from __future__ import annotations

from arp.emerging_themes.synthesis import independent_source_count
from arp.schemas.emerging_themes import ActionType, ExtractedTag, MaterialityCategory, RawMention


def tags_by_company(member_tags: list[ExtractedTag], company_ids_by_mention: dict[str, list[str]]) -> dict[str, list[ExtractedTag]]:
    """Groups a cluster's member tags by which companies their mention
    resolved to -- a tag whose mention resolved to multiple companies
    appears under each, since the underlying claim is genuinely evidence
    for all of them."""
    grouped: dict[str, list[ExtractedTag]] = {}
    for tag in member_tags:
        for company_id in company_ids_by_mention.get(tag.mention_id, []):
            grouped.setdefault(company_id, []).append(tag)
    return grouped


def compute_company_risk(company_tags: list[ExtractedTag]) -> float:
    """Share of this company's own tags whose materiality_category is
    RISK -- a narrower slice of scoring.py::compute_materiality (which
    counts every non-NONE category), scoped to one company instead of a
    whole cluster. Empty input scores 0.0."""
    if not company_tags:
        return 0.0
    risk_count = sum(1 for tag in company_tags if tag.materiality_category == MaterialityCategory.RISK)
    return risk_count / len(company_tags)


def compute_company_evidence_quality(company_tags: list[ExtractedTag], mentions_by_id: dict[str, RawMention], min_independent_sources: int) -> float:
    """This company's own independent-source count, normalized against
    the promotion threshold -- not "share grounded", since every
    surviving ExtractedTag is already grounded by construction
    (extraction.py::tag_mention drops ungrounded ones before they exist),
    so that share would always read 1.0 and isn't a useful signal here.
    Empty input, or a zero threshold, scores 0.0."""
    if not company_tags or min_independent_sources <= 0:
        return 0.0
    source_count = independent_source_count(company_tags, mentions_by_id)
    return min(1.0, source_count / min_independent_sources)


# Action strength (spec theme-radar-screen, slice 3): committed money counts more than launches and deals, those more than mentions.
_COMMITTED = {ActionType.CAPEX, ActionType.ORDERS, ActionType.CAPACITY, ActionType.HIRING}
_BASE = {3: 60, 2: 35, 1: 15}
_SOURCE_POINTS = 6
_MAX_SOURCES = 5
_CAPEX_POINTS = 10


def _tier(tag: ExtractedTag) -> int:
    return 3 if tag.action_type in _COMMITTED else 2 if tag.action_type == ActionType.PARTNERSHIP else 1


def strongest_action_tag(company_tags: list[ExtractedTag]) -> ExtractedTag | None:
    """The first grounded tag, in list order, of the highest tier; None when no tag is grounded."""
    best: ExtractedTag | None = None
    for tag in company_tags:
        if tag.grounded and (best is None or _tier(tag) > _tier(best)):
            best = tag
    return best


def compute_action_strength(company_tags: list[ExtractedTag], mentions_by_id: dict[str, RawMention], capex_pct_change: float | None) -> int:
    """0-100 from this company's own grounded claims: a base by the strongest tier, plus 6 per independent source (up to 5),
    plus or minus 10 for the SEC capex move. 0 when no tag is grounded. No model call."""
    best = strongest_action_tag(company_tags)
    if best is None:
        return 0
    sources = min(independent_source_count(company_tags, mentions_by_id), _MAX_SOURCES)
    capex = _CAPEX_POINTS if (capex_pct_change or 0) > 0 else -_CAPEX_POINTS if (capex_pct_change or 0) < 0 else 0
    return max(0, min(100, _BASE[_tier(best)] + _SOURCE_POINTS * sources + capex))
