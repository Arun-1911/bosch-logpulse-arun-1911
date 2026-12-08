"""The agent graph and its last run for a dataset (read-only; runs start from the CLI)."""

from __future__ import annotations

from typing import Annotated

import duckdb
from fastapi import APIRouter, Depends, HTTPException

from logpulse.agents.graph import ARTIFACT, graph_view
from logpulse.api.deps import get_app_settings, read_db
from logpulse.config import Settings
from logpulse.datasets.registry import DATASETS
from logpulse.domain.models import AgentGraphView, AgentRun
from logpulse.storage import db

router = APIRouter(prefix="/datasets/{dataset_id}", tags=["agents"])
Con = Annotated[duckdb.DuckDBPyConnection, Depends(read_db)]
AppSettings = Annotated[Settings, Depends(get_app_settings)]


@router.get("/agents", response_model=AgentGraphView)
def agents(dataset_id: str, con: Con, settings: AppSettings) -> AgentGraphView:
    """Nodes and edges of the LangGraph agent graph, and the last `logpulse agents run` for this dataset."""
    if dataset_id not in DATASETS:
        raise HTTPException(status_code=404, detail=f"Unknown dataset '{dataset_id}'")
    return graph_view(settings, dataset_id, db.get_artifact(con, dataset_id, ARTIFACT, AgentRun))
