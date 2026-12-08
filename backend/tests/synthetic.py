"""Deterministic synthetic OpenStack logs: VM builds with known timings, for detector tests."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from pathlib import Path

from logpulse.ingest.openstack import LABEL_FILE, LOG_FILES

CMP = "nova-compute.log.2017-05-14_21:27:09"
CTX = "[req-5a2050e7-b381-4ae9-92d2-8b08e9f9f4c0 113d3a99c3da401fbd62cc2caa5b96d2 54fadb412c4e40cdbaed9335e4c35a9e - - -]"
STARTS = (datetime(2017, 5, 14, 19, 0), datetime(2017, 5, 16, 0, 0), datetime(2017, 5, 16, 15, 0))


def inst(i: int) -> str:
    return str(uuid.UUID(int=i + 1))


def _ts(t: datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M:%S.") + f"{t.microsecond // 1000:03d}"


def build_lines(
    i: int, t0: datetime, extra_boot: float = 0.0, odd: bool = False
) -> list[tuple[datetime, str]]:
    boot = 13.0 + (i % 5) * 0.3 + extra_boot
    steps = [
        (0.0, "nova.compute.claims", "Attempting claim: memory 2048 MB, disk 20 GB, vcpus 1 CPU"),
        (0.04, "nova.compute.claims", "Claim successful"),
        (0.6, "nova.virt.libvirt.driver", "Creating image"),
        (0.6 + boot, "nova.compute.manager", "VM Started (Lifecycle Event)"),
        (6.6 + boot, "nova.compute.manager", "Instance spawned successfully."),
        (
            6.61 + boot,
            "nova.compute.manager",
            f"Took {6.0 + boot:.2f} seconds to spawn the instance on the hypervisor.",
        ),
        (6.7 + boot, "nova.compute.manager", f"Took {6.7 + boot:.2f} seconds to build instance."),
    ]
    if odd:  # an unusual order: termination logged right after the claim
        steps.insert(2, (0.05, "nova.compute.manager", "Terminating instance"))
    return [
        (
            t0 + timedelta(seconds=dt),
            f"{CMP} {_ts(t0 + timedelta(seconds=dt))} 2931 INFO {comp} {CTX} [instance: {inst(i)}] {msg}",
        )
        for dt, comp, msg in steps
    ]


def write_openstack(raw: Path, n=(70, 20, 20), slow=(60, 65), odd=(95,)) -> list[str]:
    """Write the three slices; builds start every 30 s. Returns the labelled (slow) instance ids."""
    raw.mkdir(parents=True, exist_ok=True)
    i = 0
    for name, count, start in zip(LOG_FILES, n, STARTS, strict=True):
        lines: list[tuple[datetime, str]] = []
        for k in range(count):
            lines += build_lines(i, start + timedelta(seconds=30 * k), 15.0 if i in slow else 0.0, i in odd)
            i += 1
        lines.sort(key=lambda x: x[0])
        (raw / name).write_text("".join(text + "\n" for _, text in lines), encoding="utf-8")
    (raw / LABEL_FILE).write_text("instance ids\n\n" + "\n".join(inst(s) for s in slow), encoding="utf-8")
    return [inst(s) for s in slow]


BGL_NODES = ("R02-M1-N0-C:J12-U11", "R03-M0-N4-C:J05-U01", "R10-M1-N8-C:J17-U11")
BGL_INFO = (
    "instruction cache parity error corrected",
    "generating core.{n}",
    "{n} double-hummer alignment exceptions",
)
BGL_PRECURSOR = "ciod: LOGIN chdir(/p/gb1/stella/RAPTOR/{n}) failed: Input/output error"
BGL_FATAL = "data TLB error interrupt"


def write_bgl(
    raw: Path,
    hours: int = 600,
    every: int = 15,
    seed: int = 11,
    burst_hour: int | None = None,
    untagged_burst_hour: int | None = None,
) -> list[int]:
    """Hourly BGL log. Every ``every`` hours a precursor line appears one hour before two hours of
    alert-tagged FATAL lines. ``burst_hour`` adds a one-off burst of 300 alert-tagged TLB lines on one
    node. ``untagged_burst_hour`` adds 300 lines of a new ERROR template with no alert tag (a false
    positive for the label-free detectors). Returns the onset hours."""
    import random

    from logpulse.ingest.bgl import LOG_FILE

    rnd = random.Random(seed)
    t0 = datetime(2005, 6, 3, 0, 0)
    onsets = list(range(every, hours - 3, every))
    fatal = {h for e in onsets for h in (e, e + 1)}
    pre = {e - 1 for e in onsets}
    lines = []

    def emit(h: int, minute: int, level: str, msg: str, tag: str = "-") -> None:
        t = t0 + timedelta(hours=h, minutes=minute, seconds=rnd.randint(0, 59))
        node = rnd.choice(BGL_NODES)
        lines.append(
            f"{tag} {int(t.timestamp())} {t:%Y.%m.%d} {node} {t:%Y-%m-%d-%H.%M.%S}.{rnd.randint(0, 999999):06d} "
            f"{node} RAS KERNEL {level} {msg}"
        )

    for h in range(hours):
        for _ in range(rnd.randint(3, 6)):
            emit(h, rnd.randint(0, 59), "INFO", rnd.choice(BGL_INFO).format(n=rnd.randint(1, 9999)))
        if h in pre:
            emit(h, 30, "INFO", BGL_PRECURSOR.format(n=rnd.randint(1, 99)))
        if h in fatal:
            for _ in range(3):
                emit(h, rnd.randint(0, 59), "FATAL", BGL_FATAL, tag="KERNDTLB")
        if h == burst_hour:
            for _ in range(300):
                t = t0 + timedelta(hours=h, minutes=rnd.randint(0, 59), seconds=rnd.randint(0, 59))
                node = BGL_NODES[0]
                lines.append(
                    f"KERNDTLB {int(t.timestamp())} {t:%Y.%m.%d} {node} {t:%Y-%m-%d-%H.%M.%S}."
                    f"{rnd.randint(0, 999999):06d} {node} RAS KERNEL FATAL {BGL_FATAL}"
                )
        if h == untagged_burst_hour:
            for _ in range(300):
                emit(h, rnd.randint(0, 59), "ERROR", "ciod: LOGIN chdir(/home/job) failed: No such file")
    lines.sort(key=lambda x: x.split()[4])
    raw.mkdir(parents=True, exist_ok=True)
    (raw / LOG_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return onsets
