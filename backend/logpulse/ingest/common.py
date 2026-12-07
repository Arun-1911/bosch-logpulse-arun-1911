"""Shared helpers for dataset parsers: exact line reading, record grouping, global ordering, stats.

Parsers produce one *file frame* per source file (in file order) and hand them to :func:`finalize`,
which assigns the chronological ``event_seq``, resolves ``record_seq`` and fills the event schema.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl

from logpulse.domain.events import EVENT_SCHEMA, LEVEL_MAP, Level, ParseStatus
from logpulse.domain.models import IngestStats


class UnknownLogFormat(ValueError):
    """The file does not look like the dataset's documented log format."""


# A file must have at least this share of recognised headers among its non-empty lines.
MIN_HEADER_MATCH_RATE = 0.5

# Non-header lines that start like this continue the previous record (stack traces, wrapped text).
CONTINUATION_PATTERN = r"^(\s|Traceback \(most recent call last\))"


@dataclass
class FileLines:
    source_file: str
    frame: pl.DataFrame  # columns: line_no (Int64, 1-based), line (String, without newline)
    encoding_errors: int
    empty_lines: int


def read_lines(path: Path) -> FileLines:
    """Split on '\\n' only (str.splitlines would also split on \\x0b, \\x1c, \\u2028 ... and shift line
    numbers). A trailing '\\r' is removed; undecodable bytes are replaced and counted."""
    text = path.read_bytes().decode("utf-8", errors="replace")
    lines = text.split("\n") if text else []
    if lines and lines[-1] == "":
        lines.pop()  # file ends with a newline
    frame = pl.DataFrame({"line": lines}, schema={"line": pl.String}).with_columns(
        pl.col("line").str.strip_suffix("\r"),
        pl.int_range(1, pl.len() + 1, dtype=pl.Int64).alias("line_no"),
    )
    return FileLines(
        source_file=path.name,
        frame=frame.select("line_no", "line"),
        encoding_errors=int(frame["line"].str.contains("�", literal=True).sum()),
        empty_lines=int((frame["line"].str.len_chars() == 0).sum()),
    )


def check_format(fl: FileLines, matched: pl.Series) -> None:
    """Refuse to ingest a file whose lines mostly do not match the documented header."""
    non_empty = fl.frame.height - fl.empty_lines
    if non_empty == 0:
        return
    rate = int(matched.sum()) / non_empty
    if rate < MIN_HEADER_MATCH_RATE:
        raise UnknownLogFormat(
            f"{fl.source_file}: only {rate:.1%} of {non_empty} non-empty lines match the expected log "
            f"header (minimum {MIN_HEADER_MATCH_RATE:.0%}); refusing to ingest an unknown format"
        )


def classify_unmatched(line: pl.Expr, matched: pl.Expr) -> pl.Expr:
    """ParseStatus for every line given whether its header matched (file order is required)."""
    return (
        pl.when(matched)
        .then(pl.lit(ParseStatus.OK.value))
        .when(line.str.len_chars() == 0)
        .then(pl.lit(ParseStatus.EMPTY.value))
        .when(line.str.contains(CONTINUATION_PATTERN) & (pl.int_range(pl.len()) > 0))
        .then(pl.lit(ParseStatus.CONTINUATION.value))
        .otherwise(pl.lit(ParseStatus.MALFORMED.value))
    )


def level_expr(raw_level: pl.Expr) -> pl.Expr:
    """Normalise raw levels to Level values; null stays null, unrecognised becomes UNKNOWN."""
    mapping = {k: v.value for k, v in LEVEL_MAP.items()}
    normalised = (
        raw_level.str.strip_chars()
        .str.to_uppercase()
        .replace_strict(mapping, default=Level.UNKNOWN.value, return_dtype=pl.String)
    )
    return pl.when(raw_level.is_null()).then(None).otherwise(normalised)


@dataclass
class FileFrame:
    """A parsed file in file order. ``frame`` holds event columns plus ``_rec_local``
    (record number within the file: equal for all lines of one logical record)."""

    lines: FileLines
    frame: pl.DataFrame
    file_order: int


@dataclass
class Finalized:
    events: pl.DataFrame
    stats: IngestStats
    extra: dict = field(default_factory=dict)


def finalize(
    dataset_id: str,
    files: list[FileFrame],
    *,
    duplicates: int,
    ground_truth_units: int,
    started: float,
) -> Finalized:
    event_cols = [c for c in EVENT_SCHEMA if c not in ("dataset_id", "event_seq", "record_seq")]
    parts = []
    for ff in files:
        f = ff.frame.with_columns(
            pl.lit(ff.file_order, dtype=pl.Int64).alias("_file_order"),
            pl.col("ts").forward_fill().backward_fill().alias("_sort_ts"),
            (pl.col("ts") < pl.col("ts").forward_fill().shift(1)).fill_null(False).alias("_ooo"),
        )
        parts.append(f.select([*event_cols, "_rec_local", "_file_order", "_sort_ts", "_ooo"]))
    if parts:
        allf = pl.concat(parts, how="vertical")
    else:
        allf = pl.DataFrame(
            schema={**{c: EVENT_SCHEMA[c] for c in event_cols}, "_rec_local": pl.Int64,
                    "_file_order": pl.Int64, "_sort_ts": pl.Datetime("us"), "_ooo": pl.Boolean}
        )  # fmt: skip
    allf = (
        allf.sort(["_sort_ts", "_file_order", "line_no"], nulls_last=True, maintain_order=True)
        .with_row_index("event_seq")
        .with_columns(pl.col("event_seq").cast(pl.Int64))
        .with_columns(pl.col("event_seq").min().over(["_file_order", "_rec_local"]).alias("record_seq"))
        .with_columns(pl.lit(dataset_id).alias("dataset_id"))
    )
    events = allf.select([pl.col(c).cast(t) for c, t in EVENT_SCHEMA.items()])
    status = events["parse_status"]
    ok = events.filter(pl.col("parse_status") == ParseStatus.OK.value)
    stats = IngestStats(
        dataset_id=dataset_id,
        files={ff.lines.source_file: ff.lines.frame.height for ff in files},
        lines_read=events.height,
        events_parsed=events.height,
        malformed=int((status == ParseStatus.MALFORMED.value).sum()),
        continuation_lines=int((status == ParseStatus.CONTINUATION.value).sum()),
        missing_timestamp=int(ok["ts"].null_count()),
        empty_lines=int((status == ParseStatus.EMPTY.value).sum()),
        encoding_errors=sum(ff.lines.encoding_errors for ff in files),
        unknown_level=int((ok["level"] == Level.UNKNOWN.value).sum()),
        duplicates=duplicates,
        out_of_order=int(allf["_ooo"].sum()),
        first_ts=events["ts"].min(),
        last_ts=events["ts"].max(),
        ground_truth_units=ground_truth_units,
        duration_s=round(time.perf_counter() - started, 3),
    )
    return Finalized(events=events, stats=stats)


def count_duplicates(frames: list[FileLines]) -> int:
    """Exact duplicate non-empty original lines across the whole dataset (rows kept, only counted)."""
    if not frames:
        return 0
    lines = pl.concat([f.frame.select("line") for f in frames]).filter(pl.col("line").str.len_chars() > 0)
    return lines.height - lines["line"].n_unique()
