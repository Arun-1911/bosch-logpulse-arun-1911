from datetime import datetime

import pytest

from logpulse.ingest import validate_output
from logpulse.ingest.bgl import LOG_FILE, BglParser
from logpulse.ingest.common import UnknownLogFormat

N1 = "R02-M1-N0-C:J12-U11"
LINES = [
    # standard non-alert line
    f"- 1117838570 2005.06.03 {N1} 2005-06-03-15.42.50.675872 {N1} RAS KERNEL INFO instruction cache parity error corrected",
    # alert line with category
    f"KERNDTLB 1117838571 2005.06.03 {N1} 2005-06-03-15.42.51.000001 {N1} RAS KERNEL FATAL data TLB error interrupt",
    # NULL type field
    "- 1118241709 2005.06.08 R33-M1-ND 2005-06-08-07.41.49.839299 R33-M1-ND NULL HARDWARE WARNING PrepareForService",
    # missing second node field
    "- 1119415930 2005.06.21 - 2005-06-21-21.52.10.214285 RAS KERNEL FATAL Kill job 20251 timed out. Block freed.",
    # no message
    f"APPSEV 1120866514 2005.07.08 {N1} 2005-07-08-16.48.34.004234 {N1} RAS KERNEL FATAL",
    # corrupted header: text spliced in before RAS
    "- 1133447861 2005.12.01 - 2005-12-01-06.37.41.417709 time for a single instance RAS KERNEL INFO 0 microseconds",
    # unknown location
    "- 1133447862 2005.12.01 UNKNOWN_LOCATION 2005-12-01-06.37.42.000000 UNKNOWN_LOCATION RAS MMCS ERROR idoproxy",
]  # fmt: skip


@pytest.fixture
def out(tmp_path):
    (tmp_path / LOG_FILE).write_text("\n".join(LINES) + "\n", encoding="utf-8")
    o = BglParser().parse(tmp_path)
    validate_output(o)
    return o


def test_layout_variants_parse(out):
    ev = out.events
    assert ev["parse_status"].to_list() == ["ok", "ok", "ok", "ok", "ok", "malformed", "ok"]
    assert ev["component"].to_list() == ["KERNEL", "KERNEL", "HARDWARE", "KERNEL", "KERNEL", None, "MMCS"]
    assert ev["level"].to_list() == ["INFO", "CRITICAL", "WARNING", "CRITICAL", "CRITICAL", None, "ERROR"]
    assert ev["raw_level"][1] == "FATAL"
    assert ev["message"][3] == "Kill job 20251 timed out. Block freed."
    assert ev["message"][4] is None


def test_timestamps_use_microsecond_time_field(out):
    assert out.events["ts"][0] == datetime(2005, 6, 3, 15, 42, 50, 675872)
    assert out.events["ts"].null_count() == 0  # recovered even for the malformed line


def test_missing_locations_become_null(out):
    assert out.events["host"].to_list() == [N1, N1, "R33-M1-ND", None, N1, None, None]


def test_labels_go_to_ground_truth_only(out):
    gt = out.ground_truth
    assert gt["unit_id"].to_list() == [f"{LOG_FILE}:2", f"{LOG_FILE}:5"]
    assert gt["category"].to_list() == ["KERNDTLB", "APPSEV"]
    assert set(gt["label"]) == {"alert"}
    raws = out.events["raw"].to_list()
    assert raws[1].startswith("1117838571 ")  # label column stripped
    assert not any(r.startswith(("KERNDTLB", "APPSEV", "- ")) for r in raws)


def test_stats(out):
    s = out.stats
    assert (s.lines_read, s.malformed, s.ground_truth_units, s.out_of_order) == (7, 1, 2, 0)


def test_unknown_format_is_rejected(tmp_path):
    (tmp_path / LOG_FILE).write_text("\n".join(f"hello {i}" for i in range(50)), encoding="utf-8")
    with pytest.raises(UnknownLogFormat):
        BglParser().parse(tmp_path)


def test_missing_file_is_reported(tmp_path):
    with pytest.raises(FileNotFoundError):
        BglParser().parse(tmp_path)
