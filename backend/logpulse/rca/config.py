"""Declared root-cause settings, fixed before any result was seen. Changing a value changes the hash."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class RcaConfig:
    max_hypotheses: int = 5  # supported hypotheses kept per incident (the rest are counted)
    min_history_bins: int = 24  # analysis bins needed before the incident to judge "unusual"
    min_count: int = 3  # a template needs this many lines in the incident window to be tested
    expected_floor: float = 0.1  # minimum expected lines per bin for never-seen templates
    max_adjusted_p: float = 0.01  # Bonferroni-adjusted p above this: not supported
    strong_p: float = 1e-6
    moderate_p: float = 1e-3
    strong_min_count: int = 5  # strong support also needs this many lines
    location_parts: int = 2  # BGL location compared at rack-midplane level
    localised_share: float = 0.8  # a template is localised when this share of its lines is in one place
    gap_s: float = 600.0  # a phase containing a silence this long (no line from any service) is a gap
    example_events: int = 3
    recommendations_per_incident: int = 3  # from the top supported hypotheses
    # BGL rack incidents: first-failure family over this many biggest threads (Meghna Mandawra's Agent 5)
    bgl_threads: int = 5
    bgl_categories: str = "earliest cause; memory_cpu before the first symptom"

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def config_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True).encode()).hexdigest()[:12]


DEFAULT = RcaConfig()

NOTES = {
    "first_failure": "BGL rack incidents only. The incident's suspicious error lines (not routine) on its "
    "racks are grouped by template; among the 5 biggest, each goes into a message family by a declared "
    "pattern table (Meghna Mandawra's Agent 5). The family whose first line came earliest is first, "
    "unless a memory/CPU line came before the first job-abort, I/O-comm or kernel-crash line. She chose both "
    "rules on her training period, graded against labels; they are used unchanged. Ranked first, without a "
    "p-value; support is moderate when a known cause family matched, weak for dumps or unknown lines.",
    "p_value": "Upper tail of the incident-window count given the template's mean and variance in "
    "earlier bins "
    "(negative binomial when overdispersed, else Poisson; the burst detector's test), "
    "multiplied by the number of templates tested in that incident (Bonferroni). Phase delays use the "
    "one-sided normal tail of the detector's robust z; contention and sequence use empirical ranks among "
    "earlier builds. All are approximations used to rank and to grade support, not calibrated probabilities.",
    "support": "strong: adjusted p <= 1e-6 with at least 5 lines; moderate: <= 1e-3; weak: <= 0.01.",
    "collection_gap": "Checked first for timing anomalies: a silence of 10 min or more from every "
    "service inside "
    "the slow phase means the timing reflects missing data, so it is ranked above everything else.",
}

# What each OpenStack build phase spans in nova's build flow (our reading of the nova code structure; the
# milestones are the log lines named). Used for wording only, never for scoring.
PHASE_SPANS = {
    "claim": (
        "nova.compute.claims",
        "'Attempting claim' to 'Claim successful': the resource claim on the host",
    ),
    "prepare": (
        "nova.compute.manager",
        "'Claim successful' to 'Creating image': network allocation and block-device setup before the driver "
        "spawns",
    ),
    "boot": (
        "nova.virt.libvirt.driver",
        "'Creating image' to 'VM Started': image creation and domain definition and start in the "
        "libvirt driver",
    ),
    "spawn": (
        "nova.virt.libvirt.driver",
        "'VM Started' to 'Instance spawned successfully': the domain waits paused for its network interface, "
        "then resumes",
    ),
}
