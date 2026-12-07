"""Template grouping metrics used in log-parsing benchmarks.

* Grouping accuracy (GA, Zhu et al., ICSE-SEIP 2019): a line counts as correct when the set of lines
  sharing its predicted template is exactly the set sharing its reference template.
* F1 grouping accuracy (FGA, Jiang et al., ICSE 2024 / LogHub-2.0): precision and recall over
  templates, where a predicted template is correct if its line set equals a reference template's.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Hashable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class GroupingScores:
    lines: int
    reference_groups: int
    predicted_groups: int
    correct_groups: int
    correct_lines: int

    @property
    def ga(self) -> float:
        return self.correct_lines / self.lines if self.lines else 0.0

    @property
    def fga(self) -> float:
        if not self.correct_groups:
            return 0.0
        p = self.correct_groups / self.predicted_groups
        r = self.correct_groups / self.reference_groups
        return 2 * p * r / (p + r)


def _groups(labels: Sequence[Hashable]) -> dict[Hashable, frozenset[int]]:
    g: dict[Hashable, set[int]] = defaultdict(set)
    for i, label in enumerate(labels):
        g[label].add(i)
    return {k: frozenset(v) for k, v in g.items()}


def grouping_scores(reference: Sequence[Hashable], predicted: Sequence[Hashable]) -> GroupingScores:
    if len(reference) != len(predicted):
        raise ValueError("reference and predicted must have the same length")
    ref = set(_groups(reference).values())
    pred = set(_groups(predicted).values())
    correct = ref & pred
    return GroupingScores(
        lines=len(reference),
        reference_groups=len(ref),
        predicted_groups=len(pred),
        correct_groups=len(correct),
        correct_lines=sum(len(s) for s in correct),
    )
