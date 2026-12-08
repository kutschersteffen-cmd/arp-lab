"""Deterministic, zero-LLM read primitives over the registered domain adapters (spec Phase 2.2).

Every primitive checks the metric policy, the caller's `Principal` (holdings grant, vendor entitlements) and the
trust floor here, in the platform, then reaches stores only through the ports registered at `wire()`. The routes in
`arp.api.routers.semantic` and, from Slice 4, the Code Mode sandbox call these same functions."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from arp.core.auth import Principal
from arp.platform.semantic import registry
from arp.platform.semantic.metrics import (
    AggregationPolicy,
    InvalidAggregationError,
    MetricDef,
    check_aggregation,
    merge_catalog,
    search_catalog,
)
from arp.platform.semantic.ontology import EntityKind, OntologySpec, RelationKind, build_ontology, compact_skeleton
from arp.platform.semantic.ports import HoldingRow, NameHit, StoredFact
from arp.platform.semantic.trust import (
    DEFAULT_TRUST_FLOOR,
    FactCandidate,
    Pick,
    ProvenanceEnvelope,
    TrustFloor,
    TrustTier,
    allowed_tiers,
    is_entitled,
    pick_fact,
)

P = AggregationPolicy
UNRESOLVED_REFERENCE = "Pass a canonical company UUID or typed ID (e.g. ISIN:...); call resolve_entities first."
_TYPED_ID = re.compile(r"^(ISIN|LEI|CIK|UNIVERSE|PERMID):\S+$")
SIMULATED_NOTE = "Simulated: {n} of the {total} values in scope are simulated ESG data (arp showcase load), not real data."
HOLDINGS_GRANT = "holdings_reader"
GROUP_DIMENSIONS = ("portfolio_id", "company_id", "sector", "country", "currency", "asset_class")
_TP_METRICS = ("tp_walk_share_pct", "tp_indicators_disclosed", "tp_walk_count", "tp_talk_count", "tp_confidence_pct")
_STEWARDSHIP_COUNTS = ("open_engagements", "open_commitments")
_HOLDINGS_METRICS = ("market_value_eur", "portfolio_weight_pct", "holding_count")


class UnresolvedEntityReference(ValueError):
    """A bare company name (or other non-canonical key) passed to an analytical primitive; HTTP 422."""


class UnknownMetricError(ValueError):
    """An id that is neither a stored field nor a built-in metric; HTTP 422."""


class SemanticQueryError(ValueError):
    """A well-formed request the layer cannot answer as asked (e.g. a missing adapter); HTTP 422."""


class SemanticAccessError(PermissionError):
    """The principal lacks a grant the primitive requires; HTTP 403."""


# --- request and response models -----------------------------------------------------------------------------


class DescribeOntologyRequest(BaseModel):
    entity_kind: EntityKind | None = None


class DescribeOntologyResponse(BaseModel):
    ontology: OntologySpec
    skeleton: str


class SearchMetricsRequest(BaseModel):
    query: str | None = None
    domain: str | None = None
    field_ids: list[str] | None = None
    limit: int = Field(25, ge=1, le=500)


class SearchMetricsResponse(BaseModel):
    metrics: list[MetricDef]


class Identifier(BaseModel):
    scheme: str
    value: str


class EntityCandidate(BaseModel):
    id: str
    kind: str
    name: str
    company_uuid: str | None = None
    country: str | None = None
    sector: str | None = None
    is_restricted: bool = False
    identifiers: list[Identifier] = []
    match_reason: str


class ResolveEntitiesRequest(BaseModel):
    query: str = Field(min_length=1)
    kind: Literal["company", "portfolio", "taxonomy", "dossier", "sector"] = "company"
    limit: int = Field(10, ge=1, le=50)


class ResolveEntitiesResponse(BaseModel):
    status: Literal["exact", "ambiguous", "not_found"]
    candidates: list[EntityCandidate]


class QueryFactsRequest(BaseModel):
    company_ids: list[str] | None = None
    field_ids: list[str] = Field(min_length=1)
    period_end: str | None = None
    as_of: str | None = None
    trust_floor: TrustFloor = DEFAULT_TRUST_FLOOR
    include_citations: bool = False
    limit: int = Field(500, ge=1, le=5000)


class FactRow(BaseModel):
    company_id: str
    field_id: str  # as requested (a built-in metric id or a stored field id)
    stored_field_id: str
    period_end: str | None
    basis: str
    value: Any
    unit: str | None = None
    canonical_value: float | None = None
    canonical_unit: str | None = None
    tier: TrustTier
    source: str | None = None
    valid_from: str | None = None
    citations: list[dict[str, Any]] = []


class QueryFactsResponse(BaseModel):
    rows: list[FactRow]
    provenance: ProvenanceEnvelope


class AggregateHoldingsRequest(BaseModel):
    portfolio_ids: list[str] | None = None
    metric_id: str
    aggregation: str | None = None
    group_by: Literal["portfolio_id", "company_id", "sector", "country", "currency", "asset_class"] | None = None
    filters: dict[str, str] = {}
    as_of: str | None = None
    trust_floor: TrustFloor = DEFAULT_TRUST_FLOOR


class AggregateGroup(BaseModel):
    key: str
    value: float | None
    provenance: ProvenanceEnvelope


class AggregateHoldingsResponse(BaseModel):
    metric_id: str
    aggregation: str
    value: float | None
    numerator_count: int | None = None
    denominator_count: int | None = None
    groups: list[AggregateGroup] | None = None
    provenance: ProvenanceEnvelope


class QueryStewardshipRequest(BaseModel):
    company_ids: list[str] | None = None
    status: str | None = None
    theme: str | None = None
    include_commitments: bool = True
    include_votes: bool = False


class EngagementRow(BaseModel):
    engagement_id: str
    company_id: str | None  # canonical UUID; None when the stewardship key does not bridge (see unmapped_keys)
    stw_company_id: str
    company_name: str | None = None
    theme: str | None = None
    status: str | None = None
    severity: str | None = None
    milestone_stage: str | None = None
    escalation_stage: str | None = None
    started_at: str | None = None
    objectives: list[dict[str, Any]] = []
    commitments: list[dict[str, Any]] = []
    vote_meetings: list[dict[str, Any]] = []


class QueryStewardshipResponse(BaseModel):
    rows: list[EngagementRow]
    provenance: ProvenanceEnvelope


class QueryOperationsRequest(BaseModel):
    target: Literal["issues", "outputs", "feeds"]
    filters: dict[str, str | int | float | bool | None] = {}
    contains: str | None = None
    limit: int = Field(200, ge=1, le=2000)


class QueryOperationsResponse(BaseModel):
    target: str
    total: int
    rows: list[dict[str, Any]]
    provenance: ProvenanceEnvelope


# --- shared helpers --------------------------------------------------------------------------------------------


def _catalog() -> list[MetricDef]:
    source = registry.get("MetricSource")
    return merge_catalog(source.list_metrics(), source.overlays())


def _metric(metric_id: str, catalog: list[MetricDef] | None = None) -> MetricDef:
    for m in catalog if catalog is not None else _catalog():
        if m.field_id == metric_id:
            return m
    raise UnknownMetricError(f"unknown field or metric: {metric_id}")


def _company_refs(company_ids: list[str] | None) -> tuple[list[str] | None, list[str]]:
    """Canonical UUIDs for the given refs, plus the typed ids that resolve to no company. A bare name fails."""
    if company_ids is None:
        return None, []
    uuids: list[str] = []
    typed: list[str] = []
    for ref in company_ids:
        ref = ref.strip()
        try:
            uuids.append(str(UUID(ref)))
            continue
        except ValueError:
            pass
        if not _TYPED_ID.match(ref):
            raise UnresolvedEntityReference(UNRESOLVED_REFERENCE)
        typed.append(ref)
    unmapped: list[str] = []
    if typed:
        resolved = registry.get("EntityResolver").resolve_refs(typed)
        for ref in typed:
            if resolved.get(ref):
                uuids.append(resolved[ref])
            else:
                unmapped.append(ref)
    return list(dict.fromkeys(uuids)), unmapped


def _restricted(company_uuids: Iterable[str]) -> list[str]:
    ids = sorted(set(company_uuids))
    if not ids:
        return []
    info = registry.get("EntityResolver").describe(ids)
    return [cid for cid in ids if cid in info and info[cid].is_restricted]


def _ts(sf: StoredFact) -> str | None:
    return sf.valid_from.isoformat() if sf.valid_from is not None else None


class _Picked:
    """The precedence rule applied per (company, field, period_end, basis), after the entitlement filter."""

    def __init__(self, facts: list[StoredFact], floor: TrustFloor, principal: Principal) -> None:
        self.filtered: set[str] = set()
        by_key: dict[tuple, list[StoredFact]] = defaultdict(list)
        for sf in facts:
            if not is_entitled(sf.source_slug, principal.entitled_sources):
                self.filtered.add(sf.source_slug or "")
                continue
            by_key[(sf.company_uuid, sf.field_id, sf.period_end, sf.basis)].append(sf)
        self.rows: list[tuple[StoredFact, Pick]] = []
        for key in sorted(by_key, key=lambda k: tuple("" if v is None else str(v) for v in k)):
            group = by_key[key]
            cands = [FactCandidate(TrustTier(sf.tier), sf.value, sf.valid_from, sf.source) for sf in group]
            pick = pick_fact(cands, floor)
            if pick is not None:
                self.rows.append((group[next(i for i, c in enumerate(cands) if c is pick.winner)], pick))

    def envelope(self, floor: TrustFloor, as_of: str | None, **kw) -> ProvenanceEnvelope:
        tiers: dict[str, int] = defaultdict(int)
        for sf, _ in self.rows:
            tiers[sf.tier] += 1
        simulated = tiers.get(TrustTier.SIMULATED.value, 0)
        warnings = sorted({w for _, p in self.rows for w in p.warnings} | set(kw.pop("warnings", [])))
        return ProvenanceEnvelope(
            trust_floor=floor, as_of=as_of, coverage_by_tier=dict(tiers),
            conflicting_sources_count=sum(p.conflicting for _, p in self.rows), simulated_count=simulated,
            simulated_note=SIMULATED_NOTE.format(n=simulated, total=len(self.rows)) if simulated else "",
            licences=sorted({sf.licence for sf, _ in self.rows if sf.licence}),
            filtered_unentitled_sources=sorted(self.filtered), warnings=warnings, **kw,
        )


def _number(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


# --- describe_ontology, search_metrics, resolve_entities -------------------------------------------------------


def describe_ontology(
    req: DescribeOntologyRequest, *, value_chain_built: bool,
) -> DescribeOntologyResponse:
    spec = build_ontology(value_chain_built=value_chain_built)
    if req.entity_kind is not None:
        k = req.entity_kind
        spec = spec.model_copy(update={
            "entity_kinds": [e for e in spec.entity_kinds if e.kind == k],
            "relation_kinds": [r for r in spec.relation_kinds if k in (r.from_kind, r.to_kind)],
        })
    return DescribeOntologyResponse(ontology=spec, skeleton=compact_skeleton())


def search_metrics(req: SearchMetricsRequest) -> SearchMetricsResponse:
    found = search_catalog(_catalog(), q=req.query, domain=req.domain)
    if req.field_ids is not None:
        wanted = set(req.field_ids)
        found = [m for m in found if m.field_id in wanted or m.source_field_id in wanted]
    return SearchMetricsResponse(metrics=found[: req.limit])


def _candidate(hit: NameHit, kind: str) -> EntityCandidate:
    c = hit.company
    return EntityCandidate(
        id=hit.id, kind=kind, name=hit.name, match_reason=hit.match_reason,
        company_uuid=c.company_uuid if c else None, country=c.country if c else None,
        sector=c.sector if c else None, is_restricted=c.is_restricted if c else False,
        identifiers=[Identifier(scheme=s, value=v) for s, v in c.identifiers] if c else [],
    )


def resolve_entities(req: ResolveEntitiesRequest) -> ResolveEntitiesResponse:
    """Exact when exactly one candidate matches by id, typed identifier or normalised name; a fuzzy match is always
    `ambiguous`, never silently one company (anti-goal)."""
    if req.kind in ("taxonomy", "dossier"):
        hits = registry.get("ThemeSource").find(req.kind, req.query, req.limit)
    else:
        hits = registry.get("EntityResolver").search(req.query, req.kind, req.limit)
    exact = [h for h in hits if h.exact]
    if len(exact) == 1:
        return ResolveEntitiesResponse(status="exact", candidates=[_candidate(exact[0], req.kind)])
    if not hits:
        return ResolveEntitiesResponse(status="not_found", candidates=[])
    ordered = exact + [h for h in hits if not h.exact]
    return ResolveEntitiesResponse(status="ambiguous", candidates=[_candidate(h, req.kind) for h in ordered[: req.limit]])


# --- query_facts -----------------------------------------------------------------------------------------------


def _stored_fields(field_ids: list[str], catalog: list[MetricDef]) -> dict[str, str]:
    """Requested id -> the stored field (or `tp_*` metric) it reads. Built-ins map through Phase 1.3."""
    by_id = {m.field_id: m for m in catalog}
    builtin_sources = {m.source_field_id for m in catalog if m.source_kind == "builtin" and m.source_field_id}
    out: dict[str, str] = {}
    for fid in field_ids:
        m = by_id.get(fid)
        if m is not None and m.source_kind == "builtin":
            if m.source_field_id:
                out[fid] = m.source_field_id
            elif fid in _TP_METRICS:
                out[fid] = fid
            else:
                raise SemanticQueryError(f"metric {fid} is not a company fact; use aggregate_holdings")
        elif m is not None or fid in builtin_sources:
            out[fid] = fid
        else:
            raise UnknownMetricError(f"unknown field or metric: {fid}")
    return out


def _gather(
    uuids: list[str] | None, stored: Iterable[str], *, period_end: str | None, as_of: str | None,
    include_citations: bool = False, limit: int = 5000, snapshot_date: str | None = None,
) -> list[StoredFact]:
    stored = list(dict.fromkeys(stored))
    tp = [s for s in stored if s in _TP_METRICS]
    plain = [s for s in stored if s not in _TP_METRICS]
    facts: list[StoredFact] = []
    if plain:
        facts += registry.get("FactSource").facts(
            uuids, plain, period_end=period_end, as_of=as_of, include_citations=include_citations, limit=limit,
            snapshot_date=snapshot_date,
        )
    if tp:
        facts += registry.get("TransitionSource").plan_metrics(uuids, tp)
    return facts


def query_facts(req: QueryFactsRequest, principal: Principal) -> QueryFactsResponse:
    catalog = _catalog()
    mapping = _stored_fields(req.field_ids, catalog)
    uuids, unmapped = _company_refs(req.company_ids)
    facts = _gather(uuids, mapping.values(), period_end=req.period_end, as_of=req.as_of,
                    include_citations=req.include_citations, limit=req.limit)
    picked = _Picked(facts, req.trust_floor, principal)
    requested_for: dict[str, list[str]] = defaultdict(list)
    for fid, stored in mapping.items():
        requested_for[stored].append(fid)
    rows = [
        FactRow(
            company_id=sf.company_uuid, field_id=fid, stored_field_id=sf.field_id, period_end=sf.period_end,
            basis=sf.basis, value=sf.value, unit=sf.unit, canonical_value=sf.canonical_value,
            canonical_unit=sf.canonical_unit, tier=TrustTier(sf.tier), source=sf.source, valid_from=_ts(sf),
            citations=list(sf.citations),
        )
        for sf, _ in picked.rows for fid in requested_for[sf.field_id]
    ][: req.limit]
    missing = 0
    if uuids is not None:
        have = {(r.company_id, r.field_id) for r in rows}
        missing = sum((cid, fid) not in have for cid in uuids for fid in req.field_ids)
        missing += len(unmapped) * len(req.field_ids)
    involved = uuids if uuids is not None else [r.company_id for r in rows]
    envelope = picked.envelope(req.trust_floor, req.as_of, missing_count=missing, unmapped_keys=unmapped,
                               restricted_issuers=_restricted(involved))
    return QueryFactsResponse(rows=rows, provenance=envelope)


# --- aggregate_holdings ----------------------------------------------------------------------------------------


class _Values:
    """Values of one metric for a set of holdings, keyed by (company, snapshot date), with what the provenance
    envelope needs. `by_company` is each company's value at the latest snapshot that holds it."""

    def __init__(self) -> None:
        self.by_key: dict[tuple[str, str], tuple[StoredFact, Pick]] = {}
        self.filtered: set[str] = set()

    def at(self, company: str | None, snapshot: str) -> StoredFact | None:
        hit = self.by_key.get((company, snapshot)) if company else None
        return hit[0] if hit else None

    @property
    def _latest(self) -> dict[str, tuple[StoredFact, Pick]]:
        out: dict[str, tuple[str, tuple[StoredFact, Pick]]] = {}
        for (cid, snap), hit in self.by_key.items():
            if cid not in out or snap > out[cid][0]:
                out[cid] = (snap, hit)
        return {cid: hit for cid, (_snap, hit) in out.items()}

    @property
    def by_company(self) -> dict[str, StoredFact]:
        return {cid: hit[0] for cid, hit in self._latest.items()}

    @property
    def picked(self) -> list[tuple[StoredFact, Pick]]:
        return list(self._latest.values())


def _fact_values(
    stored: str, holdings: list[HoldingRow], floor: TrustFloor, principal: Principal, as_of: str | None,
) -> _Values:
    """For each held company and each snapshot date holding it: the fact Phase 1.2 picks with the latest
    period_end on or before that date (spec Phase 2.2 defaults). Data points resolve as of the snapshot date,
    exactly as `compute_waci` does."""
    out = _Values()
    by_date: dict[str, set[str]] = defaultdict(set)
    for h in holdings:
        if h.company_uuid:
            by_date[h.as_of_date].add(h.company_uuid)
    for snap, companies in sorted(by_date.items()):
        facts = _gather(sorted(companies), [stored], period_end=None, as_of=as_of, snapshot_date=snap)
        picked = _Picked(facts, floor, principal)
        out.filtered |= picked.filtered
        for sf, pick in picked.rows:
            if sf.period_end is not None and sf.period_end > snap:
                continue
            key = (sf.company_uuid, snap)
            current = out.by_key.get(key)
            if current is None or (sf.period_end or "") > (current[0].period_end or ""):
                out.by_key[key] = (sf, pick)
    return out


def _amount(sf: StoredFact, target: str | None, warnings: set[str]) -> float | None:
    """The fact as one number in `target` (FX-converted where a rate exists); None, with a warning, otherwise."""
    if sf.canonical_value is not None and sf.canonical_unit and (target is None or sf.canonical_unit == target):
        return float(sf.canonical_value)
    value, unit = (sf.canonical_value, sf.canonical_unit) if sf.canonical_unit else (_number(sf.value), sf.unit)
    if value is None:
        return None
    if target is None or unit is None or unit == target:
        return float(value)
    converted = registry.get("FactSource").convert(float(value), unit, target, sf.period_end)
    if converted is None:
        warnings.add(f"no_fx_rate:{unit}")
    return converted


class _Result:
    def __init__(self, value: float | None = None, numerator: int | None = None, denominator: int | None = None):
        self.value, self.numerator_count, self.denominator_count = value, numerator, denominator
        self.covered: set[str] = set()  # companies whose value went into the figure
        self.picked: list[tuple[StoredFact, Pick]] = []
        self.filtered: set[str] = set()
        self.warnings: set[str] = set()
        self.missing = 0
        self.covered_mv: float | None = None


def _companies(holdings: list[HoldingRow]) -> list[str]:
    return sorted({h.company_uuid for h in holdings if h.company_uuid})


def _values_for(metric: MetricDef, holdings, floor, principal, as_of, catalog) -> _Values:
    if metric.field_id in _TP_METRICS or metric.source_kind != "builtin" or metric.source_field_id:
        return _fact_values(metric.source_field_id or metric.field_id, holdings, floor, principal, as_of)
    if metric.domain == "rd_lab":
        raise SemanticQueryError(f"metric {metric.field_id} needs the R&D Lab adapter, not registered yet")
    raise SemanticQueryError(f"metric {metric.field_id} has no per-company values")


def _sum(metric: MetricDef, holdings, floor, principal, as_of, catalog) -> _Result:
    if metric.field_id == "market_value_eur":
        return _Result(round(sum(h.market_value_eur for h in holdings), 2))
    vals = _values_for(metric, holdings, floor, principal, as_of, catalog)
    res = _Result()
    res.picked, res.filtered = vals.picked, vals.filtered
    total = 0.0
    for cid in _companies(holdings):
        sf = vals.by_company.get(cid)
        amount = _amount(sf, metric.canonical_unit, res.warnings) if sf else None
        if amount is None:
            res.missing += 1
            continue
        total += amount
        res.covered.add(cid)
    res.value = total if res.covered else None
    res.missing += sum(1 for h in holdings if not h.company_uuid)
    return res


def _ratio(metric: MetricDef, holdings, floor, principal, as_of, catalog) -> _Result:
    num_m = _metric(metric.numerator_field_id or "", catalog)
    den_m = _metric(metric.denominator_field_id or "", catalog)
    unit = num_m.canonical_unit or den_m.canonical_unit
    num = _values_for(num_m, holdings, floor, principal, as_of, catalog)
    den = _values_for(den_m, holdings, floor, principal, as_of, catalog)
    res = _Result()
    res.picked, res.filtered = num.picked + den.picked, num.filtered | den.filtered
    n_sum = d_sum = 0.0
    for cid in _companies(holdings):
        n = _amount(num.by_company[cid], unit, res.warnings) if cid in num.by_company else None
        d = _amount(den.by_company[cid], unit, res.warnings) if cid in den.by_company else None
        if n is None or d is None:
            res.missing += 1
            continue
        n_sum, d_sum = n_sum + n, d_sum + d
        res.covered.add(cid)
    res.missing += sum(1 for h in holdings if not h.company_uuid)
    res.numerator_count = res.denominator_count = len(res.covered)
    if res.covered and d_sum:
        res.value = n_sum / d_sum
    elif res.covered:
        res.warnings.add("zero_denominator")
    return res


def _weighted(metric: MetricDef, holdings, floor, principal, as_of, catalog) -> _Result:
    """Each holding weighted with its company's value as of the holding's own snapshot date."""
    vals = _values_for(metric, holdings, floor, principal, as_of, catalog)
    numbers = [_number(sf.value) if (sf := vals.at(h.company_uuid, h.as_of_date)) else None for h in holdings]
    res = _Result(registry.get("HoldingsSource").weighted_average(holdings, numbers))
    used = {(h.company_uuid, h.as_of_date) for h, v in zip(holdings, numbers, strict=True) if v is not None}
    res.picked = [vals.by_key[k] for k in sorted(used)]
    res.filtered = vals.filtered
    res.covered = {cid for cid, _snap in used}
    res.missing = sum(v is None for v in numbers)
    res.covered_mv = sum(h.market_value_eur for h, v in zip(holdings, numbers, strict=True) if v is not None)
    return res


def _pcaf(metric: MetricDef, holdings, floor, principal, as_of, catalog) -> _Result:
    out = registry.get("HoldingsSource").financed_emissions(holdings, allowed_tiers(floor))
    res = _Result(out["financed_emissions_tco2e"])
    res.missing = int(out["uncovered_holding_count"])
    res.covered_mv = float(out["covered_market_value_eur"])
    return res


def _count(metric: MetricDef, holdings, floor, principal, as_of, catalog, distinct: bool) -> _Result:
    if metric.field_id == "holding_count":
        return _Result(float(len(holdings)))
    if metric.field_id in _STEWARDSHIP_COUNTS:
        counts = registry.get("StewardshipSource").open_counts(_companies(holdings), metric.field_id)
        res = _Result(float(sum(counts.values())))
        res.covered = set(counts)
        return res
    vals = _values_for(metric, holdings, floor, principal, as_of, catalog)
    res = _Result()
    res.picked, res.filtered, res.covered = vals.picked, vals.filtered, set(vals.by_company)
    res.missing = len(_companies(holdings)) - len(vals.by_company) + sum(1 for h in holdings if not h.company_uuid)
    if distinct:
        res.value = float(len({json.dumps(sf.value, sort_keys=True, default=str) for sf in vals.by_company.values()}))
    else:
        res.value = float(len(vals.by_company))
    return res


def _latest(metric: MetricDef, holdings, floor, principal, as_of, catalog) -> _Result:
    vals = _values_for(metric, holdings, floor, principal, as_of, catalog)
    if len(vals.by_company) != 1:
        raise InvalidAggregationError(
            f"aggregation 'latest' for {metric.field_id} needs exactly one company with a value; got {len(vals.by_company)}")
    (cid, sf), = vals.by_company.items()
    res = _Result(_number(sf.value))
    res.picked, res.filtered, res.covered = vals.picked, vals.filtered, {cid}
    return res


def _weight_pct(holdings: list[HoldingRow], totals: dict[str, float]) -> float | None:
    """The holdings' share of the market value of all holdings (`totals`: per portfolio, before filters) of the
    portfolios that hold at least one of them, in percent (spec code-mode-eval D8); None when there are none or the
    total is 0."""
    total = sum(totals[p] for p in {h.portfolio_id for h in holdings})
    return sum(h.market_value_eur for h in holdings) * 100 / total if holdings and total else None


def _compute(agg: AggregationPolicy, metric: MetricDef, holdings, floor, principal, as_of, catalog, *,
             totals: dict[str, float]) -> _Result:
    args = (metric, holdings, floor, principal, as_of, catalog)
    if agg == P.SUM and metric.field_id == "portfolio_weight_pct":
        return _Result(_weight_pct(holdings, totals))
    if agg == P.SUM:
        return _sum(*args)
    if agg == P.RATIO_OF_SUMS:
        return _ratio(*args)
    if agg == P.MV_WEIGHTED_AVG:
        return _weighted(*args)
    if agg == P.EVIC_WEIGHTED:
        return _pcaf(*args)
    if agg in (P.COUNT, P.COUNT_DISTINCT):
        return _count(*args, distinct=agg == P.COUNT_DISTINCT)
    return _latest(*args)


def _envelope(res: _Result, holdings: list[HoldingRow], floor: TrustFloor, as_of: str | None) -> ProvenanceEnvelope:
    total_mv = sum(h.market_value_eur for h in holdings)
    covered_mv = res.covered_mv
    if covered_mv is None:
        covered_mv = sum(h.market_value_eur for h in holdings if h.company_uuid in res.covered) if res.covered else None
    if covered_mv is None and res.value is not None and not res.picked:  # holdings-only metrics cover every holding
        covered_mv = total_mv
    unresolved_mv = sum(h.market_value_eur for h in holdings if not h.company_uuid)
    tiers: dict[str, int] = defaultdict(int)
    for sf, _ in res.picked:
        tiers[sf.tier] += 1
    simulated = tiers.get(TrustTier.SIMULATED.value, 0)
    dates = sorted({h.as_of_date for h in holdings})
    return ProvenanceEnvelope(
        trust_floor=floor, as_of=as_of or (dates[-1] if dates else None), coverage_by_tier=dict(tiers),
        missing_count=res.missing,
        covered_weight_pct=round(covered_mv / total_mv * 100, 4) if total_mv and covered_mv is not None else None,
        unresolved_weight_pct=round(unresolved_mv / total_mv * 100, 4) if total_mv else None,
        conflicting_sources_count=sum(p.conflicting for _, p in res.picked), simulated_count=simulated,
        simulated_note=SIMULATED_NOTE.format(n=simulated, total=len(res.picked)) if simulated else "",
        licences=sorted({sf.licence for sf, _ in res.picked if sf.licence}),
        filtered_unentitled_sources=sorted(res.filtered),
        restricted_issuers=_restricted(_companies(holdings)),
        warnings=sorted(res.warnings | {w for _, p in res.picked for w in p.warnings}),
    )


def aggregate_holdings(req: AggregateHoldingsRequest, principal: Principal) -> AggregateHoldingsResponse:
    if HOLDINGS_GRANT not in principal.roles:
        raise SemanticAccessError(f"Requires role '{HOLDINGS_GRANT}'")
    catalog = _catalog()
    metric = _metric(req.metric_id, catalog)
    agg = check_aggregation(metric.field_id, metric.aggregation_policy, req.aggregation or metric.aggregation_policy)
    for key in req.filters:
        if key not in GROUP_DIMENSIONS:
            raise SemanticQueryError(f"unknown filter dimension: {key}; allowed: {', '.join(GROUP_DIMENSIONS)}")
    source = registry.get("HoldingsSource")
    pids = source.portfolio_ids() if req.portfolio_ids is None else req.portfolio_ids
    everything = source.holdings(pids, req.as_of)
    totals: dict[str, float] = defaultdict(float)
    for h in everything:
        totals[h.portfolio_id] += h.market_value_eur
    holdings = [h for h in everything if all(h.dimensions.get(k) == v for k, v in req.filters.items())]
    res = _compute(agg, metric, holdings, req.trust_floor, principal, req.as_of, catalog, totals=totals)
    groups = None
    if req.group_by:
        by_key: dict[str, list[HoldingRow]] = defaultdict(list)
        for h in holdings:
            by_key[h.dimensions.get(req.group_by) or "(unresolved)"].append(h)
        groups = []
        for key in sorted(by_key):
            g = _compute(agg, metric, by_key[key], req.trust_floor, principal, req.as_of, catalog,
                         totals=totals)
            groups.append(AggregateGroup(key=key, value=g.value,
                                         provenance=_envelope(g, by_key[key], req.trust_floor, req.as_of)))
    return AggregateHoldingsResponse(
        metric_id=metric.field_id, aggregation=agg.value, value=res.value, numerator_count=res.numerator_count,
        denominator_count=res.denominator_count, groups=groups,
        provenance=_envelope(res, holdings, req.trust_floor, req.as_of),
    )


# --- query_stewardship, query_operations -----------------------------------------------------------------------


def query_stewardship(req: QueryStewardshipRequest, principal: Principal) -> QueryStewardshipResponse:
    uuids, unmapped_refs = _company_refs(req.company_ids)
    rows, unmapped_keys = registry.get("StewardshipSource").engagements(
        uuids, status=req.status, theme=req.theme, include_commitments=req.include_commitments,
        include_votes=req.include_votes,
    )
    out = [EngagementRow(**r) for r in rows]
    envelope = ProvenanceEnvelope(
        trust_floor=DEFAULT_TRUST_FLOOR, as_of=None, coverage_by_tier={}, missing_count=len(unmapped_refs),
        unmapped_keys=sorted(set(unmapped_keys) | set(unmapped_refs)),
        restricted_issuers=_restricted(r.company_id for r in out if r.company_id),
    )
    return QueryStewardshipResponse(rows=out, provenance=envelope)


def _matches(row: dict, filters: dict, contains: str | None) -> bool:
    if any(row.get(k) != v for k, v in filters.items()):
        return False
    return not contains or contains.casefold() in json.dumps(row, default=str).casefold()


def query_operations(req: QueryOperationsRequest) -> QueryOperationsResponse:
    rows = [r for r in registry.get("OperationsSource").rows(req.target) if _matches(r, req.filters, req.contains)]
    envelope = ProvenanceEnvelope(trust_floor=DEFAULT_TRUST_FLOOR, as_of=None, coverage_by_tier={}, missing_count=0)
    return QueryOperationsResponse(target=req.target, total=len(rows), rows=rows[: req.limit], provenance=envelope)


# --- Slice 3: traverse_relations and query_themes (R&D Lab and optional graph stores) --------------------------

MAX_DEPTH = 3
MAX_EDGES_PER_RELATION = 500


class UnknownEntityError(LookupError):
    """A dossier or taxonomy id that names nothing; HTTP 404."""


def check_company_ids(ids: list[str]) -> None:
    """Each id is a canonical UUID or a typed id (`ISIN:...`, ...); else UnresolvedEntityReference (D8)."""
    for raw in ids:
        if _TYPED_ID.match(raw.strip()):
            continue
        try:
            UUID(raw)
        except ValueError:
            raise UnresolvedEntityReference(UNRESOLVED_REFERENCE) from None


def split_company_id(raw: str) -> tuple[str | None, str]:
    """(scheme, value) for a typed id, (None, uuid) for a canonical UUID; call `check_company_ids` first."""
    raw = raw.strip()
    if _TYPED_ID.match(raw):
        scheme, _, value = raw.partition(":")
        return scheme, value
    return None, raw


# --- traverse_relations ----------------------------------------------------------------------------------------


class TraverseRelationsRequest(BaseModel):
    start_kind: EntityKind = EntityKind.COMPANY
    start_ids: list[str] = []
    relations: list[RelationKind] = Field(min_length=1)
    depth: int = Field(1, ge=1, le=MAX_DEPTH)
    as_of: date | None = None
    trust_floor: TrustFloor = DEFAULT_TRUST_FLOOR


class RelationEdge(BaseModel):
    hop: int
    source_kind: EntityKind
    source: str | None = Field(description="Canonical id (company UUID, value-chain node id); None when unmapped.")
    source_key: str = Field(description="The key in the backing store (company id, EXIOBASE node id).")
    target_kind: EntityKind
    target: str | None
    target_key: str
    attributes: dict[str, Any] = {}


class RelationResult(BaseModel):
    available: bool
    unavailable_reason: str | None = None
    edges: list[RelationEdge] = []


class TraverseRelationsResponse(BaseModel):
    relations: dict[str, RelationResult]
    provenance: ProvenanceEnvelope


def traverse_relations(req: TraverseRelationsRequest, source: Any) -> TraverseRelationsResponse:
    """Multi-hop traversal (`depth <= 3`) through the registered `RelationSource`."""
    if req.start_kind == EntityKind.COMPANY:
        check_company_ids(req.start_ids)
    unsupported = [r for r in dict.fromkeys(req.relations) if r not in source.traversable]
    if unsupported:
        raise SemanticQueryError(
            f"relation '{unsupported[0]}' is not traversable; traversable: {', '.join(sorted(source.traversable))}")
    return source.traverse(req)


# --- query_themes ----------------------------------------------------------------------------------------------

ExposureTier = Literal["pure_play", "significant", "minor", "none"]
EXPOSURE_TIER_ORDER: tuple[str, ...] = ("pure_play", "significant", "minor", "none")


class QueryThemesRequest(BaseModel):
    dossier_id: str | None = None
    taxonomy_id: str | None = None
    company_ids: list[str] | None = None
    include_notes: bool = False
    include_exposures: bool = True
    min_tier: ExposureTier | None = Field(None, description="Keep exposures whose best exposure estimate is at least this.")
    trust_floor: TrustFloor = DEFAULT_TRUST_FLOOR


class ThemeDossierSummary(BaseModel):
    dossier_id: str
    name: str
    status: str
    origin: str
    taxonomy_id: str | None


class EmergingCandidateSummary(BaseModel):
    run_id: str
    theme_id: str
    theme_name: str
    status: str
    description: str


class TaxonomySummary(BaseModel):
    taxonomy_id: str
    version: int
    name: str
    status: str
    ratified_by: str | None


class ActivitySummary(BaseModel):
    activity_id: str
    name: str
    in_scope_description: str


class NoteCitationRef(BaseModel):
    source_id: str
    quote: str
    page: int | None = None
    title: str | None = None
    url: str | None = None


class NoteItemSummary(BaseModel):
    section: str
    title: str
    text: str
    citations: list[NoteCitationRef]


class ThemeNoteSummary(BaseModel):
    round: int
    taxonomy_version: int
    status: str
    approved_by: str | None
    approved_at: str | None
    items: list[NoteItemSummary]
    citations: list[NoteCitationRef] = Field(description="Every citation of the note's items, in item order.")


class IndirectExposure(BaseModel):
    upstream: float
    downstream: float


class ThemePathway(BaseModel):
    """Why a company is exposed: an activity its run included, and that activity's path to the theme in the graph."""

    activity_id: str
    node_id: str
    distance: int | None = Field(description="Least weight to the theme node; None when the node cannot reach it.")
    path: list[str] = Field(description="Edge ids from the activity node to the theme node; empty when distance is None.")


class ThemeExposure(BaseModel):
    company_id: str | None = Field(description="Canonical company UUID; None when the run company does not bridge.")
    company_key: str = Field(description="The company's id in the theme run.")
    issuer_key: str
    name: str
    taxonomy_id: str
    run_id: str
    exposure_tier: ExposureTier
    direct: float | None = Field(description="Layer 1: direct revenue share (percent).")
    supply_chain: float | None = Field(description="Layer 2: revenue from exposed customers via SUPPLIES_TO.")
    io_indirect: IndirectExposure | None = Field(description="Layer 3: input-output (Leontief/Ghosh) exposure.")
    pathways: list[ThemePathway] = Field(
        [], description="Approved theme-graph paths of the activities the run included; see provenance.warnings.")


class QueryThemesResponse(BaseModel):
    dossier: ThemeDossierSummary | None = None
    candidate: EmergingCandidateSummary | None = None
    taxonomy: TaxonomySummary | None = None
    activities: list[ActivitySummary] = []
    notes: list[ThemeNoteSummary] = []
    exposures: list[ThemeExposure] = []
    provenance: ProvenanceEnvelope


class QueryThemeGraphRequest(BaseModel):
    taxonomy_id: str
    version: int | None = Field(None, description="Taxonomy version; None is the highest ratified one with a graph.")
    include_proposed: bool = Field(False, description="Also return proposed (not yet reviewed) nodes, edges and entries.")
    as_of: date | None = Field(None, description="Keep items whose effective window contains this date; None is today.")


def query_themes(req: QueryThemesRequest, source: Any) -> QueryThemesResponse:
    """R&D Lab read through the registered `ThemeSource`; needs a dossier, a taxonomy or company ids."""
    if not (req.dossier_id or req.taxonomy_id or req.company_ids):
        raise SemanticQueryError("pass dossier_id, taxonomy_id or company_ids")
    if req.company_ids:
        check_company_ids(req.company_ids)
    return source.query_themes(req)
