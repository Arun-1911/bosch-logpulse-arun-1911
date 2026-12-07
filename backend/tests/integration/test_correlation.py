import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from logpulse.analytics.pipeline import analyse_dataset
from logpulse.api.app import create_app
from logpulse.cli import app as cli
from logpulse.config import get_settings
from logpulse.correlation.pipeline import correlate_dataset
from logpulse.detection.pipeline import detect_dataset
from logpulse.domain.models import Incident
from logpulse.evaluation.correlation import evaluate_correlation
from logpulse.ingest.pipeline import ingest_dataset
from logpulse.storage import db
from tests.synthetic import write_openstack

pytestmark = pytest.mark.integration


@pytest.fixture
def correlated(settings):
    slow = write_openstack(settings.raw_dir / "openstack", slow=(60, 61, 65))  # 60 and 61 overlap in time
    ingest_dataset("openstack", settings)
    analyse_dataset("openstack", settings)
    detect_dataset("openstack", settings)
    run = correlate_dataset("openstack", settings)
    return settings, slow, run


def _incidents(settings):
    with db.session(settings.db_path, read_only=True) as con:
        rows = con.execute("SELECT payload_json FROM incidents ORDER BY incident_id").fetchall()
    return [Incident.model_validate_json(r[0]) for r in rows]


def test_overlapping_slow_builds_form_one_incident(correlated):
    settings, slow, run = correlated
    by_size = sorted(_incidents(settings), key=lambda i: -len(i.anomaly_ids))
    big = by_size[0]
    sessions = {e.ref for e in big.evidence if e.kind == "session"}
    assert sessions == {slow[0], slow[1]}
    assert len(big.anomaly_ids) == 4  # phase + outcome timing for each build
    assert set(big.correlation_basis) == {"same_session", "temporal_proximity", "same_service"}
    alone = next(i for i in by_size if slow[2] in {e.ref for e in i.evidence if e.kind == "session"})
    assert alone.correlation_basis == ["same_session"] and len(alone.anomaly_ids) == 2
    assert big.severity == "critical" and big.detected_at < big.end_ts


def test_every_incident_cites_evidence_and_explains_itself(correlated):
    settings, _, run = correlated
    incidents = _incidents(settings)
    assert len(incidents) == run.incidents
    for inc in incidents:
        assert inc.evidence and {e.kind for e in inc.evidence} >= {"anomaly"}
        assert len(inc.anomaly_ids) == 1 or inc.links
        for lk in inc.links:
            assert lk.basis and {lk.source, lk.target} <= set(inc.anomaly_ids)


def test_shared_context_request_is_excluded_as_a_hub(correlated):
    _, _, run = correlated
    # every synthetic line carries the same request id, so it spans all 110 VM sessions
    assert list(run.hub_keys_excluded.values()) == [110]
    assert "same_request" not in run.basis_counts


def test_evaluation_counts_labelled_instances(correlated):
    settings, slow, _ = correlated
    ev = evaluate_correlation("openstack", settings)
    ab = ev.scores[0]
    assert ab.segment == "openstack_abnormal.log" and ab.labelled
    assert (ab.positive_coverage.k, ab.positive_coverage.n) == (3, 3)
    assert ab.incident_precision.k == ab.incident_precision.n == 2
    assert ab.incidents_per_covered_positive == pytest.approx(2 / 3, abs=1e-3)
    assert ev.positive_incidents[slow[0]] == ev.positive_incidents[slow[1]] != ev.positive_incidents[slow[2]]
    assert all(not s.labelled and s.incident_precision is None for s in ev.scores[1:])


def test_redetecting_clears_stale_incidents(correlated):
    settings, _, _ = correlated
    detect_dataset("openstack", settings)
    with db.session(settings.db_path, read_only=True) as con:
        assert db.first(con.execute("SELECT count(*) FROM incidents"))[0] == 0
    with pytest.raises(LookupError, match="logpulse correlate"):
        evaluate_correlation("openstack", settings)


def test_api_serves_incidents_and_graphs(correlated):
    settings, slow, _ = correlated
    evaluate_correlation("openstack", settings)
    c = TestClient(create_app(settings))
    run = c.get("/api/datasets/openstack/correlation-run").json()
    assert run["hub_keys_excluded"] and "method" in run
    page = c.get("/api/datasets/openstack/incidents", params={"sort": "size"}).json()
    first = page["items"][0]
    assert len(first["anomaly_ids"]) == 4
    assert c.get("/api/datasets/openstack/incidents", params={"basis": "same_service"}).json()["total"] == 1
    assert c.get("/api/datasets/openstack/incidents", params={"min_anomalies": 3}).json()["total"] == 1
    detail = c.get(f"/api/datasets/openstack/incidents/{first['incident_id']}").json()
    assert len(detail["anomalies"]) == 4
    g = detail["graph"]
    ids = {n["id"] for n in g["nodes"]}
    assert {f"session:{slow[0]}", f"session:{slow[1]}"} <= ids
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])
    assert any(e["relation"] == "correlated_with" and "same_service" in e["basis"] for e in g["edges"])
    assert any(n["kind"] == "event" and "Creating image" in n["label"] for n in g["nodes"])
    assert "not causation" in g["caveat"]
    assert c.get("/api/datasets/openstack/evaluation/correlation").status_code == 200
    assert c.get("/api/datasets/openstack/incidents/INC-9999").status_code == 404
    assert c.get("/api/datasets/openstack/incidents", params={"basis": "vibes"}).status_code == 422
    assert c.get("/api/datasets/bgl/incidents").status_code == 404


def test_cli_correlate_and_evaluate(settings, monkeypatch):
    monkeypatch.setenv("LOGPULSE_DATA_DIR", str(settings.data_dir))
    get_settings.cache_clear()
    try:
        runner = CliRunner()
        write_openstack(settings.raw_dir / "openstack")
        for cmd in (["ingest", "openstack"], ["analyse", "openstack"]):
            assert runner.invoke(cli, cmd).exit_code == 0
        assert runner.invoke(cli, ["correlate", "openstack"]).exit_code == 1  # detection missing
        assert runner.invoke(cli, ["detect", "openstack"]).exit_code == 0
        r = runner.invoke(cli, ["correlate", "openstack"])
        assert r.exit_code == 0 and "excluded hub request" in r.output, r.output
        r = runner.invoke(cli, ["evaluate-correlation", "openstack"])
        assert r.exit_code == 0 and "positives covered 2/2" in r.output, r.output
    finally:
        get_settings.cache_clear()
