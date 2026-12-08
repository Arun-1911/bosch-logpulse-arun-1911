"""Hypothesis tests for root-cause analysis. Pure functions: no database access.

Every test compares the incident with data from *before* the incident (earlier analysis bins, or builds that
finished before the build in question), so a hypothesis never depends on what happened afterwards.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
from scipy import stats

from logpulse.detection.lifecycle import PHASES, BaselineFactory, Lifecycle
from logpulse.detection.windows import _tail_log10
from logpulse.domain.models import Hypothesis, Support
from logpulse.rca.config import RcaConfig

P_FLOOR = 1e-300


def score_of(p: float) -> float:
    return round(-math.log10(max(p, P_FLOOR)), 2)


def support_of(p: float, count: int | None, cfg: RcaConfig) -> Support:
    if p <= cfg.strong_p and (count is None or count >= cfg.strong_min_count):
        return "strong"
    if p <= cfg.moderate_p:
        return "moderate"
    if p <= cfg.max_adjusted_p:
        return "weak"
    return "not_supported"


def window_bins(bins: list[datetime], bin_s: int, start: datetime, end: datetime) -> tuple[int, int] | None:
    """Indices (inclusive) of the bins overlapping [start, end); None if there are none."""
    lo = bisect_right(bins, start - timedelta(seconds=bin_s))
    hi = bisect_left(bins, end if end > start else start + timedelta(microseconds=1)) - 1
    return (lo, hi) if hi >= lo else None


@dataclass(frozen=True)
class TemplateTest:
    template_id: str
    count: int
    expected: float
    p: float  # raw upper tail (negative binomial when overdispersed, else Poisson)
    p_adj: float  # Bonferroni over the templates tested in this incident
    new: bool  # never seen before the incident


def template_tests(
    counts: np.ndarray, templates: list[str], lo: int, hi: int, cfg: RcaConfig
) -> tuple[list[TemplateTest], int]:
    """Templates over-represented in bins lo..hi compared with their rate in bins before lo.

    Uses the burst detector's tail: negative binomial with the history's mean and variance when counts are
    overdispersed (they usually are), Poisson otherwise.

    Returns the tests that pass ``max_adjusted_p`` (most surprising first) and how many were tested.
    """
    if lo < cfg.min_history_bins:
        return [], 0
    history = counts[:lo].astype(float)
    observed = counts[lo : hi + 1].sum(axis=0)
    width = hi - lo + 1
    lam = np.maximum(history.mean(axis=0), cfg.expected_floor) * width
    var = np.maximum(history.var(axis=0) * width, lam)  # sum of `width` bins; never below Poisson
    tested = np.flatnonzero(observed >= cfg.min_count)
    if len(tested) == 0:
        return [], 0
    p = 10.0 ** -_tail_log10(observed[tested].astype(float), lam[tested], var[tested])
    p_adj = np.minimum(1.0, p * len(tested))
    out = [
        TemplateTest(
            template_id=templates[j],
            count=int(observed[j]),
            expected=round(float(lam[j]), 3),
            p=float(pv),
            p_adj=float(pa),
            new=bool(history[:, j].sum() == 0),
        )
        for j, pv, pa in zip(tested, p, p_adj, strict=True)
        if pa <= cfg.max_adjusted_p
    ]
    out.sort(key=lambda t: (t.p_adj, -t.count, t.template_id))
    return out, len(tested)


@dataclass(frozen=True)
class PhaseTest:
    instance: str
    phase: str
    start: datetime
    end: datetime | None
    observed_s: float
    median_s: float
    threshold_s: float
    z: float
    baseline_n: int

    @property
    def over(self) -> bool:
        return self.observed_s > self.threshold_s

    @property
    def p(self) -> float:
        """One-sided normal tail of the robust z: an approximation, used to rank and grade only."""
        return float(stats.norm.sf(self.z))


def phase_tests(
    lifecycles: list[Lifecycle], instances: set[str], factory: BaselineFactory, last_ts: datetime
) -> list[PhaseTest]:
    """Every phase of the given builds against phases of builds that finished before it started.

    Uses the detector's own causal baseline, so a phase is 'over' exactly when the detector would say so.
    """
    out = []
    for name, _, _ in PHASES:
        items = [(e, (e - s).total_seconds()) for lc in lifecycles for s, e in [lc.phase(name)] if s and e]
        baseline = factory(items)
        targets = sorted(
            (lc for lc in lifecycles if lc.instance in instances and lc.phase(name)[0] is not None),
            key=lambda lc: lc.phase(name)[0],
        )
        for lc in targets:
            s, e = lc.phase(name)
            th = baseline.threshold_before(s)
            if th is None:
                continue
            observed = (e - s).total_seconds() if e else (last_ts - s).total_seconds()
            out.append(
                PhaseTest(
                    lc.instance,
                    name,
                    s,
                    e,
                    round(observed, 3),
                    round(th.median, 3),
                    round(th.threshold, 3),
                    round(th.z(observed), 3),
                    th.n,
                )
            )
    return out


def concurrency(lifecycles: list[Lifecycle]) -> dict[str, int]:
    """For each build, how many other builds overlapped it (claim start to build end)."""
    spans = [(lc.instance, lc.start_ts, lc.end_ts) for lc in lifecycles if lc.end_ts is not None]
    if not spans:
        return {}
    start = np.array([s.timestamp() for _, s, _ in spans])
    end = np.array([e.timestamp() for _, _, e in spans])
    overlap = (start[:, None] < end[None, :]) & (end[:, None] > start[None, :])
    n = overlap.sum(axis=1) - 1
    return {inst: int(k) for (inst, _, _), k in zip(spans, n, strict=True)}


@dataclass(frozen=True)
class ContentionTest:
    instance: str
    concurrent: int
    baseline_median: float
    baseline_n: int
    p: float  # share of earlier builds with at least as many concurrent builds (+1 smoothing)


def contention_test(
    lifecycles: list[Lifecycle], conc: dict[str, int], instance: str
) -> ContentionTest | None:
    """Compare a build's concurrency with that of builds that finished before it started."""
    lc = next((x for x in lifecycles if x.instance == instance), None)
    if lc is None or instance not in conc:
        return None
    earlier = [conc[x.instance] for x in lifecycles if x.end_ts is not None and x.end_ts < lc.start_ts]
    if not earlier:
        return None
    c = conc[instance]
    p = (1 + sum(v >= c for v in earlier)) / (1 + len(earlier))
    return ContentionTest(instance, c, float(np.median(earlier)), len(earlier), p)


def rank(hypotheses: list[Hypothesis], cfg: RcaConfig) -> tuple[list[Hypothesis], list[Hypothesis]]:
    """Data quality first, then the BGL first-failure family, then by score.

    Returns (supported and ranked, considered)."""
    supported = [h for h in hypotheses if h.support != "not_supported"]
    considered = [h for h in hypotheses if h.support == "not_supported"]
    supported.sort(  # gaps first; ties (scores can saturate) go to the earliest signal
        key=lambda h: (
            h.kind != "collection_gap",
            h.kind != "first_failure",  # BGL rack incidents: the declared first-failure rule leads
            -(h.score or 0.0),
            h.first_seen or datetime.max,
            h.hypothesis_id,
        )
    )
    supported = supported[: cfg.max_hypotheses]
    total = sum(h.score or 0.0 for h in supported)
    timed = [
        h for h in supported if h.first_seen is not None and h.kind in ("unusual_template", "new_template")
    ]
    earliest = min(timed, key=lambda h: h.first_seen).hypothesis_id if len(timed) > 1 else None
    ranked = [
        h.model_copy(
            update={
                "rank": i,
                "weight": round((h.score or 0.0) / total, 3) if total and h.score is not None else None,
                "earliest": h.hypothesis_id == earliest,
            }
        )
        for i, h in enumerate(supported, start=1)
    ]
    considered.sort(key=lambda h: h.hypothesis_id)
    return ranked, considered
