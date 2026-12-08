"""Incidents, their evidence graphs, the correlation run and its evaluation (read-only)."""

from __future__ import annotations

from typing import Annotated, Literal

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query

from logpulse.api.deps import read_db
from logpulse.correlation import read
from logpulse.correlation.pipeline import ARTIFACT as RUN
from logpulse.datasets.registry import DATASETS
from logpulse.domain.models import (
    CorrelationEvaluation,
    CorrelationRun,
    IncidentDetail,
    IncidentPage,
    IncidentTimeline,
    RiskTierRun,
    Severity,
)
from logpulse.evaluation.correlation import ARTIFACT as EVALUATION
from logpulse.risk.pipeline import ARTIFACT as RISK
from logpulse.storage import db

router = APIRouter(prefix="/datasets/{dataset_id}", tags=["correlation"])
Con = Annotated[duckdb.DuckDBPyConnection, Depends(read_db)]
Basis = Literal[
    "same_session",
    "same_request",
    "shared_template",
    "shared_location",
    "same_service",
    "temporal_proximity",
    "time_chain",
    "same_rack",
]


def _run(con: duckdb.DuckDBPyConnection, dataset_id: str) -> CorrelationRun:
    if dataset_id not in DATASETS:
        raise HTTPException(status_code=404, detail=f"Unknown dataset '{dataset_id}'")
    run = db.get_artifact(con, dataset_id, RUN, CorrelationRun)
    if run is None:
        raise HTTPException(
            status_code=404,
            detail=f"No incidents for '{dataset_id}'. Run: logpulse correlate {dataset_id}",
        )
    return run


@router.get("/correlation-run", response_model=CorrelationRun)
def correlation_run(dataset_id: str, con: Con) -> CorrelationRun:
    """How incidents were formed: method, configuration hash, counts per basis, excluded hub keys."""
    return _run(con, dataset_id)


@router.get("/incidents", response_model=IncidentPage)
def incidents(
    dataset_id: str,
    con: Con,
    severity: Severity | None = None,
    basis: Basis | None = None,
    min_anomalies: Annotated[int, Query(ge=1, le=1000)] = 1,
    sort: read.IncidentSort = "time",
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IncidentPage:
    """Incidents (groups of correlated anomalies). Filter by severity, correlation basis or size."""
    _run(con, dataset_id)
    return read.incidents_page(
        con,
        dataset_id,
        severity=severity.value if severity else None,
        basis=basis,
        min_anomalies=min_anomalies,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/incidents/{incident_id}", response_model=IncidentDetail)
def incident(dataset_id: str, incident_id: str, con: Con) -> IncidentDetail:
    """One incident with its member anomalies and evidence graph."""
    _run(con, dataset_id)
    detail = read.incident_detail(con, dataset_id, incident_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Unknown incident '{incident_id}'")
    return detail


@router.get("/incidents/{incident_id}/timeline", response_model=IncidentTimeline)
def incident_timeline(dataset_id: str, incident_id: str, con: Con) -> IncidentTimeline:
    """The incident's events in time order, each with the time it could have been shown live."""
    _run(con, dataset_id)
    tl = read.incident_timeline(con, dataset_id, incident_id)
    if tl is None:
        raise HTTPException(status_code=404, detail=f"Unknown incident '{incident_id}'")
    return tl


@router.get("/evaluation/correlation", response_model=CorrelationEvaluation)
def evaluation(dataset_id: str, con: Con) -> CorrelationEvaluation:
    """Incident precision and label coverage with 95% intervals."""
    _run(con, dataset_id)
    ev = db.get_artifact(con, dataset_id, EVALUATION, CorrelationEvaluation)
    if ev is None:
        raise HTTPException(
            status_code=404,
            detail=f"Correlation not evaluated for '{dataset_id}'. "
            f"Run: logpulse evaluate-correlation {dataset_id}",
        )
    return ev


@router.get("/risk-tiers", response_model=RiskTierRun)
def risk_tiers(dataset_id: str, con: Con) -> RiskTierRun:
    """Low / Med / High tier per BGL rack incident, with its reasons (a table lookup, not a probability)."""
    _run(con, dataset_id)
    run = db.get_artifact(con, dataset_id, RISK, RiskTierRun)
    if run is None:
        raise HTTPException(
            status_code=404,
            detail=f"No risk tiers for '{dataset_id}': they exist only for BGL rack incidents. "
            f"Run: logpulse correlate {dataset_id}",
        )
    return run
