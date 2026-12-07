"""Pure grouping logic: link anomalies, then take connected components as incidents."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from logpulse.correlation.context import Member
from logpulse.domain.models import CorrelationLink

KEY_BASES = (("sessions", "same_session"), ("requests", "same_request"))
CONTEXT_BASES = (("templates", "shared_template"), ("locations", "shared_location"))


def link(a: Member, b: Member, gap_s: float) -> list[str]:
    """Bases on which two anomalies are related; empty if they are not."""
    if a.sessions & b.sessions:  # same VM: nothing else to add
        return ["same_session"]
    basis = [name for attr, name in KEY_BASES if getattr(a, attr) & getattr(b, attr)]
    x, y = a.anomaly, b.anomaly
    gap = max(x.start_ts, y.start_ts) - min(x.end_ts, y.end_ts)
    if gap <= timedelta(seconds=gap_s):
        context = [name for attr, name in CONTEXT_BASES if getattr(a, attr) & getattr(b, attr)]
        if x.unit_type == y.unit_type == "session" and x.service and x.service == y.service:
            context.append("same_service")
        if context:
            basis += ["temporal_proximity", *context]
    return basis


def _shared(a: Member, b: Member) -> str:
    parts = []
    for attr in ("sessions", "requests", "templates", "locations"):
        if common := sorted(getattr(a, attr) & getattr(b, attr)):
            parts.append(f"{attr}: {', '.join(common[:3])}{' …' if len(common) > 3 else ''}")
    return "; ".join(parts)


def group(members: list[Member], gap_s: float) -> list[tuple[list[Member], list[CorrelationLink]]]:
    """Connected components of the link graph, ordered by first detection."""
    order = sorted(
        range(len(members)), key=lambda i: (members[i].anomaly.start_ts, members[i].anomaly.anomaly_id)
    )
    parent = list(range(len(members)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    links: list[tuple[int, int, list[str]]] = []
    candidates: set[tuple[int, int]] = set()
    # identifier keys: any distance in time
    for attr, _ in KEY_BASES:
        index: dict[str, list[int]] = defaultdict(list)
        for i, m in enumerate(members):
            for k in getattr(m, attr):
                index[k].append(i)
        for ids in index.values():
            candidates |= {(min(i, j), max(i, j)) for i in ids for j in ids if i != j}
    # context keys: sweep in start order, stop once the next start is past the gap
    gap = timedelta(seconds=gap_s)
    for pos, i in enumerate(order):
        end = members[i].anomaly.end_ts
        for j in order[pos + 1 :]:
            if members[j].anomaly.start_ts - end > gap:
                break
            candidates.add((min(i, j), max(i, j)))
    for i, j in sorted(candidates):
        if basis := link(members[i], members[j], gap_s):
            links.append((i, j, basis))
            parent[find(i)] = find(j)
    comps: dict[int, list[int]] = defaultdict(list)
    for i in order:
        comps[find(i)].append(i)
    out = []
    for idx in comps.values():
        inside = set(idx)
        clinks = [
            CorrelationLink(
                source=members[i].anomaly.anomaly_id,
                target=members[j].anomaly.anomaly_id,
                basis=b,
                note=_shared(members[i], members[j]),
            )
            for i, j, b in links
            if i in inside
        ]
        out.append(([members[i] for i in idx], clinks))
    out.sort(key=lambda c: min(m.anomaly.detected_at or m.anomaly.start_ts for m in c[0]))
    return out
