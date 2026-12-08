"""Time-window detectors: template bursts and first-seen templates (both datasets).

Windows are the volume bins (OpenStack 60 s, BGL 1 h). Only *active* bins (with at least one event)
form the history: an empty bin is a collection gap, not a zero count.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import duckdb
import numpy as np
from scipy import stats

from logpulse.analytics.overview import bin_seconds_for
from logpulse.detection.config import DetectionConfig
from logpulse.storage import db

MAX_SCORE = 300.0  # -log10 p is capped where float precision runs out


@dataclass(frozen=True)
class WindowMatrix:
    bins: list[datetime]
    templates: list[str]
    counts: np.ndarray  # bins x templates
    errors: np.ndarray  # ERROR + CRITICAL lines per bin
    bin_seconds: int


@dataclass(frozen=True)
class WindowAlert:
    detector: str
    bin_index: int
    bin_start: datetime
    score: float
    threshold: float
    metrics: dict[str, float]
    templates: tuple[str, ...]
    reason: str


def load_windows(con: duckdb.DuckDBPyConnection, dataset_id: str) -> WindowMatrix:
    secs = bin_seconds_for(dataset_id)
    df = db.frame(
        con,
        f"""SELECT time_bucket(INTERVAL {secs} SECOND, e.ts) AS b, t.template_id AS tpl, count(*) AS n,
                   count(*) FILTER (WHERE e.level IN ('ERROR', 'CRITICAL')) AS err
            FROM events e JOIN event_templates t USING (dataset_id, event_seq)
            WHERE e.dataset_id = ? AND e.ts IS NOT NULL GROUP BY ALL""",
        [dataset_id],
    )
    bins = sorted(set(df["b"].to_list()))
    templates = sorted(set(df["tpl"].to_list()), key=lambda t: int(t[1:]) if t[1:].isdigit() else 0)
    bi = {b: i for i, b in enumerate(bins)}
    ti = {t: j for j, t in enumerate(templates)}
    counts = np.zeros((len(bins), len(templates)), dtype=np.int64)
    errors = np.zeros(len(bins), dtype=np.int64)
    for b, tpl, n, err in df.iter_rows():
        counts[bi[b], ti[tpl]] = n
        errors[bi[b]] += err
    return WindowMatrix(bins, templates, counts, errors, secs)


def _tail_log10(x: np.ndarray, mean: np.ndarray, var: np.ndarray) -> np.ndarray:
    """-log10 P(X >= x): negative binomial with this mean and variance, Poisson if not overdispersed."""
    out = np.zeros_like(mean, dtype=float)
    over = var > mean * (1 + 1e-9)
    if np.any(~over):
        out[~over] = -stats.poisson.logsf(x[~over] - 1, mean[~over]) / np.log(10)
    if np.any(over):
        r = mean[over] ** 2 / (var[over] - mean[over])
        p = r / (r + mean[over])
        out[over] = -stats.nbinom.logsf(x[over] - 1, r, p) / np.log(10)
    return np.minimum(out, MAX_SCORE)


def template_bursts(w: WindowMatrix, cfg: DetectionConfig, warmup: int) -> list[WindowAlert]:
    """Flag bins where some template's count is improbably high given all earlier active bins."""
    threshold = -np.log10(cfg.burst_p_value)
    c = w.counts.astype(float)
    cum = np.cumsum(c, axis=0) - c  # sums over earlier bins only
    cum2 = np.cumsum(c * c, axis=0) - c * c
    out = []
    for i in range(warmup, len(w.bins)):
        mean = cum[i] / i
        var = cum2[i] / i - mean**2
        x = w.counts[i]
        cand = (x >= cfg.burst_min_count) & (x > mean) & (mean > 0)
        if not cand.any():
            continue
        idx = np.flatnonzero(cand)
        scores = _tail_log10(x[idx].astype(float), mean[idx], var[idx])
        hit = scores >= threshold
        if not hit.any():
            continue
        order = idx[hit][np.argsort(-scores[hit])]
        top = order[:5]
        s = dict(zip(idx, scores, strict=True))
        out.append(
            WindowAlert(
                detector="template_burst",
                bin_index=i,
                bin_start=w.bins[i],
                score=round(float(s[top[0]]), 2),
                threshold=float(threshold),
                metrics={
                    "bursting_templates": int(hit.sum()),
                    "top_count": int(x[top[0]]),
                    "top_expected": round(float(mean[top[0]]), 3),
                    "history_bins": i,
                },
                templates=tuple(w.templates[j] for j in top),
                reason=", ".join(
                    f"{w.templates[j]}: {int(x[j])} lines vs {mean[j]:.2f} expected" for j in top[:3]
                ),
            )
        )
    return out


def new_templates(w: WindowMatrix, warmup: int) -> list[WindowAlert]:
    """Flag the bin where a template appears for the first time, after the warm-up."""
    present = w.counts > 0
    first = np.where(present.any(axis=0), present.argmax(axis=0), -1)
    by_bin: dict[int, list[int]] = {}
    for j, i in enumerate(first):
        if i >= warmup:
            by_bin.setdefault(int(i), []).append(j)
    return [
        WindowAlert(
            detector="new_template",
            bin_index=i,
            bin_start=w.bins[i],
            score=float(len(js)),
            threshold=1.0,
            metrics={"new_templates": len(js), "history_bins": i},
            templates=tuple(w.templates[j] for j in js),
            reason=f"{len(js)} template(s) seen for the first time after {i} active bins",
        )
        for i, js in sorted(by_bin.items())
    ]


def error_bins(w: WindowMatrix, warmup: int) -> list[WindowAlert]:
    """Baseline: any ERROR or CRITICAL line in the bin."""
    return [
        WindowAlert(
            detector="baseline_error_level",
            bin_index=i,
            bin_start=w.bins[i],
            score=float(w.errors[i]),
            threshold=1.0,
            metrics={"error_lines": int(w.errors[i])},
            templates=(),
            reason=f"{int(w.errors[i])} ERROR/CRITICAL lines",
        )
        for i in range(warmup, len(w.bins))
        if w.errors[i] > 0
    ]
