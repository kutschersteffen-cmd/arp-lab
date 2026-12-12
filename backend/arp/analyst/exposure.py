"""Inputs of the analyst rating that do not come from Argus (spec analyst-agent-lab, slice D): how much of a company's
revenue the theme makes, and the ledger's STRATA figures. Pure functions over `Point`s and evidence quotes, plus one
query for the points."""

from __future__ import annotations

import re
from uuid import UUID

from arp.analyst.models import Evidence, ThemeShare
from arp.db.company_list import Point, metrics_of, pct, revenue_items, strata_points, total_of
from arp.db.session import transaction
from arp.retrieval.evidence import STOPWORDS

ROLE_PRIOR_PCT = {"pure_play": 80.0, "significant": 25.0, "minor": 5.0}  # theme share assumed where no figure is found
_GENERIC = {"scale"}  # words of theme names that say nothing about what a segment sells
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_CUSTOMER = re.compile(r"customers?|clients?|distributors?|purchasers?|offtakers?", re.I)  # concentration is no theme share
_REVENUE_SHARE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s?%\s+of\s+(?:our\s+|the\s+|its\s+|total\s+|net\s+|consolidated\s+)*(?:revenues?|sales)", re.I)


def theme_terms(theme_name: str | None, include: list[str]) -> list[str]:
    """Lower-case words of the theme name (four letters or more) and the brief's include phrases."""
    words = [w for w in re.findall(r"[a-zäöüß]{4,}", (theme_name or "").casefold()) if w not in STOPWORDS | _GENERIC]
    return [*dict.fromkeys(words), *(i.casefold() for i in include if i.strip())]


def load_points(company_ids: list[str]) -> dict[str, list[Point]]:
    """The STRATA revenue, capex and R&D facts (totals and revenue breakdowns) per company id; an id that is no UUID has none."""
    uuids = []
    for i in company_ids:
        try:
            uuids.append(UUID(i))
        except ValueError:
            continue
    with transaction() as s:
        return {str(c): p for c, p in strata_points(s, uuids).items()} if uuids else {}


def _segment_share(points: list[Point], terms: list[str]) -> tuple[float, str] | None:
    """Share of revenue in the revenue breakdown items whose name holds a theme term, at the period of the latest total."""
    revenue = total_of(points, "revenue")
    names = {p.basis.partition(":")[2]: p.value for p in revenue_items(points, revenue)} if revenue else {}
    hits = {name: value for name, value in names.items() if any(t in name.casefold() for t in terms)}
    return (pct(sum(hits.values()), revenue.value), f"Segment {', '.join(hits)}") if hits else None


def _quoted_share(evidence: list[Evidence], terms: list[str]) -> tuple[float, str] | None:
    """The largest "N % of revenue" in a sentence that also names the theme and does not talk about customers."""
    sentences = [x for e in evidence for x in _SENTENCE_END.split(e.quote)
                 if any(t in x.casefold() for t in terms) and not _CUSTOMER.search(x)]
    found = [float(m.group(1).replace(",", ".")) for x in sentences for m in _REVENUE_SHARE.finditer(x)]
    return (max(found), "Belegstelle") if found else None


def theme_share(points: list[Point], evidence: list[Evidence], terms: list[str],
                read: ThemeShare | None = None) -> tuple[float, str] | None:
    """(percent of revenue the theme makes, where it comes from): the ledger's segment figures, then the share the model read
    from a segment passage (with its quote), then a quoted "N % of revenue"; None if none has one."""
    found = _segment_share(points, terms) or (read and (read.percent, f"Segmentbeleg S. {read.page}")) or _quoted_share(evidence, terms)
    return (min(found[0], 100.0), found[1]) if found and found[0] is not None else None


def ledger_values(points: list[Point]) -> dict[str, float]:
    """Revenue growth against the previous period (percent) and capex and R&D as a percent of revenue, where known."""
    revenue = total_of(points, "revenue")
    if revenue is None:
        return {}
    head = metrics_of(points, None)
    earlier = total_of(points, "revenue", before=revenue.period_end)
    out = {"ledger_growth": round((revenue.value / earlier.value - 1) * 100, 1) if earlier and earlier.value > 0 else None,
           "ledger_capex_pct": head.capex_pct, "ledger_rnd_pct": head.rnd_pct}
    return {k: v for k, v in out.items() if v is not None}


def exposure_of(role: str, points: list[Point], evidence: list[Evidence], terms: list[str],
                read: ThemeShare | None = None) -> tuple[float, str, bool]:
    """(percent of revenue the theme makes, the driver line saying where that comes from, whether it was measured); the
    role's prior if nothing was measured."""
    if found := theme_share(points, evidence, terms, read):
        return found[0], f"Themenanteil {found[0]:g} % ({found[1]})", True
    prior = ROLE_PRIOR_PCT[role]
    return prior, f"Themenanteil geschätzt {prior:g} % (aus Rolle {role})", False
