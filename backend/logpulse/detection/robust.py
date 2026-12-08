"""Robust baseline statistics (median / MAD) used by the timing detectors."""

from __future__ import annotations

import bisect
from dataclasses import dataclass

MAD_TO_SIGMA = 1.4826


@dataclass(frozen=True)
class RobustThreshold:
    n: int
    median: float
    scale: float
    threshold: float

    def z(self, value: float) -> float:
        return (value - self.median) / self.scale


def robust_threshold(
    sorted_values: list[float], z: float, rel_floor: float, abs_floor: float
) -> RobustThreshold:
    n = len(sorted_values)
    median = _median(sorted_values)
    mad = _median(sorted(abs(v - median) for v in sorted_values))
    scale = max(MAD_TO_SIGMA * mad, rel_floor * abs(median), abs_floor)
    return RobustThreshold(n=n, median=median, scale=scale, threshold=median + z * scale)


def _median(s: list[float]) -> float:
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2


class ExpandingBaseline:
    """Values that become visible at given times. Queries must come in non-decreasing time order and
    see only values that became visible strictly before the query time."""

    def __init__(self, items: list[tuple[object, float]], z: float, rel_floor: float, abs_floor: float):
        self._pending = sorted(items, key=lambda x: x[0])  # (visible_at, value)
        self._next = 0
        self._values: list[float] = []
        self._params = (z, rel_floor, abs_floor)
        self._cache: tuple[int, RobustThreshold] | None = None
        self._last_t: object = None

    def threshold_before(self, t: object) -> RobustThreshold | None:
        if self._last_t is not None and t < self._last_t:  # type: ignore[operator]
            raise ValueError("queries must be in time order")
        self._last_t = t
        while self._next < len(self._pending) and self._pending[self._next][0] < t:  # type: ignore[operator]
            bisect.insort(self._values, self._pending[self._next][1])
            self._next += 1
        if not self._values:
            return None
        if self._cache is None or self._cache[0] != len(self._values):
            self._cache = (len(self._values), robust_threshold(self._values, *self._params))
        return self._cache[1]


class StaticBaseline:
    """A fixed reference sample (protocol P2: fit on one segment)."""

    def __init__(self, values: list[float], z: float, rel_floor: float, abs_floor: float):
        self._t = robust_threshold(sorted(values), z, rel_floor, abs_floor) if values else None

    def threshold_before(self, t: object) -> RobustThreshold | None:  # noqa: ARG002
        return self._t
