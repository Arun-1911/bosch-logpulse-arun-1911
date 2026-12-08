"""Expected time to clear for every stored incident, from earlier incidents of the same kind."""

from __future__ import annotations

from datetime import UTC, datetime

from logpulse.domain.models import (
    EvidenceRef,
    Incident,
    IncidentRecovery,
    RecoveryRun,
    RootCauseAnalysis,
)
from logpulse.recovery.config import DEFAULT, NOTES, RecoveryConfig
from logpulse.recovery.estimate import Past, estimate

ARTIFACT = "incident_recovery"
METHOD = (
    "For each incident, at its first alert: the durations of earlier incidents of the same kind "
    "(first-ranked root-cause hypothesis) that had already ended. Median and middle half (25th-75th "
    "percentile) in minutes; with fewer than {n} of the same kind, all earlier incidents; with fewer "
    "than {n} in total, no estimate."
)


def kind_of(a: RootCauseAnalysis) -> str:
    if not a.hypotheses:
        return "unexplained"
    h = a.hypotheses[0]
    return f"first_failure:{h.component}" if h.kind == "first_failure" else h.kind


def estimate_recovery(
    dataset_id: str,
    incidents: list[Incident],
    analyses: list[RootCauseAnalysis],
    rca_config_hash: str,
    cfg: RecoveryConfig = DEFAULT,
) -> RecoveryRun:
    kinds = {a.incident_id: kind_of(a) for a in analyses}
    cases = [
        Past(
            incident_id=i.incident_id,
            kind=kinds.get(i.incident_id, "unexplained"),
            decided_at=i.detected_at or i.start_ts,
            start=i.start_ts,
            end=i.end_ts,
        )
        for i in incidents
    ]
    decided = {c.incident_id: c.decided_at for c in cases}
    estimates = [
        IncidentRecovery(
            incident_id=e.incident_id,
            decided_at=decided[e.incident_id],
            kind=e.kind,
            basis=e.basis,
            earlier=e.earlier,
            median_min=e.median_min,
            p25_min=e.p25_min,
            p75_min=e.p75_min,
            long_earlier=e.long_earlier,
            actual_min=round(e.actual_min, 2),
            evidence=[EvidenceRef(kind="incident", ref=e.incident_id, note="incident estimated")]
            + [
                EvidenceRef(kind="incident", ref=x, note="earlier incident in the basis")
                for x in e.earlier_ids
            ],
        )
        for e in estimate(cases, cfg)
    ]
    return RecoveryRun(
        dataset_id=dataset_id,
        generated_at=datetime.now(UTC),
        config_hash=cfg.config_hash,
        config=cfg.as_dict(),
        rca_config_hash=rca_config_hash,
        method=METHOD.format(n=cfg.min_earlier),
        estimates=estimates,
        with_estimate=sum(e.median_min is not None for e in estimates),
        notes=list(NOTES),
    )
