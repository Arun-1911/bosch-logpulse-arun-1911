"""``logpulse analyse``: template mining followed by exploratory analytics for one dataset."""

from __future__ import annotations

from logpulse.analytics.overview import ARTIFACT as OVERVIEW
from logpulse.analytics.overview import compute_overview, compute_volume
from logpulse.config import Settings
from logpulse.domain.models import DatasetOverview, TemplateMiningRun
from logpulse.storage import db
from logpulse.templates.pipeline import run_templates


def analyse_dataset(dataset_id: str, settings: Settings) -> tuple[TemplateMiningRun, DatasetOverview]:
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        run = run_templates(con, dataset_id)
        compute_volume(con, dataset_id)
        overview = compute_overview(con, dataset_id)
        db.put_artifact(con, dataset_id, OVERVIEW, overview)
    return run, overview
