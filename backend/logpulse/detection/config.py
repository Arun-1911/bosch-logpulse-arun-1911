"""Detection settings, fixed in advance (DATASET_COMPARISON.md section 9.3) and hashed into every run."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class DetectionConfig:
    # Lifecycle detectors (OpenStack)
    warmup_lifecycles: int = 50  # completed builds before any lifecycle is scored
    robust_z: float = 3.5  # Iglewicz & Hoaglin modified z-score cut-off
    # The robust scale is max(1.4826 * MAD, rel_floor * median, abs_floor_s), so a phase whose
    # durations are almost constant cannot produce a zero-width threshold.
    scale_rel_floor: float = 0.05
    scale_abs_floor_s: float = 0.5  # revision 2, see REVISIONS
    # Window detectors (both datasets)
    warmup_bins_openstack: int = 60  # active 1-minute bins (about one hour of activity)
    warmup_bins_bgl: int = 168  # active 1-hour bins (about one week of activity)
    burst_p_value: float = 1e-6  # one-sided tail probability under Poisson / negative binomial
    burst_min_count: int = 3  # a bin needs at least this many lines of a template to burst

    def warmup_bins(self, dataset_id: str) -> int:
        return self.warmup_bins_openstack if dataset_id == "openstack" else self.warmup_bins_bgl

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def config_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True).encode()).hexdigest()[:12]


DEFAULT = DetectionConfig()


@dataclass(frozen=True)
class RackConfig:
    """BGL per-rack detector, ported from Meghna Mandawra's Agent 2 (a2-0.5, BoschHack repo).

    Her values are kept as they were, except the harmless-template rule, which here reads no labels
    (see RACK_NOTES). Thresholds were chosen on her training period, never on our results.
    """

    window_min: int = 5
    baseline_windows: int = 288  # previous 24 h of 5-minute windows, current one excluded
    z_hard: float = 4.0
    z_soft: float = 2.5
    spike_volume_z: float = 3.0
    rare_min_seen: int = 5  # a template seen fewer times than this before the line is rare
    merge_gap_min: int = 10
    cooldown_min: int = 60
    budget_per_day: float = 6.0  # alert moments per day on the training period (unlabelled count)
    budget_step: float = 0.5
    budget_max_tries: int = 4
    train_fraction: float = 0.7
    # Label-free harmless rule: an error template that is routine in training, i.e. frequent, logged on
    # many different days, and never concentrated on one day. Fixed before any result was computed.
    harmless_min_lines: int = 20
    harmless_min_days: int = 10
    harmless_max_day_share: float = 0.25
    mad_floor: tuple[tuple[str, float], ...] = (
        ("error_ratio", 0.05),
        ("susp_errors", 0.25),
        ("new_templates", 1.0),
        ("rare_templates", 1.0),
        ("log_total", 0.25),
    )
    # signal -> (count column, minimum count before the signal may count at all)
    min_count: tuple[tuple[str, str, int], ...] = (
        ("error_ratio", "errors", 3),
        ("susp_errors", "susp_errors", 1),
        ("new_templates", "new_templates", 2),
        ("rare_templates", "rare_templates", 2),
    )

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def config_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True).encode()).hexdigest()[:12]


RACK_DEFAULT = RackConfig()

RACK_NOTES: tuple[str, ...] = (
    "Ported from Meghna Mandawra's BoschHack Agent 2 (a2-0.5): per-rack robust z against the previous 24 h, "
    "suspicious error lines, new and rare templates, load-spike gate, merge, 60-min cooldown, alert budget.",
    "Her harmless-template list used training-period labels (< 5 % alert-tagged). Here a template is "
    "harmless when, in training, it has >= 20 error lines on >= 10 different days with no day holding more "
    "than 25 % of them: routine, not bursty. No labels; values fixed before the first run. The label-trained "
    "list is scored only in evaluation, as a comparison.",
    "Template ids come from LogPulse's own Drain3 miner, not hers, so her published numbers do not carry "
    "over; every result here is re-measured.",
)

# Every change made after the first run, with what it was based on. None used labels.
REVISIONS: tuple[str, ...] = (
    "rev 2: scale_abs_floor_s 0.01 -> 0.5. The first run raised 207 phase-timing alerts on the "
    "sub-second 'prepare' phase (median 0.59 s, threshold 0.69 s): scheduling jitter no operator "
    "would act on. Decided from unlabelled alert counts per phase, before any labelled result was "
    "computed. An alert now needs at least about 1.75 s over the phase median.",
)
