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


def numbers_in(text: str) -> list[float]:
    """Every value the text can mean: "1.234" is 1.234 or 1234 until the language is known, so both count."""
    tokens = [m.group() for m in _NUM_RE.finditer(text)] + [m.group().replace(" ", "\u00a0") for m in _SPACED_RE.finditer(text)]
    values = (parse_number(t, mark)[0] for t in tokens for mark in ("point", "comma"))
    return list(dict.fromkeys(v for v in values if v is not None))


def _verdict(claim: Claim) -> ClaimVerdict:
    quotes = [e.quote for e in claim.evidence if e.quote.strip()]
    if not quotes:
        return ClaimVerdict(claim_id=claim.claim_id, verdict="no_evidence", reason="no quoted page text")
    found = [v for q in quotes for v in numbers_in(q)]
    missing = [n for n in claim.numbers if not any(math.isclose(n, v, rel_tol=1e-9) for v in found)]
    if missing:
        listed = ", ".join(f"{n:g}" for n in missing)
        return ClaimVerdict(claim_id=claim.claim_id, verdict="unsupported", reason=f"not in the quote: {listed}")
    reason = "all numbers are in the quote" if claim.numbers else "quoted, but the claim has no numbers to check"
    return ClaimVerdict(claim_id=claim.claim_id, verdict="supported", reason=reason)


def check(claims: list[Claim]) -> list[ClaimVerdict]:
    """One verdict per claim, in order. A claim without numbers is supported by any non-blank quote."""
    return [_verdict(c) for c in claims]
