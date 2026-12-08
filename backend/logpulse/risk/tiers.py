"""Pure risk-tier logic (Meghna Mandawra's Agent 4): impact x hints -> Low / Med / High, past-only.

Everything a tier uses is known at its decision time, the end of the incident's first window. The outcome
(escalated) is read only from earlier incidents that had already ended, to show how often each tier
escalated before; it never changes a tier.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from logpulse.risk.config import DEFAULT, RiskTierConfig

IMPACT = ("single", "multi", "wide")
ORDER = {"Low": 0, "Med": 1, "High": 2}
OWNER = {
    "system/hardware": "system administrators (hardware / operations)",
    "application/job": "job owner / scheduler",
    "unknown": "operator triage (no suspicious line to classify)",
}


@dataclass
class Case:
    incident_id: str
    start: datetime
    end: datetime
    rack_joins: list[tuple[datetime, str]]  # first alert start per rack, in time order
    first_lines: list[tuple[datetime, str, str | None]] = field(default_factory=list)  # (ts, rack, component)


@dataclass
class Tier:
    incident_id: str
    decided_at: datetime
    tier: str
    tier_now: str
    upgraded_at: datetime | None
    impact: str
    racks_now: list[str]
    hints: list[str]
    failure_type: str
    owner: str
    escalated: bool
    earlier_same_tier: int
    earlier_same_tier_escalated: int
    reasons: list[str]


def impact(racks: int, cfg: RiskTierConfig = DEFAULT) -> str:
    return "wide" if racks >= cfg.wide_racks else "multi" if racks >= cfg.multi_racks else "single"


def escalated(c: Case, cfg: RiskTierConfig = DEFAULT) -> bool:
    """Unlabelled outcome: lasted escalate_min or longer, or reached racks not in the first window."""
    first = {r for t, r in c.rack_joins if t < c.start + timedelta(minutes=cfg.window_min)}
    return c.end - c.start >= timedelta(minutes=cfg.escalate_min) or len({r for _, r in c.rack_joins}) > len(
        first
    )


def _type(c: Case, cfg: RiskTierConfig) -> str:
    comps = [comp for _, _, comp in c.first_lines]
    if not comps:
        return "unknown"
    return (
        "application/job" if comps.count("APP") / len(comps) >= cfg.app_share_for_job else "system/hardware"
    )


def _some(racks: list[str], shown: int = 4) -> str:
    """At most ``shown`` rack names; the rest as a count, so a 64-rack hint stays one line."""
    if len(racks) <= shown:
        return ", ".join(racks)
    return f"{', '.join(racks[:shown])} and {len(racks) - shown} more"


def classify(cases: list[Case], cfg: RiskTierConfig = DEFAULT) -> list[Tier]:
    cases = sorted(cases, key=lambda c: (c.start, c.incident_id))
    step = timedelta(minutes=cfg.window_min)
    out: list[Tier] = []
    for i, c in enumerate(cases):
        now = c.start + step
        racks_now = sorted({r for t, r in c.rack_joins if t < now})
        past = [j for j in range(i) if cases[j].end <= now]
        hints = []
        if c.first_lines:
            t0 = min(t for t, _, _ in c.first_lines)
            tied = sorted({r for t, r, _ in c.first_lines if (t - t0).total_seconds() <= cfg.tie_sec})
            if len(tied) > 1:
                hints.append(f"racks {_some(tied)} logged their first suspicious line in the same second")
        recent = sorted(
            {
                r
                for j in past
                if cases[j].end >= now - timedelta(hours=cfg.recur_h)
                for _, r in cases[j].rack_joins
                if r in racks_now
            }
        )
        if recent:
            word = "rack" if len(recent) == 1 else "racks"
            hints.append(f"{word} {_some(recent)} already had an incident in the last {cfg.recur_h} h")
        row = cfg.matrix[1 if hints else 0]
        imp = impact(len(racks_now), cfg)
        tier = row[IMPACT.index(imp)]
        # live: impact follows the racks hit so far; hints stay as decided
        tier_now, upgraded = tier, None
        seen = set(racks_now)
        for t, r in c.rack_joins:
            if t < now or r in seen:
                continue
            seen.add(r)
            t_live = row[IMPACT.index(impact(len(seen), cfg))]
            if ORDER[t_live] > ORDER[tier_now]:
                tier_now = t_live
                upgraded = upgraded or t + step
        same = [j for j in past if out[j].tier == tier]
        k = sum(out[j].escalated for j in same)
        ftype = _type(c, cfg)
        reasons = [f"impact {imp}: {len(racks_now)} rack(s) flagged in the first {cfg.window_min} min"]
        reasons += [f"hint: {h}" for h in hints] or ["no escalation hint"]
        reasons.append(
            f"{tier}: {k} of {len(same)} earlier {tier} incidents escalated (lasted {cfg.escalate_min} min "
            "or more, or reached new racks)"
            if same
            else f"{tier}: no earlier {tier} incident had ended yet"
        )
        if upgraded:
            reasons.append(f"raised to {tier_now} at {upgraded:%Y-%m-%d %H:%M} as more racks joined")
        out.append(
            Tier(
                incident_id=c.incident_id,
                decided_at=now,
                tier=tier,
                tier_now=tier_now,
                upgraded_at=upgraded,
                impact=imp,
                racks_now=racks_now,
                hints=hints,
                failure_type=ftype,
                owner=OWNER[ftype],
                escalated=escalated(c, cfg),
                earlier_same_tier=len(same),
                earlier_same_tier_escalated=k,
                reasons=reasons,
            )
        )
    return out
