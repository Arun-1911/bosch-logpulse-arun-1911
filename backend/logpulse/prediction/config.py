"""Declared prediction settings, fixed before any result was seen. Changing a value changes the hash."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class PredictionConfig:
    # BGL system forecast (hourly grid)
    horizon_h: int = 1  # forecast: does severe activity start within the next hour?
    severe_min_lines: int = 1  # an hour is severe if it has at least this many ERROR/CRITICAL lines
    episode_gap_h: int = 1  # severe hours separated by at most this many quiet hours form one episode
    top_templates: int = 50  # features: the most frequent templates in the training data so far
    lookback_h: int = 6  # second feature window (counts over the last N hours)
    retrain_every_h: int = 24
    min_train_origins: int = 168  # one week of hourly origins before the first model
    min_train_positives: int = 10
    min_score_history: int = 24  # risk index needs this many earlier scores
    warning_risk_index: float = 90.0  # primary warning: score above 90 % of earlier scores
    report_thresholds: tuple[float, ...] = (80.0, 90.0, 95.0)  # all reported, none selected
    regularisation_c: float = 1.0
    # precursor screen (retrospective, label-free)
    precursor_min_followed: int = 5
    precursor_max_q: float = 0.05
    precursor_top: int = 20

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def config_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True).encode()).hexdigest()[:12]


DEFAULT = PredictionConfig()
