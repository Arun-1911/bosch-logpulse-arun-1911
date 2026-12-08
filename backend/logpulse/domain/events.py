"""The normalised event schema shared by every dataset parser.

Design rules (see docs/ARCHITECTURE.md):
* One row per original log line. ``source_file`` + ``line_no`` always point back to the raw record.
* Fields a dataset does not provide stay null - they are never invented
  (e.g. BGL has no request ids, Thunderbird has no severity).
* Ground-truth labels are NOT part of the event table. They live in a separate ground-truth
  table that only the evaluation module reads, which prevents labels leaking into detectors.
  Where a dataset embeds its label in the log line (BGL's first column), the parser strips it
  from ``raw``; provenance (source_file, line_no) still points at the original line.
* Multi-line records (e.g. Python tracebacks) keep one row per line; ``record_seq`` links every
  line to the ``event_seq`` of the line that starts its record, so analysis can count records.
"""

from __future__ import annotations

from enum import StrEnum

import polars as pl


class Level(StrEnum):
    """Normalised severity. ``raw_level`` keeps the dataset's original spelling."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"
    UNKNOWN = "UNKNOWN"


LEVEL_MAP: dict[str, Level] = {
    "TRACE": Level.DEBUG,
    "DEBUG": Level.DEBUG,
    "D": Level.DEBUG,
    "V": Level.DEBUG,
    "INFO": Level.INFO,
    "I": Level.INFO,
    "NOTICE": Level.INFO,
    "WARN": Level.WARNING,
    "WARNING": Level.WARNING,
    "W": Level.WARNING,
    "ERROR": Level.ERROR,
    "E": Level.ERROR,
    "SEVERE": Level.ERROR,
    "FAILURE": Level.CRITICAL,
    "FATAL": Level.CRITICAL,
    "CRITICAL": Level.CRITICAL,
    "F": Level.CRITICAL,
}


class ParseStatus(StrEnum):
    OK = "ok"  # header parsed
    CONTINUATION = "continuation"  # belongs to the record started by an earlier line
    MALFORMED = "malformed"  # header not recognised; raw kept, other fields best-effort/null
    EMPTY = "empty"  # blank line


def normalise_level(raw: str | None) -> Level:
    if raw is None:
        return Level.UNKNOWN
    return LEVEL_MAP.get(raw.strip().upper(), Level.UNKNOWN)


# Column order is the contract between parsers and storage.
EVENT_SCHEMA: dict[str, pl.DataType] = {
    "dataset_id": pl.String(),
    "event_seq": pl.Int64(),  # chronological order within a dataset (assigned after sorting)
    "record_seq": pl.Int64(),  # event_seq of the first line of this line's logical record
    "parse_status": pl.String(),  # ParseStatus value
    "source_file": pl.String(),  # provenance: original file name inside the dataset
    "line_no": pl.Int64(),  # provenance: 1-based line number in source_file
    "ts": pl.Datetime("us"),  # event time as written in the log (sources carry no timezone)
    "level": pl.String(),  # normalised Level value
    "raw_level": pl.String(),
    "service": pl.String(),  # e.g. nova-compute; null when the dataset has no service concept
    "component": pl.String(),  # e.g. nova.compute.manager, KERNEL
    "host": pl.String(),  # node / host / location when present
    "pid": pl.Int64(),
    "session_id": pl.String(),  # dataset-specific session key (OpenStack: VM instance UUID)
    "request_id": pl.String(),  # cross-service request key when present (OpenStack: req-...)
    "message": pl.String(),  # message body without the header
    "raw": pl.String(),  # the original line (minus any embedded label column, see module docstring)
}

GROUND_TRUTH_SCHEMA: dict[str, pl.DataType] = {
    "dataset_id": pl.String(),
    "unit_type": pl.String(),  # 'instance' (OpenStack), 'line' (BGL), 'application' (Hadoop) ...
    "unit_id": pl.String(),  # instance UUID, "<source_file>:<line_no>", application id ...
    "label": pl.String(),  # 'anomaly' / 'normal' / 'alert'
    "category": pl.String(),  # dataset-native category (e.g. BGL KERNDTLB), null if none
    "provenance": pl.String(),  # where the label came from
}


def empty_events() -> pl.DataFrame:
    return pl.DataFrame(schema=EVENT_SCHEMA)


def empty_ground_truth() -> pl.DataFrame:
    return pl.DataFrame(schema=GROUND_TRUTH_SCHEMA)
