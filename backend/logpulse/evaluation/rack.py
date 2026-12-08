"""Scores the BGL per-rack detector (ported from Meghna Mandawra's BoschHack evaluation). Reads labels.

Two views, on the test period only (after the detector's training split):
- windows: a rack x 5-minute window is anomalous when it holds at least one alert-tagged line;
- strict failure moments: alert lines on one rack less than 30 min apart form a failure episode; episodes
  starting within 10 min of each other form one failure moment. An alert counts for an episode only on the
  same rack, from 60 min before its start until 5 min after its end.
Baselines: any error line in the window, and the same alerts moved to random times.
Comparison: the same detector with her label-trained harmless list (built here, from training labels only),
so the cost of keeping labels out of the detector is visible.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import duckdb
import numpy as np
import polars as pl

from logpulse.detection import rack as rk
from logpulse.detection.config import RACK_DEFAULT, RackConfig
from logpulse.domain.models import RackEvaluation, RackScore
from logpulse.storage import db

HOLDOUT_START = datetime(2005, 12, 21)  # her sealed period; already opened once in her repo, so not fresh
EPISODE_GAP = timedelta(minutes=30)
MOMENT_GAP = timedelta(minutes=10)
LEAD = timedelta(minutes=60)
SLACK = timedelta(minutes=5)
LABEL_HARMLESS_MIN = 20
LABEL_HARMLESS_SHARE = 0.05


def alert_lines(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """seq and category of every alert-tagged BGL line."""
    return db.frame(
        con,
        """SELECT e.event_seq AS seq, g.category
           FROM ground_truth g JOIN events e
             ON e.dataset_id = g.dataset_id AND g.unit_id = e.source_file || ':' || e.line_no
           WHERE g.dataset_id = 'bgl'""",
    )


def label_logs(logs: pl.DataFrame, alerts: pl.DataFrame) -> pl.DataFrame:
    return logs.join(alerts.select("seq", pl.lit(True).alias("is_alert")), on="seq", how="left").with_columns(
        pl.col("is_alert").fill_null(False)
    )


def harmless_from_labels(labelled: pl.DataFrame, split: datetime) -> list[str]:
    """Her a2-0.5 rule: >= 20 training error lines, < 5 % of them alert-tagged. Comparison only."""
    t = (
        labelled.filter(pl.col("is_error") & (pl.col("ts") < split))
        .group_by("template_id")
        .agg(pl.len().alias("n"), pl.col("is_alert").mean().alias("share"))
        .filter((pl.col("n") >= LABEL_HARMLESS_MIN) & (pl.col("share") < LABEL_HARMLESS_SHARE))
    )
    return sorted(t["template_id"].to_list())


def episodes(labelled: pl.DataFrame) -> pl.DataFrame:
    """Alert lines on one rack less than 30 min apart form one failure episode."""
    a = labelled.filter(pl.col("is_alert") & (pl.col("rack") != "UNKNOWN")).sort("rack", "ts")
    return (
        a.with_columns(
            ((pl.col("rack") != pl.col("rack").shift()) | (pl.col("ts").diff() > EPISODE_GAP))
            .fill_null(True)
            .cum_sum()
            .alias("ep")
        )
        .group_by("ep")
        .agg(pl.col("ts").min().alias("start"), pl.col("ts").max().alias("end"), pl.col("rack").first())
        .sort("start")
    )


def _r(x: float | None, n: int = 3) -> float | None:
    return None if x is None else round(float(x), n)


def window_scores(res: rk.RackResult, labelled: pl.DataFrame, lo: datetime, hi: datetime) -> dict:
    """P/R/F1 per rack x window, for the detector and the any-error baseline."""
    pos = (
        labelled.filter(pl.col("is_alert"))
        .group_by("rack", pl.col("ts").dt.truncate("5m"))
        .agg(pl.len().alias("alerts"))
        .with_columns(pl.col("ts").cast(res.grid.schema["ts"]))
    )
    t = (
        res.grid.filter((pl.col("ts") >= lo) & (pl.col("ts") < hi))
        .join(pos, on=["rack", "ts"], how="left")
        .with_columns((pl.col("alerts").fill_null(0) > 0).alias("_y"))
    )
    y = t["_y"]
    out: dict = {"windows": t.height, "anomalous": int(y.sum()), "active": int((t["total"] > 0).sum())}
    for name, p in (("detector", t["flag"]), ("any_error_line", t["errors"] > 0)):
        tp, fp, fn = int((y & p).sum()), int((~y & p).sum()), int((y & ~p).sum())
        pr = tp / (tp + fp) if tp + fp else None
        rc = tp / (tp + fn) if tp + fn else None
        f1 = 2 * pr * rc / (pr + rc) if pr and rc else None
        out[name] = {"tp": tp, "fp": fp, "fn": fn, "precision": _r(pr), "recall": _r(rc), "f1": _r(f1)}
    out["random_precision"] = _r(out["anomalous"] / max(out["active"], 1))
    return out


def _ns(values: list[datetime]) -> np.ndarray:
    return np.array(values, dtype="datetime64[us]").astype(np.int64)


def strict_scores(events: pl.DataFrame, eps: pl.DataFrame, lo: datetime, hi: datetime, seed: int = 0) -> dict:
    """Strict rules: same rack, from 60 min before the start until 5 min after the end."""
    ev = events.filter((pl.col("alert_time") >= lo) & (pl.col("alert_time") < hi))
    all_s, all_e, all_r = (
        _ns(eps["start"].to_list()),
        _ns(eps["end"].to_list()),
        np.array(eps["rack"].to_list()),
    )
    test = eps.filter((pl.col("start") >= lo) & (pl.col("start") < hi))
    es, ee, er = _ns(test["start"].to_list()), _ns(test["end"].to_list()), np.array(test["rack"].to_list())
    us = 1_000_000
    lead, slack, gap = (
        int(LEAD.total_seconds()) * us,
        int(SLACK.total_seconds()) * us,
        int(MOMENT_GAP.total_seconds()) * us,
    )
    mom = np.cumsum(np.r_[True, np.diff(es) > gap]) - 1 if len(es) else np.zeros(0, int)
    n_m = int(mom.max() + 1) if len(es) else 0
    days = (hi - lo).total_seconds() / 86400
    by_rack = {r: np.nonzero(all_r == r)[0] for r in np.unique(all_r)}
    test_by_rack = {r: np.nonzero(er == r)[0] for r in np.unique(er)}

    def score(at: np.ndarray, ar: np.ndarray) -> dict:
        det, early = np.zeros(n_m, bool), np.zeros(n_m, bool)
        warn = np.full(n_m, -1.0)
        right = np.zeros(len(at), bool)
        for i, (t, r) in enumerate(zip(at, ar, strict=True)):
            k = by_rack.get(r, np.zeros(0, int))
            right[i] = np.any(
                ((all_s[k] > t) & (all_s[k] <= t + lead)) | ((all_s[k] <= t) & (all_e[k] >= t - slack))
            )
            j = test_by_rack.get(r, np.zeros(0, int))
            det[mom[j[(t >= es[j] - lead) & (t - slack <= ee[j])]]] = True
            for q in j[(t >= es[j] - lead) & (t < es[j])]:
                early[mom[q]] = True
                warn[mom[q]] = max(warn[mom[q]], (es[q] - t) / 60e6)
        moments = int(np.sum(np.r_[True, np.diff(np.sort(at)) > gap])) if len(at) else 0
        return {
            "alert_moments_per_day": _r(moments / days, 2),
            "detected": _r(det.mean()) if n_m else None,
            "warned_early": _r(early.mean()) if n_m else None,
            "alerts_right": _r(right.mean()) if len(at) else None,
            "median_warning_min": _r(float(np.median(warn[early])), 1) if early.any() else None,
        }

    at, ar = _ns(ev["alert_time"].to_list()), np.array(ev["rack"].to_list())
    out = {"failure_moments": n_m, "days": round(days, 1), "detector": score(at, ar)}
    rng = np.random.default_rng(seed)
    a, b = _ns([lo])[0], _ns([hi])[0]
    runs = [score(a + (at - a + rng.integers(1, b - a)) % (b - a), ar) for _ in range(20)]
    out["random_times"] = {
        k: _r(np.mean([r[k] for r in runs if r[k] is not None]))
        if any(r[k] is not None for r in runs)
        else None
        for k in runs[0]
    }
    return out


NOTES = (
    "Ported from Meghna Mandawra's BoschHack evaluation (window F1 and strict failure-moment scoring); "
    "template ids are LogPulse's own Drain3 ids, so her published numbers do not carry over.",
    "Every score is after the detector's calibration split (first 70 % of the span, unlabelled).",
    "holdout starts 2005-12-21, her sealed period. It was opened once in her repo, so it is not a fresh "
    "test here; dev_test is the part between the split and the hold-out.",
    "label_trained_harmless is a comparison only: the same detector, but its routine-template list comes "
    "from training-period labels (her a2-0.5 rule). The stored detector never reads labels.",
    "any_error_line flags every window with an error line; random_times moves the detector's alerts to "
    "random times in the period (20 draws, same racks) and averages.",
)


def _rows(period: str, method: str, uses_labels: bool, w: dict | None, st: dict) -> RackScore:
    return RackScore(
        period=period,
        method=method,
        uses_labels=uses_labels,
        tp=w and w["tp"],
        fp=w and w["fp"],
        fn=w and w["fn"],
        window_precision=w and w["precision"],
        window_recall=w and w["recall"],
        window_f1=w and w["f1"],
        alert_moments_per_day=st["alert_moments_per_day"],
        moments_detected=st["detected"],
        warned_early=st["warned_early"],
        alerts_right=st["alerts_right"],
        median_warning_min=st["median_warning_min"],
    )


def evaluate_racks(con: duckdb.DuckDBPyConnection, cfg: RackConfig = RACK_DEFAULT) -> RackEvaluation:
    logs = rk.load_rack_logs(con)
    labelled = label_logs(logs, alert_lines(con))
    free = rk.detect_racks(logs, cfg)
    trained = rk.detect_racks(logs, cfg, harmless=harmless_from_labels(labelled, free.split))
    eps = episodes(labelled)
    end = free.grid["ts"].max() + timedelta(minutes=cfg.window_min)
    cut = min(max(HOLDOUT_START, free.split), end)
    periods = {k: v for k, v in {"dev_test": (free.split, cut), "holdout": (cut, end)}.items() if v[0] < v[1]}
    scores: list[RackScore] = []
    moments, windows, anomalous = {}, {}, {}
    for name, (lo, hi) in periods.items():
        wf, wt = window_scores(free, labelled, lo, hi), window_scores(trained, labelled, lo, hi)
        sf, stt = strict_scores(free.events, eps, lo, hi), strict_scores(trained.events, eps, lo, hi)
        moments[name], windows[name], anomalous[name] = sf["failure_moments"], wf["windows"], wf["anomalous"]
        scores += [
            _rows(name, "rack_suspicious_errors", False, wf["detector"], sf["detector"]),
            _rows(name, "any_error_line", False, wf["any_error_line"], dict.fromkeys(sf["detector"])),
            _rows(name, "random_times", False, None, sf["random_times"]),
            _rows(name, "label_trained_harmless", True, wt["detector"], stt["detector"]),
        ]
    return RackEvaluation(
        dataset_id="bgl",
        generated_at=datetime.now(UTC),
        rack_config_hash=cfg.config_hash,
        split=free.split,
        periods={k: [lo, hi] for k, (lo, hi) in periods.items()},
        failure_moments=moments,
        rack_windows=windows,
        anomalous_windows=anomalous,
        harmless_templates={"label_free": len(free.harmless), "label_trained": len(trained.harmless)},
        scores=scores,
        notes=list(NOTES),
    )
