from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from logpulse.analytics.pipeline import analyse_dataset
from logpulse.api.app import create_app
from logpulse.cli import app as cli
from logpulse.config import get_settings
from logpulse.correlation.config import DEFAULT as CORR_DEFAULT
from logpulse.correlation.pipeline import correlate_dataset
from logpulse.detection.pipeline import detect_dataset
from logpulse.domain.models import Recommendation, RootCauseAnalysis
from logpulse.evaluation.rca import evaluate_rca
from logpulse.ingest.openstack import LOG_FILES
from logpulse.ingest.pipeline import ingest_dataset
from logpulse.rca.config import DEFAULT
from logpulse.rca.pipeline import analyse_dataset as rca_dataset
from logpulse.storage import db
from tests.synthetic import STARTS, build_lines, inst, write_bgl, write_openstack

pytestmark = pytest.mark.integration
GAP_BUILD = 200  # instance index of the build split across the normal1 / normal2 slices


def add_split_build(raw):
    """A build that starts at the end of normal1 and finishes in normal2, like 0f079bdd in the real data."""
    t0 = STARTS[1] + timedelta(minutes=15)
    extra = (STARTS[2] - t0).total_seconds() + 20
    lines = build_lines(GAP_BUILD, t0, extra_boot=extra)
    for name, keep in ((LOG_FILES[1], lambda t: t < STARTS[2]), (LOG_FILES[2], lambda t: t >= STARTS[2])):
        path = raw / name
        old = path.read_text(encoding="utf-8").splitlines()
        new = sorted(old + [text for t, text in lines if keep(t)])
        path.write_text("\n".join(new) + "\n", encoding="utf-8")


def run_pipeline(settings, ds, corr=CORR_DEFAULT):
    ingest_dataset(ds, settings)
    analyse_dataset(ds, settings)
    detect_dataset(ds, settings)
    correlate_dataset(ds, settings, corr)
    return rca_dataset(ds, settings)


@pytest.fixture
def openstack(settings):
    slow = write_openstack(settings.raw_dir / "openstack")
    add_split_build(settings.raw_dir / "openstack")
    return settings, slow, run_pipeline(settings, "openstack")


@pytest.fixture
def bgl(settings):
    """Older BGL path: rack grouping switched off, so the window detectors' anomalies form the incidents."""
    write_bgl(settings.raw_dir / "bgl", burst_hour=400)
    return settings, run_pipeline(settings, "bgl", replace(CORR_DEFAULT, rack_detector="(off)"))


@pytest.fixture
def bgl_racks(settings):
    """Default BGL path: rack alerts grouped. The recurring alert episodes after the rack detector's split
    log the TLB template; the one-off burst before the split keeps that template from counting as routine."""
    write_bgl(settings.raw_dir / "bgl", burst_hour=400)
    return settings, run_pipeline(settings, "bgl")


def _analyses(settings, ds):
    with db.session(settings.db_path, read_only=True) as con:
        rows = con.execute(
            "SELECT payload_json FROM root_causes WHERE dataset_id = ? ORDER BY incident_id", [ds]
        ).fetchall()
    return [RootCauseAnalysis.model_validate_json(r[0]) for r in rows]


def _recs(settings, ds):
    with db.session(settings.db_path, read_only=True) as con:
        rows = con.execute("SELECT payload_json FROM recommendations WHERE dataset_id = ?", [ds]).fetchall()
    return [Recommendation.model_validate_json(r[0]) for r in rows]


def _for(analyses, instance):
    return next(a for a in analyses if any(e.ref == instance for h in a.hypotheses for e in h.evidence))


def test_slow_builds_are_localised_to_the_boot_phase(openstack):
    settings, slow, run = openstack
    analyses = _analyses(settings, "openstack")
    assert run.incidents == len(analyses) and run.config_hash == DEFAULT.config_hash
    for unit in slow:
        a = _for(analyses, unit)
        top = a.hypotheses[0]
        assert (top.kind, top.subject, top.support) == ("phase_delay", "boot", "strong")
        rejected = {h.subject for h in a.considered if h.kind == "phase_delay"}
        assert rejected == {"claim", "prepare", "spawn"}  # the other phases were checked and were normal
        assert a.explained and a.caveats[0].startswith("Hypotheses are associations")


def test_a_gap_in_collection_is_named_before_the_slow_phase(openstack):
    settings, _, _ = openstack
    a = _for(_analyses(settings, "openstack"), inst(GAP_BUILD))
    top = a.hypotheses[0]
    assert top.kind == "collection_gap" and top.metrics["gap_s"] > 14 * 3600
    assert not any(h.kind == "phase_delay" for h in a.hypotheses)  # its boot time is not claimed as slow
    recs = [r for r in _recs(settings, "openstack") if r.incident_id == a.incident_id]
    assert recs[0].playbook_id == "GAP-1" and recs[0].priority == "high"
    assert not any(r.playbook_id.startswith("OS-BOOT") for r in recs)


def test_every_recommendation_cites_a_supported_hypothesis(openstack):
    settings, _, run = openstack
    hyps = {h.hypothesis_id: a for a in _analyses(settings, "openstack") for h in a.hypotheses}
    recs = _recs(settings, "openstack")
    assert recs and run.recommendations == len(recs)
    for r in recs:
        assert r.hypothesis_id in hyps and hyps[r.hypothesis_id].incident_id == r.incident_id
        assert r.triggered_by[0].kind == "incident" and len(r.triggered_by) > 1
        assert not any("n/a" in act for act in r.actions)
    assert {"OS-BOOT-1", "OS-BOOT-2", "GAP-1"} <= set(run.playbook_hits)


def test_openstack_evaluation_lists_labelled_instances_without_scoring(openstack):
    settings, slow, _ = openstack
    ev = evaluate_rca("openstack", settings)
    assert ev.scores == [] and set(ev.checks) == set(slow)
    assert all("boot phase overran" in text for text in ev.checks.values())
    assert any("not the injected fault" in n for n in ev.notes)


def test_bgl_points_at_the_labelled_failure_type(bgl):
    settings, run = bgl
    assert run.incidents > 0 and run.explained > 0
    tlb = [
        h
        for a in _analyses(settings, "bgl")
        for h in a.hypotheses
        if "TLB" in h.detail and h.kind != "first_failure"  # rack alerts are mixed in when grouping is off
    ]
    assert tlb and all(h.component == "KERNEL" for h in tlb)
    assert any(h.rank == 1 and h.location == "R02-M1-N0-C:J12-U11" for h in tlb)  # the burst's single node
    assert "BGL-HW-1" in run.playbook_hits
    ev = evaluate_rca("bgl", settings)
    by = {s.method: s for s in ev.scores}
    first = by["root-cause analysis, first-ranked hypothesis"]
    assert first.incidents > 0 and first.hits.k > 0
    template_rows = [s for s in ev.scores if "famil" not in s.method]
    assert len(template_rows) == 4 and all(s.incidents == first.incidents for s in template_rows)


def test_bgl_rack_incident_names_the_first_failure_family(bgl_racks):
    settings, run = bgl_racks
    analyses = _analyses(settings, "bgl")
    ff = [a.hypotheses[0] for a in analyses if any(h.kind == "first_failure" for h in a.hypotheses)]
    assert ff and run.explained > 0
    top = ff[0]
    assert "TLB" in top.detail
    assert (top.kind, top.component, top.support) == ("first_failure", "memory_cpu", "moderate")
    assert top.p_value is None and any(e.kind == "event" for e in top.evidence)
    recs = [r for r in _recs(settings, "bgl") if r.hypothesis_id == top.hypothesis_id]
    assert recs and recs[0].playbook_id == "BGL-FF-memory_cpu"
    assert not any("n/a" in act for r in recs for act in r.actions)
    ev = evaluate_rca("bgl", settings)
    fam = {s.method: s for s in ev.scores if "famil" in s.method}
    hit = fam["first-failure family = family of the first alert line on the incident's racks"]
    assert hit.incidents > 0 and hit.hits.k > 0


def test_recorrelating_clears_analyses_and_stale_config_is_refused(openstack):
    settings, _, _ = openstack
    with pytest.raises(LookupError, match="rerun: logpulse rca"):
        evaluate_rca("openstack", settings, replace(DEFAULT, min_count=4))
    correlate_dataset("openstack", settings)
    with db.session(settings.db_path, read_only=True) as con:
        assert db.first(con.execute("SELECT count(*) FROM root_causes"))[0] == 0
        assert db.first(con.execute("SELECT count(*) FROM recommendations"))[0] == 0
    with pytest.raises(LookupError, match="logpulse rca"):
        evaluate_rca("openstack", settings)


def test_api_serves_analyses_and_recommendations(openstack):
    settings, slow, run = openstack
    evaluate_rca("openstack", settings)
    c = TestClient(create_app(settings))
    assert c.get("/api/datasets/openstack/rca-run").json()["incidents"] == run.incidents
    page = c.get("/api/datasets/openstack/root-causes", params={"kind": "phase_delay"}).json()
    assert page["total"] >= 1 and all(i["hypotheses"][0]["kind"] == "phase_delay" for i in page["items"])
    assert c.get("/api/datasets/openstack/root-causes", params={"explained": False}).status_code == 200
    first = page["items"][0]["incident_id"]
    detail = c.get(f"/api/datasets/openstack/root-causes/{first}").json()
    assert detail["analysis"]["incident_id"] == first and detail["recommendations"]
    summary = c.get("/api/datasets/openstack/recommendations").json()
    assert summary[0]["priority"] == "high" and summary[0]["example"]["triggered_by"]
    assert sum(s["incidents"] for s in summary) >= len({r.incident_id for r in _recs(settings, "openstack")})
    assert c.get("/api/datasets/openstack/evaluation/rca").json()["checks"]
    assert c.get("/api/datasets/openstack/root-causes/INC-9999").status_code == 404
    assert c.get("/api/datasets/openstack/root-causes", params={"kind": "vibes"}).status_code == 422
    assert c.get("/api/datasets/bgl/rca-run").status_code == 404


def test_cli_rca_and_evaluate(settings, monkeypatch):
    monkeypatch.setenv("LOGPULSE_DATA_DIR", str(settings.data_dir))
    get_settings.cache_clear()
    try:
        runner = CliRunner()
        write_openstack(settings.raw_dir / "openstack")
        for cmd in (["ingest", "openstack"], ["analyse", "openstack"], ["detect", "openstack"]):
            assert runner.invoke(cli, cmd).exit_code == 0
        assert runner.invoke(cli, ["rca", "openstack"]).exit_code == 1  # incidents missing
        assert runner.invoke(cli, ["correlate", "openstack"]).exit_code == 0
        r = runner.invoke(cli, ["rca", "openstack"])
        assert r.exit_code == 0 and "phase_delay" in r.output, r.output
        r = runner.invoke(cli, ["evaluate-rca", "openstack"])
        assert r.exit_code == 0 and "boot phase overran" in r.output, r.output
    finally:
        get_settings.cache_clear()


def test_time_to_clear_and_timeline_are_served_and_used_by_the_advisor(bgl_racks):
    from logpulse.advisor.service import ask
    from logpulse.domain.models import RecoveryEvaluation, RecoveryRun

    settings, run = bgl_racks
    evaluate_rca("bgl", settings)
    with db.session(settings.db_path, read_only=True) as con:
        rec = db.get_artifact(con, "bgl", "incident_recovery", RecoveryRun)
        ev = db.get_artifact(con, "bgl", "recovery_evaluation", RecoveryEvaluation)
    assert rec is not None and len(rec.estimates) == run.incidents
    assert ev is not None and ev.scores[0].scored == rec.with_estimate
    for e in rec.estimates:  # every incident in the basis had ended before this one's first alert
        assert e.median_min is None or e.earlier >= rec.config["min_earlier"]
    c = TestClient(create_app(settings))
    iid = rec.estimates[-1].incident_id
    tl = c.get(f"/api/datasets/bgl/incidents/{iid}/timeline").json()
    kinds = [e["kind"] for e in tl["events"]]
    assert kinds[0] == "incident_start" and "incident_end" in kinds and "alert" in kinds
    assert [e["ts"] for e in tl["events"]] == sorted(e["ts"] for e in tl["events"])  # expected may come last
    assert tl["tier"] is not None and "tier" in kinds
    assert c.get("/api/datasets/bgl/incidents/INC-9999/timeline").status_code == 404
    with db.session(settings.db_path, read_only=True) as con:
        a = ask(con, settings, "bgl", f"Why did {iid} happen?", mode="offline")
        b = ask(con, settings, "bgl", "How long do incidents take to recover?", mode="offline")
    assert a.grounding.passed and "Risk tier:" in a.answer and "Why:" in a.answer
    assert b.grounding.passed and "Expected time to clear" in b.answer
