"""Claim checker: does the quoted page text contain the numbers a claim states? No model call, so it is exact and free."""

from __future__ import annotations

import math
import re

from arp.analyst.models import Claim, ClaimVerdict
from arp.normalise.locale import parse_number

# One separator at a time and no plain space, so "12 34" is two numbers; a no-break or thin space is a thousands group.
_NUM_RE = re.compile(r"[(\-−]?\d+(?:[.,  ]\d+)*\)?")


def numbers_in(text: str) -> list[float]:
    """Every value the text can mean: "1.234" is 1.234 or 1234 until the language is known, so both count."""
    values: list[float] = []
    for m in _NUM_RE.finditer(text):
        for mark in ("point", "comma"):
            value, _ = parse_number(m.group(), mark)
            if value is not None:
                values.append(value)
    return values


def _verdict(claim: Claim) -> ClaimVerdict:
    quotes = [e.quote for e in claim.evidence if e.quote.strip()]
    if not quotes:
        return ClaimVerdict(claim_id=claim.claim_id, verdict="no_evidence", reason="no quoted page text")
    found = [v for q in quotes for v in numbers_in(q)]
    missing = [n for n in claim.numbers if not any(math.isclose(n, v, rel_tol=1e-9) for v in found)]
    if missing:
        listed = ", ".join(f"{n:g}" for n in missing)
        return ClaimVerdict(claim_id=claim.claim_id, verdict="unsupported", reason=f"not in the quote: {listed}")
    return ClaimVerdict(claim_id=claim.claim_id, verdict="supported", reason="all numbers are in the quote")


def check(claims: list[Claim]) -> list[ClaimVerdict]:
    """One verdict per claim, in order. A claim without numbers is supported by any non-blank quote."""
    return [_verdict(c) for c in claims]
