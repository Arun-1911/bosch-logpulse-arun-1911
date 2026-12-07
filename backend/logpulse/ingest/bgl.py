"""BGL (BlueGene/L, LogHub) parser.

Line format (verified on all 4,747,963 lines, see docs/DATASET_DOCUMENTATION.md):
``<label> <epoch> <YYYY.MM.DD> <node> <YYYY-MM-DD-HH.MM.SS.ffffff> <node> <RAS|NULL>``
``<component> <level> [message]``

Observed variants handled here:
* 306 lines omit the second node field (``- <epoch> <date> - <time> RAS KERNEL FATAL ...``).
* 34,470 lines have no message.
* ~10 lines have text spliced between the time field and ``RAS``; they are kept as ``malformed``
  with their timestamp recovered from the time field.

Leakage control: the first column is the expert alert label. It is written to the ground-truth
table and **stripped from ``raw``** so nothing downstream of ingestion can see it.

Timestamps come from the microsecond time field as written (local LLNL time); it is monotonic
across the whole file, unlike a naive local-time assumption around DST would suggest.
"""

from __future__ import annotations

import time
from pathlib import Path

import polars as pl

from logpulse.domain.events import GROUND_TRUTH_SCHEMA
from logpulse.ingest.base import ParseOutput, register_parser
from logpulse.ingest.common import (
    FileFrame,
    check_format,
    classify_unmatched,
    count_duplicates,
    finalize,
    level_expr,
    read_lines,
)

DATASET_ID = "bgl"
LOG_FILE = "BGL.log"
NON_ALERT = "-"
MISSING_NODE = ("NULL", "-", "UNKNOWN_LOCATION")

HEADER = (
    r"^(?P<label>\S+) (?P<epoch>\d+) (?P<date>\d{4}\.\d{2}\.\d{2}) (?P<node>\S+) "
    r"(?P<time>\d{4}-\d{2}-\d{2}-\d{2}\.\d{2}\.\d{2}\.\d{6}) (?:(?P<node2>\S+) )?(?P<type>RAS|NULL) "
    r"(?P<component>\S+) (?P<raw_level>[A-Z]+)(?: (?P<message>.*))?$"
)
TIME_FIELD = r"^\S+ \d+ \S+ \S+ (\d{4}-\d{2}-\d{2}-\d{2}\.\d{2}\.\d{2}\.\d{6})"
TIME_FORMAT = "%Y-%m-%d-%H.%M.%S%.6f"


def parse_file(path: Path) -> tuple[FileFrame, pl.DataFrame]:
    fl = read_lines(path)
    f = fl.frame.with_columns(pl.col("line").str.extract_groups(HEADER).alias("h")).unnest("h")
    matched = f["epoch"].is_not_null()
    check_format(fl, matched)
    is_ok = pl.col("epoch").is_not_null()
    f = f.with_columns(
        classify_unmatched(pl.col("line"), is_ok).alias("parse_status"),
        pl.col("line").str.extract(r"^(\S+) ").alias("_label"),  # present on every non-empty line
    ).with_columns(
        pl.int_range(1, pl.len() + 1, dtype=pl.Int64).alias("_rec_local"),  # BGL has no multi-line records
        pl.lit(fl.source_file).alias("source_file"),
        pl.col("line")
        .str.extract(TIME_FIELD)
        .str.strptime(pl.Datetime("us"), TIME_FORMAT, strict=False)
        .alias("ts"),
        level_expr(pl.col("raw_level")).alias("level"),
        pl.lit(None, dtype=pl.String).alias("service"),
        pl.when(pl.col("node").is_in(MISSING_NODE)).then(None).otherwise(pl.col("node")).alias("host"),
        pl.lit(None, dtype=pl.Int64).alias("pid"),
        pl.lit(None, dtype=pl.String).alias("session_id"),
        pl.lit(None, dtype=pl.String).alias("request_id"),
        pl.when(is_ok)
        .then(pl.col("message"))
        .otherwise(pl.col("line").str.replace(r"^\S+ ", ""))
        .alias("message"),
        pl.col("line").str.replace(r"^\S+ ", "").alias("raw"),  # label column removed (leakage control)
    )
    gt = (
        f.filter(pl.col("_label").is_not_null() & (pl.col("_label") != NON_ALERT))
        .select(
            pl.lit(DATASET_ID).alias("dataset_id"),
            pl.lit("line").alias("unit_type"),
            (pl.lit(f"{fl.source_file}:") + pl.col("line_no").cast(pl.String)).alias("unit_id"),
            pl.lit("alert").alias("label"),
            pl.col("_label").alias("category"),
            pl.lit(f"{fl.source_file} first column").alias("provenance"),
        )
        .cast(GROUND_TRUTH_SCHEMA)
    )
    return FileFrame(lines=fl, frame=f.drop("_label"), file_order=0), gt


class BglParser:
    dataset_id = DATASET_ID

    def parse(self, raw_dir: Path) -> ParseOutput:
        started = time.perf_counter()
        path = raw_dir / LOG_FILE
        if not path.is_file():
            raise FileNotFoundError(f"BGL file missing: {path} (run: logpulse fetch bgl)")
        ff, gt = parse_file(path)
        fin = finalize(
            DATASET_ID,
            [ff],
            duplicates=count_duplicates([ff.lines]),
            ground_truth_units=gt.height,
            started=started,
        )
        return ParseOutput(events=fin.events, ground_truth=gt, stats=fin.stats)


register_parser(DATASET_ID)(BglParser)
