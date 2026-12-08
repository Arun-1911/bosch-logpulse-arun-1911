from dataclasses import replace
from datetime import datetime

import polars as pl
import pytest

from logpulse.ingest import (
    ContractViolation,
    get_parser,
    register_parser,
    registered_parsers,
    validate_output,
)
from tests.conftest import make_events


def test_valid_output_passes(parse_output):
    validate_output(parse_output)


def test_schema_mismatch_is_rejected(parse_output):
    bad = parse_output.events.drop("raw")
    with pytest.raises(ContractViolation, match="schema mismatch"):
        validate_output(replace(parse_output, events=bad))


def test_null_provenance_is_rejected(parse_output):
    bad = parse_output.events.with_columns(pl.lit(None, dtype=pl.String).alias("source_file"))
    with pytest.raises(ContractViolation, match="source_file"):
        validate_output(replace(parse_output, events=bad))


def test_non_chronological_order_is_rejected(parse_output):
    ts = [datetime(2017, 5, 14, 20), datetime(2017, 5, 14, 19), datetime(2017, 5, 14, 21)]
    bad = parse_output.events.with_columns(pl.Series("ts", ts, dtype=pl.Datetime("us")))
    with pytest.raises(ContractViolation, match="chronological"):
        validate_output(replace(parse_output, events=bad))


def test_duplicate_provenance_is_rejected(parse_output):
    bad = parse_output.events.with_columns(pl.lit(1, dtype=pl.Int64).alias("line_no"))
    with pytest.raises(ContractViolation, match="duplicate"):
        validate_output(replace(parse_output, events=bad))


def test_unknown_level_is_rejected(parse_output):
    bad = parse_output.events.with_columns(pl.lit("LOUD").alias("level"))
    with pytest.raises(ContractViolation, match="levels"):
        validate_output(replace(parse_output, events=bad))


def test_stats_must_match_event_count(parse_output):
    stats = parse_output.stats.model_copy(update={"events_parsed": 99})
    with pytest.raises(ContractViolation, match="events_parsed"):
        validate_output(replace(parse_output, stats=stats))


def test_mixed_datasets_are_rejected(parse_output):
    bad = pl.concat(
        [
            make_events(2),
            make_events(1, "bgl").with_columns(
                pl.lit(2, dtype=pl.Int64).alias("event_seq"), pl.lit(3, dtype=pl.Int64).alias("line_no")
            ),
        ]
    )
    with pytest.raises(ContractViolation, match="dataset_id"):
        validate_output(replace(parse_output, events=bad))


def test_null_timestamps_are_allowed(parse_output):
    ev = parse_output.events.with_columns(
        pl.when(pl.col("event_seq") == 1).then(None).otherwise(pl.col("ts")).alias("ts")
    )
    validate_output(replace(parse_output, events=ev))


def test_parser_registry_roundtrip():
    class Dummy:
        dataset_id = "dummy-test"

        def parse(self, raw_dir):  # pragma: no cover - not called
            raise NotImplementedError

    register_parser("dummy-test")(Dummy)
    assert "dummy-test" in registered_parsers()
    assert isinstance(get_parser("dummy-test"), Dummy)
    with pytest.raises(KeyError):
        get_parser("does-not-exist")
