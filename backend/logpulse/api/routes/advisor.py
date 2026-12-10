"""AI advisor: questions answered from stored results with citations (Claude API or offline)."""

from __future__ import annotations

from typing import Annotated, Literal

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from logpulse.advisor import service
from logpulse.api.deps import get_app_settings, read_db
from logpulse.config import Settings
from logpulse.datasets.registry import DATASETS
from logpulse.domain.models import AdvisorAnswer, AdvisorStatus

router = APIRouter(prefix="/advisor", tags=["advisor"])
Con = Annotated[duckdb.DuckDBPyConnection, Depends(read_db)]
AppSettings = Annotated[Settings, Depends(get_app_settings)]


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: str = Field(description="one dataset per question; datasets are never pooled")
    question: str = Field(min_length=3, max_length=1000)
    mode: Literal["auto", "claude", "groq", "offline"] | None = Field(
        default=None, description="default: the server's LOGPULSE_ADVISOR_MODE (auto)"
    )


@router.get("/status", response_model=AdvisorStatus)
def advisor_status(settings: AppSettings) -> AdvisorStatus:
    """Which model-backed advisors are configured, which models, and the tools every mode uses."""
    return service.status(settings)


@router.post("/ask", response_model=AdvisorAnswer)
def ask(body: AskRequest, request: Request, con: Con, settings: AppSettings) -> AdvisorAnswer:
    """Answer one question with citations; every answer carries the result of its grounding check."""
    if body.dataset_id not in DATASETS:
        raise HTTPException(status_code=404, detail=f"Unknown dataset '{body.dataset_id}'")
    client = getattr(request.app.state, "advisor_client", None)  # tests inject clients here
    http = getattr(request.app.state, "advisor_http", None)
    return service.ask(
        con, settings, body.dataset_id, body.question.strip(), body.mode, client=client, http=http
    )
