"""The narrative check (spec hardened-execution-sandbox, Phase 0 "Narrative check"): which numbers a model's narrative
states that its exploration's artifact does not contain."""
from __future__ import annotations

import re
from typing import Any

_NUMBER = re.compile(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?")


def _payload_numbers(value: Any) -> set[float]:
    if isinstance(value, bool):
        return set()
    if isinstance(value, int | float):
        return {round(float(value), 2)}
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return set().union(*(_payload_numbers(v) for v in value)) if value else set()
    return set()


def unverified_numbers(narrative: str, payload: Any) -> list[float]:
    """The narrative's numbers, in order, that no number in `payload` equals after rounding both to 2 decimals.
    Thousands commas are removed (a trailing `%` is not part of the match); integers 1900-2100 count as years and
    are skipped."""
    known = _payload_numbers(payload)
    out = []
    for match in _NUMBER.finditer(narrative or ""):
        token = match.group().replace(",", "")
        n = float(token)
        if "." not in token and 1900 <= n <= 2100:
            continue
        if round(n, 2) not in known:
            out.append(n)
    return out
