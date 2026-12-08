"""Risk tiers for stored BGL rack incidents, from their anomalies and first-window log lines."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta

import duckdb

from logpulse.domain.models import (
    Anomaly,
    DetectionRun,
    EvidenceRef,
    Incident,
    IncidentRiskTier,
    RiskTierRun,
)
from logpulse.risk.config import DEFAULT, NOTES, RiskTierConfig
from logpulse.risk.tiers import Case, classify
from logpulse.storage import db

ARTIFACT = "incident_risk"
METHOD = (
    "Tier = impact (racks flagged in the incident's first {w} min: 1 single, 2-7 multi, 8+ wide) x hints "
    "(several racks' first suspicious line in the same second; a rack with an incident in the last {h} h). "
    "No hint: Low / Low / Med; any hint: Med / Med / High. Later racks can raise the tier, hints stay fixed."
)


def _first_lines(
    con: duckdb.DuckDBPyConnection,
    harmless: list[str],
    start: datetime,
    racks: list[str],
    cfg: RiskTierConfig,
) -> list[tuple[datetime, str, str | None, int]]:
    """Suspicious error lines (not routine) on the given racks in the incident's first window."""
    rows = con.execute(
        """SELECT e.ts, regexp_extract(e.host, '^(R[0-9A-Z]{2})', 1) AS rack, e.component, e.event_seq
           FROM events e JOIN event_templates t USING (dataset_id, event_seq)
           WHERE e.dataset_id = 'bgl' AND e.ts >= ? AND e.ts < ? AND e.level IN ('ERROR', 'CRITICAL')
             AND regexp_extract(e.host, '^(R[0-9A-Z]{2})', 1) IN (SELECT unnest(?::VARCHAR[]))
             AND t.template_id NOT IN (SELECT unnest(?::VARCHAR[]))
           ORDER BY e.ts, e.event_seq""",
        [start, start + timedelta(minutes=cfg.window_min), racks, harmless],
    ).fetchall()
    return [(t, r, c, s) for t, r, c, s in rows]


def tier_incidents(
    con: duckdb.DuckDBPyConnection,
    dataset_id: str,
    incidents: list[Incident],
    correlation_config_hash: str,
    cfg: RiskTierConfig = DEFAULT,
) -> RiskTierRun | None:
    """Tiers for rack incidents; None when the dataset has no rack incidents."""
    det = db.get_artifact(con, dataset_id, "detection_run", DetectionRun)
    if det is None or "rack_harmless" not in det.config:
        return None
    harmless = det.config["rack_harmless"]
    anomalies = {
        a.anomaly_id: a
        for (p,) in con.execute(
            "SELECT payload_json FROM anomalies WHERE dataset_id = ? AND unit_type = 'rack_window'",
            [dataset_id],
        ).fetchall()
        for a in [Anomaly.model_validate_json(p)]
    }
    cases, seqs = [], {}
    for inc in incidents:
        members = [anomalies[i] for i in inc.anomaly_ids if i in anomalies]
        if not members:
            continue
        joins: dict[str, datetime] = {}
        for a in sorted(members, key=lambda a: a.start_ts):
            joins.setdefault(a.component or "?", a.start_ts)
        first = [r for r, t in joins.items() if t < inc.start_ts + timedelta(minutes=cfg.window_min)]
        lines = _first_lines(con, harmless, inc.start_ts, first, cfg)
        seqs[inc.incident_id] = [s for *_, s in lines[:10]]
        cases.append(
            Case(
                incident_id=inc.incident_id,
                start=inc.start_ts,
                end=inc.end_ts,
                rack_joins=sorted((t, r) for r, t in joins.items()),
                first_lines=[(t, r, c) for t, r, c, _ in lines],
            )
        )
    if not cases:
        return None
    tiers = [
        IncidentRiskTier(
            **vars(t),
            evidence=[EvidenceRef(kind="incident", ref=t.incident_id, note="incident tiered")]
            + [
                EvidenceRef(kind="event", ref=str(s), note="suspicious line in the first window")
                for s in seqs[t.incident_id]
            ],
        )
        for t in classify(cases, cfg)
    ]
    return RiskTierRun(
        dataset_id=dataset_id,
        generated_at=datetime.now(UTC),
        config_hash=cfg.config_hash,
        config=cfg.as_dict(),
        correlation_config_hash=correlation_config_hash,
        method=METHOD.format(w=cfg.window_min, h=cfg.recur_h),
        tiers=tiers,
        counts=dict(Counter(t.tier for t in tiers)),
        notes=list(NOTES),
    )
