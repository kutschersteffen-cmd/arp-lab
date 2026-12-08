"""Trust tiers, trust floors, the provenance envelope and the multi-store precedence rule (spec Phase 1.2)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel


class TrustTier(StrEnum):
    """Highest authority first; the declaration order is the ranking."""

    PUBLISHED = "published"
    APPROVED = "approved"
    AUTO_ACCEPTED = "auto_accepted"
    XBRL = "xbrl"
    PROVIDER = "provider"
    PENDING_REVIEW = "pending_review"
    HELD = "held"
    ESTIMATED_PROXY = "estimated_proxy"
    SIMULATED = "simulated"
    EXPLORATORY = "exploratory"


TRUST_TIER_ORDER: tuple[TrustTier, ...] = tuple(TrustTier)
_RANK = {t: i for i, t in enumerate(TRUST_TIER_ORDER)}

TrustFloor = Literal["published", "accepted", "include_unreviewed", "include_proxies", "include_simulated"]
DEFAULT_TRUST_FLOOR: TrustFloor = "accepted"
# How many tiers (from the top) each floor admits. `exploratory` is never admitted.
_FLOOR_DEPTH: dict[str, int] = {
    "published": 1, "accepted": 5, "include_unreviewed": 6, "include_proxies": 8, "include_simulated": 9,
}


def allowed_tiers(floor: TrustFloor) -> frozenset[TrustTier]:
    """The tiers a query at `floor` may return."""
    return frozenset(TRUST_TIER_ORDER[: _FLOOR_DEPTH[floor]])


def tier_rank(tier: TrustTier) -> int:
    """0 for the highest tier; lower wins."""
    return _RANK[tier]


def is_entitled(source_slug: str | None, entitled_sources: Sequence[str] | None) -> bool:
    """D15 vendor seat-licence filter: `None` entitlements means unrestricted; a row without a source is kept."""
    return entitled_sources is None or source_slug is None or source_slug in entitled_sources


class ProvenanceEnvelope(BaseModel):
    trust_floor: str
    as_of: str | None
    coverage_by_tier: dict[str, int]
    missing_count: int
    covered_weight_pct: float | None = None
    unresolved_weight_pct: float | None = None
    unmapped_keys: list[str] = []
    conflicting_sources_count: int = 0
    simulated_count: int = 0
    simulated_note: str = ""
    licences: list[str] = []
    filtered_unentitled_sources: list[str] = []
    restricted_issuers: list[str] = []
    warnings: list[str] = []


UNPUBLISHED_NEWER_FACT = "unpublished_newer_fact"
DEFAULT_CROSS_SOURCE_TOLERANCE = 0.01


@dataclass(frozen=True)
class FactCandidate:
    """One eligible stored value for a `(company_uuid, field_id, period_end, basis)` key."""

    tier: TrustTier
    value: float | str | bool | None
    valid_from: date | datetime | None = None
    source: str | None = None  # data_sources.slug, or the store when there is none


@dataclass
class Pick:
    winner: FactCandidate
    conflicting: bool = False
    warnings: list[str] = field(default_factory=list)


def _ts(c: FactCandidate) -> datetime:
    v = c.valid_from
    if v is None:
        return datetime.min
    if isinstance(v, datetime):
        return v.astimezone(UTC).replace(tzinfo=None) if v.tzinfo else v
    return datetime(v.year, v.month, v.day)


def _disagree(a: object, b: object, tolerance: float) -> bool:
    if a is None or b is None:  # a missing value is not a second opinion
        return False
    if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, int | float) or not isinstance(b, int | float):
        return a != b
    scale = max(abs(a), abs(b))
    return scale > 0 and abs(a - b) / scale > tolerance


def pick_fact(
    candidates: Sequence[FactCandidate],
    floor: TrustFloor = DEFAULT_TRUST_FLOOR,
    *,
    cross_source_tolerance: float = DEFAULT_CROSS_SOURCE_TOLERANCE,
) -> Pick | None:
    """Apply the precedence rule to the candidates of one key. Candidates must already be filtered to the
    caller's entitlements; tiers outside `floor` are dropped here. Returns None when nothing is eligible."""
    eligible = [c for c in candidates if c.tier in allowed_tiers(floor)]
    if not eligible:
        return None
    best = min(tier_rank(c.tier) for c in eligible)
    winner = max((c for c in eligible if tier_rank(c.tier) == best), key=_ts)
    warnings: list[str] = []
    if winner.tier is TrustTier.PUBLISHED and floor != "published":
        newer = [c for c in eligible if c.tier is TrustTier.APPROVED and _ts(c) > _ts(winner)]
        if newer:
            winner = max(newer, key=_ts)
            warnings.append(UNPUBLISHED_NEWER_FACT)
    conflicting = any(
        c.source != winner.source and _disagree(c.value, winner.value, cross_source_tolerance) for c in eligible
    )
    return Pick(winner=winner, conflicting=conflicting, warnings=warnings)
