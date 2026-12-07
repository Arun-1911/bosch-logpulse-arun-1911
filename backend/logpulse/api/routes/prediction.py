"""Forecasts, early warnings, risk index and their evaluation (read-only)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query

from logpulse.api.deps import read_db
from logpulse.datasets.registry import DATASETS
from logpulse.domain.models import ForecastPage, PredictionEvaluation, PredictionRun, RiskSeries
from logpulse.evaluation.prediction import ARTIFACT as EVALUATION
from logpulse.prediction import read
from logpulse.prediction.pipeline import ARTIFACT as RUN
from logpulse.storage import db

router = APIRouter(prefix="/datasets/{dataset_id}", tags=["prediction"])
Con = Annotated[duckdb.DuckDBPyConnection, Depends(read_db)]


def _run(con: duckdb.DuckDBPyConnection, dataset_id: str) -> PredictionRun:
    if dataset_id not in DATASETS:
        raise HTTPException(status_code=404, detail=f"Unknown dataset '{dataset_id}'")
    run = db.get_artifact(con, dataset_id, RUN, PredictionRun)
    if run is None:
        raise HTTPException(
            status_code=404, detail=f"No forecasts for '{dataset_id}'. Run: logpulse predict {dataset_id}"
        )
    return run


@router.get("/prediction-run", response_model=PredictionRun)
def prediction_run(dataset_id: str, con: Con) -> PredictionRun:
    """Method, target, configuration, counts and the precursor screen of the stored forecast run."""
    return _run(con, dataset_id)


@router.get("/forecasts", response_model=ForecastPage)
def forecasts(
    dataset_id: str,
    con: Con,
    warnings_only: bool = True,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ForecastPage:
    """Stored forecasts in issue order (warnings only by default), with drivers and evidence."""
    _run(con, dataset_id)
    return read.forecasts_page(
        con, dataset_id, warnings_only=warnings_only, start=start, end=end, limit=limit, offset=offset
    )


@router.get("/risk", response_model=RiskSeries)
def risk(dataset_id: str, con: Con) -> RiskSeries:
    """System risk index over time (relative, 0-100; not a probability). Empty for OpenStack."""
    run = _run(con, dataset_id)
    return read.risk_series(con, dataset_id, float(run.config.get("warning_risk_index", 90.0)))


@router.get("/evaluation/prediction", response_model=PredictionEvaluation)
def evaluation(dataset_id: str, con: Con) -> PredictionEvaluation:
    """Precision, recall, lift over the base rate and lead times, against labels and the derived target."""
    _run(con, dataset_id)
    ev = db.get_artifact(con, dataset_id, EVALUATION, PredictionEvaluation)
    if ev is None:
        raise HTTPException(
            status_code=404,
            detail=f"Forecasts not evaluated for '{dataset_id}'. "
            f"Run: logpulse evaluate-prediction {dataset_id}",
        )
    return ev
