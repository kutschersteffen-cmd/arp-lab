"""Whole-word keyword matching for a theme's activities, shared by the revenue-share resolver (segment names) and
theme tracking (news and filing texts)."""

from __future__ import annotations

import re
from functools import cache

from arp.schemas.thematic import ActivityDefinition


@cache
def kw_pattern(keyword: str) -> re.Pattern[str]:
    """The keyword's words in order, whitespace-flexible, not part of a longer word, any case."""
    return re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, keyword.split())) + r"(?!\w)", re.IGNORECASE)


def kw_match(keyword: str, text: str) -> bool:
    return bool(keyword.strip()) and kw_pattern(keyword).search(text) is not None


def activity_match(activity: ActivityDefinition, text: str) -> bool:
    """A seed keyword occurs and no exclusion keyword does."""
    return any(kw_match(k, text) for k in activity.seed_keywords) and not any(
        kw_match(k, text) for k in activity.exclusion_keywords
    )
