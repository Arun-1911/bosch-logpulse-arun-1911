"""Shared FastAPI dependencies."""

from __future__ import annotations

from collections.abc import Iterator

import duckdb
from fastapi import HTTPException, Request

from logpulse.config import Settings
from logpulse.storage import db


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def read_db(request: Request) -> Iterator[duckdb.DuckDBPyConnection]:
    """Read-only DuckDB connection, or 503 if ingestion has not created the database yet."""
    settings: Settings = request.app.state.settings
    try:
        con = db.connect(settings.db_path, read_only=True)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503, detail="Database not created yet. Run: logpulse init-db"
        ) from exc
    try:
        yield con
    finally:
        con.close()
