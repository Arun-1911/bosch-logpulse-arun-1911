"""``logpulse detect``: run every applicable detector under protocol P1 and store the anomalies."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta

import duckdb
import polars as pl

from logpulse.config import Settings
from logpulse.detection import lifecycle as lc_mod
from logpulse.detection import windows as win
from logpulse.detection.config import DEFAULT, DetectionConfig
from logpulse.detection.lifecycle import Lifecycle, LifecycleAlert
from logpulse.detection.windows import WindowAlert, WindowMatrix
from logpulse.domain.models import Anomaly, DetectionRun, DetectorSummary, EvidenceRef, Severity
from logpulse.storage import db
from logpulse.templates.miner import config_for

ARTIFACT = "detection_run"
DESCRIPTIONS = {
    "lifecycle_phase_timing": "Early warning: a VM build phase (claim, prepare, boot, spawn) ran past its "
    "robust threshold from earlier builds. Fires before the build finishes.",
    "lifecycle_outcome_timing": "At completion: the derived build time ('Took N seconds to build') exceeds "
    "its robust threshold from earlier builds.",
    "lifecycle_sequence": "A VM lifecycle contains a template transition never logged before.",
    "template_burst": "A template's count in a time bin is improbably high given all earlier bins "
    "(negative binomial / Poisson tail).",
    "new_template": "A template appears for the first time after the warm-up.",
    "baseline_error_level": "Baseline for comparison: any ERROR or CRITICAL line.",
}


def severity_for(ratio: float) -> Severity:
    if ratio >= 3:
        return Severity.CRITICAL
    if ratio >= 2:
        return Severity.HIGH
    if ratio >= 1.5:
        return Severity.MEDIUM
    return Severity.LOW


def _lifecycle_anomaly(dataset_id: str, a: LifecycleAlert, lc: Lifecycle, cfg: DetectionConfig) -> Anomaly:
    threshold = cfg.robust_z if a.detector.endswith("timing") else 1.0
    if a.detector == "lifecycle_sequence":
        sev = Severity.HIGH if a.score >= 4 else Severity.MEDIUM if a.score >= 2 else Severity.LOW
    elif a.detector == "baseline_error_level":
        sev = Severity.MEDIUM
    else:
        sev = severity_for(a.score / threshold)
    titles = {
        "lifecycle_phase_timing": "Slow VM build phase",
        "lifecycle_outcome_timing": "Slow VM build (derived build time)",
        "lifecycle_sequence": "Unusual event sequence in VM lifecycle",
        "baseline_error_level": "ERROR/CRITICAL lines in VM lifecycle",
    }
    last = lc.events[-1][1]
    return Anomaly(
        anomaly_id=f"{a.detector}:{lc.instance}",
        dataset_id=dataset_id,
        detector=a.detector,
        unit_type="session",
        unit_id=lc.instance,
        start_ts=lc.start_ts,
        end_ts=max(last, a.alert_ts),
        score=a.score,
        threshold=threshold,
        severity=sev,
        title=f"{titles[a.detector]}: instance {lc.instance[:8]}",
        summary=a.reason,
        service="nova-compute",
        detected_at=a.alert_ts,
        metrics={k: float(v) for k, v in a.metrics.items()}
        | ({"lead_s": a.lead_s} if a.lead_s is not None else {}),
        evidence=[EvidenceRef(kind="session", ref=lc.instance, note=f"VM lifecycle in {lc.segment}")]
        + [EvidenceRef(kind="event", ref=str(s), note="supporting log line") for s in a.evidence_seqs]
        + [EvidenceRef(kind="metric", ref=k, note=str(v)) for k, v in a.metrics.items()],
    )


def _window_anomaly(
    dataset_id: str, a: WindowAlert, w: WindowMatrix, template_levels: dict[str, dict[str, int]]
) -> Anomaly:
    if a.detector == "new_template":
        levels = set().union(*(template_levels.get(t, {}) for t in a.templates))
        sev = (
            Severity.HIGH
            if levels & {"ERROR", "CRITICAL"}
            else Severity.MEDIUM
            if "WARNING" in levels
            else Severity.LOW
        )
        title = "New log template: " + ", ".join(a.templates[:3])
    elif a.detector == "template_burst":
        sev = severity_for(a.score / a.threshold)
        title = f"Template burst: {a.templates[0]}"
    else:
        sev = Severity.MEDIUM
        title = "ERROR/CRITICAL lines in window"
    return Anomaly(
        anomaly_id=f"{a.detector}:{a.bin_start.isoformat()}",
        dataset_id=dataset_id,
        detector=a.detector,
        unit_type="window",
        unit_id=a.bin_start.isoformat(),
        start_ts=a.bin_start,
        end_ts=a.bin_start + timedelta(seconds=w.bin_seconds),
        score=a.score,
        threshold=a.threshold,
        severity=sev,
        title=title,
        summary=a.reason,
        detected_at=a.bin_start + timedelta(seconds=w.bin_seconds),
        metrics={k: float(v) for k, v in a.metrics.items()},
        evidence=[EvidenceRef(kind="template", ref=t, note="involved template") for t in a.templates]
        + [EvidenceRef(kind="metric", ref=k, note=str(v)) for k, v in a.metrics.items()],
    )


def lifecycle_alerts_p1(
    lifecycles: list[Lifecycle], last_ts: datetime, cfg: DetectionConfig
) -> tuple[datetime | None, list[Lifecycle], list[LifecycleAlert]]:
    """Protocol P1: expanding baselines over every earlier lifecycle; score builds after the warm-up."""
    w_end = lc_mod.warmup_end(lifecycles, cfg.warmup_lifecycles)
    scored = [lc for lc in lifecycles if w_end is not None and lc.start_ts >= w_end]
    factory = lc_mod.expanding(cfg)
    alerts = (
        lc_mod.phase_timing(scored, lifecycles, factory, last_ts)
        + lc_mod.outcome_timing(scored, lifecycles, factory)
        + lc_mod.sequence_novelty(scored, lifecycles, causal=True)
        + lc_mod.error_level(scored)
    )
    return w_end, scored, alerts


def detect_dataset(dataset_id: str, settings: Settings, cfg: DetectionConfig = DEFAULT) -> DetectionRun:
    started = time.perf_counter()
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        mined = db.first(
            con.execute("SELECT count(*) FROM event_templates WHERE dataset_id = ?", [dataset_id])
        )
        if not mined or not mined[0]:
            raise LookupError(f"Templates not mined for '{dataset_id}'. Run: logpulse analyse {dataset_id}")
        anomalies, run = _detect(con, dataset_id, cfg)
        rows = pl.DataFrame(
            [
                {
                    "dataset_id": a.dataset_id,
                    "anomaly_id": a.anomaly_id,
                    "detector": a.detector,
                    "unit_type": a.unit_type,
                    "unit_id": a.unit_id,
                    "start_ts": a.start_ts,
                    "end_ts": a.end_ts,
                    "detected_at": a.detected_at,
                    "score": a.score,
                    "threshold": a.threshold,
                    "severity": a.severity.value,
                    "payload_json": a.model_dump_json(),
                }
                for a in anomalies
            ],
            schema_overrides={
                "start_ts": pl.Datetime("us"),
                "end_ts": pl.Datetime("us"),
                "detected_at": pl.Datetime("us"),
            },
        )
        db.replace_rows(con, "anomalies", dataset_id, rows)
        # incidents are built from these anomalies: drop them so nothing stale is served
        con.execute("DELETE FROM incidents WHERE dataset_id = ?", [dataset_id])
        db.clear_rca(con, dataset_id)
        con.execute(
            "DELETE FROM artifacts WHERE dataset_id = ? "
            "AND kind IN ('correlation_run', 'correlation_evaluation')",
            [dataset_id],
        )
        if dataset_id == "openstack":  # OpenStack early warnings are read from these anomalies
            con.execute("DELETE FROM forecasts WHERE dataset_id = ?", [dataset_id])
            con.execute(
                "DELETE FROM artifacts WHERE dataset_id = ? "
                "AND kind IN ('prediction_run', 'prediction_evaluation')",
                [dataset_id],
            )
        run = run.model_copy(update={"duration_s": round(time.perf_counter() - started, 2)})
        db.put_artifact(con, dataset_id, ARTIFACT, run)
    return run


def _detect(
    con: duckdb.DuckDBPyConnection, dataset_id: str, cfg: DetectionConfig
) -> tuple[list[Anomaly], DetectionRun]:
    anomalies: list[Anomaly] = []
    units: dict[str, int] = {}
    w_end = None
    warmup_text = []
    if dataset_id == "openstack":
        lifecycles, last_ts = lc_mod.load_lifecycles(con, dataset_id)
        w_end, scored, alerts = lifecycle_alerts_p1(lifecycles, last_ts, cfg)
        by_id = {lc.instance: lc for lc in lifecycles}
        anomalies += [_lifecycle_anomaly(dataset_id, a, by_id[a.instance], cfg) for a in alerts]
        units["session"] = len(scored)
        warmup_text.append(
            f"VM lifecycles starting before the {cfg.warmup_lifecycles}th completed build ({w_end}) "
            "are not scored"
        )
    w = win.load_windows(con, dataset_id)
    warm = cfg.warmup_bins(dataset_id)
    levels = {
        tid: json.loads(lv)
        for tid, lv in con.execute(
            "SELECT template_id, levels_json FROM templates WHERE dataset_id = ?", [dataset_id]
        ).fetchall()
    }
    walerts = win.template_bursts(w, cfg, warm) + win.new_templates(w, warm) + win.error_bins(w, warm)
    anomalies += [_window_anomaly(dataset_id, a, w, levels) for a in walerts]
    units["window"] = max(0, len(w.bins) - warm)
    warmup_text.append(
        f"the first {warm} active {w.bin_seconds}-second bins are warm-up for window detectors"
    )
    ran = ["template_burst", "new_template", "baseline_error_level"]
    if dataset_id == "openstack":
        ran += ["lifecycle_phase_timing", "lifecycle_outcome_timing", "lifecycle_sequence"]
    # Every detector that ran is listed, including those that found nothing.
    counts: dict[str, tuple[str, int]] = {
        d: ("session" if d.startswith("lifecycle") else "window", 0) for d in ran
    }
    for a in anomalies:
        unit, n = counts[a.detector]
        counts[a.detector] = (unit, n + 1)
    run = DetectionRun(
        dataset_id=dataset_id,
        generated_at=datetime.now(UTC),
        config_hash=cfg.config_hash,
        config=cfg.as_dict(),
        template_config_hash=config_for(dataset_id).config_hash,
        warmup="; ".join(warmup_text) + ".",
        warmup_end=w_end,
        units_scored=units,
        detectors=[
            DetectorSummary(
                detector=d,
                unit_type=u,
                is_baseline=d.startswith("baseline"),
                anomalies=n,
                description=DESCRIPTIONS[d],
            )
            for d, (u, n) in sorted(counts.items())
        ],
        duration_s=0.0,
    )
    return anomalies, run
