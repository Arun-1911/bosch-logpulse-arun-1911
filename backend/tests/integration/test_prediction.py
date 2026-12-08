from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from logpulse.analytics.pipeline import analyse_dataset
from logpulse.api.app import create_app
from logpulse.cli import app as cli
from logpulse.config import get_settings
from logpulse.detection.pipeline import detect_dataset
from logpulse.domain.models import Forecast
from logpulse.evaluation.prediction import evaluate_prediction
from logpulse.ingest.pipeline import ingest_dataset
from logpulse.prediction.config import DEFAULT
from logpulse.prediction.pipeline import predict_dataset
from logpulse.storage import db
from tests.synthetic import write_bgl, write_openstack

pytestmark = pytest.mark.integration

T0 = datetime(2005, 6, 3, 0, 0)


@pytest.fixture
def bgl(settings):
    onsets = write_bgl(settings.raw_dir / "bgl")
    ingest_dataset("bgl", settings)
    analyse_dataset("bgl", settings)
    run = predict_dataset("bgl", settings)
    return settings, onsets, run


@pytest.fixture
def openstack(settings):
    slow = write_openstack(settings.raw_dir / "openstack")
    ingest_dataset("openstack", settings)
    analyse_dataset("openstack", settings)
    detect_dataset("openstack", settings)
    run = predict_dataset("openstack", settings)
    return settings, slow, run


def _forecasts(settings, ds):
    with db.session(settings.db_path, read_only=True) as con:
        rows = con.execute(
            "SELECT payload_json FROM forecasts WHERE dataset_id = ? ORDER BY issued_at", [ds]
        ).fetchall()
    return [Forecast.model_validate_json(r[0]) for r in rows]


def test_bgl_warnings_precede_planted_episodes(bgl):
    settings, onsets, run = bgl
    assert run.retrains > 0 and run.first_forecast_at is not None
    scored = [e for e in onsets if T0 + timedelta(hours=e) > run.first_forecast_at]
    assert run.target_events == len(scored)  # onsets in the scored period
    warned = [f for f in _forecasts(settings, "bgl") if f.warning]
    assert warned
    onset_ts = {T0 + timedelta(hours=e) for e in onsets}
    hits = [f for f in warned if f.issued_at in onset_ts]  # issued at the end of the hour before
    assert len(hits) >= 0.8 * len(warned)  # warnings are issued just before an onset
    assert all(f.drivers and f.evidence for f in warned)
    assert run.precursors and run.precursors[0].q_value < 0.05
    assert "LOGIN" in run.precursors[0].template
    assert run.precursors[0].relative_risk is None  # never absent before an onset: unbounded


def test_bgl_evaluation_reports_lead_time_and_baseline(bgl):
    settings, onsets, _ = bgl
    ev = evaluate_prediction("bgl", settings)
    model = next(
        s for s in ev.scores if s.against == "derived_target" and s.threshold == DEFAULT.warning_risk_index
    )
    assert model.recall.k >= 0.7 * model.recall.n and model.lift and model.lift > 3
    lab = next(s for s in ev.scores if s.against == "labels" and s.threshold == DEFAULT.warning_risk_index)
    assert lab.median_lead_s is not None and 0 < lab.median_lead_s <= 3600
    assert lab.warnings_per_day is not None and lab.warnings_per_day > 0
    base = [s for s in ev.scores if s.method.startswith("baseline")]
    assert base and all(s.threshold is None for s in base)


def test_openstack_early_warning_scored_against_both_targets(openstack):
    settings, slow, run = openstack
    assert run.retrains == 0 and run.target_events == len(slow) and not run.precursors
    assert {f.scope_id for f in _forecasts(settings, "openstack")} == set(slow)
    ev = evaluate_prediction("openstack", settings)
    by = {(s.against, s.segment): s for s in ev.scores}
    derived = by[("derived_target", "openstack_abnormal.log")]
    assert (derived.precision.k, derived.recall.k, derived.recall.n) == (2, 2, 2)
    assert derived.median_lead_s and derived.median_lead_s > 0
    labels = by[("labels", "openstack_abnormal.log")]
    assert labels.labelled and labels.recall.k == labels.recall.n == 2


def test_stale_config_and_redetect_are_refused(openstack):
    settings, _, _ = openstack
    with pytest.raises(LookupError, match="rerun: logpulse predict"):
        evaluate_prediction("openstack", settings, replace(DEFAULT, horizon_h=2))
    detect_dataset("openstack", settings)
    with db.session(settings.db_path, read_only=True) as con:
        assert db.first(con.execute("SELECT count(*) FROM forecasts"))[0] == 0
    with pytest.raises(LookupError, match="logpulse predict"):
        evaluate_prediction("openstack", settings)


def test_api_serves_forecasts_risk_and_evaluation(bgl):
    settings, _, run = bgl
    evaluate_prediction("bgl", settings)
    c = TestClient(create_app(settings))
    r = c.get("/api/datasets/bgl/prediction-run").json()
    assert r["forecasts"] == run.forecasts and "alert labels are never read" in r["method"]
    page = c.get("/api/datasets/bgl/forecasts", params={"limit": 5}).json()
    assert page["total"] == run.warnings and all(f["warning"] for f in page["items"])
    every = c.get("/api/datasets/bgl/forecasts", params={"warnings_only": False}).json()
    assert every["total"] == 600  # every hour with data; warm-up hours carry no score
    assert sum(f["score"] is not None for f in every["items"]) <= every["total"]
    risk = c.get("/api/datasets/bgl/risk").json()
    assert risk["warning_threshold"] == DEFAULT.warning_risk_index
    idx = [p["risk_index"] for p in risk["points"] if p["risk_index"] is not None]
    assert idx and all(0 <= v <= 100 for v in idx)  # null while score history is short
    assert c.get("/api/datasets/bgl/evaluation/prediction").status_code == 200
    assert c.get("/api/datasets/openstack/forecasts").status_code == 404
    assert c.get("/api/datasets/nope/risk").status_code == 404
    assert c.get("/api/datasets/bgl/forecasts", params={"limit": 0}).status_code == 422


def test_cli_predict_and_evaluate(settings, monkeypatch):
    monkeypatch.setenv("LOGPULSE_DATA_DIR", str(settings.data_dir))
    get_settings.cache_clear()
    try:
        runner = CliRunner()
        write_openstack(settings.raw_dir / "openstack")
        assert runner.invoke(cli, ["predict", "openstack"]).exit_code == 1  # nothing ingested
        for cmd in (["ingest", "openstack"], ["analyse", "openstack"], ["detect", "openstack"]):
            assert runner.invoke(cli, cmd).exit_code == 0
        r = runner.invoke(cli, ["predict", "openstack"])
        assert r.exit_code == 0 and "2 warnings" in r.output, r.output
        r = runner.invoke(cli, ["evaluate-prediction", "openstack"])
        assert r.exit_code == 0 and "recall 2/2" in r.output, r.output
    finally:
        get_settings.cache_clear()
