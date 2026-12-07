"""Read-only root-cause and recommendation queries shared by the API and (later) the advisor."""

from __future__ import annotations

from collections import defaultdict

import duckdb

from logpulse.domain.models import (
    Recommendation,
    RecommendationSummary,
    RootCauseAnalysis,
    RootCauseDetail,
    RootCausePage,
)
from logpulse.storage import db

_SEVERITY_RANK = "CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END"
_PRIORITY = {"high": 0, "medium": 1, "low": 2}
_SEV = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def analyses_page(
    con: duckdb.DuckDBPyConnection,
    dataset_id: str,
    *,
    explained: bool | None = None,
    kind: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> RootCausePage:
    where, params = ["dataset_id = ?"], [dataset_id]
    if explained is not None:
        where.append("explained = ?")
        params.append(explained)
    if kind:
        where.append("top_kind = ?")
        params.append(kind)
    clause = " AND ".join(where)
    total = db.first(con.execute(f"SELECT count(*) FROM root_causes WHERE {clause}", params))[0]
    rows = con.execute(
        f"SELECT payload_json FROM root_causes WHERE {clause} "
        f"ORDER BY {_SEVERITY_RANK}, start_ts, incident_id LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()
    return RootCausePage(total=total, items=[RootCauseAnalysis.model_validate_json(r[0]) for r in rows])


def analysis_detail(
    con: duckdb.DuckDBPyConnection, dataset_id: str, incident_id: str
) -> RootCauseDetail | None:
    row = db.first(
        con.execute(
            "SELECT payload_json FROM root_causes WHERE dataset_id = ? AND incident_id = ?",
            [dataset_id, incident_id],
        )
    )
    if row is None:
        return None
    recs = [
        Recommendation.model_validate_json(r[0])
        for r in con.execute(
            "SELECT payload_json FROM recommendations WHERE dataset_id = ? AND incident_id = ? "
            "ORDER BY recommendation_id",
            [dataset_id, incident_id],
        ).fetchall()
    ]
    return RootCauseDetail(analysis=RootCauseAnalysis.model_validate_json(row[0]), recommendations=recs)


def recommendation_summaries(con: duckdb.DuckDBPyConnection, dataset_id: str) -> list[RecommendationSummary]:
    """Recommendations grouped by playbook rule, most urgent and most frequent first."""
    rows = con.execute(
        """SELECT r.payload_json, c.severity FROM recommendations r
           JOIN root_causes c USING (dataset_id, incident_id) WHERE r.dataset_id = ?""",
        [dataset_id],
    ).fetchall()
    groups: dict[str, list[tuple[Recommendation, str]]] = defaultdict(list)
    for payload, sev in rows:
        rec = Recommendation.model_validate_json(payload)
        groups[rec.playbook_id or "unknown"].append((rec, sev))
    out = []
    for pid, items in groups.items():
        items.sort(key=lambda x: (_PRIORITY[x[0].priority], _SEV.get(x[1], 9), x[0].incident_id or ""))
        best = items[0][0]
        out.append(
            RecommendationSummary(
                playbook_id=pid,
                kind=best.kind,
                title=best.title,
                rationale=best.rationale,
                priority=best.priority,
                incidents=len({r.incident_id for r, _ in items}),
                incident_ids=list(dict.fromkeys(r.incident_id for r, _ in items if r.incident_id))[:20],
                example=best,
            )
        )
    out.sort(key=lambda s: (_PRIORITY[s.priority], -s.incidents, s.playbook_id))
    return out
