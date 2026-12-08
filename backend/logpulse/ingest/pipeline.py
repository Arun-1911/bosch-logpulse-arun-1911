"""Ingestion pipeline: raw files -> parser -> contract validation -> atomic DuckDB replace."""

from __future__ import annotations

import logging

from logpulse.config import Settings
from logpulse.datasets.fetch import raw_dataset_dir
from logpulse.datasets.registry import get_spec
from logpulse.domain.models import IngestStats
from logpulse.ingest.base import get_parser, validate_output
from logpulse.storage import db

log = logging.getLogger(__name__)


def ingest_dataset(dataset_id: str, settings: Settings) -> IngestStats:
    spec = get_spec(dataset_id)
    parser = get_parser(spec.dataset_id)
    out = parser.parse(raw_dataset_dir(spec, settings))
    validate_output(out)  # nothing is stored unless the contract holds
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        db.replace_dataset(con, out.events, out.ground_truth, out.stats)
    log.info(
        "%s: %d events (%d malformed, %d continuation), %d ground-truth units",
        spec.dataset_id,
        out.stats.events_parsed,
        out.stats.malformed,
        out.stats.continuation_lines,
        out.stats.ground_truth_units,
    )
    return out.stats
