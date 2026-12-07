"""Read-only anomaly queries shared by the API and (later) the advisor."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

import duckdb

from logpulse.domain.models import Anomaly, AnomalyDetail, AnomalyPage, EventSample
from logpulse.storage import db

AnomalySort = Literal["time", "score"]
_SEVERITY_RANK = "CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END"


def anomalies_page(
    con: duckdb.DuckDBPyConnection,
    dataset_id: str,
    *,
    detector: str | None = None,
    severity: str | None = None,
    include_baselines: bool = False,
    start: datetime | None = None,
    end: datetime | None = None,
    sort: AnomalySort = "time",
    limit: int = 50,
    offset: int = 0,
) -> AnomalyPage:
    where, params = ["dataset_id = ?"], [dataset_id]
    if detector:
        where.append("detector = ?")
        params.append(detector)
    elif not include_baselines:
        where.append("detector NOT LIKE 'baseline%'")
    if severity:
        where.append("severity = ?")
        params.append(severity)
    if start:
        where.append("end_ts >= ?")
        params.append(start)
    if end:
        where.append("start_ts <= ?")
        params.append(end)
    clause = " AND ".join(where)
    order = "detected_at, anomaly_id" if sort == "time" else f"{_SEVERITY_RANK}, score DESC, anomaly_id"
    total = db.first(con.execute(f"SELECT count(*) FROM anomalies WHERE {clause}", params))[0]
    rows = con.execute(
        f"SELECT payload_json FROM anomalies WHERE {clause} ORDER BY {order} LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()
    return AnomalyPage(total=total, items=[Anomaly.model_validate_json(r[0]) for r in rows])


_SAMPLE_COLS = "e.event_seq, e.ts, e.level, e.component, e.source_file, e.line_no, e.message"


def anomaly_detail(con: duckdb.DuckDBPyConnection, dataset_id: str, anomaly_id: str) -> AnomalyDetail | None:
    row = db.first(
        con.execute(
            "SELECT payload_json FROM anomalies WHERE dataset_id = ? AND anomaly_id = ?",
            [dataset_id, anomaly_id],
        )
    )
    if row is None:
        return None
    a = Anomaly.model_validate_json(row[0])
    seqs = [int(e.ref) for e in a.evidence if e.kind == "event"]
    templates = [e.ref for e in a.evidence if e.kind == "template"]
    if seqs:
        rows = con.execute(
            f"SELECT {_SAMPLE_COLS} FROM events e WHERE e.dataset_id = ? AND e.event_seq IN "
            f"(SELECT unnest(?::BIGINT[])) ORDER BY e.event_seq",
            [dataset_id, seqs],
        ).fetchall()
    elif templates:  # window anomaly: first lines of the involved templates inside the window
        rows = con.execute(
            f"""SELECT {_SAMPLE_COLS} FROM events e JOIN event_templates t USING (dataset_id, event_seq)
                WHERE e.dataset_id = ? AND t.template_id IN (SELECT unnest(?::VARCHAR[]))
                AND e.ts >= ? AND e.ts < ? ORDER BY e.event_seq LIMIT 20""",
            [dataset_id, templates, a.start_ts, a.end_ts],
        ).fetchall()
    else:
        rows = con.execute(
            f"""SELECT {_SAMPLE_COLS} FROM events e WHERE e.dataset_id = ? AND e.ts >= ? AND e.ts < ?
                AND e.level IN ('ERROR', 'CRITICAL') ORDER BY e.event_seq LIMIT 20""",
            [dataset_id, a.start_ts, a.end_ts],
        ).fetchall()
    events = [
        EventSample(
            event_seq=r[0], ts=r[1], level=r[2], component=r[3], source_file=r[4], line_no=r[5], message=r[6]
        )
        for r in rows
    ]
    return AnomalyDetail(anomaly=a, events=events)
