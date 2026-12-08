import csv
import hashlib
import pathlib

import httpx
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

import logpulse
from logpulse.analytics.pipeline import analyse_dataset
from logpulse.api.app import create_app
from logpulse.cli import app as cli
from logpulse.config import get_settings
from logpulse.datasets import annotations
from logpulse.datasets.annotations import AnnotationFile, annotation_path, fetch_annotations
from logpulse.datasets.fetch import FetchError
from logpulse.evaluation.templates import evaluate_templates
from logpulse.ingest.pipeline import ingest_dataset
from logpulse.storage import db

pytestmark = pytest.mark.integration
NODE = "R02-M1-N0-C:J12-U11"


def bgl_line(day: int, hour: int, sec: int, level: str, msg: str, label: str = "-") -> str:
    ts = f"2005-06-{day:02d}-{hour:02d}.00.{sec:02d}.000000"
    return f"{label} 1117838570 2005.06.{day:02d} {NODE} {ts} {NODE} RAS KERNEL {level} {msg}"


# Three event types over two days with a long gap; one alert label that must never reach analytics.
LINES = (
    [bgl_line(3, 10, s, "INFO", f"{s} ddr errors(s) detected and corrected on rank 0") for s in range(6)]
    + [bgl_line(3, 11, s, "FATAL", f"data TLB error interrupt at 0x{s:04x}", "KERNDTLB") for s in range(3)]
    + [bgl_line(5, 9, s, "INFO", "generating core.4123") for s in range(2)]
)
CONTENT = [line.split(" KERNEL ", 1)[1].split(" ", 1)[1] for line in LINES]
REFERENCE = ["E1"] * 6 + ["E2"] * 3 + ["E3"] * 2


@pytest.fixture
def analysed(settings):
    raw = settings.raw_dir / "bgl"
    raw.mkdir(parents=True)
    (raw / "BGL.log").write_text("\n".join(LINES) + "\n", encoding="utf-8")
    ingest_dataset("bgl", settings)
    analyse_dataset("bgl", settings)
    return settings


def write_annotations(settings, reference=REFERENCE):
    for a in annotations.annotation_files("bgl"):
        path = annotation_path(a, settings)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["LineId", "Time", "Content", "EventId", "EventTemplate"])
            for i, (line, content, ref) in enumerate(zip(LINES, CONTENT, reference, strict=True), 1):
                w.writerow([i, line.split()[4], content, ref, f"template {ref}"])


def test_templates_are_stored_per_event(analysed):
    with db.session(analysed.db_path, read_only=True) as con:
        assert con.execute("SELECT count(*) FROM event_templates").fetchall()[0][0] == len(LINES)
        rows = con.execute("SELECT template, event_count FROM templates ORDER BY event_count DESC").fetchall()
    assert [n for _, n in rows] == [6, 3, 2]
    assert rows[0][0] == "<*> ddr errors(s) detected and corrected on rank <*>"
    assert rows[2][0] == "generating <*>"


def test_overview_reports_gaps_and_never_uses_labels(analysed):
    with db.session(analysed.db_path, read_only=True) as con:
        ov = db.get_artifact(con, "bgl", "overview", logpulse.domain.DatasetOverview)
    assert ov.events == len(LINES) and ov.template_count == 3
    assert ov.levels.items[0].value == "INFO"
    assert ov.active_bins == 3 and ov.total_bins > 40
    assert ov.largest_gaps[0].seconds > 86400
    assert any("collection gaps" in n for n in ov.notes)
    assert ov.sessions == []  # BGL has no session keys
    assert "KERNDTLB" not in ov.model_dump_json()


def test_reingest_clears_derived_tables(analysed):
    ingest_dataset("bgl", analysed)
    with db.session(analysed.db_path, read_only=True) as con:
        for table in db.DERIVED_TABLES:
            assert con.execute(f"SELECT count(*) FROM {table}").fetchall()[0][0] == 0, table


def test_api_serves_analytics(analysed):
    c = TestClient(create_app(analysed))
    assert c.get("/api/datasets/bgl/overview").json()["template_count"] == 3
    vol = c.get("/api/datasets/bgl/volume").json()
    assert vol["bin_seconds"] == 3600 and len(vol["points"]) == 3
    assert vol["points"][1]["counts"] == {"CRITICAL": 3}
    page = c.get("/api/datasets/bgl/templates", params={"limit": 2}).json()
    assert page["total"] == 3 and [t["event_count"] for t in page["items"]] == [6, 3]
    assert (
        c.get("/api/datasets/bgl/templates", params={"sort": "rarity"}).json()["items"][0]["event_count"] == 2
    )
    found = c.get("/api/datasets/bgl/templates", params={"q": "TLB"}).json()
    assert found["total"] == 1
    tid = found["items"][0]["template_id"]
    detail = c.get(f"/api/datasets/bgl/templates/{tid}", params={"samples": 2}).json()
    assert [s["line_no"] for s in detail["samples"]] == [7, 8]
    assert detail["evidence"][0] == {"kind": "event", "ref": "6", "note": "BGL.log:7"}
    assert c.get("/api/datasets/bgl/template-run").json()["events_mined"] == len(LINES)
    assert c.get("/api/datasets/bgl/templates/T999").status_code == 404
    assert c.get("/api/datasets/bgl/templates", params={"limit": 501}).status_code == 422
    assert c.get("/api/datasets/bgl/templates", params={"sort": "random"}).status_code == 422


def test_api_reports_missing_analysis(settings):
    c = TestClient(create_app(settings))
    assert c.get("/api/datasets/bgl/overview").status_code == 503  # no database yet
    with db.session(settings.db_path) as con:
        db.init_schema(con)
    r = c.get("/api/datasets/bgl/overview")
    assert r.status_code == 404 and "logpulse analyse bgl" in r.json()["detail"]
    assert c.get("/api/datasets/bgl/templates").status_code == 404
    assert c.get("/api/datasets/nope/overview").status_code == 404
    assert "fetch-annotations" in c.get("/api/datasets/bgl/evaluation/templates").json()["detail"]


def test_template_evaluation_end_to_end(analysed):
    with pytest.raises(FileNotFoundError, match="fetch-annotations"):
        evaluate_templates("bgl", analysed)
    write_annotations(analysed)
    ev = evaluate_templates("bgl", analysed)
    assert ev.matched_lines == ev.annotated_lines == len(LINES)
    assert {(r.variant, r.mode) for r in ev.results} == {
        ("loghub", "isolated"),
        ("loghub", "in_situ"),
        ("corrected", "isolated"),
        ("corrected", "in_situ"),
    }
    assert all(r.ga == 1.0 and r.fga == 1.0 for r in ev.results)
    assert ev.errors == []
    body = TestClient(create_app(analysed)).get("/api/datasets/bgl/evaluation/templates").json()
    assert body["matched_lines"] == len(LINES)


def test_template_evaluation_reports_merges(analysed):
    write_annotations(analysed, ["E1"] * 3 + ["E9"] * 3 + ["E2"] * 3 + ["E3"] * 2)
    ev = evaluate_templates("bgl", analysed)
    in_situ = next(r for r in ev.results if r.variant == "corrected" and r.mode == "in_situ")
    assert in_situ.ga == round(5 / 11, 4)  # stored rounded to 4 decimals
    assert ev.errors[0].kind == "merged" and ev.errors[0].lines == 6


def test_fetch_annotations_verifies_md5(settings, monkeypatch):
    body = b"LineId,Time,Content,EventId,EventTemplate\n"
    good = AnnotationFile(
        "bgl", "loghub", "https://example.test/a.csv", hashlib.md5(body).hexdigest(), len(body)
    )
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, content=body)))
    monkeypatch.setattr(annotations, "ANNOTATIONS", (good,))
    out = fetch_annotations("bgl", settings, client=client)
    assert (out / "loghub_2k_structured.csv").read_bytes() == body
    assert (out / "PROVENANCE.json").is_file()
    bad = AnnotationFile("openstack", "loghub", "https://example.test/b.csv", "0" * 32, len(body))
    monkeypatch.setattr(annotations, "ANNOTATIONS", (bad,))
    with pytest.raises(FetchError, match="MD5 mismatch"):
        fetch_annotations("openstack", settings, client=client)


def test_cli_analyse_and_evaluate(settings, monkeypatch):
    monkeypatch.setenv("LOGPULSE_DATA_DIR", str(settings.data_dir))
    get_settings.cache_clear()
    try:
        runner = CliRunner()
        assert runner.invoke(cli, ["analyse", "bgl"]).exit_code == 1  # nothing ingested
        raw = settings.raw_dir / "bgl"
        raw.mkdir(parents=True)
        (raw / "BGL.log").write_text("\n".join(LINES) + "\n", encoding="utf-8")
        assert runner.invoke(cli, ["ingest", "bgl"]).exit_code == 0
        r = runner.invoke(cli, ["analyse", "bgl"])
        assert r.exit_code == 0, r.output
        assert "11 events -> 3 templates" in r.output
        r = runner.invoke(cli, ["evaluate-templates", "bgl"])
        assert r.exit_code == 1 and "fetch-annotations" in r.output
        write_annotations(settings)
        r = runner.invoke(cli, ["evaluate-templates", "bgl"])
        assert r.exit_code == 0 and "GA 1.000" in r.output
        assert runner.invoke(cli, ["analyse", "hdfs"]).exit_code == 1
    finally:
        get_settings.cache_clear()


def test_analysis_code_never_reads_labels():
    """Leakage guard: only logpulse.evaluation, ingest and storage may mention ground truth."""
    root = pathlib.Path(logpulse.__file__).parent
    for package in (
        "templates",
        "analytics",
        "detection",
        "correlation",
        "prediction",
        "rca",
        "recommend",
        "advisor",
        "api",
    ):
        for path in (root / package).rglob("*.py"):
            assert "ground_truth" not in path.read_text(encoding="utf-8"), path
