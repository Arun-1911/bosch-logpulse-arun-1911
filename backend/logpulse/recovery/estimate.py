"""Pure estimate of how long an incident will take to clear, from earlier incidents only."""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import datetime

from logpulse.recovery.config import DEFAULT, RecoveryConfig


@dataclass(frozen=True)
class Past:
    incident_id: str
    kind: str
    decided_at: datetime  # first alert: when the estimate is made
    start: datetime
    end: datetime

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60


@dataclass(frozen=True)
class Estimate:
    incident_id: str
    kind: str
    basis: str  # "same kind", "all earlier incidents" or "not enough history"
    earlier: int
    median_min: float | None
    p25_min: float | None
    p75_min: float | None
    long_earlier: int  # earlier incidents in the basis that lasted >= long_min
    earlier_ids: list[str]  # up to 5 most recent, for evidence
    actual_min: float


def _quartiles(values: list[float]) -> tuple[float, float, float]:
    if len(values) == 1:
        return values[0], values[0], values[0]
    q1, q2, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return q1, q2, q3


def estimate(cases: list[Past], cfg: RecoveryConfig = DEFAULT) -> list[Estimate]:
    """One estimate per case, using only cases that ended at or before its decision time."""
    out = []
    for c in cases:
        ended = [p for p in cases if p.incident_id != c.incident_id and p.end <= c.decided_at]
        same = [p for p in ended if p.kind == c.kind]
        if len(same) >= cfg.min_earlier:
            basis, pool = "same kind", same
        elif len(ended) >= cfg.min_earlier:
            basis, pool = "all earlier incidents", ended
        else:
            basis, pool = "not enough history", []
        mins = [p.minutes for p in pool]
        q1, q2, q3 = _quartiles(mins) if mins else (None, None, None)
        recent = sorted(pool, key=lambda p: p.end, reverse=True)[:5]
        out.append(
            Estimate(
                incident_id=c.incident_id,
                kind=c.kind,
                basis=basis,
                earlier=len(pool),
                median_min=q2,
                p25_min=q1,
                p75_min=q3,
                long_earlier=sum(m >= cfg.long_min for m in mins),
                earlier_ids=[p.incident_id for p in recent],
                actual_min=c.minutes,
            )
        )
    return out
