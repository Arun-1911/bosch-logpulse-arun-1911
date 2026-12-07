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

# Every change made after the first run, with what it was based on. None used labels.
REVISIONS: tuple[str, ...] = (
    "rev 2: scale_abs_floor_s 0.01 -> 0.5. The first run raised 207 phase-timing alerts on the "
    "sub-second 'prepare' phase (median 0.59 s, threshold 0.69 s): scheduling jitter no operator "
    "would act on. Decided from unlabelled alert counts per phase, before any labelled result was "
    "computed. An alert now needs at least about 1.75 s over the phase median.",
)
