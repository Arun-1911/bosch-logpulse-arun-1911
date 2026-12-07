"""Root-cause hypotheses, recommendations and their evaluation (read-only)."""

from __future__ import annotations

from typing import Annotated, Literal

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query

from logpulse.api.deps import read_db
from logpulse.datasets.registry import DATASETS
from logpulse.domain.models import (
    RcaEvaluation,
    RcaRun,
    RecommendationSummary,
    RootCauseDetail,
    RootCausePage,
)
from logpulse.evaluation.rca import ARTIFACT as EVALUATION
from logpulse.rca import read
from logpulse.rca.pipeline import ARTIFACT as RUN
from logpulse.storage import db

router = APIRouter(prefix="/datasets/{dataset_id}", tags=["root cause"])
Con = Annotated[duckdb.DuckDBPyConnection, Depends(read_db)]
Kind = Literal[
    "collection_gap", "phase_delay", "unusual_template", "new_template", "contention", "sequence_deviation"
]


def _run(con: duckdb.DuckDBPyConnection, dataset_id: str) -> RcaRun:
    if dataset_id not in DATASETS:
        raise HTTPException(status_code=404, detail=f"Unknown dataset '{dataset_id}'")
    run = db.get_artifact(con, dataset_id, RUN, RcaRun)
    if run is None:
        raise HTTPException(
            status_code=404,
            detail=f"No root-cause analysis for '{dataset_id}'. Run: logpulse rca {dataset_id}",
        )
    return run


@router.get("/rca-run", response_model=RcaRun)
def rca_run(dataset_id: str, con: Con) -> RcaRun:
    """Method, configuration, playbook hash, counts by first-ranked hypothesis kind and playbook hits."""
    return _run(con, dataset_id)


@router.get("/root-causes", response_model=RootCausePage)
def root_causes(
    dataset_id: str,
    con: Con,
    explained: bool | None = None,
    kind: Kind | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RootCausePage:
    """One analysis per incident (most severe first): ranked hypotheses, rejected ones and caveats."""
    _run(con, dataset_id)
    return read.analyses_page(con, dataset_id, explained=explained, kind=kind, limit=limit, offset=offset)


@router.get("/root-causes/{incident_id}", response_model=RootCauseDetail)
def root_cause(dataset_id: str, incident_id: str, con: Con) -> RootCauseDetail:
    """One incident's analysis with the recommendations that act on its hypotheses."""
    _run(con, dataset_id)
    detail = read.analysis_detail(con, dataset_id, incident_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"No analysis for incident '{incident_id}'")
    return detail


@router.get("/recommendations", response_model=list[RecommendationSummary])
def recommendations(dataset_id: str, con: Con) -> list[RecommendationSummary]:
    """Recommendations grouped by playbook rule, with the incidents that triggered each and an example."""
    _run(con, dataset_id)
    return read.recommendation_summaries(con, dataset_id)


@router.get("/evaluation/rca", response_model=RcaEvaluation)
def evaluation(dataset_id: str, con: Con) -> RcaEvaluation:
    """BGL: hit rates against labelled failure categories with baselines. OpenStack: per-instance listing."""
    _run(con, dataset_id)
    ev = db.get_artifact(con, dataset_id, EVALUATION, RcaEvaluation)
    if ev is None:
        raise HTTPException(
            status_code=404,
            detail=f"Root causes not evaluated for '{dataset_id}'. Run: logpulse evaluate-rca {dataset_id}",
        )
    return ev
