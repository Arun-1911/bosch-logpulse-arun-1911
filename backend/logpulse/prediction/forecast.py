"""Rolling-origin forecasting on an hourly grid (pure NumPy / scikit-learn, no database).

Target (label-free): a *severe-activity onset* - the first hour of a run of hours with ERROR/CRITICAL
lines - within the next ``horizon_h`` hours. A forecast is issued at the end of hour ``s`` using hours
``<= s`` only. A model used at origin ``s`` was trained on origins ``o`` with ``o + horizon_h <= s``,
i.e. whose outcome was already observed when the model was fitted.
"""

from __future__ import annotations

from bisect import bisect_right, insort
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from logpulse.detection.windows import WindowMatrix
from logpulse.prediction.config import PredictionConfig

BASE_FEATURES = (
    "errors_now",
    "errors_lookback",
    "severe_now",
    "hours_since_severe",
    "new_templates",
    "has_data",
)


@dataclass(frozen=True)
class HourGrid:
    hours: list[datetime]
    templates: list[str]
    counts: np.ndarray  # hours x templates (0 where no data)
    errors: np.ndarray
    has_data: np.ndarray  # bool

    @classmethod
    def from_windows(cls, w: WindowMatrix) -> HourGrid:
        if not w.bins:
            return cls(
                [],
                w.templates,
                np.zeros((0, len(w.templates)), np.int64),
                np.zeros(0, np.int64),
                np.zeros(0, bool),
            )
        step = timedelta(seconds=w.bin_seconds)
        n = int((w.bins[-1] - w.bins[0]) / step) + 1
        hours = [w.bins[0] + i * step for i in range(n)]
        idx = [int((b - w.bins[0]) / step) for b in w.bins]
        counts = np.zeros((n, len(w.templates)), np.int64)
        errors = np.zeros(n, np.int64)
        has = np.zeros(n, bool)
        counts[idx] = w.counts
        errors[idx] = w.errors
        has[idx] = True
        return cls(hours, w.templates, counts, errors, has)

    def prefix(self, n: int) -> HourGrid:
        return HourGrid(self.hours[:n], self.templates, self.counts[:n], self.errors[:n], self.has_data[:n])


def severe_onsets(g: HourGrid, cfg: PredictionConfig) -> tuple[np.ndarray, np.ndarray]:
    """Severe hours and episode onsets. Whether hour h is an onset depends only on hours <= h."""
    severe = g.has_data & (g.errors >= cfg.severe_min_lines)
    onset = np.zeros(len(severe), bool)
    last = None
    for h in np.flatnonzero(severe):
        if last is None or h - last > cfg.episode_gap_h + 1:
            onset[h] = True
        last = h
    return severe, onset


def targets(onset: np.ndarray, horizon: int) -> np.ndarray:
    """y[s] = an onset in hours s+1 .. s+horizon (NaN where that window runs past the data)."""
    n = len(onset)
    y = np.full(n, np.nan)
    c = np.concatenate([[0], np.cumsum(onset)])
    s = np.arange(n - horizon)
    y[: n - horizon] = (c[s + horizon + 1] - c[s + 1]) > 0
    return y


@dataclass
class Features:
    names: list[str]
    template_ids: list[str | None]
    x: np.ndarray
    log_scaled: np.ndarray  # per column: the model sees log1p(raw); drivers report the raw value

    def raw(self, row: int, col: int) -> float:
        v = float(self.x[row, col])
        return float(np.expm1(v)) if self.log_scaled[col] else v


def features(
    g: HourGrid, severe: np.ndarray, top: np.ndarray, origins: np.ndarray, cfg: PredictionConfig
) -> Features:
    lb = cfg.lookback_h
    cs = np.vstack([np.zeros((1, len(top)), np.int64), np.cumsum(g.counts[:, top], axis=0)])
    ce = np.concatenate([[0], np.cumsum(g.errors)])
    lo = np.maximum(origins + 1 - lb, 0)
    now = g.counts[origins][:, top]
    look = cs[origins + 1] - cs[lo]
    last_sev = np.maximum.accumulate(np.where(severe, np.arange(len(severe)), -1))
    since = np.where(last_sev[origins] >= 0, origins - last_sev[origins], 720)
    first_seen = np.where(
        g.counts.any(axis=0), (g.counts > 0).argmax(axis=0), len(g.hours) + 1
    )  # first appearance
    fs_sorted = np.sort(first_seen)
    new = np.searchsorted(fs_sorted, origins, side="right") - np.searchsorted(
        fs_sorted, origins - lb, side="right"
    )
    x = np.column_stack(
        [
            np.log1p(now),
            np.log1p(look),
            np.log1p(g.errors[origins]),
            np.log1p(ce[origins + 1] - ce[lo]),
            severe[origins].astype(float),
            np.log1p(np.minimum(since, 720)),
            new,
            g.has_data[origins].astype(float),
        ]
    )
    tids = [g.templates[j] for j in top]
    names = [f"{t} now" for t in tids] + [f"{t} last {lb}h" for t in tids] + list(BASE_FEATURES)
    logged = np.array([True] * (2 * len(tids)) + [True, True, False, True, False, False])
    assert len(logged) == x.shape[1]
    return Features(names, tids + tids + [None] * len(BASE_FEATURES), x.astype(float), logged)


@dataclass
class Scored:
    origin: int
    issued_at: datetime
    score: float | None
    risk_index: float | None
    warning: bool
    trained_through: int | None  # last training origin; its outcome ended at trained_through + horizon
    drivers: list[tuple[str, str | None, float, float]] = field(default_factory=list)


def rolling_forecast(g: HourGrid, cfg: PredictionConfig) -> tuple[list[Scored], int]:
    """Forecast at every hour with data. Returns the forecasts and the number of model fits."""
    severe, onset = severe_onsets(g, cfg)
    y = targets(onset, cfg.horizon_h)
    origins = np.flatnonzero(g.has_data)
    step = g.hours[1] - g.hours[0] if len(g.hours) > 1 else timedelta(hours=1)
    raw: dict[int, tuple[float, int, list]] = {}
    fits = 0
    pos = 0
    while pos < len(origins):
        s = int(origins[pos])
        train = origins[(origins + cfg.horizon_h <= s) & ~np.isnan(y[origins])]
        if len(train) < cfg.min_train_origins or np.nansum(y[train]) < cfg.min_train_positives:
            pos += 1
            continue
        totals = g.counts[: s + 1].sum(axis=0)
        top = np.argsort(-totals, kind="stable")[: cfg.top_templates]
        top = top[totals[top] > 0]
        f = features(g, severe, top, train, cfg)
        scaler = StandardScaler().fit(f.x)
        model = LogisticRegression(C=cfg.regularisation_c, class_weight="balanced", max_iter=2000)
        model.fit(scaler.transform(f.x), y[train].astype(int))
        through = int(train.max())
        assert through + cfg.horizon_h <= s, "training outcome not yet observed"
        fits += 1
        end = np.searchsorted(origins, s + cfg.retrain_every_h)
        batch = origins[pos:end]
        fb = features(g, severe, top, batch, cfg)
        z = scaler.transform(fb.x)
        scores = model.decision_function(z)
        contrib = z * model.coef_[0]
        for k, o in enumerate(batch):
            order = np.argsort(-contrib[k])[:3]
            drivers = [
                (fb.names[i], fb.template_ids[i], round(fb.raw(k, i), 4), round(float(contrib[k, i]), 4))
                for i in order
                if contrib[k, i] > 0
            ]
            raw[int(o)] = (round(float(scores[k]), 4), through, drivers)
        pos = end
    out: list[Scored] = []
    history: list[float] = []
    for o in origins:
        issued = g.hours[o] + step
        if int(o) not in raw:
            out.append(Scored(int(o), issued, None, None, False, None))
            continue
        score, through, drivers = raw[int(o)]
        risk = None
        if len(history) >= cfg.min_score_history:
            risk = round(100.0 * bisect_right(history, score) / len(history), 2)
        warn = risk is not None and risk >= cfg.warning_risk_index
        out.append(Scored(int(o), issued, score, risk, warn, through, drivers))
        insort(history, score)
    return out, fits


def precursors(g: HourGrid, cfg: PredictionConfig) -> list[dict]:
    """Retrospective screen: templates seen in a quiet hour that is followed by a severe onset more often
    than other quiet hours are (one-sided Fisher exact test, Benjamini-Hochberg)."""
    severe, onset = severe_onsets(g, cfg)
    y = targets(onset, cfg.horizon_h)
    quiet = np.flatnonzero(g.has_data & ~severe & ~np.isnan(y))
    if len(quiet) == 0:
        return []
    yq = y[quiet].astype(bool)
    present = g.counts[quiet] > 0
    rows = []
    n1 = int(yq.sum())
    n = len(quiet)
    for j, tid in enumerate(g.templates):
        p = present[:, j]
        a = int((p & yq).sum())
        b = int(p.sum()) - a
        if a < cfg.precursor_min_followed:
            continue
        c, d = n1 - a, (n - n1) - b
        pval = stats.fisher_exact([[a, b], [c, d]], alternative="greater").pvalue
        rest = c / (c + d) if c + d else 0.0
        rr = (a / (a + b)) / rest if rest > 0 else float("inf")
        rows.append({"j": j, "template_id": tid, "present": a + b, "followed": a, "rr": rr, "p": float(pval)})
    if not rows:
        return []
    ps = np.array([r["p"] for r in rows])
    order = np.argsort(ps)
    q = np.empty(len(ps))
    prev = 1.0
    for rank, i in reversed(list(enumerate(order, start=1))):
        prev = min(prev, ps[i] * len(ps) / rank)
        q[i] = prev
    for r, qv in zip(rows, q, strict=True):
        r["q"] = float(qv)
        r["examples"] = [g.hours[quiet[k]] for k in np.flatnonzero(present[:, r["j"]] & yq)[:3]]
    keep = [r for r in rows if r["q"] <= cfg.precursor_max_q and r["rr"] > 1]
    keep.sort(key=lambda r: (-r["rr"], r["q"]))
    return keep[: cfg.precursor_top]
