"""Exploratory analytics for one dataset: volume over time, distributions, sessions, gaps, templates."""

from __future__ import annotations

from datetime import UTC, datetime

import duckdb
import polars as pl

from logpulse.analytics.read import templates_page
from logpulse.domain.models import (
    CountItem,
    DatasetOverview,
    Distribution,
    NumericSummary,
    SessionSummary,
    TimeGap,
)
from logpulse.storage import db

ARTIFACT = "overview"
BIN_SECONDS = {"openstack": 60, "bgl": 3600}
DIMENSIONS = ("service", "component", "host", "source_file")
SESSION_KEYS = ("session_id", "request_id")
TOP = 15


def bin_seconds_for(dataset_id: str) -> int:
    return BIN_SECONDS.get(dataset_id, 3600)


def compute_volume(con: duckdb.DuckDBPyConnection, dataset_id: str) -> int:
    """Store event counts per time bin and level. Returns the number of rows written."""
    secs = bin_seconds_for(dataset_id)
    rows = db.frame(
        con,
        f"""SELECT ? AS dataset_id, time_bucket(INTERVAL {secs} SECOND, ts) AS bin_start,
                   {secs}::INTEGER AS bin_seconds, coalesce(level, 'NONE') AS level, count(*) AS count
            FROM events WHERE dataset_id = ? AND ts IS NOT NULL AND parse_status <> 'continuation'
            GROUP BY ALL""",
        [dataset_id, dataset_id],
    )
    db.replace_rows(con, "volume", dataset_id, rows)
    return rows.height


def _distribution(con: duckdb.DuckDBPyConnection, dataset_id: str, column: str, top: int) -> Distribution:
    base = "FROM events WHERE dataset_id = ? AND parse_status <> 'continuation'"
    distinct, nulls = db.first(
        con.execute(
            f"SELECT count(DISTINCT {column}), count(*) FILTER (WHERE {column} IS NULL) {base}", [dataset_id]
        )
    )
    rows = con.execute(
        f"SELECT {column}, count(*) AS n {base} AND {column} IS NOT NULL "
        "GROUP BY 1 ORDER BY n DESC, 1 LIMIT ?",
        [dataset_id, top],
    ).fetchall()
    return Distribution(
        dimension=column,
        distinct=distinct,
        null_count=nulls,
        items=[CountItem(value=str(v), count=n) for v, n in rows],
    )


def _summary(values: list[float]) -> NumericSummary:
    if not values:
        return NumericSummary(count=0, p50=None, p90=None, p99=None, max=None)
    s = pl.Series(values, dtype=pl.Float64)
    return NumericSummary(
        count=len(values),
        p50=round(s.quantile(0.5, "linear"), 3),
        p90=round(s.quantile(0.9, "linear"), 3),
        p99=round(s.quantile(0.99, "linear"), 3),
        max=round(s.max(), 3),
    )


def _sessions(con: duckdb.DuckDBPyConnection, dataset_id: str, key: str) -> SessionSummary | None:
    df = db.frame(
        con,
        f"""SELECT {key} AS k, count(*) AS n, epoch(max(ts)) - epoch(min(ts)) AS dur,
                   count(DISTINCT source_file) AS files
            FROM events WHERE dataset_id = ? AND {key} IS NOT NULL GROUP BY 1""",
        [dataset_id],
    )
    if df.is_empty():
        return None
    return SessionSummary(
        key=key,
        sessions=df.height,
        events_per_session=_summary(df["n"].cast(pl.Float64).to_list()),
        duration_s=_summary(df["dur"].drop_nulls().to_list()),
        multi_file=int((df["files"] > 1).sum()),
    )


def _gaps(con: duckdb.DuckDBPyConnection, dataset_id: str, n: int = 5) -> list[TimeGap]:
    rows = con.execute(
        """WITH t AS (
             SELECT event_seq, ts, lag(event_seq) OVER w AS prev_seq, lag(ts) OVER w AS prev_ts
             FROM events WHERE dataset_id = ? AND ts IS NOT NULL WINDOW w AS (ORDER BY event_seq))
           SELECT prev_seq, event_seq, prev_ts, ts, epoch(ts) - epoch(prev_ts) AS s
           FROM t WHERE prev_ts IS NOT NULL ORDER BY s DESC LIMIT ?""",
        [dataset_id, n],
    ).fetchall()
    return [
        TimeGap(before_seq=a, after_seq=b, start_ts=c, end_ts=d, seconds=round(s, 3))
        for a, b, c, d, s in rows
    ]


def compute_overview(con: duckdb.DuckDBPyConnection, dataset_id: str) -> DatasetOverview:
    events, first_ts, last_ts = db.first(
        con.execute(
            "SELECT count(*), min(ts), max(ts) FROM events "
            "WHERE dataset_id = ? AND parse_status <> 'continuation'",
            [dataset_id],
        )
    )
    if not events:
        raise LookupError(f"Dataset '{dataset_id}' has no stored events. Run: logpulse ingest {dataset_id}")
    secs = bin_seconds_for(dataset_id)
    span = (last_ts - first_ts).total_seconds() if first_ts and last_ts else 0.0
    total_bins = int(span // secs) + 1 if first_ts else 0
    active_bins = db.first(
        con.execute("SELECT count(DISTINCT bin_start) FROM volume WHERE dataset_id = ?", [dataset_id])
    )[0]
    levels = _distribution(con, dataset_id, "level", 20)
    errors = sum(i.count for i in levels.items if i.value in ("ERROR", "CRITICAL"))
    dists = [_distribution(con, dataset_id, d, TOP) for d in DIMENSIONS]
    present = [d for d in dists if d.distinct > 0]
    notes = [
        f"'{d.dimension}' is not present in this dataset's logs (left null, never invented)."
        for d in dists
        if d.distinct == 0
    ]

    counts = db.frame(
        con, "SELECT event_count FROM templates WHERE dataset_id = ? ORDER BY event_count DESC", [dataset_id]
    )["event_count"]
    mined = int(counts.sum()) if counts.len() else 0
    cover = int((counts.cum_sum() < 0.9 * mined).sum()) + 1 if mined else 0
    if not mined:
        notes.append("Templates have not been mined for this dataset yet.")
    if total_bins > active_bins:
        notes.append(
            f"{total_bins - active_bins:,} of {total_bins:,} {secs}-second bins between the first and "
            "last event are empty: the log has collection gaps, so an empty bin is missing data, "
            "not zero activity."
        )
    notes.append("Timestamps are used as written in the logs; no timezone is assumed.")
    notes.append("Level is the logger's severity, not an incident or anomaly label.")

    sessions = [s for k in SESSION_KEYS if (s := _sessions(con, dataset_id, k)) is not None]
    return DatasetOverview(
        dataset_id=dataset_id,
        generated_at=datetime.now(UTC),
        events=events,
        first_ts=first_ts,
        last_ts=last_ts,
        span_s=span,
        bin_seconds=secs,
        active_bins=active_bins,
        total_bins=total_bins,
        error_share=errors / events,
        levels=levels,
        distributions=present,
        template_count=counts.len(),
        singleton_templates=int((counts == 1).sum()),
        templates_for_90pct=cover,
        top_templates=templates_page(con, dataset_id, sort="count", limit=10).items,
        rare_templates=templates_page(con, dataset_id, sort="first_seen", limit=20, max_count=3).items,
        sessions=sessions,
        largest_gaps=_gaps(con, dataset_id),
        notes=notes,
    )
