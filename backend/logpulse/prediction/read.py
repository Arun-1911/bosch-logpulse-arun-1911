"""Read-only forecast queries shared by the API and (later) the advisor."""

from __future__ import annotations

from datetime import datetime

import duckdb

from logpulse.domain.models import Forecast, ForecastPage, RiskPoint, RiskSeries
from logpulse.storage import db


def forecasts_page(
    con: duckdb.DuckDBPyConnection,
    dataset_id: str,
    *,
    warnings_only: bool = True,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ForecastPage:
    where, params = ["dataset_id = ?"], [dataset_id]
    if warnings_only:
        where.append("warning")
    if start:
        where.append("issued_at >= ?")
        params.append(start)
    if end:
        where.append("issued_at <= ?")
        params.append(end)
    clause = " AND ".join(where)
    total = db.first(con.execute(f"SELECT count(*) FROM forecasts WHERE {clause}", params))[0]
    rows = con.execute(
        f"SELECT payload_json FROM forecasts WHERE {clause} ORDER BY issued_at, scope_id LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()
    return ForecastPage(total=total, items=[Forecast.model_validate_json(r[0]) for r in rows])


def risk_series(con: duckdb.DuckDBPyConnection, dataset_id: str, threshold: float) -> RiskSeries:
    rows = con.execute(
        "SELECT issued_at, risk_index, warning FROM forecasts WHERE dataset_id = ? AND scope = 'system' "
        "AND score IS NOT NULL ORDER BY issued_at",
        [dataset_id],
    ).fetchall()
    return RiskSeries(
        dataset_id=dataset_id,
        warning_threshold=threshold,
        points=[RiskPoint(issued_at=t, risk_index=r, warning=w) for t, r, w in rows],
    )
