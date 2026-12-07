import duckdb
import pytest
from fastapi.testclient import TestClient

from logpulse.api.app import create_app
from logpulse.ingest.pipeline import ingest_dataset
from logpulse.storage import db
from tests.unit.test_bgl_parser import LINES

pytestmark = pytest.mark.integration


@pytest.fixture
def bgl_raw(settings):
    d = settings.raw_dir / "bgl"
    d.mkdir(parents=True)
    (d / "BGL.log").write_text("\n".join(LINES) + "\n", encoding="utf-8")
    return d


def test_ingest_stores_events_and_ground_truth_separately(settings, bgl_raw):
    stats = ingest_dataset("bgl", settings)
    assert stats.events_parsed == len(LINES)
    with db.session(settings.db_path, read_only=True) as con:
        assert con.execute("SELECT count(*) FROM events WHERE dataset_id='bgl'").fetchone()[0] == len(LINES)
        assert con.execute("SELECT count(*) FROM ground_truth WHERE dataset_id='bgl'").fetchone()[0] == 2
        # no stored event text carries an alert category
        leaked = con.execute(
            "SELECT count(*) FROM events WHERE raw LIKE 'KERNDTLB%' OR raw LIKE 'APPSEV%'"
        ).fetchone()[0]
        assert leaked == 0


def test_reingest_replaces_rows(settings, bgl_raw):
    ingest_dataset("bgl", settings)
    ingest_dataset("bgl", settings)
    with db.session(settings.db_path, read_only=True) as con:
        assert con.execute("SELECT count(*) FROM events").fetchone()[0] == len(LINES)


def test_ingestion_endpoint(settings, bgl_raw):
    client = TestClient(create_app(settings))
    assert client.get("/api/datasets/bgl/ingestion").status_code == 404  # no database yet
    ingest_dataset("bgl", settings)
    r = client.get("/api/datasets/bgl/ingestion")
    assert r.status_code == 200
    assert r.json()["lines_read"] == len(LINES)
    assert r.json()["malformed"] == 1
    assert client.get("/api/datasets/openstack/ingestion").status_code == 404
    assert client.get("/api/datasets/nope/ingestion").status_code == 404
    assert client.get("/api/datasets/bgl").json()["ingested"] is True


def test_v1_database_is_migrated(settings):
    settings.db_path.parent.mkdir(parents=True)
    with duckdb.connect(str(settings.db_path)) as con:
        con.execute("CREATE TABLE schema_meta (key VARCHAR PRIMARY KEY, value VARCHAR)")
        con.execute("INSERT INTO schema_meta VALUES ('schema_version', '1')")
        con.execute(
            "CREATE TABLE events (dataset_id VARCHAR NOT NULL, event_seq BIGINT NOT NULL, "
            "source_file VARCHAR NOT NULL, line_no BIGINT NOT NULL, ts TIMESTAMP, level VARCHAR, "
            "raw_level VARCHAR, service VARCHAR, component VARCHAR, host VARCHAR, pid BIGINT, "
            "session_id VARCHAR, request_id VARCHAR, message VARCHAR, raw VARCHAR NOT NULL)"
        )
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        cols = {r[0] for r in con.execute("DESCRIBE events").fetchall()}
        assert {"record_seq", "parse_status"} <= cols
        assert db.schema_version(con) == db.SCHEMA_VERSION
