"""Declared correlation settings. Changing any value changes the hash; record why in NOTES."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class CorrelationConfig:
    # Two anomalies at most this far apart (span to span) may be linked by context; set to each
    # dataset's analysis bin size (60 s / 1 h), fixed before any incident was formed.
    link_gap_s_openstack: float = 60.0
    link_gap_s_bgl: float = 3600.0
    # A request id seen in more than this many VM sessions is a shared context, not a request.
    max_request_fanout: int = 5
    # BGL locations are compared at this many '-' separated parts (2 = rack + midplane, e.g. R02-M1).
    location_parts: int = 2
    include_baselines: bool = False
    graph_events_per_anomaly: int = 3
    graph_items_per_anomaly: int = 5
    graph_max_nodes: int = 150

    def link_gap_s(self, dataset_id: str) -> float:
        return self.link_gap_s_openstack if dataset_id == "openstack" else self.link_gap_s_bgl

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def config_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True).encode()).hexdigest()[:12]


DEFAULT = CorrelationConfig()

NOTES: tuple[str, ...] = (
    "Link gap = the dataset's analysis bin size (OpenStack 60 s, BGL 1 h), chosen before any incident "
    "was formed. Time proximity alone never links two anomalies: they must also share a template, a "
    "BGL location (rack-midplane) or, for OpenStack VM builds, the logging service.",
    "Request fan-out limit 5: one OpenStack request id appears in 2,066 VM sessions (a shared context "
    "id, not a request), every other one in exactly one. The limit was set after seeing that; any "
    "value from 2 to 2,065 gives the same result on this data.",
    "Baseline detectors (ERROR/CRITICAL lines) are not grouped: they exist for comparison only.",
)
