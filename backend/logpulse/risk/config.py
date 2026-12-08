"""Incident risk tiers (BGL), ported from Meghna Mandawra's Agent 4 (a4-0.2). Hashed into every run."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class RiskTierConfig:
    window_min: int = 5  # the tier is decided at the end of the incident's first 5-minute window
    escalate_min: int = 30  # outcome: the incident lasts at least this long ...
    recur_h: int = 6  # hint: a rack of the first window had an incident that ended in the last 6 h
    tie_sec: float = 1.0  # hint: several racks' first suspicious lines within this many seconds
    multi_racks: int = 2  # impact: 1 rack single, 2-7 multi, >= 8 wide
    wide_racks: int = 8
    app_share_for_job: float = 0.5  # >= this share of APP lines -> application/job, else system/hardware
    # tier = matrix[any hint][impact]; rows: no hint / at least one hint; columns: single / multi / wide
    matrix: tuple[tuple[str, str, str], tuple[str, str, str]] = (
        ("Low", "Low", "Med"),
        ("Med", "Med", "High"),
    )

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def config_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True).encode()).hexdigest()[:12]


DEFAULT = RiskTierConfig()

NOTES: tuple[str, ...] = (
    "Ported from Meghna Mandawra's Agent 4: a likelihood x impact table an operator can check, decided at "
    "the end of an incident's first 5-minute window. Impact = racks flagged in that window; hints = several "
    "racks failing in the same second, or a rack that had an incident in the last 6 h.",
    "Her matrix and thresholds were chosen on her training-period incidents against an unlabelled outcome "
    "(the incident lasted 30 min or more, or reached new racks). They are used unchanged; no labels.",
    "The escalation rate shown per tier counts only earlier incidents that had ended by the decision time, "
    "so it is an observed frequency with its counts, not a probability or a calibrated forecast.",
    "Differences from hers: incidents here are built from stored alerts after the cooldown, so windows "
    "the cooldown held back do not count towards 'racks in the first window' or later rack growth.",
)
