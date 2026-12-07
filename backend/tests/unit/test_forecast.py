from dataclasses import replace
from datetime import datetime, timedelta

import numpy as np
import pytest

from logpulse.evaluation.prediction import window_scores
from logpulse.prediction.config import DEFAULT
from logpulse.prediction.forecast import HourGrid, precursors, rolling_forecast, severe_onsets, targets

T0 = datetime(2005, 6, 3)


def grid(n=500, every=12, seed=1, gaps=()):
    rng = np.random.default_rng(seed)
    counts = rng.poisson(4, size=(n, 4)).astype(np.int64)
    counts[:, 3] = 0
    errors = np.zeros(n, np.int64)
    for e in range(every, n - 2, every):
        counts[e - 1, 3] = 2  # precursor template T3 an hour before each onset
        errors[e : e + 2] = 3
    has = np.ones(n, bool)
    for g in gaps:
        has[g] = False
        counts[g] = 0
        errors[g] = 0
    return HourGrid(
        [T0 + timedelta(hours=h) for h in range(n)], ["T0", "T1", "T2", "T3"], counts, errors, has
    )


def test_onsets_merge_runs_separated_by_one_quiet_hour():
    g = grid(10, every=100)
    g.errors[:] = [0, 1, 0, 1, 0, 0, 1, 0, 0, 0]
    sev, onset = severe_onsets(g, DEFAULT)
    assert list(np.flatnonzero(onset)) == [1, 6]
    y = targets(onset, 1)
    assert list(y[:7]) == [1, 0, 0, 0, 0, 1, 0] and np.isnan(y[-1])


def test_models_only_train_on_outcomes_already_observed():
    out, fits = rolling_forecast(grid(), DEFAULT)
    assert fits > 5
    scored = [o for o in out if o.score is not None]
    assert scored and all(o.trained_through + DEFAULT.horizon_h <= o.origin for o in scored)
    assert all(o.issued_at == T0 + timedelta(hours=o.origin + 1) for o in out)


@pytest.mark.parametrize("cut", [200, 333, 480])
def test_forecasts_are_prefix_invariant(cut):
    g = grid(gaps=(50, 51, 300))
    full = {o.origin: (o.score, o.risk_index, o.warning) for o in rolling_forecast(g, DEFAULT)[0]}
    part = {o.origin: (o.score, o.risk_index, o.warning) for o in rolling_forecast(g.prefix(cut), DEFAULT)[0]}
    assert part == {k: v for k, v in full.items() if k < cut}


def test_no_forecast_in_gaps_or_before_enough_history():
    out, _ = rolling_forecast(grid(gaps=(300,)), DEFAULT)
    assert 300 not in {o.origin for o in out}
    assert all(o.score is None for o in out if o.origin < DEFAULT.min_train_origins)


def test_planted_precursor_is_learned_and_screened():
    out, _ = rolling_forecast(grid(), DEFAULT)
    warned = [o for o in out if o.warning]
    on_precursor = [o for o in warned if o.origin % 12 == 11]  # the hour holding the precursor
    scored_precursor_hours = [o for o in out if o.score is not None and o.origin % 12 == 11]
    assert len(on_precursor) >= 0.9 * len(warned)
    assert len(on_precursor) >= 0.9 * len(scored_precursor_hours)  # early ones may lack score history
    assert any(d[1] == "T3" for d in on_precursor[0].drivers)
    for _, tid, value, _ in on_precursor[0].drivers:  # raw line counts, not the model's log1p scale
        if tid:
            assert value >= 1 and abs(value - round(value)) < 1e-6
    pre = precursors(grid(), DEFAULT)
    assert pre[0]["template_id"] == "T3" and pre[0]["q"] < 0.001


def test_risk_index_is_a_percentile_of_earlier_scores():
    out, _ = rolling_forecast(grid(), replace(DEFAULT, min_score_history=5))
    scored = [o for o in out if o.score is not None]
    for k, o in enumerate(scored):
        earlier = [p.score for p in scored[:k]]
        if len(earlier) >= 5:
            assert o.risk_index == pytest.approx(
                100 * sum(e <= o.score for e in earlier) / len(earlier), abs=0.01
            )
        else:
            assert o.risk_index is None and not o.warning


def test_window_scores_hits_recall_and_lead():
    issued = [T0 + timedelta(hours=h) for h in range(10)]
    warn = [h in (2, 3, 7) for h in range(10)]
    events = [T0 + timedelta(hours=3, minutes=30), T0 + timedelta(hours=9, minutes=10)]
    s = window_scores("m", 90, "labels", "x", issued, warn, timedelta(hours=1), events, True)
    assert (s.precision.k, s.precision.n) == (1, 3) and (s.recall.k, s.recall.n) == (1, 2)
    assert s.median_lead_s == 1800.0 and s.base_rate == 0.2 and s.lift == pytest.approx(1.667, abs=1e-3)
