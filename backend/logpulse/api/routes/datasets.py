"""Dataset catalogue and ingestion status."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from logpulse.api.deps import get_app_settings
from logpulse.config import Settings
from logpulse.datasets.fetch import is_raw_available
from logpulse.datasets.registry import DATASETS
from logpulse.domain.models import DatasetInfo, IngestStats
from logpulse.storage import db

router = APIRouter(tags=["datasets"])


def _status(settings: Settings) -> dict[str, dict]:
    if not settings.db_path.exists():
        return {}
    with db.session(settings.db_path, read_only=True) as con:
        if db.schema_version(con) is None:
            return {}
        return db.dataset_status(con)


def _info(dataset_id: str, settings: Settings, status: dict[str, dict]) -> DatasetInfo:
    spec = DATASETS[dataset_id]
    st = status.get(dataset_id)
    return DatasetInfo(
        dataset_id=spec.dataset_id,
        name=spec.name,
        domain=spec.domain,
        description=spec.description,
        label_semantics=spec.label_semantics,
        raw_available=is_raw_available(spec, settings),
        ingested=st is not None,
        event_count=st["event_count"] if st else None,
    )


@router.get("/datasets", response_model=list[DatasetInfo])
def list_datasets(settings: Annotated[Settings, Depends(get_app_settings)]) -> list[DatasetInfo]:
    status = _status(settings)
    return [_info(d, settings, status) for d in DATASETS]


@router.get("/datasets/{dataset_id}/ingestion", response_model=IngestStats)
def get_ingestion(dataset_id: str, settings: Annotated[Settings, Depends(get_app_settings)]) -> IngestStats:
    """Statistics recorded by the last successful ingestion of this dataset."""
    if dataset_id not in DATASETS:
        raise HTTPException(status_code=404, detail=f"Unknown dataset '{dataset_id}'")
    st = _status(settings).get(dataset_id)
    if not st or not st["stats"]:
        raise HTTPException(
            status_code=404,
            detail=f"Dataset '{dataset_id}' has not been ingested yet. Run: logpulse ingest {dataset_id}",
        )
    return IngestStats.model_validate(st["stats"])


@router.get("/datasets/{dataset_id}", response_model=DatasetInfo)
def get_dataset(dataset_id: str, settings: Annotated[Settings, Depends(get_app_settings)]) -> DatasetInfo:
    if dataset_id not in DATASETS:
        raise HTTPException(status_code=404, detail=f"Unknown dataset '{dataset_id}'")
    return _info(dataset_id, settings, _status(settings))
