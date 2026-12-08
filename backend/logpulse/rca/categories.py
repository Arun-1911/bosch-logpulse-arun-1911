"""BGL message families and the 'first failure' rule, ported from Meghna Mandawra's Agent 5 (a5-0.1).

Each family says what a Blue Gene/L message means (compute nodes run CNK and the job runtime "rts"; I/O nodes
run "ciod"; the service node controls hardware over IDO/JTAG; link cards join midplanes; the file system is
Lustre). Written from message meaning, not learned from labels. The first family whose pattern matches a
template's text wins, so order matters (interconnect before memory_cpu: "external input interrupt ...
uncorrectable torus error" is a network fault).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Family:
    id: str
    title: str
    owner: str
    means: str
    patterns: tuple[str, ...] = ()


SYSADMIN, JOB_OWNER = "system administrators", "job owner / scheduler"
STORAGE, FACILITIES = "storage administrators", "facilities + system administrators"

FAMILIES: tuple[Family, ...] = (
    Family(
        "power_thermal",
        "Power or cooling fault",
        FACILITIES,
        "the service network reports a temperature, fan or power-supply problem on a card",
        (
            r"Temperature Over Limit",
            r"FanModule",
            r"fan speed",
            r"power module",
            r"Power deactivated",
            r"Power Good signal",
            r"PGOOD",
        ),
    ),
    Family(
        "interconnect",
        "Interconnect (torus / tree network) error",
        SYSADMIN,
        "packets on the torus or tree network between nodes were lost or corrupted",
        (r"torus", r"tree network", r"tree header", r"Error receiving packet", r"external input interrupt"),
    ),
    Family(
        "memory_cpu",
        "Node hardware fault (memory / CPU)",
        SYSADMIN,
        "a compute node's CPU or memory raised a hardware exception (machine check, parity, TLB / storage "
        "interrupt)",
        (
            r"machine check",
            r"parity error",
            r"TLB error",
            r"data storage interrupt",
            r"instruction storage",
            r"\bddr:",
            r"bit steering",
            r"L3 major internal",
            r"L3 .*error",
            r"floating point unavailable",
            r"program interrupt",
            r"correctable error",
        ),
    ),
    Family(
        "filesystem",
        "Parallel file system (Lustre) unavailable",
        STORAGE,
        "I/O nodes could not mount or read the Lustre file system",
        (r"Lustre mount FAILED", r"unable to mount filesystem", r"chdir\(.*\) failed: Input/output error"),
    ),
    Family(
        "control_network",
        "Control / service network fault",
        SYSADMIN,
        "the service node lost its control connection (IDO / JTAG) to hardware or a link card, or a control "
        "daemon exited",
        (
            r"MailboxMonitor",
            r"lib_ido_error",
            r"idoproxy",
            r"IDO_PKT_TIMEOUT",
            r"Microloader",
            r"ScomError",
            r"MidplaneSwitchController",
            r"mmcs_server",
            r"ciodb exited",
            r"monitor caught",
            r"JTAG",
            r"While inserting monitor info",
            r"ddrSize ==",
            r"VALIDATE_LOAD_IMAGE",
        ),
    ),
    Family(
        "ethernet",
        "I/O node Ethernet link down",
        SYSADMIN,
        "an I/O node lost its Ethernet link to the functional network",
        (r"no ethernet link", r"ethernet arl"),
    ),
    Family(
        "job_config",
        "Job launch / configuration error",
        JOB_OWNER,
        "ciod could not start the job: node-map file, program image or directory missing or unusable",
        (
            r"Error creating node map",
            r"Error loading",
            r"not a CNK program image",
            r"invalid or missing program",
            r"LOGIN chdir\(.*\) failed: No such file",
        ),
    ),
    Family(
        "io_node_comm",
        "Compute <-> I/O node communication lost",
        JOB_OWNER,
        "ciod on the I/O node lost its socket to a compute-node job (usually the job or node died first)",
        (r"ciod: Error reading message prefix", r"ciod: failed to read message prefix", r"CioStream"),
    ),
    Family(
        "job_abort",
        "Job runtime abort on compute nodes",
        JOB_OWNER,
        "the compute-node kernel (CNK) runtime stopped the job",
        (
            r"rts panic",
            r"rts: kernel terminated",
            r"rts assertion failed",
            r"bad message header",
            r"rts internal error",
        ),
    ),
    Family("kernel_crash", "Node kernel crash", SYSADMIN, "a node's kernel crashed", (r"kernel panic",)),
)
CRASH_DUMP = Family(
    "crash_dump",
    "Register / crash dump",
    SYSADMIN,
    "register and CPU state printed by a node while it crashed",
)
UNKNOWN = Family(
    "unknown", "Unrecognised error pattern", "operator triage", "error messages no family covers"
)
# State lines a node prints while it crashes: context, not a cause.
DUMP_PATTERNS = (
    r"^invalid <\*>$",
    r"^enable <\*> exceptions",
    r"^invalid operation exception",
    r"^disable speculative access",
    r"^close EDRAM pages",
    r"^size of scratchpad portion of L3",
    r"^disable all access to cache directory",
    r"^round toward",
    r"machine state register",
    r"^,? ?m?ax=<\*>$",
)
CAUSES = tuple(f.id for f in FAMILIES)
BY_ID = {f.id: f for f in (*FAMILIES, CRASH_DUMP, UNKNOWN)}
# Her 'hardware before the symptom' rule: a memory/CPU line before the first job-abort, I/O-comm or
# kernel-crash line makes memory_cpu the first failure.
HARDWARE_FIRST = ("memory_cpu",)
SYMPTOMS = ("job_abort", "io_node_comm", "kernel_crash")

_COMPILED = [(f, [re.compile(p, re.I) for p in f.patterns]) for f in FAMILIES]
_DUMP = [re.compile(p, re.I) for p in DUMP_PATTERNS]
CATEGORIES_HASH = hashlib.sha256(
    json.dumps([[f.id, f.patterns] for f in FAMILIES] + [list(DUMP_PATTERNS)]).encode()
).hexdigest()[:12]


def is_dump(text: str) -> bool:
    """A template with no real word (e.g. '8:01bb0800 9:00000028 ...'): a numbers-only register dump."""
    words = [
        w
        for w in (text or "").replace("<*>", " ").split()
        if not re.search(r"\d", w) and not re.fullmatch(r"[0-9a-fA-F]{8}", w)
    ]
    return not any(re.search(r"[A-Za-z]{2,}", w) for w in words)


def categorize(text: str) -> Family:
    if is_dump(text):
        return CRASH_DUMP
    for f, rx in _COMPILED:
        if any(r.search(text or "") for r in rx):
            return f
    if any(r.search((text or "").strip()) for r in _DUMP):
        return CRASH_DUMP
    return UNKNOWN


@dataclass(frozen=True)
class Thread:
    template_id: str
    text: str
    lines: int
    racks: int
    first: datetime
    first_seq: int


def first_failure(threads: list[Thread], max_threads: int = 5) -> tuple[Family, list[Thread]] | None:
    """Her rule over the incident's biggest threads: the cause family whose first line came earliest (ties by
    family order), unless a memory/CPU line came before the first symptom line. Dumps and unknown lines are
    the answer only when no cause family is present. None when there is no thread."""
    top = sorted(threads, key=lambda t: (-t.lines, t.first, t.template_id))[:max_threads]
    by: dict[str, list[Thread]] = {}
    for t in top:
        by.setdefault(categorize(t.text).id, []).append(t)
    if not by:
        return None
    first = {c: min(t.first for t in ts) for c, ts in by.items()}
    causes = [c for c in by if c in CAUSES]
    if causes:
        main = min(causes, key=lambda c: (first[c], CAUSES.index(c)))
        symptoms = [first[c] for c in SYMPTOMS if c in by]
        for hw in HARDWARE_FIRST:
            if hw in by and symptoms and first[hw] < min(symptoms):
                main = hw
    else:
        main = "unknown" if "unknown" in by else "crash_dump"
    return BY_ID[main], sorted(by[main], key=lambda t: t.first)
