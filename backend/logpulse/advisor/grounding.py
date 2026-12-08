"""Checks every advisor answer against the tool results it was built from.

The checks test *grounding*, not correctness: every citation must be an id a tool returned for this
question, and every number in the text must appear in some tool result (allowing rounding, a
percentage form of a fraction and s -> min / h / day conversions). A failed check does not hide the
answer; it is flagged so the reader knows which parts are not backed by stored results.
"""

from __future__ import annotations

import re

from logpulse.domain.models import Citation, GroundingCheck

REFUSAL = "I can't answer that from the stored results"
CITE_RE = re.compile(r"\[([a-z_]+):([^\]\s]+)\]")
_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?")
# Atomic group: a number is matched whole or not at all (no backtracking to "22" inside "22.4").
# Not preceded by a word character or "X-" (ids such as T12, INC-0003, BGL-HW-1); ranges like
# 22.4-34.6 yield both ends.
_NUM = r"(?>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?)"
_NUM_RE = re.compile(rf"(?<![\w.:/])(?<![A-Za-z]-){_NUM}%?(?![\w:])")
_UNITS = (1.0, 100.0, 1 / 60, 1 / 3600, 1 / 86400)
TRIVIAL = {0.0, 1.0}


def is_refusal(text: str) -> bool:
    return REFUSAL.lower() in text.replace("’", "'").lower()[:300]


def cited_ids(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for kind, ref in CITE_RE.findall(text):
        seen.setdefault(f"{kind}:{ref}", None)
    return list(seen)


def _value(token: str) -> tuple[float, int | None]:
    """(value, decimals) of a number token; decimals None for scientific notation."""
    t = token.rstrip("%").replace(",", "")
    if "e" in t.lower():
        return float(t), None
    decimals = len(t.split(".")[1]) if "." in t else 0
    return float(t), decimals


def tool_numbers(outputs: list[str]) -> tuple[set[float], set[str]]:
    """All numbers and date strings that appear in the tool results."""
    numbers: set[float] = set()
    dates: set[str] = set()
    for text in outputs:
        for d in _DATE_RE.findall(text):
            norm = d.replace("T", " ")
            dates.add(norm)
            numbers.add(float(norm[:4]))  # a year on its own is supported by any date in that year
        for token in _NUM_RE.findall(_DATE_RE.sub(" ", text)):
            numbers.add(_value(token)[0])
    return numbers, dates


def _supported(token: str, numbers: set[float]) -> bool:
    value, decimals = _value(token)
    if value in TRIVIAL:
        return True
    for t in numbers:
        for unit in _UNITS:
            scaled = t * unit
            if decimals is None:
                if scaled and abs(scaled - value) <= 0.05 * abs(scaled):
                    return True
            elif round(scaled, decimals) == value:
                return True
    return False


def check(
    answer: str, citations: dict[str, Citation], outputs: list[str]
) -> tuple[GroundingCheck, list[Citation]]:
    ids = cited_ids(answer)
    valid = [citations[i] for i in ids if i in citations]
    invalid = [i for i in ids if i not in citations]
    numbers, dates = tool_numbers(outputs)
    prose = CITE_RE.sub(" ", answer)
    unsupported: list[str] = []
    for d in _DATE_RE.findall(prose):
        if d.replace("T", " ") not in dates and not any(x.startswith(d.replace("T", " ")) for x in dates):
            unsupported.append(d)
    for token in _NUM_RE.findall(_DATE_RE.sub(" ", prose)):
        if not _supported(token, numbers) and token not in unsupported:
            unsupported.append(token)
    refused = is_refusal(answer)
    uncited = not refused and not valid
    grounding = GroundingCheck(
        passed=not invalid and not unsupported and not uncited,
        cited=len(valid),
        invalid_citations=invalid,
        unsupported_numbers=unsupported,
        uncited=uncited,
    )
    return grounding, valid
