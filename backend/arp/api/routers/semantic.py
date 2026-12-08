"""Read-only semantic layer: ontology, metric catalog and the query primitives (spec agent-semantic-layer-ontology)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from arp.api.auth import current_user
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.core.auth import Principal
from arp.domains.rd_lab.public import QueryThemeGraphResponse
from arp.platform.semantic import query_engine as qe
from arp.platform.semantic import registry
from arp.platform.semantic.metrics import InvalidAggregationError, MetricDef, merge_catalog, search_catalog
from arp.platform.semantic.ontology import OntologySpec, build_ontology
from arp.platform.semantic.query_engine import (
    SemanticAccessError,
    SemanticQueryError,
    UnknownEntityError,
    UnknownMetricError,
    UnresolvedEntityReference,
)
from arp.retrieval import section_search

router = APIRouter(prefix="/api/semantic", tags=["semantic"])


@router.get("/ontology", response_model=OntologySpec)
def get_ontology(settings: Settings = Depends(settings_dep)) -> OntologySpec:
    """Entity kinds, relation kinds (optional ones with `available`) and trust tiers, highest first."""
    vc = settings.value_chain_dir
    return build_ontology(value_chain_built=vc is not None and (vc / "manifest.json").is_file())


@router.get("/metrics", response_model=list[MetricDef])
def list_metrics(q: str | None = None, domain: str | None = None, include_retired: bool = False) -> list[MetricDef]:
    """Built-in, live and preset metrics with overlays applied, filtered by keyword, domain and retirement."""
    source = registry.get("MetricSource")
    catalog = merge_catalog(source.list_metrics(include_retired=include_retired), source.overlays())
    return search_catalog(catalog, q=q, domain=domain, include_retired=include_retired)


# --- Slice 2: agent-callable query primitives (D14: tags=["agent-semantic"], explicit operation_id) -----------
# Viewer and up may call them (they only read); `aggregate_holdings` also needs the holdings grant, checked in the
# engine. Mounted with its own dependency in `arp.api.main`, since `authorize` asks an analyst for every POST.

query_router = APIRouter(prefix="/api/semantic/query", tags=["agent-semantic"])


def _run(fn, *args):
    try:
        return fn(*args)
    except SemanticAccessError as exc:
        raise HTTPException(403, str(exc)) from None
    except (InvalidAggregationError, UnresolvedEntityReference, UnknownMetricError, SemanticQueryError) as exc:
        raise HTTPException(422, str(exc)) from None
    except UnknownEntityError as exc:
        raise HTTPException(404, str(exc)) from None


@query_router.post("/describe-ontology", operation_id="describe_ontology", response_model=qe.DescribeOntologyResponse)
def describe_ontology(
    req: qe.DescribeOntologyRequest, settings: Settings = Depends(settings_dep),
) -> qe.DescribeOntologyResponse:
    """Compact entity, edge and trust-tier schema, optionally for one entity kind."""
    vc = settings.value_chain_dir
    return qe.describe_ontology(req, value_chain_built=vc is not None and (vc / "manifest.json").is_file())


@query_router.post("/search-metrics", operation_id="search_metrics", response_model=qe.SearchMetricsResponse)
def search_metrics(req: qe.SearchMetricsRequest) -> qe.SearchMetricsResponse:
    """Metrics by keyword, domain, synonym, XBRL tag or id, with unit, aggregation policy and relations."""
    return _run(qe.search_metrics, req)


@query_router.post("/resolve-entities", operation_id="resolve_entities", response_model=qe.ResolveEntitiesResponse)
def resolve_entities(req: qe.ResolveEntitiesRequest) -> qe.ResolveEntitiesResponse:
    """Free text or a typed identifier to canonical ids: `exact`, `ambiguous` (ranked candidates) or `not_found`."""
    return _run(qe.resolve_entities, req)


@query_router.post("/facts", operation_id="query_facts", response_model=qe.QueryFactsResponse)
def query_facts(req: qe.QueryFactsRequest, user: Principal = Depends(current_user)) -> qe.QueryFactsResponse:
    """Company facts at a trust floor (default `accepted`), filtered to the caller's entitled sources."""
    return _run(qe.query_facts, req, user)


@query_router.post("/aggregate-holdings", operation_id="aggregate_holdings", response_model=qe.AggregateHoldingsResponse)
def aggregate_holdings(
    req: qe.AggregateHoldingsRequest, user: Principal = Depends(current_user),
) -> qe.AggregateHoldingsResponse:
    """A metric over portfolio holdings under its aggregation policy, with coverage and weight accounting."""
    return _run(qe.aggregate_holdings, req, user)


@query_router.post("/stewardship", operation_id="query_stewardship", response_model=qe.QueryStewardshipResponse)
def query_stewardship(
    req: qe.QueryStewardshipRequest, user: Principal = Depends(current_user),
) -> qe.QueryStewardshipResponse:
    """StewardIQ engagements with objectives, commitments and (optionally) vote meetings."""
    return _run(qe.query_stewardship, req, user)


@query_router.post("/operations", operation_id="query_operations", response_model=qe.QueryOperationsResponse)
def query_operations(req: qe.QueryOperationsRequest) -> qe.QueryOperationsResponse:
    """Data Hub open issues, output catalog or feed freshness, filtered without any model call."""
    return _run(qe.query_operations, req)


@query_router.post("/traverse-relations", operation_id="traverse_relations", response_model=qe.TraverseRelationsResponse)
def traverse_relations(req: qe.TraverseRelationsRequest) -> qe.TraverseRelationsResponse:
    """Multi-hop typed traversal (`depth <= 3`) over the company relations `SUPPLIES_TO`, `PPA_SUPPLIES_TO` and
    `PARENT_OF` and optional EXIOBASE `FLOWS_TO`; an unconfigured store answers `available: false` with its
    `unavailable_reason`."""
    return _run(qe.traverse_relations, req, registry.get("RelationSource"))


@query_router.post("/themes", operation_id="query_themes", response_model=qe.QueryThemesResponse)
def query_themes(req: qe.QueryThemesRequest) -> qe.QueryThemesResponse:
    """R&D Lab: a Theme Dossier with its candidate, ratified taxonomy and activities, approved research notes and the
    3-layer company exposure (`direct`, `supply_chain`, `io_indirect`) of the newest completed theme run."""
    return _run(qe.query_themes, req, registry.get("ThemeSource"))


@query_router.post("/theme-graph", operation_id="query_theme_graph", response_model=QueryThemeGraphResponse)
def query_theme_graph(req: qe.QueryThemeGraphRequest) -> QueryThemeGraphResponse:
    """R&D Lab: the approved theme knowledge graph of a taxonomy version (nodes, edges, knowledge entries), each node
    with its `distance` (hops, sub-themes free) and `path_to_theme` (edge ids) to the theme node, valid on `as_of`."""
    return _run(registry.get("ThemeSource").query_theme_graph, req)


@query_router.post("/search-sections", operation_id="search_sections", response_model=section_search.SearchSectionsResponse)
def search_sections(req: section_search.SearchSectionsRequest) -> section_search.SearchSectionsResponse:
    """Full-text search over the stored filing chunks (`document_chunks`, current chunker version): web-search syntax,
    optional company and document-type filters; each hit is a chunk with its section heading and page."""
    return _run(section_search.search_sections, req)
