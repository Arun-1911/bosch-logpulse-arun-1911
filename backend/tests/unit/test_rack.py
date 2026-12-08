"""BGL per-rack detector (ported from Meghna Mandawra's Agent 2): planted cases, causality, label boundary."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from logpulse.detection import rack as rk
from logpulse.detection.config import RACK_DEFAULT

T0 = datetime(2005, 6, 1)
DAYS = 20
BAD_AT = T0 + timedelta(days=17, hours=10)  # after the 70 % calibration split (day 14)
SPIKE_AT = T0 + timedelta(days=16, hours=10)


def _logs(plant_bad: bool = True) -> pl.DataFrame:
    """Three quiet racks: 3 info lines per 5 minutes, one routine error per hour. Planted: a burst of a
    never-seen error template on R01, and a pure volume spike of the usual info line on R02."""
    rows: list[tuple[datetime, str, str, bool]] = []
    step = timedelta(minutes=5)
    for i in range(DAYS * 288):
        t = T0 + i * step
        for rack in ("R00", "R01", "R02"):
            rows += [(t + timedelta(seconds=s), rack, "T_info", False) for s in (10, 70, 130)]
            if i % 12 == 0:
                rows.append((t + timedelta(seconds=200), rack, "T_routine", True))
    if plant_bad:
        rows += [(BAD_AT + timedelta(seconds=s), "R01", "T_bad", True) for s in range(30)]
    rows += [(SPIKE_AT + timedelta(seconds=s), "R02", "T_info", False) for s in range(240)]
    rows.sort(key=lambda r: r[0])
    return pl.DataFrame(
        {
            "ts": [r[0] for r in rows],
            "seq": list(range(len(rows))),
            "rack": [r[1] for r in rows],
            "template_id": [r[2] for r in rows],
            "is_error": [r[3] for r in rows],
        },
        schema_overrides={"ts": pl.Datetime("us")},
    )


@pytest.fixture(scope="module")
def result() -> tuple[pl.DataFrame, rk.RackResult]:
    logs = _logs()
    return logs, rk.detect_racks(logs)


def test_routine_error_template_is_harmless_without_labels(result):
    _, res = result
    assert res.harmless == ["T_routine"]


def test_planted_burst_raises_one_serious_alert_on_its_rack(result):
    _, res = result
    after = res.events.filter(pl.col("alert_time") >= res.split)
    assert after["rack"].to_list() == ["R01"]
    e = after.row(0, named=True)
    assert e["level"] == "serious"
    assert e["start"] == BAD_AT.replace(minute=BAD_AT.minute // 5 * 5)
    assert e["alert_time"] == e["start"] + timedelta(minutes=RACK_DEFAULT.window_min)
    assert e["score"] >= res.z_hard


def test_pure_volume_spike_is_not_an_alert(result):
    _, res = result
    assert res.events.filter(pl.col("rack") == "R02").is_empty()


def test_evidence_lines_are_the_planted_lines(result):
    logs, res = result
    after = res.events.filter(pl.col("alert_time") >= res.split)
    lines = rk.evidence_lines(logs, after, res.harmless, per_event=5)
    (ev,) = lines.values()
    assert {t for _, t in ev} == {"T_bad"} and len(ev) == 5


def test_nothing_fires_without_the_planted_burst():
    res = rk.detect_racks(_logs(plant_bad=False))
    assert res.events.filter(pl.col("alert_time") >= res.split).is_empty()


def test_robust_z_uses_only_earlier_windows():
    """Appending later data must not change the z of any earlier window (past-only baselines)."""
    logs = _logs()

    def z(lg: pl.DataFrame) -> pl.DataFrame:
        grid = rk.add_rare_templates(rk.prepare(rk.build_windows(lg)), lg)
        return rk.robust_z(rk.add_suspicious_errors(grid, lg, ["T_routine"]))

    full = z(logs)
    part = z(logs.filter(pl.col("ts") < BAD_AT - timedelta(days=1)))
    cols = ["rack", "ts", *(f"z_{c}" for c in ("error_ratio", *rk.SIGNALS, "log_total"))]
    joined = part.select(cols).join(full.select(cols), on=["rack", "ts"], suffix="_full")
    assert joined.height == part.height
    for c in cols[2:]:
        assert (joined[c].fill_null(0.0) - joined[f"{c}_full"].fill_null(0.0)).abs().max() < 1e-9


ANALYSIS_PACKAGES = (
    "analytics",
    "templates",
    "detection",
    "correlation",
    "prediction",
    "rca",
    "recommend",
    "risk",
    "recovery",
)


@pytest.mark.parametrize("package", [*ANALYSIS_PACKAGES, "advisor", "api", "agents"])
def test_labels_are_read_only_in_evaluation(package):
    """Only logpulse/evaluation may name the ground_truth table (ingest writes it, storage defines it)."""
    root = Path(rk.__file__).parents[1] / package
    for f in root.rglob("*.py"):
        assert "ground_truth" not in f.read_text(encoding="utf-8"), f


@pytest.mark.parametrize("package", ANALYSIS_PACKAGES)
def test_analysis_code_does_not_import_evaluation(package):
    root = Path(rk.__file__).parents[1] / package
    for f in root.rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert "from logpulse.evaluation" not in text and "import logpulse.evaluation" not in text, f
