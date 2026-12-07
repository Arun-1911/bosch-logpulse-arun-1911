import duckdb
import polars as pl
import pytest
from fastapi.testclient import TestClient

from logpulse.api.app import create_app
from logpulse.domain.events import empty_ground_truth
from logpulse.storage import db
from tests.conftest import make_events

pytestmark = pytest.mark.integration


def test_init_schema_is_idempotent(settings):
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        db.init_schema(con)
        assert db.schema_version(con) == db.SCHEMA_VERSION


def test_replace_dataset_roundtrip_and_replacement(settings, parse_output):
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        db.replace_dataset(con, parse_output.events, parse_output.ground_truth, parse_output.stats)
        db.replace_dataset(con, parse_output.events, parse_output.ground_truth, parse_output.stats)
        assert con.execute("SELECT count(*) FROM events").fetchone()[0] == 3
        status = db.dataset_status(con)
        assert status["openstack"]["event_count"] == 3
        assert status["openstack"]["stats"]["lines_read"] == 3


def test_replace_dataset_rolls_back_on_failure(settings, parse_output):
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        db.replace_dataset(con, parse_output.events, parse_output.ground_truth, parse_output.stats)
        broken = parse_output.events.with_columns(pl.lit(None, dtype=pl.String).alias("raw"))  # NOT NULL
        with pytest.raises(duckdb.Error):
            db.replace_dataset(con, broken, empty_ground_truth(), parse_output.stats)
        assert con.execute("SELECT count(*) FROM events").fetchone()[0] == 3


def test_labels_are_stored_apart_from_events(settings, parse_output):
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        cols = {r[0] for r in con.execute("DESCRIBE events").fetchall()}
        assert not {"label", "category"} & cols


def test_health_reports_missing_database(settings):
    client = TestClient(create_app(settings))
    body = client.get("/api/health").json()
    assert body["status"] == "degraded"
    assert body["database"] == "missing"


def test_health_ok_after_init(settings):
    with db.session(settings.db_path) as con:
        db.init_schema(con)
    body = TestClient(create_app(settings)).get("/api/health").json()
    assert body == {
        "status": "ok",
        "version": body["version"],
        "database": "ready",
        "schema_version": db.SCHEMA_VERSION,
        "detail": None,
    }


def test_datasets_endpoint_reflects_ingestion(settings, parse_output):
    client = TestClient(create_app(settings))
    before = {d["dataset_id"]: d for d in client.get("/api/datasets").json()}
    assert before["openstack"]["ingested"] is False
    assert before["openstack"]["raw_available"] is False
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        db.replace_dataset(con, make_events(), empty_ground_truth(), parse_output.stats)
    one = client.get("/api/datasets/openstack").json()
    assert one["ingested"] is True and one["event_count"] == 3


def test_unknown_dataset_is_404(settings):
    r = TestClient(create_app(settings)).get("/api/datasets/hdfs")
    assert r.status_code == 404
