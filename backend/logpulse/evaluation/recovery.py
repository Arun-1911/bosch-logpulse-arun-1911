"""Score the expected time to clear against what each incident actually did.

No labels are needed: the outcome is the incident's own measured duration, known only after it ended and
never an input to its estimate. The estimate is compared with a baseline that ignores the kind (all earlier
incidents), so the table shows whether knowing the kind helps.
"""

from __future__ import annotations

import statistics
from datetime import UTC, datetime

import duckdb

from logpulse.domain.models import Incident, RecoveryEvaluation, RecoveryRun, RecoveryScore
from logpulse.evaluation.detection import rate
from logpulse.recovery.config import DEFAULT, RecoveryConfig
from logpulse.recovery.estimate import Estimate, Past, estimate
from logpulse.recovery.pipeline import ARTIFACT as RUN_ARTIFACT
from logpulse.storage import db

ARTIFACT = "recovery_evaluation"


def _score(method: str, ests: list[Estimate]) -> RecoveryScore:
    scored = [e for e in ests if e.median_min is not None]
    inside = sum(e.p25_min <= e.actual_min <= e.p75_min for e in scored)  # type: ignore[operator]
    errors = [abs(e.actual_min - e.median_min) for e in scored]  # type: ignore[operator]
    return RecoveryScore(
        method=method,
        scored=len(scored),
        within_middle_half=rate(inside, len(scored)),
        median_abs_error_min=round(statistics.median(errors), 2) if errors else None,
        mean_abs_error_min=round(statistics.fmean(errors), 2) if errors else None,
    )


def evaluate_recovery(
    con: duckdb.DuckDBPyConnection, dataset_id: str, cfg: RecoveryConfig = DEFAULT
) -> RecoveryEvaluation | None:
    """Score the stored estimates; None when there are none yet."""
    run = db.get_artifact(con, dataset_id, RUN_ARTIFACT, RecoveryRun)
    if run is None:
        return None
    incidents = {
        i.incident_id: i
        for (p,) in con.execute(
            "SELECT payload_json FROM incidents WHERE dataset_id = ?", [dataset_id]
        ).fetchall()
        for i in [Incident.model_validate_json(p)]
    }
    cases = [
        Past(
            e.incident_id,
            e.kind,
            e.decided_at,
            incidents[e.incident_id].start_ts,
            incidents[e.incident_id].end_ts,
        )
        for e in run.estimates
        if e.incident_id in incidents
    ]
    model = estimate(cases, cfg)
    same_only = [e for e in model if e.basis == "same kind"]
    baseline = estimate([Past(c.incident_id, "any", c.decided_at, c.start, c.end) for c in cases], cfg)
    ids = {e.incident_id for e in same_only}
    ev = RecoveryEvaluation(
        dataset_id=dataset_id,
        generated_at=datetime.now(UTC),
        recovery_config_hash=run.config_hash,
        incidents=len(cases),
        scores=[
            _score("LogPulse estimate (same kind, else all earlier)", model),
            _score("LogPulse, incidents with a same-kind basis", same_only),
            _score("baseline: all earlier incidents, kind ignored", baseline),
            _score("baseline on the same-kind incidents", [b for b in baseline if b.incident_id in ids]),
        ],
        notes=[
            "within_middle_half: the actual duration fell inside the 25th-75th percentile range of the "
            "estimate's basis. A well-calibrated range would hold about half of them.",
            "Errors are |actual - median| in minutes. BGL durations come in 5-minute steps (alert "
            "windows), so many errors are exactly 0 or 5.",
            "No labels are read: the outcome is each incident's own duration, measured after it ended.",
        ],
    )
    db.put_artifact(con, dataset_id, ARTIFACT, ev)
    return ev
