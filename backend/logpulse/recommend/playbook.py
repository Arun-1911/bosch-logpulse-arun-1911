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
    "3: BGL-FF-* rules added for the first_failure hypothesis: one per message family of Meghna Mandawra's "
    "Agent 5 playbook, her actions reworded to the fields available here (location, first_seen, subject).",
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
    # --- BGL first-failure families (Meghna Mandawra's Agent 5 playbook, matched on the family id) ---
    Rule(
        "BGL-FF-power_thermal",
        "corrective",
        "bgl",
        ("first_failure",),
        r"^power_thermal$",
        "Act on the power or cooling fault",
        (
            "Check temperature, fans and power modules for {location} (first line {first_seen}: {detail})",
            "Do not restart jobs on {location} until the card reports normal",
            "Replace the failed fan or power module if the fault persists",
        ),
        "The service network reported a temperature, fan or power-supply problem; hardware can be damaged.",
    ),
    Rule(
        "BGL-FF-interconnect",
        "corrective",
        "bgl",
        ("first_failure",),
        r"^interconnect$",
        "Run link diagnostics on the interconnect",
        (
            "Run torus / tree link diagnostics for {location}; {count} lines from {first_seen} ({subject})",
            "Check the link-card cables of {location}",
            "Avoid scheduling large jobs across these midplanes until the links pass",
        ),
        "Packets between nodes were lost or corrupted; multi-node jobs across these midplanes hang or abort.",
    ),
    Rule(
        "BGL-FF-memory_cpu",
        "corrective",
        "bgl",
        ("first_failure",),
        r"^memory_cpu$",
        "Drain and test the failing nodes",
        (
            "Check which nodes on {location} repeat {subject} ({count} lines from {first_seen})",
            "Drain those nodes from the job scheduler so no new jobs land there",
            "Run hardware diagnostics on their node cards; replace the card if errors return",
        ),
        "A node's CPU or memory raised hardware exceptions; jobs there keep failing until it is drained.",
    ),
    Rule(
        "BGL-FF-filesystem",
        "corrective",
        "bgl",
        ("first_failure",),
        r"^filesystem$",
        "Restore the parallel file system",
        (
            "Check the Lustre servers and the path from the I/O nodes of {location} (from {first_seen})",
            "Remount the file system on the affected I/O nodes once the servers answer",
            "Hold job submissions that use this file system until mounts succeed",
        ),
        "I/O nodes could not mount or read Lustre; every job that needs it fails until it is back.",
    ),
    Rule(
        "BGL-FF-control_network",
        "investigation",
        "bgl",
        ("first_failure",),
        r"^control_network$",
        "Check the service node and control network",
        (
            "Check idoproxy / mmcs_server / ciodb on the service node (first line {first_seen}: {detail})",
            "Check control-network links to {location}",
            "Confirm whether a reset or maintenance was running at {first_seen}",
        ),
        "The service node lost its control connection to hardware, or a control daemon exited.",
    ),
    Rule(
        "BGL-FF-ethernet",
        "corrective",
        "bgl",
        ("first_failure",),
        r"^ethernet$",
        "Restore the I/O node Ethernet link",
        (
            "Check the Ethernet cable and switch port of the I/O nodes on {location} (from {first_seen})",
            "Reset the link or the I/O node if the cable and port look fine",
        ),
        "An I/O node lost its functional-network link; compute nodes behind it lose file and socket I/O.",
    ),
    Rule(
        "BGL-FF-job_config",
        "investigation",
        "bgl",
        ("first_failure",),
        r"^job_config$",
        "Tell the job owner the job input is invalid",
        (
            "Tell the job owner the map file, program image or directory is missing or invalid ({detail})",
            "Check the scheduler for the same job being resubmitted on {location}",
            "No hardware action unless another family appears in this incident",
        ),
        "ciod could not start the job: a user or job-script error, not hardware.",
    ),
    Rule(
        "BGL-FF-io_node_comm",
        "investigation",
        "bgl",
        ("first_failure",),
        r"^io_node_comm$",
        "Find what failed before the I/O connection dropped",
        (
            "Look at what failed first on {location} before {first_seen} and at the other hypotheses",
            "Check the I/O nodes of {location} (ciod running, memory, network)",
            "Restart the affected jobs once the cause is clear",
        ),
        "ciod lost its socket to a compute-node job, usually because the job or node died first.",
    ),
    Rule(
        "BGL-FF-job_abort",
        "investigation",
        "bgl",
        ("first_failure",),
        r"^job_abort$",
        "Check the aborted jobs and whether the nodes repeat",
        (
            "Check the exit reason of the jobs on {location} at {first_seen} and inform the job owner",
            "If the same nodes abort again, treat it as a hardware fault and drain them",
            "Keep the crash lines ({subject}) for the vendor if it repeats",
        ),
        "The compute-node runtime stopped the job; repeats on the same nodes point to hardware.",
    ),
    Rule(
        "BGL-FF-kernel_crash",
        "corrective",
        "bgl",
        ("first_failure",),
        r"^kernel_crash$",
        "Recover the crashed node",
        (
            "Collect the crash output on {location} from {first_seen}",
            "Reboot the node and run diagnostics before returning it to the scheduler",
        ),
        "A node's kernel crashed; it stays down until rebooted.",
    ),
    Rule(
        "BGL-FF-crash_dump",
        "investigation",
        "bgl",
        ("first_failure",),
        r"^crash_dump$",
        "Attach the crash dump to the investigation",
        (
            "Attach the register-dump lines ({subject}, from {first_seen}) to the incident investigation",
        ),
        "Register and CPU state printed while a node crashed: a side effect, not a cause on its own.",
    ),
    Rule(
        "BGL-FF-unknown",
        "investigation",
        "bgl",
        ("first_failure",),
        r"^unknown$",
        "Classify the unrecognised error lines",
        (
            "Read the first lines of {subject} on {location} ({first_seen}): {detail}",
            "Add the pattern to the BGL message families once classified",
        ),
        "No declared message family covers these error lines.",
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
