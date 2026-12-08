"""An incident's timeline, built only from stored results (inspired by Chethan's incident event timeline).

Every event cites what it came from. ``known_at`` is when the event could have been shown live, so the
dashboard can replay the incident: alerts at their detection time, the risk tier at its decision time, the
expected time to clear at the first alert. Root-cause hypotheses read the whole incident window, so they
are marked retrospective (known_at None) and shown with their earliest line's time.
"""

from __future__ import annotations

from datetime import timedelta

from logpulse.domain.models import (
    Anomaly,
    EvidenceRef,
    Incident,
    IncidentRecovery,
    IncidentRiskTier,
    IncidentTimeline,
    RootCauseAnalysis,
    TimelineEvent,
)

MAX_ALERTS = 12
NOTES = [
    "Built from stored results; nothing here is recomputed. Each event cites its source.",
    "Replay shows an event from its known_at time: alerts when they were raised, the risk tier when it was "
    "decided. Root-cause hypotheses read the whole incident and are marked retrospective.",
    "Expected time to clear = median duration of earlier incidents of the same kind (or of all earlier "
    "incidents); it is how long those lasted, not a promise.",
]


def _short(text: str, n: int = 140) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def build_timeline(
    inc: Incident,
    anomalies: list[Anomaly],
    tier: IncidentRiskTier | None,
    analysis: RootCauseAnalysis | None,
    recovery: IncidentRecovery | None,
) -> IncidentTimeline:
    ref = EvidenceRef(kind="incident", ref=inc.incident_id, note="")
    ev: list[TimelineEvent] = [
        TimelineEvent(
            ts=inc.start_ts,
            known_at=inc.detected_at or inc.start_ts,
            kind="incident_start",
            title=f"{inc.incident_id} starts ({inc.severity})",
            detail=inc.title,
            evidence=[ref],
        )
    ]
    ordered = sorted(anomalies, key=lambda a: (a.start_ts, a.anomaly_id))
    for a in ordered[:MAX_ALERTS]:
        where = f" on {a.component}" if a.component else ""
        ev.append(
            TimelineEvent(
                ts=a.start_ts,
                known_at=a.detected_at or a.end_ts,
                kind="alert",
                title=f"{a.detector.replace('_', ' ')}{where} ({a.severity})",
                detail=_short(a.title),
                evidence=[EvidenceRef(kind="anomaly", ref=a.anomaly_id, note="member anomaly")],
            )
        )
    if len(ordered) > MAX_ALERTS:
        rest = ordered[MAX_ALERTS:]
        places = sorted({a.component for a in rest if a.component})
        ev.append(
            TimelineEvent(
                ts=rest[0].start_ts,
                known_at=rest[0].detected_at or rest[0].end_ts,
                kind="alerts_collapsed",
                title=f"{len(rest)} more alerts",
                detail=(
                    f"on {len(places)} more places: "
                    + ", ".join(places[:6])
                    + (" …" if len(places) > 6 else "")
                )
                if places
                else "",
                evidence=[ref],
            )
        )
    if analysis is not None:
        for h in analysis.hypotheses[:3]:
            if h.first_seen is None:
                continue
            ev.append(
                TimelineEvent(
                    ts=h.first_seen,
                    known_at=None,
                    kind="first_sign",
                    title=f"Earliest sign for hypothesis #{h.rank}: {h.kind.replace('_', ' ')} ({h.support})",
                    detail=_short(h.statement, 200),
                    evidence=[
                        EvidenceRef(
                            kind="incident", ref=inc.incident_id, note=f"hypothesis {h.hypothesis_id}"
                        ),
                        *h.evidence[:2],
                    ],
                )
            )
    if tier is not None:
        ev.append(
            TimelineEvent(
                ts=tier.decided_at,
                known_at=tier.decided_at,
                kind="tier",
                title=f"Risk tier {tier.tier} ({tier.impact} impact)",
                detail="; ".join(tier.hints) or "no hint",
                evidence=tier.evidence[:2],
            )
        )
        if tier.upgraded_at is not None and tier.tier_now != tier.tier:
            ev.append(
                TimelineEvent(
                    ts=tier.upgraded_at,
                    known_at=tier.upgraded_at,
                    kind="tier_raised",
                    title=f"Tier raised to {tier.tier_now}: {len(tier.racks_now)} racks now",
                    evidence=[ref],
                )
            )
    if recovery is not None and recovery.median_min is not None:
        ev.append(
            TimelineEvent(
                ts=recovery.decided_at + timedelta(minutes=recovery.median_min),
                known_at=recovery.decided_at,
                kind="expected_clear",
                title=f"Expected to clear (median of {recovery.earlier} earlier incidents, {recovery.basis})",
                detail=f"middle half {recovery.p25_min:g}-{recovery.p75_min:g} min after the first alert",
                evidence=recovery.evidence[:3],
            )
        )
    span_min = (inc.end_ts - inc.start_ts).total_seconds() / 60
    ev.append(
        TimelineEvent(
            ts=inc.end_ts,
            known_at=inc.end_ts,
            kind="incident_end",
            title=f"Last alert ends: {span_min:.1f} min after the start",
            evidence=[ref],
        )
    )
    ev.sort(key=lambda e: (e.ts, e.kind != "incident_start", e.kind == "incident_end"))
    return IncidentTimeline(
        incident_id=inc.incident_id,
        dataset_id=inc.dataset_id,
        start_ts=inc.start_ts,
        end_ts=inc.end_ts,
        events=ev,
        recovery=recovery,
        tier=tier,
        notes=NOTES,
    )
