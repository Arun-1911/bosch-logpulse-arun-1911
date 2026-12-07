from datetime import datetime, timedelta

import numpy as np
import pytest

from logpulse.detection.robust import ExpandingBaseline, robust_threshold
from logpulse.detection.windows import _tail_log10
from logpulse.evaluation.detection import rate, score_units


def test_robust_threshold_uses_median_and_mad():
    th = robust_threshold(sorted([10, 11, 12, 13, 100]), 3.5, 0.0, 0.0)
    assert th.median == 12 and th.scale == pytest.approx(1.4826)
    assert th.threshold == pytest.approx(12 + 3.5 * 1.4826)


def test_scale_floors_prevent_zero_width_thresholds():
    th = robust_threshold([2.0] * 20, 3.5, 0.05, 0.5)
    assert th.scale == 0.5 and th.threshold == pytest.approx(3.75)


def test_expanding_baseline_sees_only_strictly_earlier_values():
    t0 = datetime(2017, 5, 14)
    b = ExpandingBaseline([(t0 + timedelta(seconds=s), float(s)) for s in range(10)], 3.5, 0, 0)
    assert b.threshold_before(t0) is None
    assert b.threshold_before(t0 + timedelta(seconds=3)).n == 3
    with pytest.raises(ValueError):
        b.threshold_before(t0)


def test_clopper_pearson_matches_known_values():
    r = rate(4, 4)
    assert r.value == 1.0 and r.ci95.low == pytest.approx(0.3976, abs=1e-4) and r.ci95.high == 1.0
    assert rate(0, 4).ci95.high == pytest.approx(0.6024, abs=1e-4)
    assert rate(0, 0).value is None


def test_score_units_keeps_unlabelled_segments_unscored():
    s = score_units("P1", "d", "session", "n1", {"a", "b", "c"}, None, {"a"})
    assert s.precision is None and s.recall is None and s.alert_rate.k == 1
    s = score_units("P1", "d", "session", "ab", {"a", "b", "c"}, {"a", "b"}, {"a", "c"}, {"a": 5.0, "c": 9.0})
    assert (s.tp, s.fp, s.fn) == (1, 1, 1) and s.f1 == 0.5 and s.median_lead_s == 5.0


def test_tail_probability_poisson_and_overdispersed():
    x = np.array([10.0, 10.0])
    poisson = _tail_log10(x, np.array([2.0, 2.0]), np.array([2.0, 2.0]))
    nb = _tail_log10(x, np.array([2.0, 2.0]), np.array([2.0, 20.0]))
    assert poisson[0] == pytest.approx(poisson[1])
    assert nb[1] < nb[0]  # a bursty history makes the same count less surprising
