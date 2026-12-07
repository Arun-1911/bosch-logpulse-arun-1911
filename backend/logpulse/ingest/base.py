"""Parser contract: every dataset-specific parser turns raw files into the normalised event table.

Parsers are registered by dataset id. Implementations live next to this module
(e.g. ``ingest/openstack.py``) and must return frames that pass :func:`validate_output`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import polars as pl

from logpulse.domain.events import EVENT_SCHEMA, GROUND_TRUTH_SCHEMA, Level
from logpulse.domain.models import IngestStats


class ContractViolation(ValueError):
    """Raised when a parser's output breaks the normalised-event contract."""


@dataclass(frozen=True)
class ParseOutput:
    events: pl.DataFrame
    ground_truth: pl.DataFrame
    stats: IngestStats


class DatasetParser(Protocol):
    dataset_id: str

    def parse(self, raw_dir: Path) -> ParseOutput: ...


_PARSERS: dict[str, Callable[[], DatasetParser]] = {}


def register_parser(dataset_id: str) -> Callable[[Callable[[], DatasetParser]], Callable[[], DatasetParser]]:
    def deco(factory: Callable[[], DatasetParser]) -> Callable[[], DatasetParser]:
        _PARSERS[dataset_id] = factory
        return factory

    return deco


def get_parser(dataset_id: str) -> DatasetParser:
    if dataset_id not in _PARSERS:
        raise KeyError(f"No parser registered for dataset '{dataset_id}' (registered: {sorted(_PARSERS)})")
    return _PARSERS[dataset_id]()


def registered_parsers() -> list[str]:
    return sorted(_PARSERS)


_VALID_LEVELS = {lv.value for lv in Level}


def validate_output(out: ParseOutput) -> None:
    """Check schema and invariants. Raises ContractViolation with every problem found."""
    problems: list[str] = []
    ev, gt = out.events, out.ground_truth
    if dict(ev.schema) != EVENT_SCHEMA:
        problems.append(f"events schema mismatch: {dict(ev.schema)}")
    if dict(gt.schema) != GROUND_TRUTH_SCHEMA:
        problems.append(f"ground_truth schema mismatch: {dict(gt.schema)}")
    if not problems and ev.height:
        if ev["dataset_id"].n_unique() != 1 or ev["dataset_id"][0] != out.stats.dataset_id:
            problems.append("events must contain exactly one dataset_id matching stats.dataset_id")
        for col in ("source_file", "line_no", "raw", "event_seq"):
            if ev[col].null_count():
                problems.append(f"provenance column '{col}' has nulls")
        if ev["event_seq"].n_unique() != ev.height:
            problems.append("event_seq is not unique")
        if not ev["event_seq"].is_sorted():
            problems.append("events are not ordered by event_seq")
        ts = ev.filter(pl.col("ts").is_not_null())["ts"]
        if not ts.is_sorted():
            problems.append("event_seq order is not chronological for timestamped events")
        bad_levels = set(ev["level"].drop_nulls().unique()) - _VALID_LEVELS
        if bad_levels:
            problems.append(f"unknown normalised levels: {sorted(bad_levels)}")
        if ev.select(pl.struct("source_file", "line_no").is_duplicated().any()).item():
            problems.append("duplicate (source_file, line_no) provenance keys")
    if out.stats.events_parsed != ev.height:
        problems.append(f"stats.events_parsed={out.stats.events_parsed} but {ev.height} events returned")
    if problems:
        raise ContractViolation("; ".join(problems))
