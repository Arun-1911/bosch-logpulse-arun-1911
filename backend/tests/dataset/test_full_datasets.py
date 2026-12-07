"""Checks against the real downloaded datasets. Skipped when data/raw is absent (e.g. in CI).

Expected values were measured independently during dataset profiling
(docs/DATASET_COMPARISON.md, research/dataset_profiling/).
"""

import polars as pl
import pytest

from logpulse.config import get_settings
from logpulse.datasets.fetch import is_raw_available
from logpulse.datasets.registry import BGL, OPENSTACK
from logpulse.ingest import validate_output
from logpulse.ingest.bgl import BglParser
from logpulse.ingest.openstack import OpenStackParser

pytestmark = pytest.mark.dataset
SETTINGS = get_settings()


@pytest.mark.skipif(not is_raw_available(OPENSTACK, SETTINGS), reason="OpenStack raw data not fetched")
def test_openstack_full():
    out = OpenStackParser().parse(SETTINGS.raw_dir / "openstack")
    validate_output(out)
    s, ev = out.stats, out.events
    assert s.files == {
        "openstack_abnormal.log": 18_434,
        "openstack_normal1.log": 52_312,
        "openstack_normal2.log": 137_074,
    }
    assert s.lines_read == 207_820  # LogHub README figure
    assert (s.malformed, s.missing_timestamp, s.out_of_order, s.duplicates) == (0, 0, 0, 0)
    assert s.continuation_lines == 184  # 8 tracebacks x 23 continuation lines
    assert s.ground_truth_units == 4
    assert ev["session_id"].n_unique() - 1 == 2_069
    assert set(ev["service"].drop_nulls()) == {"nova-api", "nova-compute", "nova-scheduler"}
    assert ev.filter(pl.col("level") == "ERROR").height == 194
    assert str(s.first_ts) == "2017-05-14 19:39:01.445000"
    assert str(s.last_ts) == "2017-05-17 12:02:35.320000"


@pytest.mark.skipif(not is_raw_available(BGL, SETTINGS), reason="BGL raw data not fetched")
def test_bgl_full():
    out = BglParser().parse(SETTINGS.raw_dir / "bgl")
    validate_output(out)
    s, gt = out.stats, out.ground_truth
    assert s.lines_read == 4_747_963
    assert s.ground_truth_units == 348_460  # matches Oliner & Stearley (2007)
    assert gt["category"].n_unique() == 41
    assert (s.out_of_order, s.missing_timestamp, s.empty_lines) == (0, 0, 0)
    assert s.malformed == 10
    assert out.events.filter(pl.col("raw").str.contains(r"^(-|[A-Z_]+) \d{10} ")).height == 0
