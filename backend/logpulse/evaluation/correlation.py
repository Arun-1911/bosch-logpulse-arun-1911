"""How incidents line up with the labels. Reads ``ground_truth``; the correlation code never does."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

import duckdb

from logpulse.config import Settings
from logpulse.correlation.config import DEFAULT, NOTES, CorrelationConfig
from logpulse.correlation.config import DEFAULT as CORR
from logpulse.correlation.pipeline import ARTIFACT as RUN_ARTIFACT
from logpulse.detection.config import DEFAULT as DETECTION
from logpulse.detection.pipeline import ARTIFACT as DETECTION_RUN
from logpulse.detection.windows import load_windows
from logpulse.domain.models import (
    CorrelationEvaluation,
    CorrelationRun,
    DetectionRun,
    Incident,
    IncidentScore,
)
from logpulse.evaluation.detection import ABNORMAL, NORMAL1, NORMAL2, alert_episodes, bgl_alert_times, rate
from logpulse.storage import db

ARTIFACT = "correlation_evaluation"


def _incidents(con: duckdb.DuckDBPyConnection, dataset_id: str) -> list[Incident]:
    rows = con.execute(
        "SELECT payload_json FROM incidents WHERE dataset_id = ? ORDER BY incident_id", [dataset_id]
    ).fetchall()
    return [Incident.model_validate_json(r[0]) for r in rows]


def _reduction(anomalies: int, incidents: int) -> float | None:
    return round(anomalies / incidents, 3) if incidents else None


def _openstack(con: duckdb.DuckDBPyConnection, incidents: list[Incident]):  # noqa: ANN202
    ranges = con.execute(
        "SELECT source_file, min(ts), max(ts) FROM events WHERE dataset_id = 'openstack' GROUP BY 1"
    ).fetchall()

    def segment(ts: datetime) -> str:
        best = None
        for f, lo, _ in sorted(ranges, key=lambda r: r[1]):
            if lo <= ts:
                best = f
        return best or ranges[0][0]

    positives = {
        r[0]
        for r in con.execute(
            "SELECT unit_id FROM ground_truth WHERE dataset_id = 'openstack' AND unit_type = 'instance'"
        ).fetchall()
    }
    by_seg: dict[str, list[Incident]] = defaultdict(list)
    for inc in incidents:
        by_seg[segment(inc.start_ts)].append(inc)
    sessions = {inc.incident_id: {e.ref for e in inc.evidence if e.kind == "session"} for inc in incidents}
    where = {
        p: next((i.incident_id for i in incidents if p in sessions[i.incident_id]), None) for p in positives
    }
    scores = []
    for seg in (ABNORMAL, NORMAL1, NORMAL2):
        incs = by_seg.get(seg, [])
        n_anom = sum(len(i.anomaly_ids) for i in incs)
        if seg == ABNORMAL:
            hit = [i for i in incs if sessions[i.incident_id] & positives]
            covered = [p for p, i in where.items() if i]
            scores.append(
                IncidentScore(
                    segment=seg,
                    labelled=True,
                    anomalies=n_anom,
                    incidents=len(incs),
                    reduction=_reduction(n_anom, len(incs)),
                    incident_precision=rate(len(hit), len(incs)),
                    positive_coverage=rate(len(covered), len(positives)),
                    incidents_per_covered_positive=round(len({where[p] for p in covered}) / len(covered), 3)
                    if covered
                    else None,
                )
            )
        else:
            scores.append(
                IncidentScore(
                    segment=seg,
                    labelled=False,
                    anomalies=n_anom,
                    incidents=len(incs),
                    reduction=_reduction(n_anom, len(incs)),
                    incident_precision=None,
                    positive_coverage=None,
                )
            )
    notes = [
        "Labels exist only for VM instances in the abnormal slice. An incident counts as matching if it "
        "contains at least one labelled instance; incidents in normal1 and normal2 are unverified.",
        "incidents_per_covered_positive below 1 means labelled builds were grouped together.",
    ]
    return scores, where, notes


def _bgl(con: duckdb.DuckDBPyConnection, incidents: list[Incident]):  # noqa: ANN202
    w = load_windows(con, "bgl")
    warm = DETECTION.warmup_bins("bgl")
    first = w.bins[warm] if len(w.bins) > warm else None
    det = db.get_artifact(con, "bgl", DETECTION_RUN, DetectionRun)
    split = det.config.get("rack_split") if det else None
    rack_mode = split is not None and any(
        a.startswith(f"{CORR.rack_detector}:") for i in incidents for a in i.anomaly_ids
    )
    if rack_mode and first:  # rack alerts are stored only after the detector's calibration split
        first = max(first, datetime.fromisoformat(split))
    episodes = [e for e in alert_episodes(bgl_alert_times(con)) if first and e[0] >= first]

    def overlaps(inc: Incident, ep: tuple[datetime, datetime]) -> bool:
        return inc.start_ts <= ep[1] and ep[0] < inc.end_ts

    hit = [i for i in incidents if any(overlaps(i, e) for e in episodes)]
    covered = [e for e in episodes if any(overlaps(i, e) for i in incidents)]
    n_anom = sum(len(i.anomaly_ids) for i in incidents)
    scores = [
        IncidentScore(
            segment=f"BGL.log after {split[:10]}" if rack_mode else "BGL.log",
            labelled=True,
            anomalies=n_anom,
            incidents=len(incidents),
            reduction=_reduction(n_anom, len(incidents)),
            incident_precision=rate(len(hit), len(incidents)),
            positive_coverage=rate(len(covered), len(episodes)),
            incidents_per_covered_positive=None,
        )
    ]
    notes = [
        "An incident matches if its time span overlaps an alert episode (alert lines less than one hour "
        "apart). positive_coverage is the share of episodes after the detection warm-up that overlap an "
        "incident; it cannot exceed what the detectors found.",
        *(
            [
                f"Rack alerts exist only after the detector's calibration split ({split}); earlier "
                "episodes are not counted."
            ]
            if rack_mode
            else []
        ),
    ]
    return scores, {}, notes


def evaluate_correlation(
    dataset_id: str, settings: Settings, cfg: CorrelationConfig = DEFAULT
) -> CorrelationEvaluation:
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        run = db.get_artifact(con, dataset_id, RUN_ARTIFACT, CorrelationRun)
        if run is None:
            raise LookupError(f"No correlation run for '{dataset_id}'. Run: logpulse correlate {dataset_id}")
        if run.config_hash != cfg.config_hash:
            raise LookupError(
                f"Stored incidents used config {run.config_hash}; rerun: logpulse correlate {dataset_id}"
            )
        incidents = _incidents(con, dataset_id)
        if dataset_id == "openstack":
            scores, where, notes = _openstack(con, incidents)
        elif dataset_id == "bgl":
            scores, where, notes = _bgl(con, incidents)
        else:
            raise KeyError(dataset_id)
        ev = CorrelationEvaluation(
            dataset_id=dataset_id,
            generated_at=datetime.now(UTC),
            correlation_config_hash=cfg.config_hash,
            scores=scores,
            positive_incidents=where,
            notes=[*notes, *NOTES],
        )
        db.put_artifact(con, dataset_id, ARTIFACT, ev)
    return ev
