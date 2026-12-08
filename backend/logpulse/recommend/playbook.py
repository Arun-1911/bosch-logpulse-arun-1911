"""Recommendation playbook: declared rules that turn a supported hypothesis into actions.

The wording is operations guidance written by us, not learned from data. What the data decides is whether a
rule fires (a supported hypothesis of the right kind whose text matches) and which facts fill it in; every
recommendation cites the hypothesis evidence. Changing a rule changes the hash.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from typing import Literal

Kind = Literal["preventive", "corrective", "investigation"]


@dataclass(frozen=True)
class Rule:
    playbook_id: str
    kind: Kind
    dataset: str | None  # None = any dataset
    hypothesis_kinds: tuple[str, ...]
    pattern: str | None  # regex over subject, detail and component (case-insensitive); None = any
    title: str
    actions: tuple[str, ...]  # str.format fields: see FIELDS
    rationale: str


# Processor and memory exceptions. "storage interrupt" and "program interrupt" are PowerPC
# exceptions, not I/O.
HW_PATTERN = (
    r"TLB|parity|ECC|machine check|cache|DDR|memory|instruction address|L3|EDRAM|storage interrupt|"
    r"program interrupt|exception syndrome|alignment exception|floating point"
)

# Rule changes after a first look at matches on real templates (wording only; no effect on hypotheses):
REVISIONS = (
    "2: 'data storage interrupt' (a PowerPC memory-access exception) matched the I/O rule through 'storage', "
    "and 'program interrupt' matched the application rule. Both now match the hardware rule; the I/O rule "
    "uses 'file system' and 'I/O node' instead of 'file' and 'storage'.",
)

FIELDS = (
    "subject, detail, component, location, first_seen, count, expected, observed_s, median_s, threshold_s, "
    "builds, concurrent, baseline_median, gap_s, window"
)

RULES: tuple[Rule, ...] = (
    # --- data quality first -------------------------------------------------------------------------
    Rule(
        "GAP-1",
        "investigation",
        None,
        ("collection_gap",),
        None,
        "Treat the delay as missing data before acting on it",
        (
            "Recover the logs for the {gap_s:.0f} s silence ({detail}) before drawing conclusions",
            "Monitor log shipping so collection gaps raise their own alert",
        ),
        "No service logged anything during the slow phase, so its measured duration reflects missing data.",
    ),
    # --- OpenStack build phases --------------------------------------------------------------------------
    Rule(
        "OS-BOOT-1",
        "corrective",
        "openstack",
        ("phase_delay",),
        r"^boot$",
        "Check image creation and domain start on the compute host",
        (
            "Compare 'Creating image' to 'VM Started' for {builds}: {observed_s} against a typical "
            "{median_s:.1f} s",
            "Check image-backend and host disk I/O latency during {window}",
            "Check whether the base image came from the image cache (nova.virt.libvirt.imagecache) "
            "or was fetched",
        ),
        "The boot phase covers image creation and domain definition and start in the libvirt driver.",
    ),
    Rule(
        "OS-BOOT-2",
        "preventive",
        "openstack",
        ("phase_delay",),
        r"^boot$",
        "Alert on slow boot phases while the build is still running",
        (
            "Keep the in-build warning: alert when the boot phase passes its robust threshold "
            "({threshold_s:.1f} s at the time), before the build completes",
            "Pre-cache commonly used base images on compute hosts",
        ),
        "The phase-timing detector already fires mid-build; acting on it shortens the delay users see.",
    ),
    Rule(
        "OS-CLAIM-1",
        "corrective",
        "openstack",
        ("phase_delay",),
        r"^claim$",
        "Check the resource tracker and claim path",
        (
            "Check resource-tracker and database latency for {builds} during {window}",
            "Compare the free memory, disk and vCPU reported in the claim lines with earlier builds",
        ),
        "The claim phase is the resource claim on the host (nova.compute.claims).",
    ),
    Rule(
        "OS-PREP-1",
        "corrective",
        "openstack",
        ("phase_delay",),
        r"^prepare$",
        "Check network allocation and block-device setup",
        ("Check Neutron port creation and volume attachment latency for {builds} during {window}",),
        "Between 'Claim successful' and 'Creating image' nova allocates the network and prepares "
        "block devices.",
    ),
    Rule(
        "OS-SPAWN-1",
        "corrective",
        "openstack",
        ("phase_delay",),
        r"^spawn$",
        "Check network interface plugging",
        (
            "Check how long the Neutron agent took to report the interface plugged for {builds} "
            "during {window}",
        ),
        "During spawn the domain waits paused for its network interface before resuming.",
    ),
    Rule(
        "OS-CONT-1",
        "preventive",
        "openstack",
        ("contention",),
        None,
        "Limit concurrent builds on one host",
        (
            "{concurrent} builds overlapped {subject}, against a typical {baseline_median:.0f}; cap "
            "concurrent "
            "builds per host (max_concurrent_builds) or spread them across hosts",
        ),
        "Overlapping builds compete for the same image backend, disk and CPU on a single compute host.",
    ),
    Rule(
        "OS-SEQ-1",
        "investigation",
        "openstack",
        ("sequence_deviation",),
        None,
        "Review the unusual lifecycle path",
        ("Read the lines of {subject} around {first_seen}: {detail}",),
        "The build logged a sequence of steps not seen in any earlier build.",
    ),
    # --- BGL failure families (matched on template text and component) -----------------------------
    Rule(
        "BGL-HW-1",
        "corrective",
        "bgl",
        ("unusual_template", "new_template"),
        HW_PATTERN,
        "Run hardware diagnostics on the affected nodes",
        (
            "Run memory and CPU diagnostics on {location} ({count} lines of {subject} from {first_seen})",
            "Drain the node(s) from scheduling if the errors continue",
        ),
        "The template reports memory, cache or processor errors.",
    ),
    Rule(
        "BGL-HW-2",
        "preventive",
        "bgl",
        ("unusual_template", "new_template"),
        HW_PATTERN,
        "Track hardware error rates per node",
        ("Count {subject} per node over time and schedule replacement for nodes above an agreed rate",),
        "Correctable hardware errors often recur on the same node before it fails.",
    ),
    Rule(
        "BGL-NET-1",
        "corrective",
        "bgl",
        ("unusual_template", "new_template"),
        r"torus|link|receiver|sender|tree|network|ethernet|socket|connection",
        "Check the interconnect around the affected midplane",
        ("Check link cards and cables for {location}; {count} lines of {subject} from {first_seen}",),
        "The template reports interconnect (torus, tree or link) problems.",
    ),
    Rule(
        "BGL-IO-1",
        "corrective",
        "bgl",
        ("unusual_template", "new_template"),
        r"ciod|lustre|nfs|mount|Input/output|disk|file ?system|I/O node",
        "Check the I/O nodes and file system",
        (
            "Check I/O-node and file-system health for {location} from {first_seen} ({count} lines "
            "of {subject})",
        ),
        "The template reports I/O-node or file-system errors.",
    ),
    Rule(
        "BGL-SVC-1",
        "investigation",
        "bgl",
        ("unusual_template", "new_template"),
        r"PrepareForService|Service Action|service action",
        "Check whether planned maintenance explains the incident",
        (
            "Match the service action in {subject} ({first_seen}, {location}) against the maintenance log",
            "Drain jobs from hardware before service actions so they do not fail mid-run",
        ),
        "Service-action messages mean hardware was being taken down for maintenance.",
    ),
    Rule(
        "BGL-APP-1",
        "investigation",
        "bgl",
        ("unusual_template", "new_template"),
        r"\bapp|job|program|segmentation|signal|terminated|rts",
        "Check the affected jobs",
        ("Identify the jobs running on {location} at {first_seen} and check their exit status",),
        "The template reports application or job-level failures.",
    ),
    # --- fallback: always something evidence-linked to look at --------------------------------------
    Rule(
        "GEN-1",
        "investigation",
        None,
        ("unusual_template", "new_template"),
        None,
        "Review the unusual log lines",
        ("Read the {count} lines of {subject} ({component}) from {first_seen}; typical is {expected:.1f}",),
        "No specific rule matched; the most unusual signal is the first place to look.",
    ),
)

PLAYBOOK_HASH = hashlib.sha256(json.dumps([asdict(r) for r in RULES], sort_keys=True).encode()).hexdigest()[
    :12
]


def matches(rule: Rule, dataset_id: str, kind: str, fields: tuple[str, ...]) -> bool:
    """Kind and dataset must fit; the pattern must match at least one field (subject, detail, component)."""
    if rule.dataset not in (None, dataset_id) or kind not in rule.hypothesis_kinds:
        return False
    return rule.pattern is None or any(re.search(rule.pattern, f, re.IGNORECASE) for f in fields if f)
