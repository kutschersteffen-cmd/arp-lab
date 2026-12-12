"""Claim checker: does the quoted page text contain the numbers a claim states? No model call, so it is exact and free."""

from __future__ import annotations

import math
import re

from arp.analyst.models import Claim, ClaimVerdict
from arp.normalise.locale import parse_number

# One separator at a time, so "12 34" is two numbers; a no-break or thin space is a thousands group.
# A hyphen right after a word character is a range ("2025-2030", "Scope 1-3"), not a minus sign.
_NUM_RE = re.compile(r"(?:(?<!\w)[(\-\u2212])?\d+(?:[.,\u00a0\u202f]\d+)*\)?")
# pdftotext writes thousands groups with a plain space ("14 210"); read it in addition to the two numbers it could be.
_SPACED_RE = re.compile(r"\d{1,3}(?: \d{3})+(?!\d)")

# A number counts as quoted only with the same unit ("3 GWh" is not "Note 3"). Without a unit, a number below 10 is too
# easily a footnote, a list item or a count of something else, so it is never supported; years and larger numbers still need
# to appear in the quote.
_MIN_BARE_NUMBER = 10
_MIN_YEAR, _MAX_YEAR = 1900, 2100
_UNIT_ALIASES = {
    **dict.fromkeys(("%", "percent", "prozent", "pct"), "%"),
    **dict.fromkeys(("eur", "euro", "euros", "\u20ac"), "eur"),
    **dict.fromkeys(("usd", "dollar", "dollars", "$"), "usd"),
    **dict.fromkeys(("gbp", "\u00a3"), "gbp"),
    **dict.fromkeys(("million", "mio", "mn"), "million"),
    **dict.fromkeys(("billion", "bn", "bln", "mrd", "milliarde", "milliarden"), "billion"),
    **dict.fromkeys(("thousand", "tsd"), "thousand"),
}
_CURRENCIES = {"eur", "usd", "gbp"}
_SCALES = {"million", "billion", "thousand"}
_STOP_WORDS = frozenset(re.findall(r"\w+", "a an and as at by for in is of on or per the to vs und oder von im der die das"))
_AFTER_RE = re.compile(r"\.?[ \u00a0]?(%|[^\W\d_][\w/]*|[\u20ac$\u00a3])")
_BEFORE_RE = re.compile(r"(?:^|[\s(])(EUR|USD|GBP|[\u20ac$\u00a3])\s?$", re.IGNORECASE)


def _occurrences(text: str) -> list[tuple[list[float], frozenset[str] | None]]:
    """Each number in the text with every value it can mean and its unit ("34 %" -> {"%"}, "EUR 5 million" -> {"eur", "million"})."""
    found = [(m.group(), m.start(), m.end()) for m in _NUM_RE.finditer(text)]
    found += [(m.group().replace(" ", "\u00a0"), m.start(), m.end()) for m in _SPACED_RE.finditer(text)]
    out = []
    for token, start, end in found:
        values = [v for mark in ("point", "comma") if (v := parse_number(token, mark)[0]) is not None]
        unit = None if _is_year(token) else _unit(text, start, end)
        out.append((list(dict.fromkeys(values)), unit))
    return out


def _is_year(token: str) -> bool:
    """A bare four-digit year is written without a unit on both sides ("In 2024 ..." and "During 2024, ...")."""
    return token.isdigit() and _MIN_YEAR <= int(token) <= _MAX_YEAR


def numbers_in(text: str) -> list[float]:
    """Every value the text can mean: "1.234" is 1.234 or 1234 until the language is known, so both count."""
    return list(dict.fromkeys(v for values, _ in _occurrences(text) for v in values))


def _unit(text: str, start: int, end: int) -> frozenset[str] | None:
    """The unit written with the number: the word after it, a scale word with its currency, or a currency before it."""
    after = _AFTER_RE.match(text, end)
    word = _UNIT_ALIASES.get(after.group(1).lower(), after.group(1).lower()) if after else None
    if word in _STOP_WORDS:
        word = None
    unit = {word} if word else set()
    if (
        word in _SCALES
        and (more := _AFTER_RE.match(text, after.end()))
        and _UNIT_ALIASES.get(more.group(1).lower()) in _CURRENCIES
    ):
        unit.add(_UNIT_ALIASES[more.group(1).lower()])
    if before := _BEFORE_RE.search(text[:start]):
        unit.add(_UNIT_ALIASES[before.group(1).lower()])
    return frozenset(unit) or None


def _claim_unit(claim: Claim, number: float) -> frozenset[str] | None:
    """The unit the claim's own text gives the number; None when it has none or does not write the number out."""
    for values, unit in _occurrences(claim.text):
        if any(math.isclose(number, v, rel_tol=1e-9) for v in values):
            return unit
    return None


def _unmatched(claim: Claim, quotes: list[str]) -> tuple[list[float], list[float]]:
    """(numbers missing from the quotes, small numbers that carry no unit and so cannot be told apart from a footnote)."""
    quoted = [occurrence for q in quotes for occurrence in _occurrences(q)]
    missing, bare = [], []
    for n in claim.numbers:
        unit = _claim_unit(claim, n)
        if unit is None and abs(n) < _MIN_BARE_NUMBER:
            bare.append(n)
        elif not any(u == unit or unit is None for values, u in quoted if any(math.isclose(n, v, rel_tol=1e-9) for v in values)):
            missing.append(n)
    return missing, bare


def unbacked(claim: Claim) -> list[float]:
    """The claim's numbers that `check` would not call quoted: missing from every quote with their unit, or too small to tell
    from a footnote. All of them when the claim has no quoted text."""
    quotes = [e.quote for e in claim.evidence if e.quote.strip()]
    if not quotes:
        return list(claim.numbers)
    missing, bare = _unmatched(claim, quotes)
    return [*missing, *bare]


def _verdict(claim: Claim) -> ClaimVerdict:
    quotes = [e.quote for e in claim.evidence if e.quote.strip()]
    if not quotes:
        return ClaimVerdict(claim_id=claim.claim_id, verdict="no_evidence", reason="no quoted page text")
    missing, bare = _unmatched(claim, quotes)
    reasons = []
    if missing:
        reasons.append("not in the quote with the same unit: " + ", ".join(f"{n:g}" for n in missing))
    if bare:
        reasons.append("no unit to match a number below 10: " + ", ".join(f"{n:g}" for n in bare))
    if reasons:
        return ClaimVerdict(claim_id=claim.claim_id, verdict="unsupported", reason="; ".join(reasons))
    reason = "all numbers are in the quote" if claim.numbers else "quoted, but the claim has no numbers to check"
    return ClaimVerdict(claim_id=claim.claim_id, verdict="supported", reason=reason)


def check(claims: list[Claim]) -> list[ClaimVerdict]:
    """One verdict per claim, in order. A claim without numbers is supported by any non-blank quote."""
    return [_verdict(c) for c in claims]
