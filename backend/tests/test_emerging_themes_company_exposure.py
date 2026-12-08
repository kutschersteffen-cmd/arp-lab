from arp.emerging_themes.company_exposure import (
    compute_action_strength,
    compute_company_evidence_quality,
    compute_company_risk,
    strongest_action_tag,
    tags_by_company,
)
from arp.schemas.emerging_themes import ActionType, ExtractedTag, MaterialityCategory, MentionSourceType, RawMention


def _tag(tag_id: str, mention_id: str, materiality: MaterialityCategory = MaterialityCategory.NONE) -> ExtractedTag:
    return ExtractedTag(tag_id=tag_id, mention_id=mention_id, label="l", claim="c", quote="q", materiality_category=materiality, grounded=True)


def _mention(mention_id: str, url: str) -> RawMention:
    return RawMention(mention_id=mention_id, source_type=MentionSourceType.GDELT, title="t", text="x", url=url)


# --- tags_by_company ---

def test_tags_by_company_groups_by_resolved_company():
    tags = [_tag("t1", "m1"), _tag("t2", "m2"), _tag("t3", "m3")]
    company_ids_by_mention = {"m1": ["acme"], "m2": ["acme", "beta"], "m3": ["beta"]}

    grouped = tags_by_company(tags, company_ids_by_mention)

    assert {t.tag_id for t in grouped["acme"]} == {"t1", "t2"}
    assert {t.tag_id for t in grouped["beta"]} == {"t2", "t3"}


def test_tags_by_company_ignores_unresolved_mentions():
    tags = [_tag("t1", "m1")]
    grouped = tags_by_company(tags, {})
    assert grouped == {}


# --- compute_company_risk ---

def test_company_risk_is_zero_for_empty_input():
    assert compute_company_risk([]) == 0.0


def test_company_risk_is_share_of_risk_category():
    tags = [
        _tag("t1", "m1", materiality=MaterialityCategory.RISK),
        _tag("t2", "m2", materiality=MaterialityCategory.REVENUE),
        _tag("t3", "m3", materiality=MaterialityCategory.NONE),
    ]
    assert compute_company_risk(tags) == 1 / 3


# --- compute_company_evidence_quality ---

def test_evidence_quality_is_zero_for_empty_input():
    assert compute_company_evidence_quality([], {}, min_independent_sources=2) == 0.0


def test_evidence_quality_is_zero_for_zero_threshold():
    tags = [_tag("t1", "m1")]
    mentions_by_id = {"m1": _mention("m1", "https://a.example.com")}
    assert compute_company_evidence_quality(tags, mentions_by_id, min_independent_sources=0) == 0.0


def test_evidence_quality_is_normalized_below_threshold():
    tags = [_tag("t1", "m1")]
    mentions_by_id = {"m1": _mention("m1", "https://a.example.com")}
    assert compute_company_evidence_quality(tags, mentions_by_id, min_independent_sources=2) == 0.5


def test_evidence_quality_is_capped_at_one_above_threshold():
    tags = [_tag("t1", "m1"), _tag("t2", "m2"), _tag("t3", "m3")]
    mentions_by_id = {
        "m1": _mention("m1", "https://a.example.com"),
        "m2": _mention("m2", "https://b.example.com"),
        "m3": _mention("m3", "https://c.example.com"),
    }
    assert compute_company_evidence_quality(tags, mentions_by_id, min_independent_sources=2) == 1.0


# --- action strength (theme-radar-screen slice 3, AC-70 to AC-77) ---

def _act(tag_id: str, mention_id: str, action: ActionType, *, grounded: bool = True, claim: str = "c") -> ExtractedTag:
    return ExtractedTag(tag_id=tag_id, mention_id=mention_id, label="l", claim=claim, quote="q", action_type=action, grounded=grounded)


def _mentions(n: int) -> dict[str, RawMention]:
    return {f"m{i}": _mention(f"m{i}", f"https://u{i}.example.com") for i in range(1, n + 1)}


def test_action_strength_counts_tier_sources_and_capex_move():
    tags = [_act("t1", "m1", ActionType.CAPEX), _act("t2", "m2", ActionType.OTHER), _act("t3", "m2", ActionType.PARTNERSHIP)]
    m = _mentions(2)
    assert compute_action_strength(tags, m, None) == 72  # 60 + 6 * 2 sources
    assert [compute_action_strength(tags, m, x) for x in (0.05, -0.03, 0.0)] == [82, 62, 72]


def test_action_strength_lower_tiers_and_the_source_cap():
    assert compute_action_strength([_act("t1", "m1", ActionType.PARTNERSHIP)], _mentions(1), None) == 41
    others = [_act(f"t{i}", f"m{i}", ActionType.OTHER) for i in range(1, 8)]
    assert compute_action_strength(others, _mentions(7), None) == 45  # 15 + 6 * 5, capped
    capex = [_act(f"t{i}", f"m{i}", ActionType.CAPEX) for i in range(1, 6)]
    assert compute_action_strength(capex, _mentions(5), 0.1) == 100  # clamped


def test_action_strength_ignores_ungrounded_tags():
    mixed = [_act("t1", "m1", ActionType.CAPEX, grounded=False), _act("t2", "m2", ActionType.OTHER)]
    m = {"m1": _mention("m1", "https://a.example.com"), "m2": _mention("m2", "https://a.example.com")}
    assert compute_action_strength(mixed, m, 0.2) == 31  # 15 + 6 + 10
    assert compute_action_strength([], {}, 0.5) == 0
    assert compute_action_strength([_act("t1", "m1", ActionType.CAPEX, grounded=False)], _mentions(1), 0.5) == 0


def test_strongest_action_tag_is_the_first_of_the_highest_tier():
    tags = [_act("t1", "m1", ActionType.PARTNERSHIP), _act("t2", "m2", ActionType.CAPEX, claim="Acme will build a plant."), _act("t3", "m3", ActionType.ORDERS)]
    assert strongest_action_tag(tags).claim == "Acme will build a plant."
    assert strongest_action_tag([_act("t1", "m1", ActionType.CAPEX, grounded=False)]) is None
