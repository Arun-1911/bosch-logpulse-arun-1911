"""Correlation keys of each anomaly, read from stored events (never from labels)."""

from __future__ import annotations

from dataclasses import dataclass, field

import duckdb

from logpulse.correlation.config import CorrelationConfig
from logpulse.domain.models import Anomaly


@dataclass
class Member:
    anomaly: Anomaly
    sessions: set[str] = field(default_factory=set)
    requests: set[str] = field(default_factory=set)
    templates: set[str] = field(default_factory=set)
    locations: set[str] = field(default_factory=set)


def location_of(host: str | None, parts: int) -> str | None:
    """BGL node location truncated to rack-midplane, e.g. 'R02-M1-N0-C:J12-U11' -> 'R02-M1'."""
    if not host:
        return None
    return "-".join(host.split("-")[:parts])


def hub_requests(con: duckdb.DuckDBPyConnection, dataset_id: str, cfg: CorrelationConfig) -> dict[str, int]:
    rows = con.execute(
        """SELECT request_id, count(DISTINCT session_id) n FROM events
           WHERE dataset_id = ? AND session_id IS NOT NULL AND request_id IS NOT NULL
           GROUP BY 1 HAVING count(DISTINCT session_id) > ?""",
        [dataset_id, cfg.max_request_fanout],
    ).fetchall()
    return {r: n for r, n in rows}


def build_members(
    con: duckdb.DuckDBPyConnection,
    dataset_id: str,
    anomalies: list[Anomaly],
    hubs: set[str],
    cfg: CorrelationConfig,
) -> list[Member]:
    members = []
    for a in anomalies:
        m = Member(a)
        if a.unit_type == "session":
            m.sessions.add(a.unit_id)
            m.requests = {
                r[0]
                for r in con.execute(
                    "SELECT DISTINCT request_id FROM events WHERE dataset_id = ? AND session_id = ? "
                    "AND request_id IS NOT NULL",
                    [dataset_id, a.unit_id],
                ).fetchall()
            } - hubs
        else:
            m.templates = {e.ref for e in a.evidence if e.kind == "template"}
            if m.templates:
                rows = con.execute(
                    """SELECT DISTINCT e.session_id, e.host FROM events e
                       JOIN event_templates t USING (dataset_id, event_seq)
                       WHERE e.dataset_id = ? AND t.template_id IN (SELECT unnest(?::VARCHAR[]))
                       AND e.ts >= ? AND e.ts < ?""",
                    [dataset_id, sorted(m.templates), a.start_ts, a.end_ts],
                ).fetchall()
                m.sessions = {s for s, _ in rows if s}
                m.locations = {loc for _, h in rows if (loc := location_of(h, cfg.location_parts))}
        members.append(m)
    return members
