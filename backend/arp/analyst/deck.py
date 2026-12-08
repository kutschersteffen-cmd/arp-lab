"""What an analyst package hands to the deck (slice F): the text and tables the Present gatherer reads, and the sources slide's rows.

Only claims with a `supported` verdict reach the deck; every other claim becomes an open point instead (spec AC-15).
Pure functions on `AnalystPackage`: no store, no model."""
from __future__ import annotations

from arp.analyst.models import AnalystPackage, Claim, Verdict


def _split_claims(package: AnalystPackage) -> tuple[list[Claim], list[Claim]]:
    """(claims with a `supported` verdict, all others: unsupported, no evidence or never checked)."""
    ok = {v.claim_id for v in package.verdicts if v.verdict == Verdict.SUPPORTED}
    return [c for c in package.claims if c.claim_id in ok], [c for c in package.claims if c.claim_id not in ok]


def with_open_points(package: AnalystPackage) -> AnalystPackage:
    """The package with the text of each claim that is not `supported` added to `open_points` (once)."""
    points = list(package.open_points)
    points += [c.text for c in _split_claims(package)[1] if c.text not in points]
    return package.model_copy(update={"open_points": points})


def source_rows(package: AnalystPackage) -> list[dict[str, str]]:
    """One row per cited document with its pages, e.g. `{"Dokument": "rwe_ar_2025", "Seiten": "12, 49"}`.
    Cited = the universe's evidence and the supported claims'; a dropped claim's source is not on the deck."""
    cited = [e for m in package.universe for e in m.evidence] + [e for c in _split_claims(package)[0] for e in c.evidence]
    pages: dict[str, set[int]] = {}
    for e in cited:
        pages.setdefault(e.doc_id, set()).add(e.page)
    return [{"Dokument": doc, "Seiten": ", ".join(map(str, sorted(p)))} for doc, p in sorted(pages.items())]


def universe_rows(package: AnalystPackage) -> list[dict[str, str]]:
    bands = package.rating.bands if package.rating else {}
    return [{"Unternehmen": m.name, "Rolle": m.role.value, "Rating": bands.get(m.company_id, ""), "Begründung": m.reason}
            for m in package.universe]


def deck_notes(package: AnalystPackage) -> str:
    """The qualitative notes for the deck: the question, the theme, supported claims with their evidence. Open points stay out: they hold the claims the deck must not state."""
    theme = package.brief.theme
    lines = [f"Frage: {package.brief.question}", f"Thema: {theme.name or 'nicht im Katalog'}"]
    for c in _split_claims(package)[0]:
        quotes = "; ".join(f"{e.doc_id} S. {e.page}: {e.quote}" for e in c.evidence)
        lines.append(f"- {c.text}" + (f" ({quotes})" if quotes else ""))
    return "\n".join(lines)
