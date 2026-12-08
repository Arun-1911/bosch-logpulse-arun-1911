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
from pydantic import BaseModel

from logpulse.domain.models import IngestStats

SCHEMA_VERSION = 7

# Tables derived from events by analysis stages; cleared whenever a dataset is re-ingested.
DERIVED_TABLES = (
    "event_templates",
    "templates",
    "volume",
    "artifacts",
    "anomalies",
    "incidents",
    "forecasts",
    "root_causes",
    "recommendations",
)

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
    # v3: template mining and exploratory analytics
    """CREATE TABLE IF NOT EXISTS event_templates (
        dataset_id VARCHAR NOT NULL,
        event_seq BIGINT NOT NULL,
        template_id VARCHAR NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS templates (
        dataset_id VARCHAR NOT NULL,
        template_id VARCHAR NOT NULL,
        template VARCHAR NOT NULL,
        event_count BIGINT NOT NULL,
        first_seen_seq BIGINT NOT NULL,
        first_ts TIMESTAMP,
        last_ts TIMESTAMP,
        levels_json VARCHAR NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS volume (
        dataset_id VARCHAR NOT NULL,
        bin_start TIMESTAMP NOT NULL,
        bin_seconds INTEGER NOT NULL,
        level VARCHAR NOT NULL,
        count BIGINT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS artifacts (
        dataset_id VARCHAR NOT NULL,
        kind VARCHAR NOT NULL,
        created_at TIMESTAMP NOT NULL,
        payload_json VARCHAR NOT NULL,
        PRIMARY KEY (dataset_id, kind)
    )""",
    # v4: anomalies (protocol P1 output of every detector; payload_json is the validated Anomaly)
    """CREATE TABLE IF NOT EXISTS anomalies (
        dataset_id VARCHAR NOT NULL,
        anomaly_id VARCHAR NOT NULL,
        detector VARCHAR NOT NULL,
        unit_type VARCHAR NOT NULL,
        unit_id VARCHAR NOT NULL,
        start_ts TIMESTAMP NOT NULL,
        end_ts TIMESTAMP NOT NULL,
        detected_at TIMESTAMP,
        score DOUBLE NOT NULL,
        threshold DOUBLE NOT NULL,
        severity VARCHAR NOT NULL,
        payload_json VARCHAR NOT NULL
    )""",
    # v5: incidents (groups of anomalies; payload_json is the Incident, graph_json its EvidenceGraph)
    """CREATE TABLE IF NOT EXISTS incidents (
        dataset_id VARCHAR NOT NULL,
        incident_id VARCHAR NOT NULL,
        start_ts TIMESTAMP NOT NULL,
        end_ts TIMESTAMP NOT NULL,
        detected_at TIMESTAMP,
        severity VARCHAR NOT NULL,
        n_anomalies INTEGER NOT NULL,
        bases VARCHAR NOT NULL,
        payload_json VARCHAR NOT NULL,
        graph_json VARCHAR NOT NULL
    )""",
    # v6: forecasts (payload_json is the validated Forecast; score is NOT a probability)
    """CREATE TABLE IF NOT EXISTS forecasts (
        dataset_id VARCHAR NOT NULL,
        scope VARCHAR NOT NULL,
        scope_id VARCHAR NOT NULL,
        issued_at TIMESTAMP NOT NULL,
        score DOUBLE,
        risk_index DOUBLE,
        warning BOOLEAN NOT NULL,
        payload_json VARCHAR NOT NULL
    )""",
    # v7: root-cause analyses (one per incident) and the recommendations that follow from them
    """CREATE TABLE IF NOT EXISTS root_causes (
        dataset_id VARCHAR NOT NULL,
        incident_id VARCHAR NOT NULL,
        start_ts TIMESTAMP NOT NULL,
        severity VARCHAR NOT NULL,
        explained BOOLEAN NOT NULL,
        top_kind VARCHAR,
        n_hypotheses BIGINT NOT NULL,
        payload_json VARCHAR NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS recommendations (
        dataset_id VARCHAR NOT NULL,
        recommendation_id VARCHAR NOT NULL,
        incident_id VARCHAR,
        playbook_id VARCHAR,
        kind VARCHAR NOT NULL,
        priority VARCHAR NOT NULL,
        payload_json VARCHAR NOT NULL
    )""",
]


def first(cursor: duckdb.DuckDBPyConnection) -> tuple | None:
    """First row of the last result, consuming it fully (DuckDB 2 keeps partial results open)."""
    rows = cursor.fetchall()
    return rows[0] if rows else None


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
    3: [],  # new tables only; created by the DDL above
    4: [],
    5: [],
    6: [],
    7: [],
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
        row = first(con.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'"))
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
        for table in ("events", "ground_truth", "datasets", *DERIVED_TABLES):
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


def frame(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> pl.DataFrame:
    """Run a query and return the full result as a Polars frame."""
    return con.sql(sql, params=params).pl()


def replace_rows(con: duckdb.DuckDBPyConnection, table: str, dataset_id: str, rows: pl.DataFrame) -> None:
    """Atomically replace one dataset's rows in a derived table."""
    if table not in DERIVED_TABLES:
        raise ValueError(f"not a derived table: {table}")
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute(f"DELETE FROM {table} WHERE dataset_id = ?", [dataset_id])
        if rows.height:
            con.register("_rows", rows.to_arrow())
            con.execute(f"INSERT INTO {table} BY NAME SELECT * FROM _rows")
            con.unregister("_rows")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def put_artifact(con: duckdb.DuckDBPyConnection, dataset_id: str, kind: str, model: BaseModel) -> None:
    con.execute(
        "INSERT OR REPLACE INTO artifacts VALUES (?, ?, now(), ?)",
        [dataset_id, kind, model.model_dump_json()],
    )


def get_artifact[M: BaseModel](
    con: duckdb.DuckDBPyConnection, dataset_id: str, kind: str, model: type[M]
) -> M | None:
    try:
        row = first(
            con.execute(
                "SELECT payload_json FROM artifacts WHERE dataset_id = ? AND kind = ?", [dataset_id, kind]
            )
        )
    except duckdb.CatalogException:
        return None
    return model.model_validate_json(row[0]) if row else None


def clear_rca(con: duckdb.DuckDBPyConnection, dataset_id: str) -> None:
    """Drop root-cause results built on incidents that are about to change."""
    con.execute("DELETE FROM root_causes WHERE dataset_id = ?", [dataset_id])
    con.execute("DELETE FROM recommendations WHERE dataset_id = ?", [dataset_id])
    con.execute(
        "DELETE FROM artifacts WHERE dataset_id = ? AND kind IN "
        "('rca_run', 'rca_evaluation', 'incident_recovery', 'recovery_evaluation')",
        [dataset_id],
    )
