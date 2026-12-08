"""Expected time to clear: how long earlier incidents of the same kind lasted. Hashed into every run.

Inspired by Chethan's runbook recovery times; his values were written by hand, so here the estimate
comes only from measured durations of earlier incidents."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class RecoveryConfig:
    # An estimate needs at least this many earlier incidents that had ended before the decision time.
    min_earlier: int = 5
    # "Long" incidents: the share of earlier ones that lasted at least this long is reported as a count.
    long_min: int = 30

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def config_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True).encode()).hexdigest()[:12]


DEFAULT = RecoveryConfig()

NOTES: tuple[str, ...] = (
    "Duration = from the incident's first alert to the end of its last alert: the time until the unusual "
    "log activity stopped, not a confirmed repair time. Logs do not record when operators fixed anything.",
    "Only incidents that had ended before this incident's decision time (its first alert) are used, so the "
    "estimate is what could have been known then.",
    "Kind = the first-ranked root-cause hypothesis (for BGL, the first-failure family). With fewer than 5 "
    "earlier incidents of that kind, all earlier incidents are used and the basis says so; with fewer than "
    "5 in total, no estimate is given.",
    "min_earlier (5) and long_min (30, the same threshold as the risk tiers' escalation outcome) were fixed "
    "before the first run.",
)
