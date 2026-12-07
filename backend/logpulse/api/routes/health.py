"""Liveness and readiness."""

from __future__ import annotations

from typing import Annotated, Literal

import duckdb
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from logpulse import __version__
from logpulse.api.deps import get_app_settings
from logpulse.config import Settings
from logpulse.storage import db

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    database: Literal["ready", "missing", "error"]
    schema_version: int | None
    detail: str | None = None


@router.get("/health", response_model=Health)
def health(settings: Annotated[Settings, Depends(get_app_settings)]) -> Health:
    if not settings.db_path.exists():
        return Health(
            status="degraded",
            version=__version__,
            database="missing",
            schema_version=None,
            detail="Database not created yet - run `logpulse init-db`.",
        )
    try:
        with db.session(settings.db_path, read_only=True) as con:
            version = db.schema_version(con)
        return Health(status="ok", version=__version__, database="ready", schema_version=version)
    except duckdb.Error as exc:
        return Health(
            status="degraded", version=__version__, database="error", schema_version=None, detail=str(exc)
        )
