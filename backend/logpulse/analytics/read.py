"""Read-only queries over derived tables, shared by the API, overview and (later) the advisor."""

from __future__ import annotations

import json
from typing import Literal

import duckdb

from logpulse.domain.models import (
    EventSample,
    EvidenceRef,
    TemplateDetail,
    TemplateInfo,
    TemplatePage,
    VolumePoint,
    VolumeSeries,
)
from logpulse.storage import db

TemplateSort = Literal["count", "first_seen", "rarity"]
_ORDER = {
    "count": "event_count DESC, first_seen_seq",
    "first_seen": "first_seen_seq",
    "rarity": "event_count ASC, first_seen_seq",
}
_COLS = "template_id, template, event_count, first_seen_seq, first_ts, last_ts, levels_json"


def mined_total(con: duckdb.DuckDBPyConnection, dataset_id: str) -> int:
    row = db.first(con.execute("SELECT sum(event_count) FROM templates WHERE dataset_id = ?", [dataset_id]))
    return int(row[0] or 0)


def _info(row: tuple, total: int) -> TemplateInfo:
    tid, text, count, first_seq, first_ts, last_ts, levels = row
    return TemplateInfo(
        template_id=tid,
        template=text,
        event_count=count,
        share=count / total if total else 0.0,
        first_seen_seq=first_seq,
        first_ts=first_ts,
        last_ts=last_ts,
        levels=json.loads(levels),
    )


def templates_page(
    con: duckdb.DuckDBPyConnection,
    dataset_id: str,
    *,
    q: str | None = None,
    sort: TemplateSort = "count",
    limit: int = 50,
    offset: int = 0,
    max_count: int | None = None,
) -> TemplatePage:
    where, params = ["dataset_id = ?"], [dataset_id]
    if q:
        where.append("(template ILIKE ? OR template_id = ?)")
        params += [f"%{q}%", q]
    if max_count is not None:
        where.append("event_count <= ?")
        params.append(max_count)
    clause = " AND ".join(where)
    total = db.first(con.execute(f"SELECT count(*) FROM templates WHERE {clause}", params))[0]
    rows = con.execute(
        f"SELECT {_COLS} FROM templates WHERE {clause} ORDER BY {_ORDER[sort]} LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()
    all_mined = mined_total(con, dataset_id)
    return TemplatePage(total=total, items=[_info(r, all_mined) for r in rows])


def template_detail(
    con: duckdb.DuckDBPyConnection, dataset_id: str, template_id: str, samples: int = 10
) -> TemplateDetail | None:
    row = db.first(
        con.execute(
            f"SELECT {_COLS} FROM templates WHERE dataset_id = ? AND template_id = ?",
            [dataset_id, template_id],
        )
    )
    if row is None:
        return None
    rows = con.execute(
        """SELECT e.event_seq, e.ts, e.level, e.component, e.source_file, e.line_no, e.message
           FROM event_templates t JOIN events e USING (dataset_id, event_seq)
           WHERE t.dataset_id = ? AND t.template_id = ? ORDER BY e.event_seq LIMIT ?""",
        [dataset_id, template_id, samples],
    ).fetchall()
    sample = [
        EventSample(
            event_seq=r[0], ts=r[1], level=r[2], component=r[3], source_file=r[4], line_no=r[5], message=r[6]
        )
        for r in rows
    ]
    return TemplateDetail(
        template=_info(row, mined_total(con, dataset_id)),
        samples=sample,
        evidence=[
            EvidenceRef(kind="event", ref=str(s.event_seq), note=f"{s.source_file}:{s.line_no}")
            for s in sample
        ],
    )


def volume_series(con: duckdb.DuckDBPyConnection, dataset_id: str) -> VolumeSeries | None:
    rows = con.execute(
        "SELECT bin_start, bin_seconds, level, count FROM volume WHERE dataset_id = ? ORDER BY bin_start",
        [dataset_id],
    ).fetchall()
    if not rows:
        return None
    points: dict = {}
    levels: set[str] = set()
    for ts, _, level, n in rows:
        points.setdefault(ts, {})[level] = n
        levels.add(level)
    return VolumeSeries(
        dataset_id=dataset_id,
        bin_seconds=rows[0][1],
        levels=sorted(levels),
        points=[VolumePoint(ts=ts, counts=c) for ts, c in points.items()],
    )
