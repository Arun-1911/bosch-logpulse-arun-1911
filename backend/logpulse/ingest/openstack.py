"""OpenStack (LogHub) parser.

Line format (verified on all 207,820 lines, see docs/DATASET_DOCUMENTATION.md):
``<source logfile> <YYYY-MM-DD> <HH:MM:SS.mmm> <pid> <LEVEL> <component> [<context>] <message>``
where ``<context>`` is ``req-<uuid> <user> <tenant> - - -`` (or ``- - - - -``) and is absent on the
continuation lines of a Python traceback. Traceback lines repeat the header of the ERROR line that
starts them, so they are folded into that record via ``record_seq``.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import polars as pl

from logpulse.domain.events import GROUND_TRUTH_SCHEMA, ParseStatus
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

DATASET_ID = "openstack"
LOG_FILES = ("openstack_abnormal.log", "openstack_normal1.log", "openstack_normal2.log")
LABEL_FILE = "anomaly_labels.txt"

UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
HEADER = (
    r"^(?P<logrecord>\S+) (?P<date>\d{4}-\d{2}-\d{2}) (?P<time>\d{2}:\d{2}:\d{2}\.\d{3}) (?P<pid>\d+) "
    r"(?P<raw_level>[A-Z]+) (?P<component>\S+)(?: (?:\[(?P<ctx>(?:req-|-)[^\]]*)\] ?)?(?P<message>.*))?$"
)  # the body is optional: 8 traceback lines end right after the component (empty traceback line)
_HEADER_KEY = ["logrecord", "date", "time", "pid", "raw_level", "component"]


def parse_file(path: Path, file_order: int) -> FileFrame:
    fl = read_lines(path)
    f = fl.frame.with_columns(pl.col("line").str.extract_groups(HEADER).alias("h")).unnest("h")
    matched = f["logrecord"].is_not_null()
    check_format(fl, matched)
    same_header_as_prev = pl.all_horizontal([pl.col(c) == pl.col(c).shift(1) for c in _HEADER_KEY]).fill_null(
        False
    )
    f = f.with_columns(
        pl.when(pl.col("logrecord").is_not_null() & pl.col("ctx").is_null() & same_header_as_prev)
        .then(pl.lit(ParseStatus.CONTINUATION.value))
        .otherwise(classify_unmatched(pl.col("line"), pl.col("logrecord").is_not_null()))
        .alias("parse_status"),
    )
    f = f.with_columns(
        (pl.col("parse_status") != ParseStatus.CONTINUATION.value)
        .cum_sum()
        .cast(pl.Int64)
        .alias("_rec_local"),
        pl.lit(fl.source_file).alias("source_file"),
        (pl.col("date") + " " + pl.col("time"))
        .str.strptime(pl.Datetime("us"), "%Y-%m-%d %H:%M:%S%.3f", strict=False)
        .alias("ts"),
        level_expr(pl.col("raw_level")).alias("level"),
        pl.col("logrecord").str.extract(r"^([A-Za-z0-9_-]+?)\.log").alias("service"),
        pl.lit(None, dtype=pl.String).alias("host"),
        pl.col("pid").cast(pl.Int64, strict=False),
        pl.col("line").str.extract(rf"\[instance: ({UUID})\]").alias("session_id"),
        pl.col("ctx").str.extract(rf"^(req-{UUID})").alias("request_id"),
        pl.when(pl.col("logrecord").is_not_null())
        .then(pl.col("message"))
        .otherwise(pl.col("line"))
        .alias("message"),
        pl.col("line").alias("raw"),
    )
    return FileFrame(lines=fl, frame=f, file_order=file_order)


def parse_labels(path: Path) -> pl.DataFrame:
    rows = []
    for no, line in enumerate(path.read_text(encoding="utf-8").split("\n"), start=1):
        if re.fullmatch(UUID, line.strip()):
            rows.append(
                {
                    "dataset_id": DATASET_ID,
                    "unit_type": "instance",
                    "unit_id": line.strip(),
                    "label": "anomaly",
                    "category": None,
                    "provenance": f"{path.name}:{no}",
                }
            )
    return pl.DataFrame(rows, schema=GROUND_TRUTH_SCHEMA)


class OpenStackParser:
    dataset_id = DATASET_ID

    def parse(self, raw_dir: Path) -> ParseOutput:
        started = time.perf_counter()
        missing = [f for f in (*LOG_FILES, LABEL_FILE) if not (raw_dir / f).is_file()]
        if missing:
            raise FileNotFoundError(f"OpenStack files missing in {raw_dir}: {missing} (run: logpulse fetch)")
        files = [parse_file(raw_dir / name, i) for i, name in enumerate(LOG_FILES)]
        gt = parse_labels(raw_dir / LABEL_FILE)
        fin = finalize(
            DATASET_ID,
            files,
            duplicates=count_duplicates([f.lines for f in files]),
            ground_truth_units=gt.height,
            started=started,
        )
        return ParseOutput(events=fin.events, ground_truth=gt, stats=fin.stats)


register_parser(DATASET_ID)(OpenStackParser)
