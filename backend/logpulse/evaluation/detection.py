"""Detection metrics under the causal protocol P1 and the cross-segment protocol P2.

This module reads labels (``ground_truth``); detectors never do. Protocols are described in
docs/DATASET_COMPARISON.md section 9.
"""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from datetime import UTC, datetime, timedelta

import duckdb
from scipy import stats

from logpulse.config import Settings
from logpulse.detection import lifecycle as lc_mod
from logpulse.detection.config import DEFAULT, REVISIONS, DetectionConfig
from logpulse.detection.lifecycle import PHASES, Lifecycle, LifecycleAlert
from logpulse.detection.pipeline import ARTIFACT as RUN_ARTIFACT
from logpulse.domain.models import (
    DetectionEvaluation,
    DetectionRun,
    DetectorScore,
    FalsePositive,
    Interval,
    LabelledUnit,
    Rate,
    UnlabelledFinding,
)
from logpulse.storage import db
from logpulse.templates.miner import config_for

ARTIFACT = "detection_evaluation"
RACK_ARTIFACT = "rack_evaluation"
PROTOCOLS = {
    "P1": "Causal replay in global time order; every baseline uses only data logged before the decision; "
    "nothing is scored during the warm-up. The primary protocol for all claims.",
    "P2": "Cross-segment check (OpenStack only): baselines fitted once on normal1, then applied to the "
    "abnormal slice and normal2. normal1 was logged two days AFTER the abnormal slice, so this is not a "
    "prediction claim.",
}
LIFECYCLE_DETECTORS = ("lifecycle_phase_timing", "lifecycle_outcome_timing", "lifecycle_sequence")
ABNORMAL, NORMAL1, NORMAL2 = "openstack_abnormal.log", "openstack_normal1.log", "openstack_normal2.log"


def rate(k: int, n: int) -> Rate:
    """Proportion with a two-sided 95% Clopper-Pearson interval."""
    if n == 0:
        return Rate(k=k, n=n, value=None, ci95=None)
    low = 0.0 if k == 0 else float(stats.beta.ppf(0.025, k, n - k + 1))
    high = 1.0 if k == n else float(stats.beta.ppf(0.975, k + 1, n - k))
    return Rate(k=k, n=n, value=k / n, ci95=Interval(low=round(low, 4), high=round(high, 4)))


def score_units(
    protocol: str,
    detector: str,
    unit_type: str,
    segment: str,
    units: set[str],
    positives: set[str] | None,
    flagged: set[str],
    leads: dict[str, float | None] | None = None,
) -> DetectorScore:
    """Precision/recall when ``positives`` is given, otherwise only an alert rate (unlabelled data)."""
    flagged &= units
    pos = (positives or set()) & units
    tp, fp, fn = len(flagged & pos), len(flagged - pos), len(pos - flagged)
    labelled = positives is not None
    precision = rate(tp, tp + fp) if labelled else None
    recall = rate(tp, len(pos)) if labelled else None
    f1 = None
    if labelled and precision.value and recall.value:
        f1 = round(2 * precision.value * recall.value / (precision.value + recall.value), 4)
    tp_leads = [v for u, v in (leads or {}).items() if u in flagged & pos and v is not None]
    return DetectorScore(
        protocol=protocol,  # type: ignore[arg-type]
        detector=detector,
        unit_type=unit_type,
        segment=segment,
        labelled=labelled,
        n_units=len(units),
        positives=len(pos),
        flagged=len(flagged),
        tp=tp,
        fp=fp,
        fn=fn,
        precision=precision,
        recall=recall,
        f1=f1,
        alert_rate=rate(len(flagged - pos), len(units - pos)),
        median_lead_s=round(statistics.median(tp_leads), 2) if tp_leads else None,
    )


def _labels(con: duckdb.DuckDBPyConnection, dataset_id: str, unit_type: str) -> list[str]:
    return [
        r[0]
        for r in con.execute(
            "SELECT unit_id FROM ground_truth WHERE dataset_id = ? AND unit_type = ?", [dataset_id, unit_type]
        ).fetchall()
    ]


def _stored(con: duckdb.DuckDBPyConnection, dataset_id: str) -> dict[str, dict[str, dict]]:
    out: dict[str, dict[str, dict]] = defaultdict(dict)
    for det, unit, payload in con.execute(
        "SELECT detector, unit_id, payload_json FROM anomalies WHERE dataset_id = ?", [dataset_id]
    ).fetchall():
        out[det][unit] = json.loads(payload)
    return out


def _false_positives(
    stored: dict[str, dict[str, dict]],
    detectors: tuple[str, ...],
    segment: str,
    units: set[str],
    positives: set[str],
    adjacent: dict[str, bool] | None = None,
) -> list[FalsePositive]:
    """Alerts on scored, not-positive units, with what the alert cited, so they can be read one by one."""
    out = []
    for det in detectors:
        for unit, a in sorted(stored.get(det, {}).items()):
            if unit not in units or unit in positives:
                continue
            out.append(
                FalsePositive(
                    detector=det,
                    segment=segment,
                    unit_id=unit,
                    detected_at=a.get("detected_at"),
                    title=a["title"],
                    summary=a["summary"],
                    templates=[e["ref"] for e in a.get("evidence", []) if e.get("kind") == "template"],
                    adjacent_to_positive=adjacent.get(unit) if adjacent is not None else None,
                )
            )
    return out


def _checkpoint_recall(alerts: dict[str, dict], positives: list[Lifecycle]) -> dict[str, float]:
    """Share of positives already flagged when each build milestone was logged."""
    out = {}
    if not positives:
        return out
    for _, _, end in PHASES:
        hit = 0
        for lc in positives:
            a = alerts.get(lc.instance)
            mark = lc.milestones.get(end)
            if a and mark and datetime.fromisoformat(a["detected_at"]) <= mark[0]:
                hit += 1
        out[f"by_{end}"] = round(hit / len(positives), 4)
    hit = sum(
        1
        for lc in positives
        if (a := alerts.get(lc.instance))
        and lc.end_ts
        and datetime.fromisoformat(a["detected_at"]) <= lc.end_ts
    )
    out["by_built"] = round(hit / len(positives), 4)
    return out


def _openstack(con, cfg: DetectionConfig, run: DetectionRun):  # noqa: ANN001, ANN202
    ds = "openstack"
    lifecycles, last_ts = lc_mod.load_lifecycles(con, ds)
    labelled = set(_labels(con, ds, "instance"))
    stored = _stored(con, ds)
    w_end = run.warmup_end
    seg_units = defaultdict(set)
    for lc in lifecycles:
        if w_end is not None and lc.start_ts >= w_end:
            seg_units[lc.segment].add(lc.instance)
    scores: list[DetectorScore] = []
    # --- P1: the stored anomalies
    p1_sets = {d: set(stored.get(d, {})) for d in (*LIFECYCLE_DETECTORS, "baseline_error_level")}
    p1_sets["any_lifecycle_detector"] = set().union(*(p1_sets[d] for d in LIFECYCLE_DETECTORS))
    p1_sets["baseline_error_level"] = {
        u for u, a in stored.get("baseline_error_level", {}).items() if a["unit_type"] == "session"
    }
    by_id = {lc.instance: lc for lc in lifecycles}
    for det, flagged in p1_sets.items():
        alerts: dict[str, dict] = {}  # earliest alert per unit across the detectors in this row
        for d in LIFECYCLE_DETECTORS if det == "any_lifecycle_detector" else (det,):
            for u, a in stored.get(d, {}).items():
                if a["unit_type"] == "session" and (
                    u not in alerts or a["detected_at"] < alerts[u]["detected_at"]
                ):
                    alerts[u] = a
        leads = {u: a["metrics"].get("lead_s") for u, a in alerts.items()}
        for seg in (ABNORMAL, NORMAL1, NORMAL2):
            s = score_units(
                "P1",
                det,
                "session",
                seg,
                seg_units[seg],
                labelled if seg == ABNORMAL else None,
                set(flagged),
                leads,
            )
            if seg == ABNORMAL:
                pos = [by_id[u] for u in labelled & seg_units[seg]]
                s = s.model_copy(update={"recall_at_checkpoint": _checkpoint_recall(alerts, pos)})
            scores.append(s)
    # --- P2: baselines fitted on normal1 only, applied to the abnormal slice and normal2
    ref = [lc for lc in lifecycles if lc.segment == NORMAL1]
    targets = [lc for lc in lifecycles if lc.segment in (ABNORMAL, NORMAL2)]
    factory = lc_mod.static(cfg)
    p2: dict[str, list[LifecycleAlert]] = {
        "lifecycle_phase_timing": lc_mod.phase_timing(targets, ref, factory, last_ts),
        "lifecycle_outcome_timing": lc_mod.outcome_timing(targets, ref, factory),
        "lifecycle_sequence": lc_mod.sequence_novelty(targets, ref, causal=False),
        "baseline_error_level": lc_mod.error_level(targets),
    }
    p2["any_lifecycle_detector"] = [a for d in LIFECYCLE_DETECTORS for a in p2[d]]
    for det, alerts in p2.items():
        flagged = {a.instance for a in alerts}
        leads: dict[str, float | None] = {}
        for a in alerts:
            if a.lead_s is not None:
                leads[a.instance] = max(leads.get(a.instance) or a.lead_s, a.lead_s)
        for seg in (ABNORMAL, NORMAL2):
            units = {lc.instance for lc in targets if lc.segment == seg}
            scores.append(
                score_units(
                    "P2", det, "session", seg, units, labelled if seg == ABNORMAL else None, flagged, leads
                )
            )
    # --- labelled units, one row each
    rows = []
    for inst in sorted(labelled):
        lc = by_id.get(inst)
        det = {
            d: {"score": a["score"], "lead_s": a["metrics"].get("lead_s")}
            for d in (*LIFECYCLE_DETECTORS, "baseline_error_level")
            if (a := stored.get(d, {}).get(inst))
        }
        derived = {}
        if lc and lc.build_s is not None:
            derived["build_s"] = lc.build_s
        if lc:
            for name, *_ in PHASES:
                s_, e_ = lc.phase(name)
                if s_ and e_:
                    derived[f"{name}_s"] = round((e_ - s_).total_seconds(), 3)
        rows.append(
            LabelledUnit(
                unit_id=inst,
                segment=lc.segment if lc else "not found",
                scored=bool(lc and w_end and lc.start_ts >= w_end),
                derived=derived,
                detections=det,
            )
        )
    findings = [
        UnlabelledFinding(segment=src, template_id=tid, template=text, level=level, count=n)
        for src, tid, text, level, n in con.execute(
            """SELECT e.source_file, t.template_id, tp.template, e.level, count(*)
               FROM events e LEFT JOIN event_templates t USING (dataset_id, event_seq)
               LEFT JOIN templates tp ON tp.dataset_id = e.dataset_id AND tp.template_id = t.template_id
               WHERE e.dataset_id = ? AND e.level IN ('ERROR', 'CRITICAL') AND e.source_file <> ?
               AND e.parse_status = 'ok' GROUP BY ALL ORDER BY 1, 5 DESC""",
            [ds, ABNORMAL],
        ).fetchall()
    ]
    notes = [
        "Only 4 instances are labelled, so every recall is k/4 with a very wide interval.",
        "Instances in the abnormal slice that are not in anomaly_labels.txt are assumed normal.",
        "normal1 and normal2 carry no labels: flagged instances there are reported as an alert rate on "
        "presumed-normal builds, not as confirmed false positives.",
        "The lifecycle timing detectors were chosen knowing (from dataset profiling) that the labelled "
        "anomalies show up as slow builds; thresholds were fixed in advance, never fitted to labels.",
        "lifecycle_outcome_timing uses the logged build time, so it can only fire when the build finishes "
        "(lead time 0). Early warning claims rest on lifecycle_phase_timing and lifecycle_sequence.",
        "ERROR/CRITICAL lines in normal1/normal2 are listed as unlabelled findings, never scored.",
        *REVISIONS,
    ]
    fps = _false_positives(stored, LIFECYCLE_DETECTORS, ABNORMAL, seg_units[ABNORMAL], labelled)
    return scores, rows, findings, fps, notes, w_end


def bgl_alert_times(con: duckdb.DuckDBPyConnection) -> list[datetime]:
    """Timestamps of BGL alert-tagged lines, in order (labels: evaluation only)."""
    return [
        r[0]
        for r in con.execute(
            """SELECT e.ts FROM ground_truth g JOIN events e
               ON e.dataset_id = g.dataset_id AND g.unit_id = e.source_file || ':' || e.line_no
               WHERE g.dataset_id = 'bgl' AND e.ts IS NOT NULL ORDER BY e.ts"""
        ).fetchall()
    ]


def alert_episodes(alert_ts: list[datetime], gap_s: float = 3600) -> list[tuple[datetime, datetime]]:
    """Alert lines separated by more than ``gap_s`` start a new episode."""
    episodes: list[tuple[datetime, datetime]] = []
    for t in alert_ts:
        if episodes and (t - episodes[-1][1]).total_seconds() <= gap_s:
            episodes[-1] = (episodes[-1][0], t)
        else:
            episodes.append((t, t))
    return episodes


def _bgl(con, cfg: DetectionConfig, run: DetectionRun):  # noqa: ANN001, ANN202
    from logpulse.detection.windows import load_windows

    ds = "bgl"
    w = load_windows(con, ds)
    warm = cfg.warmup_bins(ds)
    secs = w.bin_seconds
    bins = w.bins[warm:]
    units = {b.isoformat() for b in bins}
    alert_ts = bgl_alert_times(con)

    def bin_of(ts: datetime) -> str:
        epoch = int(ts.timestamp()) if ts.tzinfo else int((ts - datetime(1970, 1, 1)).total_seconds())
        return (datetime(1970, 1, 1) + timedelta(seconds=epoch - epoch % secs)).isoformat()

    positives = {bin_of(t) for t in alert_ts} & units
    episodes = alert_episodes(alert_ts)
    first_scored = bins[0] if bins else None
    episodes = [e for e in episodes if first_scored and e[0] >= first_scored]
    stored = _stored(con, ds)
    sets = {d: set(stored.get(d, {})) for d in ("template_burst", "new_template", "baseline_error_level")}
    sets["burst_or_new_template"] = sets["template_burst"] | sets["new_template"]
    scores = []
    for det, flagged in sets.items():
        s = score_units("P1", det, "window", "BGL.log", units, positives, flagged)
        hit = 0
        for start, end in episodes:
            b = datetime.fromisoformat(bin_of(start))
            while b <= end:
                if b.isoformat() in flagged:
                    hit += 1
                    break
                b += timedelta(seconds=secs)
        scores.append(s.model_copy(update={"episode_recall": rate(hit, len(episodes))}))
    step = timedelta(seconds=secs)
    adjacent = {
        u: (datetime.fromisoformat(u) - step).isoformat() in positives
        or (datetime.fromisoformat(u) + step).isoformat() in positives
        for u in units
    }
    fps = _false_positives(stored, ("template_burst", "new_template"), "BGL.log", units, positives, adjacent)
    # Rack detector: alerts are stored only after its calibration split, so score every detector again on
    # the hourly bins after that split, side by side.
    split = run.config.get("rack_split")
    if split and "rack_suspicious_errors" in stored:
        after = {u for u in units if u >= split[:13]}
        rack_bins: set[str] = set()
        for p in stored["rack_suspicious_errors"].values():
            b = datetime.fromisoformat(bin_of(datetime.fromisoformat(p["start_ts"])))
            while b < datetime.fromisoformat(p["end_ts"]):
                rack_bins.add(b.isoformat())
                b += step
        sets_after = sets | {"rack_suspicious_errors": rack_bins}
        seg = f"BGL.log after {split[:10]}"
        for det, flagged in sets_after.items():
            scores.append(score_units("P1", det, "window", seg, after, positives, set(flagged)))
    notes = [
        f"Units are active {secs}-second bins after a warm-up of {warm} bins; a bin is positive if it "
        "contains at least one alert-tagged line. Episodes group alert lines less than one hour apart.",
        "BGL alert tags are line-level; many alert lines are also FATAL-level, so the ERROR/CRITICAL "
        "baseline is strong here. Both are reported so the comparison is visible.",
        "Detectors never read the alert column: it is stripped from the stored text at ingestion.",
        "rack_suspicious_errors (ported from Meghna Mandawra's Agent 2) stores alerts only after its "
        "calibration split; the 'after' rows score every detector on those hours only. Its own per-rack "
        "scoring is the rack_evaluation artifact.",
        *REVISIONS,
    ]
    return scores, [], [], fps, notes, None


def evaluate_detection(
    dataset_id: str, settings: Settings, cfg: DetectionConfig = DEFAULT
) -> DetectionEvaluation:
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        run = db.get_artifact(con, dataset_id, RUN_ARTIFACT, DetectionRun)
        if run is None:
            raise LookupError(f"No detection run for '{dataset_id}'. Run: logpulse detect {dataset_id}")
        if run.config_hash != cfg.config_hash:
            raise LookupError(
                f"Stored detection used config {run.config_hash}; rerun: logpulse detect {dataset_id}"
            )
        if dataset_id == "openstack":
            scores, rows, findings, fps, notes, w_end = _openstack(con, cfg, run)
            protocols = PROTOCOLS
        elif dataset_id == "bgl":
            scores, rows, findings, fps, notes, w_end = _bgl(con, cfg, run)
            protocols = {"P1": PROTOCOLS["P1"]}
        else:
            raise KeyError(dataset_id)
        ev = DetectionEvaluation(
            dataset_id=dataset_id,
            generated_at=datetime.now(UTC),
            detection_config_hash=cfg.config_hash,
            template_config_hash=config_for(dataset_id).config_hash,
            protocols=protocols,
            warmup_end=w_end,
            scores=scores,
            labelled_units=rows,
            unlabelled_findings=findings,
            false_positives=fps,
            notes=notes,
        )
        db.put_artifact(con, dataset_id, ARTIFACT, ev)
        if dataset_id == "bgl" and run.config.get("rack_config_hash"):
            from logpulse.evaluation.rack import evaluate_racks

            db.put_artifact(con, dataset_id, RACK_ARTIFACT, evaluate_racks(con))
    return ev
