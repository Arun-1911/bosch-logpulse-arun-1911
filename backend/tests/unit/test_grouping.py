import pytest

from logpulse.evaluation.grouping import grouping_scores


def test_perfect_grouping_ignores_label_names():
    s = grouping_scores(["a", "a", "b"], ["T9", "T9", "T1"])
    assert (s.ga, s.fga) == (1.0, 1.0)


def test_merged_groups_count_every_affected_line_as_wrong():
    # reference: {0,1} {2} {3}; predicted merges 2 and 3
    s = grouping_scores(["a", "a", "b", "c"], ["x", "x", "y", "y"])
    assert s.correct_lines == 2 and s.ga == 0.5
    assert (s.reference_groups, s.predicted_groups, s.correct_groups) == (3, 2, 1)
    p, r = 1 / 2, 1 / 3
    assert s.fga == pytest.approx(2 * p * r / (p + r))


def test_split_group_is_wrong_even_if_most_lines_agree():
    s = grouping_scores(["a", "a", "a"], ["x", "x", "y"])
    assert s.ga == 0.0 and s.fga == 0.0


def test_length_mismatch_is_rejected():
    with pytest.raises(ValueError):
        grouping_scores(["a"], [])
