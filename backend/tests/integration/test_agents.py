"""The agent graph on synthetic OpenStack data: same stored results as the stage commands, served by the API."""

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from logpulse.agents.graph import run_agents
from logpulse.api.app import create_app
from logpulse.cli import app as cli
from logpulse.config import Settings
from logpulse.ingest.pipeline import ingest_dataset
from logpulse.prediction.pipeline import predict_dataset
from logpulse.storage import db
from tests.integration.test_rca import add_split_build, run_pipeline
from tests.synthetic import write_openstack


def _settings(root):
    s = Settings(data_dir=root / "data", _env_file=None)
    write_openstack(s.raw_dir / "openstack")
    add_split_build(s.raw_dir / "openstack")
    return s


def _stored(s):
    with db.session(s.db_path, read_only=True) as con:
        return {
            "incidents": con.execute(
                "SELECT incident_id, start_ts, end_ts, n_anomalies, payload_json FROM incidents ORDER BY incident_id"
            ).fetchall(),
            "root_causes": con.execute(
                "SELECT incident_id, payload_json FROM root_causes ORDER BY incident_id"
            ).fetchall(),
        }


def test_graph_run_stores_what_the_stage_commands_store_and_the_api_serves_it(tmp_path, monkeypatch):
    direct = _settings(tmp_path / "direct")
    run_pipeline(direct, "openstack")
    predict_dataset("openstack", direct)

    graph = _settings(tmp_path / "graph")
    ingest_dataset("openstack", graph)
    run = run_agents("openstack", graph, evaluate=True)
    assert run.status == "ok" and all(s.status == "ok" for s in run.steps)
    assert [s.agent for s in run.steps][-1] == "evaluator"
    assert "templates skipped" in run.steps[-1].summary  # no annotations in the synthetic data
    assert _stored(graph) == _stored(direct) and _stored(graph)["incidents"]

    monkeypatch.setenv("LOGPULSE_DATA_DIR", str(graph.data_dir))
    with TestClient(create_app(graph)) as client:
        body = client.get("/api/datasets/openstack/agents").json()
        assert body["last_run"]["status"] == "ok"
        assert [n["id"] for n in body["nodes"] if n["reads_labels"]] == ["evaluator"]
        assert client.get("/api/datasets/nope/agents").status_code == 404

    from logpulse.config import get_settings

    get_settings.cache_clear()
    try:
        out = CliRunner().invoke(cli, ["agents", "run", "openstack", "--from", "root_cause_analyst"])
    finally:
        get_settings.cache_clear()
    assert out.exit_code == 0, out.output
    assert "root_cause_analyst  ok" in out.output and "template_miner" not in out.output
