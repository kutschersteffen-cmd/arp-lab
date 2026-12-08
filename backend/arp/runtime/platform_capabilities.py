"""The 18 capabilities registered by `wire()`: 11 sandbox-lane reads, 6 plan-lane steps and 1 router-lane read.

Sandbox lane (effect `read`): the zero-LLM semantic primitives (spec agent-semantic-layer-ontology), each the
`agent-semantic` route of the same `operation_id`; its `handler` runs what that route runs (spec agent-turn-router D1).
Plan lane (effect `run`): the step kinds a plan may use (spec agent-panel-code-mode). Router lane: the
transition plan read, which only the agent turn router calls (D2)."""
from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel, Field

from arp.config import get_settings
from arp.core.auth import Principal
from arp.orchestration.step_inputs import (
    DocumentDiscovery,
    Extraction,
    IdentityResolution,
    ReportRender,
    UniverseBuild,
    XbrlFacts,
)
from arp.platform.agent.catalog import Capability
from arp.platform.semantic import query_engine as qe
from arp.platform.semantic import registry
from arp.retrieval.section_search import SearchSectionsRequest, search_sections


def _run(id: str, summary: str, model: type[BaseModel]) -> Capability:
    return Capability(id, summary, "platform", "run", "plan", model, "Result: id, run_id, companies")


def _read(id: str, summary: str, model: type[BaseModel], output: str,
          call: Callable[[BaseModel, Principal], BaseModel]) -> Capability:
    return Capability(id, summary, "platform", "read", "sandbox", model, output,
                      handler=lambda req, who: call(req, who).model_dump(mode="json"))


def _describe_ontology(req: qe.DescribeOntologyRequest, _who: Principal) -> qe.DescribeOntologyResponse:
    settings = get_settings()
    vc = settings.value_chain_dir
    return qe.describe_ontology(req, value_chain_built=vc is not None and (vc / "manifest.json").is_file())


class TransitionPlanQuery(BaseModel):
    company: str = Field(min_length=1, max_length=200)


def _transition_plan(req: TransitionPlanQuery, who: Principal) -> dict:
    """The newest transition plan assessment of a company: the card's fields plus the sentence Ask ARP shows."""
    from arp.ask import newest_transition_plan
    from arp.storage import factories

    card, text = newest_transition_plan(factories.get_run_store(), who, req.company)
    return {**(card.model_dump(mode="json") if card else {}), "answer_text": text}


PLATFORM_CAPABILITIES: tuple[Capability, ...] = (
    _read("describe_ontology", "Entity, edge and trust-tier schema of ARP's ontology.", qe.DescribeOntologyRequest,
          "DescribeOntologyResponse", _describe_ontology),
    _read("search_metrics", "Metrics by keyword, domain, synonym or XBRL tag, with unit and aggregation policy.",
          qe.SearchMetricsRequest, "SearchMetricsResponse", lambda req, _who: qe.search_metrics(req)),
    _read("resolve_entities", "Free text or an identifier to canonical ids (exact, ambiguous or not_found).",
          qe.ResolveEntitiesRequest, "ResolveEntitiesResponse", lambda req, _who: qe.resolve_entities(req)),
    _read("query_facts", "Company facts at a trust floor, filtered to the caller's entitled sources.",
          qe.QueryFactsRequest, "QueryFactsResponse", qe.query_facts),
    _read("aggregate_holdings", "A metric over portfolio holdings under its aggregation policy, with coverage.",
          qe.AggregateHoldingsRequest, "AggregateHoldingsResponse", qe.aggregate_holdings),
    _read("traverse_relations",
          "Typed multi-hop relations (SUPPLIES_TO, PPA_SUPPLIES_TO, PARENT_OF, FLOWS_TO) from companies or sectors.",
          qe.TraverseRelationsRequest, "TraverseRelationsResponse",
          lambda req, _who: qe.traverse_relations(req, registry.get("RelationSource"))),
    _read("query_themes", "R&D Lab dossiers, taxonomies, approved notes and 3-layer company exposures.",
          qe.QueryThemesRequest, "QueryThemesResponse", lambda req, _who: qe.query_themes(req, registry.get("ThemeSource"))),
    _read("search_sections", "Full-text search over the stored filing chunks, with heading, page and document type.",
          SearchSectionsRequest, "SearchSectionsResponse", lambda req, _who: search_sections(req)),
    _read("query_theme_graph", "The approved theme knowledge graph of a taxonomy version, with each node's distance to the theme.",
          qe.QueryThemeGraphRequest, "QueryThemeGraphResponse",
          lambda req, _who: registry.get("ThemeSource").query_theme_graph(req)),
    _read("query_stewardship", "StewardIQ engagements with objectives, commitments and vote meetings.",
          qe.QueryStewardshipRequest, "QueryStewardshipResponse", qe.query_stewardship),
    _read("query_operations", "Data Hub open issues, output catalog or feed freshness.", qe.QueryOperationsRequest,
          "QueryOperationsResponse", lambda req, _who: qe.query_operations(req)),
    _run("universe_build", "Build a theme universe from a saved company universe.", UniverseBuild),
    _run("document_discovery", "Find and download each company's documents.", DocumentDiscovery),
    _run("extraction", "Extract a schema's fields from each company's documents.", Extraction),
    _run("xbrl_facts", "Fetch each company's XBRL facts.", XbrlFacts),
    _run("report_render", "Draft a house deck from runs; it stops at its storyline for review.", ReportRender),
    _run("identity_resolution", "Resolve each company's website, CIK and LEI.", IdentityResolution),
    Capability("query_transition_plan", "A company's newest transition plan assessment, with its figures.",
               "transition", "read", "router", TransitionPlanQuery, "The plan card's fields and answer_text",
               handler=_transition_plan),
)
