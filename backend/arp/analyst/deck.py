"""What an analyst package hands to the deck (slice F): the text and tables the Present gatherer reads, and the sources slide's rows.

Only claims with a `supported` verdict reach the deck (spec AC-15); the run (slice C) lists the others as open points.
Pure functions on `AnalystPackage`: no store, no model."""
from __future__ import annotations

from arp.analyst.check import numbers_in
from arp.analyst.models import AnalystPackage, Claim, UniverseMember, Verdict


def supported_claims(package: AnalystPackage) -> list[Claim]:
    """Claims whose verdicts are all `supported`; a claim with a second, failing verdict stays out."""
    failed = {v.claim_id for v in package.verdicts if v.verdict != Verdict.SUPPORTED}
    ok = {v.claim_id for v in package.verdicts if v.verdict == Verdict.SUPPORTED} - failed
    return [c for c in package.claims if c.claim_id in ok]


def source_rows(package: AnalystPackage, claims: list[Claim]) -> list[dict[str, str]]:
    """One row per cited document with its pages, e.g. `{"Dokument": "rwe_ar_2025", "Seiten": "12, 49"}`.
    Cited = the universe's evidence and the given (supported) claims'; a dropped claim's source is not on the deck."""
    cited = [e for m in package.universe for e in m.passages] + [e for c in claims for e in c.evidence]
    pages: dict[str, set[int]] = {}
    for e in cited:
        pages.setdefault(e.doc_id, set()).add(e.page)
    return [{"Dokument": doc, "Seiten": ", ".join(map(str, sorted(p)))} for doc, p in sorted(pages.items())]


def claim_text(member: UniverseMember) -> str:
    """The text of the member's claim (slice C builds it, the deck finds it again by it): the member's reason; one with an unbacked figure
    was rewritten without it, so no claim text states a number no source has (the figure is in the claim's `numbers` and an open point)."""
    return f"{member.name}: {member.reason}"


def universe_rows(package: AnalystPackage) -> list[dict[str, str]]:
    """One row per member. The Begründung is the member's reason if its claim is supported, if it was rewritten without its
    unsourced figure, or if it has no claim and states no number; else "Begründung ohne Beleg" (the run lists the claim as an
    open point)."""
    bands = package.rating.bands if package.rating else {}
    supported = {c.text for c in supported_claims(package)}
    claimed = {c.text for c in package.claims}

    def reason(m: UniverseMember) -> str:
        text = claim_text(m)
        return m.reason if text in supported or m.unsourced or (text not in claimed and not numbers_in(m.reason)) else "Begründung ohne Beleg"

    return [{"Unternehmen": m.name, "Rolle": m.role.value, "Rating": bands.get(m.band_key, ""), "Begründung": reason(m)}
            for m in package.universe]


def deck_notes(package: AnalystPackage, claims: list[Claim]) -> str:
    """The qualitative notes for the deck: the question, the theme, the given (supported) claims with their evidence.
    Open points stay out: they hold the claims the deck must not state."""
    theme = package.brief.theme
    lines = [f"Frage: {package.brief.question}", f"Thema: {theme.name or 'nicht im Katalog'}"]
    for c in claims:
        quotes = "; ".join(f"{e.doc_id} S. {e.page}: {e.quote}" for e in c.evidence)
        lines.append(f"- {c.text}" + (f" ({quotes})" if quotes else ""))
    return "\n".join(lines)
