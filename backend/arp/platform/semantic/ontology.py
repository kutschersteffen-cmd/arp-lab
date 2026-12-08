"""The operational ontology: entity kinds, typed relations and trust tiers (spec Phase 1.1)."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel

from arp.platform.semantic.trust import TRUST_TIER_ORDER, TrustTier


class EntityKind(StrEnum):
    COMPANY = "Company"
    SECTOR = "Sector"
    SECURITY = "Security"
    PORTFOLIO = "Portfolio"
    HOLDING = "Holding"
    FACT = "Fact"
    DOCUMENT = "Document"
    TRANSITION_BARRIER = "TransitionBarrier"
    THEME_DOSSIER = "ThemeDossier"
    EMERGING_THEME_CANDIDATE = "EmergingThemeCandidate"
    TAXONOMY = "Taxonomy"
    BUSINESS_ACTIVITY = "BusinessActivity"
    THEME_RESEARCH_NOTE = "ThemeResearchNote"
    VALUE_CHAIN_SECTOR = "ValueChainSector"
    ENGAGEMENT = "Engagement"
    VOTE_MEETING = "VoteMeeting"
    RUN = "Run"
    THEME = "Theme"
    SUB_THEME = "SubTheme"
    PRODUCT_TECHNOLOGY = "ProductTechnology"
    INPUT_MATERIAL = "InputMaterial"
    APPLICATION = "Application"


class RelationKind(StrEnum):
    HELD_IN = "HELD_IN"
    ISSUES = "ISSUES"
    HAS_FACT = "HAS_FACT"
    CITES = "CITES"
    EXPOSED_TO_THEME = "EXPOSED_TO_THEME"
    SUPPLIES_TO = "SUPPLIES_TO"
    PPA_SUPPLIES_TO = "PPA_SUPPLIES_TO"
    PARENT_OF = "PARENT_OF"
    FLOWS_TO = "FLOWS_TO"
    IN_SECTOR = "IN_SECTOR"
    SUBJECT_TO_BARRIER = "SUBJECT_TO_BARRIER"
    ORIGINATED_FROM = "ORIGINATED_FROM"
    DEFINED_BY = "DEFINED_BY"
    HAS_RESEARCH_NOTE = "HAS_RESEARCH_NOTE"
    HAS_ENGAGEMENT = "HAS_ENGAGEMENT"
    HAS_VOTE_MEETING = "HAS_VOTE_MEETING"
    # Theme graph (spec theme-knowledge-graph).
    HAS_SUBTHEME = "HAS_SUBTHEME"
    INCLUDES_ACTIVITY = "INCLUDES_ACTIVITY"
    PRODUCES = "PRODUCES"
    PROVIDES_SERVICE = "PROVIDES_SERVICE"
    USES_TECHNOLOGY = "USES_TECHNOLOGY"
    INPUT_TO = "INPUT_TO"
    COMPONENT_OF = "COMPONENT_OF"
    PROCESSED_INTO = "PROCESSED_INTO"
    USED_IN = "USED_IN"
    ENABLES = "ENABLES"
    CONTRIBUTES_TO = "CONTRIBUTES_TO"
    DRIVES_DEMAND_FOR = "DRIVES_DEMAND_FOR"
    SUBSTITUTES_FOR = "SUBSTITUTES_FOR"
    DISPLACED_BY = "DISPLACED_BY"
    REDUCES_NEED_FOR = "REDUCES_NEED_FOR"
    THREATENED_BY = "THREATENED_BY"
    DEPENDS_ON = "DEPENDS_ON"


class EntitySpec(BaseModel):
    kind: EntityKind
    key: str
    store: str
    workspaces: list[str]


class RelationSpec(BaseModel):
    kind: RelationKind
    from_kind: EntityKind
    to_kind: EntityKind
    attributes: list[str]
    store: str
    optional: bool
    available: bool
    unavailable_reason: str | None = None
    family: str | None = None  # what kind of claim a theme graph edge makes; None for the other relations


class OntologySpec(BaseModel):
    entity_kinds: list[EntitySpec]
    relation_kinds: list[RelationSpec]
    trust_tiers: list[TrustTier]


E = EntityKind
_ENTITIES: tuple[EntitySpec, ...] = tuple(EntitySpec(kind=k, key=key, store=store, workspaces=ws) for k, key, store, ws in (
    (E.COMPANY, "company_uuid", "companies + company_identifiers", ["All"]),
    (E.SECTOR, "(scheme, code)", "companies, IssuerSectorStore, standards_mapping crosswalk", ["All"]),
    (E.SECURITY, "security_id", "securities + security_resolutions", ["Data Hub", "Transition Intel"]),
    (E.PORTFOLIO, "portfolio_id", "portfolios", ["Transition Intel"]),
    (E.HOLDING, "(portfolio_id, security_id, as_of_date)", "holdings", ["Transition Intel"]),
    (E.FACT, "fact_id", "company_facts, published_facts, field_observations", ["Argus", "Data Hub", "Transition Intel"]),
    (E.DOCUMENT, "doc_id", "documents, value_citations", ["Argus", "Data Hub"]),
    (E.TRANSITION_BARRIER, "(sector, jurisdiction, criterion_id)", "barrier_facts, barrier_choices", ["Transition Intel"]),
    (E.THEME_DOSSIER, "dossier_id", "themes/dossiers", ["R&D Lab"]),
    (E.EMERGING_THEME_CANDIDATE, "(run_id, theme_id)", "emerging_themes runs", ["R&D Lab"]),
    (E.TAXONOMY, "(taxonomy_id, version)", "TaxonomyStore", ["R&D Lab"]),
    (E.BUSINESS_ACTIVITY, "(taxonomy_id, version, activity_id)", "Taxonomy.theme.activities", ["R&D Lab"]),
    (E.THEME_RESEARCH_NOTE, "(dossier_id, round)", "themes/research", ["R&D Lab"]),
    (E.VALUE_CHAIN_SECTOR, "(region, sector_code)", "EXIOBASE value_chain (optional)", ["R&D Lab"]),
    (E.ENGAGEMENT, "engagement_id", "stw_engagements, stw_objectives, stw_commitments", ["StewardIQ"]),
    (E.VOTE_MEETING, "meeting_id", "vote_meetings, vote_items, vote_decisions", ["StewardIQ"]),
    (E.RUN, "run_id", "runs", ["All"]),
    *((k, "(taxonomy_id, version, node_id)", "theme_graph_nodes", ["R&D Lab"])
      for k in (E.THEME, E.SUB_THEME, E.PRODUCT_TECHNOLOGY, E.INPUT_MATERIAL, E.APPLICATION)),
))

R = RelationKind
# (kind, from, to, attributes, store, optional)
_RELATIONS: tuple[tuple[RelationKind, EntityKind, EntityKind, list[str], str, bool], ...] = (
    (R.HELD_IN, E.SECURITY, E.PORTFOLIO, ["as_of_date", "weight", "market_value_eur"], "holdings", False),
    (R.ISSUES, E.COMPANY, E.SECURITY, [], "security_resolutions + company_identifiers", False),
    (R.HAS_FACT, E.COMPANY, E.FACT, ["period_end", "basis", "status", "valid_from", "valid_to"],
     "company_facts / published_facts", False),
    (R.CITES, E.FACT, E.DOCUMENT, ["page", "quote", "grounded"], "value_citations", False),
    (R.EXPOSED_TO_THEME, E.COMPANY, E.TAXONOMY, ["layer", "exposure_tier", "revenue_share"],
     "derived: theme run include verdicts + theme_graph_edges", False),
    (R.SUPPLIES_TO, E.COMPANY, E.COMPANY, ["revenue_share", "effective_date", "published_at"],
     "company_relations", True),
    (R.PPA_SUPPLIES_TO, E.COMPANY, E.COMPANY, ["share_pct", "effective_date", "published_at"],
     "company_relations", True),
    (R.PARENT_OF, E.COMPANY, E.COMPANY, ["share_pct", "effective_date", "published_at"], "company_relations", True),
    (R.FLOWS_TO, E.VALUE_CHAIN_SECTOR, E.VALUE_CHAIN_SECTOR, ["upstream", "downstream"], "EXIOBASE value_chain", True),
    (R.IN_SECTOR, E.COMPANY, E.SECTOR, ["scheme"], "companies + IssuerSectorStore + crosswalk", False),
    (R.SUBJECT_TO_BARRIER, E.COMPANY, E.TRANSITION_BARRIER, ["sector", "jurisdiction"], "barrier_facts", False),
    (R.ORIGINATED_FROM, E.THEME_DOSSIER, E.EMERGING_THEME_CANDIDATE, [], "Dossier", False),
    (R.DEFINED_BY, E.THEME_DOSSIER, E.TAXONOMY, [], "Dossier", False),
    (R.HAS_RESEARCH_NOTE, E.THEME_DOSSIER, E.THEME_RESEARCH_NOTE, ["round"], "themes/research", False),
    (R.HAS_ENGAGEMENT, E.COMPANY, E.ENGAGEMENT, ["status", "milestone_stage", "escalation_stage", "commitments"],
     "stw_engagements via stewardship_keys", False),
    (R.HAS_VOTE_MEETING, E.COMPANY, E.VOTE_MEETING, ["meeting_date", "items", "decisions"],
     "vote_meetings via stewardship_keys", False),
)

# Theme graph edges: relation -> (family, in V1, allowed (from, to) pairs). One RelationSpec per pair.
_THEME, _SUB, _ACT, _PROD, _MAT, _APP = (
    E.THEME, E.SUB_THEME, E.BUSINESS_ACTIVITY, E.PRODUCT_TECHNOLOGY, E.INPUT_MATERIAL, E.APPLICATION)
_THEME_GRAPH_RELATIONS: tuple[tuple[RelationKind, str, bool, tuple[tuple[EntityKind, EntityKind], ...]], ...] = (
    (R.HAS_SUBTHEME, "structural", True, ((_THEME, _SUB),)),
    (R.INCLUDES_ACTIVITY, "structural", True, ((_THEME, _ACT), (_SUB, _ACT))),
    (R.PRODUCES, "structural", True, ((_ACT, _PROD), (_ACT, _MAT))),
    (R.PROVIDES_SERVICE, "structural", True, ((_ACT, _PROD),)),
    (R.USES_TECHNOLOGY, "functional", True, ((_ACT, _PROD), (_PROD, _PROD))),
    (R.INPUT_TO, "physical", True, ((_MAT, _PROD), (_MAT, _MAT))),
    (R.COMPONENT_OF, "physical", True, ((_PROD, _PROD),)),  # always part -> whole
    (R.PROCESSED_INTO, "physical", True, ((_MAT, _MAT),)),
    (R.USED_IN, "functional", True, ((_PROD, _APP),)),
    (R.ENABLES, "functional", True, ((_PROD, _APP), (_PROD, _PROD))),
    (R.CONTRIBUTES_TO, "thematic", True, ((_APP, _THEME), (_APP, _SUB))),
    (R.DRIVES_DEMAND_FOR, "economic", True, ((_APP, _PROD), (_PROD, _MAT))),
    (R.SUBSTITUTES_FOR, "negative", True, ((_PROD, _PROD),)),
    (R.DISPLACED_BY, "negative", True, ((_ACT, _ACT), (_PROD, _PROD))),
    (R.REDUCES_NEED_FOR, "negative", False, ((_APP, _PROD),)),
    (R.THREATENED_BY, "negative", False, ((_ACT, _APP),)),
    (R.DEPENDS_ON, "economic", False, ((_ACT, _ACT),)),
)

EDGE_ATTRIBUTES = ["specificity", "dependency", "substitutability", "geography", "sources", "effective_from",
                   "effective_to", "methodology_version", "status", "reviewed_by"]
THEME_GRAPH_EDGE_STORE = "theme_graph_edges"
NOT_IN_V1 = "not_in_v1"

VALUE_CHAIN_NOT_BUILT = "value_chain_not_built"


def build_ontology(*, value_chain_built: bool) -> OntologySpec:
    """The full ontology; the optional value-chain relation carries `available` from the caller's configuration."""
    unavailable = {
        R.FLOWS_TO: None if value_chain_built else VALUE_CHAIN_NOT_BUILT,
    }
    relations = [
        RelationSpec(kind=k, from_kind=f, to_kind=t, attributes=a, store=s, optional=o,
                     available=unavailable.get(k) is None, unavailable_reason=unavailable.get(k))
        for k, f, t, a, s, o in _RELATIONS
    ]
    relations += [
        RelationSpec(kind=k, from_kind=f, to_kind=t, attributes=EDGE_ATTRIBUTES, store=THEME_GRAPH_EDGE_STORE,
                     optional=False, available=in_v1, unavailable_reason=None if in_v1 else NOT_IN_V1, family=family)
        for k, family, in_v1, pairs in _THEME_GRAPH_RELATIONS for f, t in pairs
    ]
    return OntologySpec(entity_kinds=list(_ENTITIES), relation_kinds=relations, trust_tiers=list(TRUST_TIER_ORDER))


def compact_skeleton() -> str:
    """The always-in-prompt skeleton (D12): entity kinds with keys, relation edges, trust tiers."""
    lines = ["Entities: " + "; ".join(f"{e.kind}({e.key})" for e in _ENTITIES)]
    edges = [f"{f}-[{k}{'?' if o else ''}]->{t}" for k, f, t, _a, _s, o in _RELATIONS]
    edges += [f"{f}-[{k}]->{t}" for k, _family, in_v1, pairs in _THEME_GRAPH_RELATIONS if in_v1 for f, t in pairs]
    lines.append("Relations: " + "; ".join(edges))
    lines.append("Trust tiers (high to low): " + ", ".join(TRUST_TIER_ORDER))
    return "\n".join(lines)
