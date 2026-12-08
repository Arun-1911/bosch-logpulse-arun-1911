"""Evidence graph of one incident: anomalies, what they are about, and the log lines behind them."""

from __future__ import annotations

import re

import duckdb

from logpulse.correlation.config import CorrelationConfig
from logpulse.correlation.context import Member
from logpulse.domain.models import CorrelationLink, EvidenceGraph, GraphEdge, GraphNode, Incident
from logpulse.storage import db

CAVEAT = (
    "Edges show shared identifiers, templates, locations or closeness in time: correlation, not causation."
)


class _Builder:
    def __init__(self, max_nodes: int) -> None:
        self.nodes: dict[str, GraphNode] = {}
        self.edges: list[GraphEdge] = []
        self.max_nodes = max_nodes
        self.truncated = False

    def node(self, kind: str, ref: str, label: str, detail: str = "") -> str | None:
        nid = f"{kind}:{ref}"
        if nid not in self.nodes:
            if len(self.nodes) >= self.max_nodes:
                self.truncated = True
                return None
            self.nodes[nid] = GraphNode(id=nid, kind=kind, label=label, detail=detail)  # type: ignore[arg-type]
        return nid

    def edge(self, src: str | None, dst: str | None, relation: str, **kw: object) -> None:
        if src and dst:
            self.edges.append(GraphEdge(source=src, target=dst, relation=relation, **kw))  # type: ignore[arg-type]


_INSTANCE = re.compile(r"^\[instance: [0-9a-fA-F-]{36}\]\s*")


def _short(text: str | None, n: int = 90) -> str:
    text = _INSTANCE.sub("", text or "")
    return text if len(text) <= n else text[: n - 1] + "…"


def build_graph(
    con: duckdb.DuckDBPyConnection,
    dataset_id: str,
    incident: Incident,
    members: list[Member],
    links: list[CorrelationLink],
    cfg: CorrelationConfig,
) -> EvidenceGraph:
    g = _Builder(cfg.graph_max_nodes)
    k = cfg.graph_items_per_anomaly
    root = g.node("incident", incident.incident_id, incident.title, incident.summary)
    for m in members:
        a = m.anomaly
        an = g.node("anomaly", a.anomaly_id, a.title, a.summary)
        g.edge(root, an, "contains")
        for s in sorted(m.sessions)[:k]:
            sn = g.node("session", s, f"VM {s[:8]}", s)
            g.edge(an, sn, "about" if a.unit_type == "session" else "involves")
            for r in sorted(m.requests)[:k] if a.unit_type == "session" else []:
                rn = g.node("request", r, r[:12], r)
                g.edge(sn, rn, "uses_request")
                for seq, service, msg in con.execute(
                    """SELECT event_seq, service, message FROM events WHERE dataset_id = ? AND request_id = ?
                       AND session_id IS NULL ORDER BY event_seq LIMIT 2""",
                    [dataset_id, r],
                ).fetchall():
                    en = g.node("event", str(seq), f"{service}: {_short(msg, 48)}", _short(msg, 300))
                    g.edge(rn, en, "logged_by", note=service or "")
        for t in sorted(m.templates)[:k]:
            row = db.first(
                con.execute(
                    "SELECT template FROM templates WHERE dataset_id = ? AND template_id = ?", [dataset_id, t]
                )
            )
            tn = g.node("template", t, t, _short(row[0] if row else "", 300))
            g.edge(an, tn, "involves")
        for loc in sorted(m.locations)[:k]:
            g.edge(an, g.node("location", loc, loc, "BGL rack-midplane"), "located_on")
        seqs = [e.ref for e in a.evidence if e.kind == "event"][: cfg.graph_events_per_anomaly]
        if seqs:
            for seq, ts, msg in con.execute(
                """SELECT event_seq, ts, message FROM events WHERE dataset_id = ?
                   AND event_seq IN (SELECT unnest(?::BIGINT[])) ORDER BY event_seq""",
                [dataset_id, [int(s) for s in seqs]],
            ).fetchall():
                en = g.node("event", str(seq), _short(msg, 48), f"{ts} {_short(msg, 300)}")
                g.edge(an, en, "evidenced_by")
    for lk in links:
        src, dst = f"anomaly:{lk.source}", f"anomaly:{lk.target}"
        if src in g.nodes and dst in g.nodes:  # a truncated graph may have dropped either end
            g.edge(src, dst, "correlated_with", basis=lk.basis, note=lk.note)
        else:
            g.truncated = True
    return EvidenceGraph(nodes=list(g.nodes.values()), edges=g.edges, truncated=g.truncated, caveat=CAVEAT)
