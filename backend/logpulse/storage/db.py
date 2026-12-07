"""DuckDB storage: one embedded analytical database file under data/.

The schema is versioned; ``init_schema`` is idempotent. Event and ground-truth tables are kept
separate so detectors never read labels (leakage control - see docs/DATASET_COMPARISON.md section 9).
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb
import polars as pl

from logpulse.domain.models import IngestStats

SCHEMA_VERSION = 2

_DDL = [
    "CREATE TABLE IF NOT EXISTS schema_meta (key VARCHAR PRIMARY KEY, value VARCHAR)",
    """CREATE TABLE IF NOT EXISTS datasets (
        dataset_id VARCHAR PRIMARY KEY,
        ingested_at TIMESTAMP,
        event_count BIGINT,
        stats_json VARCHAR
    )""",
    """CREATE TABLE IF NOT EXISTS events (
        dataset_id VARCHAR NOT NULL,
        event_seq BIGINT NOT NULL,
        record_seq BIGINT NOT NULL,
        parse_status VARCHAR NOT NULL,
        source_file VARCHAR NOT NULL,
        line_no BIGINT NOT NULL,
        ts TIMESTAMP,
        level VARCHAR,
        raw_level VARCHAR,
        service VARCHAR,
        component VARCHAR,
        host VARCHAR,
        pid BIGINT,
        session_id VARCHAR,
        request_id VARCHAR,
        message VARCHAR,
        raw VARCHAR NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS ground_truth (
        dataset_id VARCHAR NOT NULL,
        unit_type VARCHAR NOT NULL,
        unit_id VARCHAR NOT NULL,
        label VARCHAR NOT NULL,
        category VARCHAR,
        provenance VARCHAR
    )""",
]


def connect(db_path: Path, *, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    if read_only and not db_path.exists():
        raise FileNotFoundError(f"database not found: {db_path} (run ingestion first)")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(db_path), read_only=read_only)


@contextmanager
def session(db_path: Path, *, read_only: bool = False) -> Iterator[duckdb.DuckDBPyConnection]:
    con = connect(db_path, read_only=read_only)
    try:
        yield con
    finally:
        con.close()


# Forward migrations: version -> statements that bring a database *from* the previous version to it.
_MIGRATIONS: dict[int, list[str]] = {
    2: [
        "DELETE FROM events",  # v1 rows cannot be backfilled with record grouping; re-ingest instead
        "DELETE FROM datasets",
        "DELETE FROM ground_truth",
        "ALTER TABLE events ADD COLUMN IF NOT EXISTS record_seq BIGINT",
        "ALTER TABLE events ADD COLUMN IF NOT EXISTS parse_status VARCHAR",
    ],
}


def init_schema(con: duckdb.DuckDBPyConnection) -> None:
    current = schema_version(con)
    for stmt in _DDL:
        con.execute(stmt)
    if current is not None:
        for version in range(current + 1, SCHEMA_VERSION + 1):
            for stmt in _MIGRATIONS.get(version, []):
                con.execute(stmt)
    con.execute("INSERT OR REPLACE INTO schema_meta VALUES ('schema_version', ?)", [str(SCHEMA_VERSION)])


def schema_version(con: duckdb.DuckDBPyConnection) -> int | None:
    try:
        row = con.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    except duckdb.CatalogException:
        return None
    return int(row[0]) if row else None


def replace_dataset(
    con: duckdb.DuckDBPyConnection,
    events: pl.DataFrame,
    ground_truth: pl.DataFrame,
    stats: IngestStats,
) -> None:
    """Atomically replace all stored rows for one dataset."""
    ds = stats.dataset_id
    con.execute("BEGIN TRANSACTION")
    try:
        for table in ("events", "ground_truth", "datasets"):
            con.execute(f"DELETE FROM {table} WHERE dataset_id = ?", [ds])
        con.register("_ev", events.to_arrow())
        con.execute("INSERT INTO events BY NAME SELECT * FROM _ev")
        con.unregister("_ev")
        con.register("_gt", ground_truth.to_arrow())
        con.execute("INSERT INTO ground_truth BY NAME SELECT * FROM _gt")
        con.unregister("_gt")
        con.execute(
            "INSERT INTO datasets VALUES (?, now(), ?, ?)",
            [ds, events.height, json.dumps(stats.model_dump(mode="json"))],
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def dataset_status(con: duckdb.DuckDBPyConnection) -> dict[str, dict]:
    rows = con.execute("SELECT dataset_id, ingested_at, event_count, stats_json FROM datasets").fetchall()
    return {
        r[0]: {"ingested_at": r[1], "event_count": r[2], "stats": json.loads(r[3]) if r[3] else None}
        for r in rows
    }
