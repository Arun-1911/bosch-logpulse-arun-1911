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

from logpulse.domain.events import EVENT_SCHEMA, GROUND_TRUTH_SCHEMA, Level, ParseStatus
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
_VALID_STATUS = {s.value for s in ParseStatus}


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
        for col in ("source_file", "line_no", "raw", "event_seq", "record_seq", "parse_status"):
            if ev[col].null_count():
                problems.append(f"required column '{col}' has nulls")
        bad_status = set(ev["parse_status"].drop_nulls().unique()) - _VALID_STATUS
        if bad_status:
            problems.append(f"unknown parse_status values: {sorted(bad_status)}")
        if (ev["record_seq"] > ev["event_seq"]).any():
            problems.append("record_seq must not point forward (record_seq > event_seq)")
        heads = set(ev.filter(pl.col("record_seq") == pl.col("event_seq"))["event_seq"])
        if set(ev["record_seq"].drop_nulls().unique()) - heads:
            problems.append("record_seq points at a line that does not start a record")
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
    if out.stats.lines_read != ev.height:
        problems.append(f"stats.lines_read={out.stats.lines_read} but {ev.height} rows (one row per line)")
    if problems:
        raise ContractViolation("; ".join(problems))
