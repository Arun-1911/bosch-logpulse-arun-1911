from dataclasses import replace
from datetime import datetime, timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from logpulse.analytics.pipeline import analyse_dataset
from logpulse.api.app import create_app
from logpulse.cli import app as cli
from logpulse.config import get_settings
from logpulse.detection import lifecycle as lc_mod
from logpulse.detection import windows as win
from logpulse.detection.config import DEFAULT
from logpulse.detection.pipeline import detect_dataset, lifecycle_alerts_p1
from logpulse.evaluation.detection import evaluate_detection
from logpulse.ingest.pipeline import ingest_dataset
from logpulse.storage import db
from tests.synthetic import inst, write_bgl, write_openstack

pytestmark = pytest.mark.integration


@pytest.fixture
def detected(settings):
    slow = write_openstack(settings.raw_dir / "openstack")
    ingest_dataset("openstack", settings)
    analyse_dataset("openstack", settings)
    detect_dataset("openstack", settings)
    return settings, slow


def _score(ev, protocol, detector, segment_suffix):
    return next(
        s
        for s in ev.scores
        if s.protocol == protocol and s.detector == detector and s.segment.endswith(segment_suffix)
    )


def test_slow_builds_are_flagged_early_and_normal_builds_are_not(detected):
    settings, slow = detected
    with db.session(settings.db_path, read_only=True) as con:
        rows = con.execute(
            "SELECT unit_id, detected_at, payload_json FROM anomalies WHERE detector = 'lifecycle_phase_timing'"
        ).fetchall()
    assert sorted(r[0] for r in rows) == sorted(slow)
    for _, _, payload in rows:
        assert '"boot_observed_s"' in payload and '"lead_s"' in payload


def test_evaluation_p1_p2_and_baseline(detected):
    settings, slow = detected
    ev = evaluate_detection("openstack", settings)
    p1 = _score(ev, "P1", "lifecycle_phase_timing", "abnormal.log")
    assert (p1.tp, p1.fp, p1.fn) == (2, 0, 0)
    assert p1.recall.ci95.low < 0.25 and p1.recall.ci95.high == 1.0  # 2/2 is weak evidence
    assert p1.median_lead_s > 0
    assert p1.recall_at_checkpoint["by_vm_started"] == 1.0 and p1.recall_at_checkpoint["by_image"] == 0.0
    assert _score(ev, "P1", "lifecycle_outcome_timing", "abnormal.log").median_lead_s == 0.0
    assert _score(ev, "P1", "baseline_error_level", "abnormal.log").tp == 0
    n1 = _score(ev, "P1", "lifecycle_phase_timing", "normal1.log")
    assert not n1.labelled and n1.alert_rate.k == 0 and n1.recall is None
    seq = _score(ev, "P1", "lifecycle_sequence", "normal2.log")
    assert seq.flagged == 1  # the one lifecycle with an unusual order
    assert _score(ev, "P2", "lifecycle_phase_timing", "abnormal.log").tp == 2
    labelled = {u.unit_id: u for u in ev.labelled_units}
    assert set(labelled) == set(slow) and all(u.scored for u in labelled.values())
    assert labelled[slow[0]].derived["boot_s"] > 25
    assert any("presumed-normal" in n for n in ev.notes)
    # Every P1 false positive in the labelled slice is listed, one row per unit, never a labelled unit.
    for det in ("lifecycle_phase_timing", "lifecycle_outcome_timing", "lifecycle_sequence"):
        rows = [f for f in ev.false_positives if f.detector == det]
        assert len(rows) == _score(ev, "P1", det, "abnormal.log").fp
    assert not {f.unit_id for f in ev.false_positives} & set(slow)
    assert all(f.segment.endswith("abnormal.log") for f in ev.false_positives)


def test_warmup_lifecycles_are_never_scored(detected):
    settings, _ = detected
    with db.session(settings.db_path, read_only=True) as con:
        flagged = {
            r[0] for r in con.execute("SELECT unit_id FROM anomalies WHERE unit_type = 'session'").fetchall()
        }
        run_warmup = con.execute(
            "SELECT payload_json FROM artifacts WHERE kind = 'detection_run'"
        ).fetchall()[0][0]
    assert not flagged & {inst(i) for i in range(50)}
    assert "50th completed build" in run_warmup


def test_phase_timing_is_causal(detected):
    """Alerts raised before time t are identical when every event after t is removed."""
    settings, _ = detected
    with db.session(settings.db_path, read_only=True) as con:
        lifecycles, last_ts = lc_mod.load_lifecycles(con, "openstack")
    full = {
        (a.detector, a.instance, a.alert_ts) for a in lifecycle_alerts_p1(lifecycles, last_ts, DEFAULT)[2]
    }
    for cut in sorted({a[2] for a in full}) + [last_ts]:
        t = cut + timedelta(milliseconds=1)
        truncated = []
        for lc in lifecycles:
            if lc.start_ts >= t:
                continue
            ms = {k: v for k, v in lc.milestones.items() if v[0] < t}
            truncated.append(
                replace(
                    lc,
                    milestones=ms,
                    events=[e for e in lc.events if e[1] < t],
                    build_s=lc.build_s if "built" in ms else None,
                )
            )
        part = {(a.detector, a.instance, a.alert_ts) for a in lifecycle_alerts_p1(truncated, t, DEFAULT)[2]}
        assert {a for a in full if a[2] < t} == {a for a in part if a[2] < t}


def test_window_detectors_are_causal():
    rng = np.random.default_rng(7)
    counts = rng.poisson(3.0, size=(300, 4))
    counts[250, 1] = 60  # a burst
    counts[270:, 3] = 0
    counts[:200, 2] = 0  # template 2 first appears at bin 200
    bins = [datetime(2005, 6, 1) + timedelta(hours=h) for h in range(300)]
    w = win.WindowMatrix(bins, ["T1", "T2", "T3", "T4"], counts, np.zeros(300, dtype=np.int64), 3600)
    full = win.template_bursts(w, DEFAULT, 168) + win.new_templates(w, 168)
    assert any(a.detector == "template_burst" and a.bin_index == 250 for a in full)
    assert [a.bin_index for a in full if a.detector == "new_template"] == [200]
    for k in (200, 251, 290):
        part = win.WindowMatrix(bins[:k], w.templates, counts[:k], w.errors[:k], 3600)
        got = win.template_bursts(part, DEFAULT, 168) + win.new_templates(part, 168)
        assert {(a.detector, a.bin_index) for a in got} == {
            (a.detector, a.bin_index) for a in full if a.bin_index < k
        }


def test_api_serves_anomalies_and_metrics(detected):
    settings, slow = detected
    evaluate_detection("openstack", settings)
    c = TestClient(create_app(settings))
    run = c.get("/api/datasets/openstack/detection-run").json()
    assert run["units_scored"]["session"] == 60
    counts = {d["detector"]: d["anomalies"] for d in run["detectors"]}
    assert (
        counts["template_burst"] == 0 and counts["lifecycle_phase_timing"] == 2
    )  # zero-result detectors listed
    page = c.get("/api/datasets/openstack/anomalies", params={"detector": "lifecycle_phase_timing"}).json()
    assert page["total"] == 2
    first = page["items"][0]
    assert first["detected_at"] < first["end_ts"] and first["evidence"][0]["kind"] == "session"
    detail = c.get(f"/api/datasets/openstack/anomalies/{first['anomaly_id']}").json()
    assert [e["message"].split("] ", 1)[1] for e in detail["events"]] == [
        "Creating image",
        "VM Started (Lifecycle Event)",
    ]
    by_score = c.get("/api/datasets/openstack/anomalies", params={"sort": "score"}).json()["items"]
    assert by_score[0]["severity"] == "critical"
    hidden = c.get("/api/datasets/openstack/anomalies").json()["total"]
    shown = c.get("/api/datasets/openstack/anomalies", params={"include_baselines": True}).json()["total"]
    assert shown >= hidden
    ev = c.get("/api/datasets/openstack/evaluation/detection").json()
    assert set(ev["protocols"]) == {"P1", "P2"}
    assert c.get("/api/datasets/openstack/anomalies/nope").status_code == 404
    assert c.get("/api/datasets/openstack/anomalies", params={"severity": "huge"}).status_code == 422
    assert c.get("/api/datasets/bgl/anomalies").status_code == 404


def test_evaluation_refuses_a_stale_run(detected):
    settings, _ = detected
    with pytest.raises(LookupError, match="logpulse detect"):
        evaluate_detection("openstack", settings, replace(DEFAULT, robust_z=4.0))


def test_cli_detect_and_evaluate(settings, monkeypatch):
    monkeypatch.setenv("LOGPULSE_DATA_DIR", str(settings.data_dir))
    get_settings.cache_clear()
    try:
        runner = CliRunner()
        assert runner.invoke(cli, ["detect", "openstack"]).exit_code == 1
        write_openstack(settings.raw_dir / "openstack")
        for cmd in (["ingest", "openstack"], ["analyse", "openstack"]):
            assert runner.invoke(cli, cmd).exit_code == 0
        r = runner.invoke(cli, ["detect", "openstack"])
        assert r.exit_code == 0 and "lifecycle_phase_timing" in r.output, r.output
        r = runner.invoke(cli, ["evaluate-detection", "openstack"])
        assert r.exit_code == 0 and "recall 2/2" in r.output, r.output
    finally:
        get_settings.cache_clear()


def test_bgl_evaluation_lists_each_false_positive_window(settings):
    write_bgl(settings.raw_dir / "bgl", burst_hour=400, untagged_burst_hour=452)  # hour 451 has alerts
    for stage in (ingest_dataset, analyse_dataset, detect_dataset):
        stage("bgl", settings)
    ev = evaluate_detection("bgl", settings)
    for det in ("template_burst", "new_template"):
        rows = [f for f in ev.false_positives if f.detector == det]
        assert len(rows) == _score(ev, "P1", det, "BGL.log").fp
    assert not any(f.detector.startswith("baseline") for f in ev.false_positives)
    # The untagged new template is a false positive next to an alert hour; the planted TLB burst is
    # labelled, so it is not.
    planted = [f for f in ev.false_positives if f.unit_id == "2005-06-21T20:00:00"]
    assert "new_template" in {f.detector for f in planted}
    assert all(f.adjacent_to_positive is True and f.templates for f in planted)
    assert "2005-06-19T16:00:00" not in {f.unit_id for f in ev.false_positives}
