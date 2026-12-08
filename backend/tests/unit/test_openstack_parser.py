from datetime import datetime

import polars as pl
import pytest

from logpulse.ingest import ContractViolation, validate_output
from logpulse.ingest.common import UnknownLogFormat
from logpulse.ingest.openstack import LABEL_FILE, LOG_FILES, OpenStackParser

INST = "544fd51c-4edc-4780-baae-ba1d80a0acfc"
REQ = "req-5a2050e7-b381-4ae9-92d2-8b08e9f9f4c0"
API = "nova-api.log.2017-05-14_21:27:04"
CMP = "nova-compute.log.2017-05-14_21:27:09"


def line(src, ts, level, comp, body, pid=2931):
    return f"{src} {ts} {pid} {level} {comp} {body}"


def write_dataset(d, abnormal, normal1=(), normal2=(), labels=f"header\n\n{INST}", raw_bytes=None):
    d.mkdir(parents=True, exist_ok=True)
    for name, lines in zip(LOG_FILES, (abnormal, normal1, normal2), strict=True):
        (d / name).write_text("".join(x + "\n" for x in lines), encoding="utf-8")
    if raw_bytes is not None:
        (d / LOG_FILES[0]).write_bytes(raw_bytes)
    (d / LABEL_FILE).write_text(labels, encoding="utf-8")
    return d


def parse(d):
    out = OpenStackParser().parse(d)
    validate_output(out)
    return out


def test_happy_path_extracts_fields_and_labels(tmp_path):
    d = write_dataset(
        tmp_path,
        abnormal=[
            line(API, "2017-05-14 19:39:01.445", "INFO", "nova.osapi_compute.wsgi.server",
                 f"[{REQ} 113d 54fa - - -] 10.11.10.1 \"GET /v2/servers/detail HTTP/1.1\" status: 200"),
            line(CMP, "2017-05-14 19:39:02.007", "INFO", "nova.virt.libvirt.driver",
                 f"[{REQ} 113d 54fa - - -] [instance: {INST}] Creating image"),
            line(CMP, "2017-05-14 19:39:03.166", "INFO", "nova.compute.manager",
                 f"[-] [instance: {INST}] VM Stopped (Lifecycle Event)"),
        ],
        normal1=[line(API, "2017-05-16 00:00:00.008", "WARNING", "nova.compute.manager", "[- - - - -] w")],
    )  # fmt: skip
    out = parse(d)
    ev = out.events
    assert ev.height == 4
    assert ev["service"].to_list() == ["nova-api", "nova-compute", "nova-compute", "nova-api"]
    assert ev["session_id"].to_list() == [None, INST, INST, None]
    assert ev["request_id"].to_list() == [REQ, REQ, None, None]
    assert ev["message"][1] == f"[instance: {INST}] Creating image"
    assert ev["ts"][0] == datetime(2017, 5, 14, 19, 39, 1, 445000)
    assert ev["level"].to_list() == ["INFO", "INFO", "INFO", "WARNING"]
    assert ev["parse_status"].unique().to_list() == ["ok"]
    gt = out.ground_truth
    assert gt.rows() == [("openstack", "instance", INST, "anomaly", None, f"{LABEL_FILE}:3")]
    assert out.stats.ground_truth_units == 1


def test_events_are_ordered_globally_by_time_across_files(tmp_path):
    d = write_dataset(
        tmp_path,
        abnormal=[line(CMP, "2017-05-16 12:00:00.000", "INFO", "c", "[-] late")],
        normal1=[line(CMP, "2017-05-14 09:00:00.000", "INFO", "c", "[-] early")],
    )
    ev = parse(d).events
    assert ev["message"].to_list() == ["early", "late"]
    assert ev["source_file"].to_list() == ["openstack_normal1.log", "openstack_abnormal.log"]


def test_traceback_lines_fold_into_their_error_record(tmp_path):
    ts = "2017-05-16 03:19:45.356"
    comp = "oslo_service.periodic_task"
    d = write_dataset(
        tmp_path,
        abnormal=[
            line(
                CMP,
                ts,
                "ERROR",
                comp,
                "[req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Error during pass",
            ),
            line(CMP, ts, "ERROR", comp, "Traceback (most recent call last):"),
            line(CMP, ts, "ERROR", comp, '  File "/usr/lib/x.py", line 220, in run'),
            f"{CMP} {ts} 2931 ERROR {comp}",  # empty traceback line: no body at all
            line(CMP, ts, "ERROR", comp, "InvalidDiskInfo: Disk info file is invalid"),
            line(CMP, "2017-05-16 03:19:46.000", "INFO", "nova.compute.manager", "[-] next record"),
        ],
    )
    out = parse(d)
    ev = out.events
    assert ev["parse_status"].to_list() == ["ok", "continuation", "continuation", "continuation",
                                            "continuation", "ok"]  # fmt: skip
    assert ev["record_seq"].to_list() == [0, 0, 0, 0, 0, 5]
    assert out.stats.continuation_lines == 4
    assert out.stats.malformed == 0


def test_unparseable_lines_are_kept_and_classified(tmp_path):
    d = write_dataset(
        tmp_path,
        abnormal=[
            line(CMP, "2017-05-14 19:00:00.000", "INFO", "c", "[-] first"),
            "    indented wrapped text",
            "garbage without header",
            "",
            line(CMP, "2017-05-14 19:00:01.000", "INFO", "c", "[-] second"),
        ],
    )
    out = parse(d)
    ev = out.events
    assert ev["parse_status"].to_list() == ["ok", "continuation", "malformed", "empty", "ok"]
    assert ev["line_no"].to_list() == [1, 2, 3, 4, 5]  # stays in file position
    assert ev["record_seq"].to_list() == [0, 0, 2, 3, 4]
    assert ev["ts"].null_count() == 3
    assert ev["raw"][2] == "garbage without header"
    s = out.stats
    assert (s.malformed, s.continuation_lines, s.empty_lines) == (1, 1, 1)


def test_invalid_timestamp_is_null_and_counted(tmp_path):
    d = write_dataset(
        tmp_path,
        abnormal=[
            line(CMP, "2017-05-14 19:00:00.000", "INFO", "c", "[-] ok"),
            line(CMP, "2017-13-45 19:00:00.000", "INFO", "c", "[-] bad date"),
        ],
    )
    out = parse(d)
    assert out.stats.missing_timestamp == 1
    assert out.events["ts"].null_count() == 1


def test_out_of_order_lines_are_counted_and_sorted(tmp_path):
    d = write_dataset(
        tmp_path,
        abnormal=[
            line(CMP, "2017-05-14 19:00:02.000", "INFO", "c", "[-] b"),
            line(CMP, "2017-05-14 19:00:01.000", "INFO", "c", "[-] a"),
        ],
    )
    out = parse(d)
    assert out.stats.out_of_order == 1
    assert out.events["message"].to_list() == ["a", "b"]


def test_duplicates_are_kept_and_counted(tmp_path):
    x = line(CMP, "2017-05-14 19:00:00.000", "INFO", "c", "[-] same")
    out = parse(write_dataset(tmp_path, abnormal=[x, x, x]))
    assert out.events.height == 3
    assert out.stats.duplicates == 2


def test_crlf_and_invalid_bytes_are_handled(tmp_path):
    good = line(CMP, "2017-05-14 19:00:00.000", "INFO", "c", "[-] ok").encode()
    bad = line(CMP, "2017-05-14 19:00:01.000", "INFO", "c", "[-] caf").encode() + b"\xff"
    out = parse(write_dataset(tmp_path, abnormal=[], raw_bytes=good + b"\r\n" + bad + b"\r\n"))
    assert out.events["raw"][0].endswith("ok")  # no trailing \r
    assert out.stats.encoding_errors == 1
    assert out.events.height == 2


def test_empty_files_produce_no_events(tmp_path):
    out = parse(write_dataset(tmp_path, abnormal=[]))
    assert out.events.height == 0
    assert out.stats.files == {name: 0 for name in LOG_FILES}


def test_unknown_format_is_rejected(tmp_path):
    d = write_dataset(tmp_path, abnormal=[f"this is not an openstack log line {i}" for i in range(30)])
    with pytest.raises(UnknownLogFormat, match="refusing"):
        OpenStackParser().parse(d)


def test_missing_files_are_reported(tmp_path):
    with pytest.raises(FileNotFoundError, match="logpulse fetch"):
        OpenStackParser().parse(tmp_path)


def test_contract_rejects_forward_record_pointer(tmp_path):
    out = parse(
        write_dataset(tmp_path, abnormal=[line(CMP, "2017-05-14 19:00:00.000", "INFO", "c", "[-] a")])
    )
    bad = out.events.with_columns(pl.lit(5, dtype=pl.Int64).alias("record_seq"))
    with pytest.raises(ContractViolation, match="record_seq"):
        validate_output(type(out)(events=bad, ground_truth=out.ground_truth, stats=out.stats))
