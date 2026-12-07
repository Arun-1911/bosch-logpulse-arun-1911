"""Templates, exploratory analytics and template-accuracy results (read-only)."""

from __future__ import annotations

from typing import Annotated

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from logpulse.analytics import read
from logpulse.analytics.overview import ARTIFACT as OVERVIEW
from logpulse.api.deps import read_db
from logpulse.datasets.registry import DATASETS
from logpulse.domain.models import (
    DatasetOverview,
    TemplateDetail,
    TemplateEvaluation,
    TemplateMiningRun,
    TemplatePage,
    VolumeSeries,
)
from logpulse.evaluation.templates import ARTIFACT as EVALUATION
from logpulse.storage import db
from logpulse.templates.pipeline import ARTIFACT as TEMPLATE_RUN

router = APIRouter(prefix="/datasets/{dataset_id}", tags=["analytics"])
Con = Annotated[duckdb.DuckDBPyConnection, Depends(read_db)]


def _known(dataset_id: str) -> None:
    if dataset_id not in DATASETS:
        raise HTTPException(status_code=404, detail=f"Unknown dataset '{dataset_id}'")


def _not_analysed(dataset_id: str) -> HTTPException:
    return HTTPException(
        status_code=404,
        detail=f"Dataset '{dataset_id}' has not been analysed yet. Run: logpulse analyse {dataset_id}",
    )


def _artifact[M: BaseModel](con: duckdb.DuckDBPyConnection, dataset_id: str, kind: str, model: type[M]) -> M:
    _known(dataset_id)
    found = db.get_artifact(con, dataset_id, kind, model)
    if found is None:
        raise _not_analysed(dataset_id)
    return found


@router.get("/overview", response_model=DatasetOverview)
def overview(dataset_id: str, con: Con) -> DatasetOverview:
    """Exploratory summary: levels, distributions, sessions, gaps and template concentration."""
    return _artifact(con, dataset_id, OVERVIEW, DatasetOverview)


@router.get("/template-run", response_model=TemplateMiningRun)
def template_run(dataset_id: str, con: Con) -> TemplateMiningRun:
    """How templates were mined: configuration, hash, counts and timing."""
    return _artifact(con, dataset_id, TEMPLATE_RUN, TemplateMiningRun)


@router.get("/volume", response_model=VolumeSeries)
def volume(dataset_id: str, con: Con) -> VolumeSeries:
    """Event counts per time bin and level. Bins with no events are omitted (collection gaps)."""
    _artifact(con, dataset_id, OVERVIEW, DatasetOverview)
    series = read.volume_series(con, dataset_id)
    if series is None:
        raise _not_analysed(dataset_id)
    return series


@router.get("/templates", response_model=TemplatePage)
def templates(
    dataset_id: str,
    con: Con,
    q: Annotated[
        str | None, Query(max_length=200, description="substring of the template, or a template id")
    ] = None,
    sort: read.TemplateSort = "count",
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TemplatePage:
    _artifact(con, dataset_id, TEMPLATE_RUN, TemplateMiningRun)
    return read.templates_page(con, dataset_id, q=q, sort=sort, limit=limit, offset=offset)


@router.get("/templates/{template_id}", response_model=TemplateDetail)
def template(
    dataset_id: str, template_id: str, con: Con, samples: Annotated[int, Query(ge=1, le=100)] = 10
) -> TemplateDetail:
    """One template with its first events as evidence (event_seq and file:line)."""
    _artifact(con, dataset_id, TEMPLATE_RUN, TemplateMiningRun)
    detail = read.template_detail(con, dataset_id, template_id, samples)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Unknown template '{template_id}' in '{dataset_id}'")
    return detail


@router.get("/evaluation/templates", response_model=TemplateEvaluation)
def template_evaluation(dataset_id: str, con: Con) -> TemplateEvaluation:
    """Grouping accuracy (GA, FGA) against the LogHub 2k annotations."""
    _known(dataset_id)
    found = db.get_artifact(con, dataset_id, EVALUATION, TemplateEvaluation)
    if found is None:
        raise HTTPException(
            status_code=404,
            detail=f"Template accuracy not evaluated for '{dataset_id}'. Run: logpulse fetch-annotations "
            f"{dataset_id}; logpulse evaluate-templates {dataset_id}",
        )
    return found
