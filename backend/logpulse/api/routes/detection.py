"""Anomalies, the detection run and detection metrics (read-only)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query

from logpulse.api.deps import read_db
from logpulse.datasets.registry import DATASETS
from logpulse.detection import read
from logpulse.detection.pipeline import ARTIFACT as RUN
from logpulse.domain.models import (
    AnomalyDetail,
    AnomalyPage,
    DetectionEvaluation,
    DetectionRun,
    RackEvaluation,
    Severity,
)
from logpulse.evaluation.detection import ARTIFACT as EVALUATION
from logpulse.evaluation.detection import RACK_ARTIFACT as RACK_EVALUATION
from logpulse.storage import db

router = APIRouter(prefix="/datasets/{dataset_id}", tags=["detection"])
Con = Annotated[duckdb.DuckDBPyConnection, Depends(read_db)]


def _run(con: duckdb.DuckDBPyConnection, dataset_id: str) -> DetectionRun:
    if dataset_id not in DATASETS:
        raise HTTPException(status_code=404, detail=f"Unknown dataset '{dataset_id}'")
    run = db.get_artifact(con, dataset_id, RUN, DetectionRun)
    if run is None:
        raise HTTPException(
            status_code=404,
            detail=f"No anomaly detection run for '{dataset_id}'. Run: logpulse detect {dataset_id}",
        )
    return run


@router.get("/detection-run", response_model=DetectionRun)
def detection_run(dataset_id: str, con: Con) -> DetectionRun:
    """Detectors, configuration hash, warm-up and anomaly counts of the stored run."""
    return _run(con, dataset_id)


@router.get("/anomalies", response_model=AnomalyPage)
def anomalies(
    dataset_id: str,
    con: Con,
    detector: Annotated[str | None, Query(max_length=64)] = None,
    severity: Severity | None = None,
    include_baselines: bool = False,
    start: datetime | None = None,
    end: datetime | None = None,
    sort: read.AnomalySort = "time",
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AnomalyPage:
    """Stored anomalies (protocol P1). Baseline detectors are hidden unless asked for."""
    _run(con, dataset_id)
    return read.anomalies_page(
        con,
        dataset_id,
        detector=detector,
        severity=severity.value if severity else None,
        include_baselines=include_baselines,
        start=start,
        end=end,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/anomalies/{anomaly_id}", response_model=AnomalyDetail)
def anomaly(dataset_id: str, anomaly_id: str, con: Con) -> AnomalyDetail:
    """One anomaly with its evidence log lines."""
    _run(con, dataset_id)
    found = read.anomaly_detail(con, dataset_id, anomaly_id)
    if found is None:
        raise HTTPException(status_code=404, detail=f"Unknown anomaly '{anomaly_id}' in '{dataset_id}'")
    return found


@router.get("/evaluation/detection", response_model=DetectionEvaluation)
def detection_evaluation(dataset_id: str, con: Con) -> DetectionEvaluation:
    """Precision, recall, alert rates and lead times with 95% intervals (P1, and P2 for OpenStack)."""
    _run(con, dataset_id)
    ev = db.get_artifact(con, dataset_id, EVALUATION, DetectionEvaluation)
    if ev is None:
        raise HTTPException(
            status_code=404,
            detail=f"Detection not evaluated for '{dataset_id}'. "
            f"Run: logpulse evaluate-detection {dataset_id}",
        )
    return ev


@router.get("/evaluation/rack", response_model=RackEvaluation)
def rack_evaluation(dataset_id: str, con: Con) -> RackEvaluation:
    """BGL per-rack detector scored Meghna Mandawra's way (windows and strict failure moments), with baselines
    and the label-trained comparison row."""
    _run(con, dataset_id)
    ev = db.get_artifact(con, dataset_id, RACK_EVALUATION, RackEvaluation)
    if ev is None:
        raise HTTPException(
            status_code=404,
            detail=f"No per-rack evaluation for '{dataset_id}' (BGL only). "
            f"Run: logpulse evaluate-detection {dataset_id}",
        )
    return ev
