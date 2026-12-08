"""Request and record models of the theme graph API (spec theme-knowledge-graph, "Records").

Requests forbid unknown fields, so a caller cannot send `status` or a numeric `relevance` (A1, A3). Records are what
the API returns and what `GET /api/theme-graph/{taxonomy_id}/{version}` lists. Nothing here touches the database.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from arp.platform.semantic.trust import ProvenanceEnvelope

NodeKind = Literal["Theme", "SubTheme", "BusinessActivity", "ProductTechnology", "InputMaterial", "Application"]
Status = Literal["proposed", "approved", "rejected"]
Band = Literal["high", "medium", "low"]
Language = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{2}$")]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Record(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Source(_Request):
    title: str
    url: str | None = None
    doc_id: str | None = None
    page: int | None = None
    quote: str


class Proposer(_Request):
    kind: Literal["model", "user"]
    id: str


class IndustryCode(_Request):
    scheme: Literal["ISIC", "NACE", "NAICS", "SIC", "GICS", "CPC", "CPA", "HS"]
    code: str


class ExternalId(_Request):
    """A node's id in a public vocabulary; a Wikidata id is a `Q` number, any other id just must not be blank."""

    scheme: Literal["wikidata", "eurovoc", "eclass", "conceptnet", "bonsai"]
    id: str

    @model_validator(mode="after")
    def _id_fits_the_scheme(self):
        pattern = r"Q[1-9][0-9]*" if self.scheme == "wikidata" else r"\s*\S.*"
        if not re.fullmatch(pattern, self.id, re.DOTALL):
            raise ValueError(f"bad {self.scheme} id")
        return self


class _Proposal(_Request):
    """What a caller sends for every node and edge; the server adds ids, status and timestamps."""

    sources: list[Source] = []
    proposer: Proposer
    methodology_version: str = Field(min_length=1, max_length=40)
    effective_from: date | None = None
    effective_to: date | None = None

    @model_validator(mode="after")
    def _window_runs_forward(self):
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to is before effective_from")
        return self


class NodeIn(_Proposal):
    kind: NodeKind
    name: str = Field(min_length=1, max_length=200)
    definition: str = ""
    synonyms: list[str] = []
    abbreviations: list[str] = []
    translations: dict[Language, str] = {}
    industry_codes: list[IndustryCode] = []
    external_ids: list[ExternalId] = []
    activity_id: str | None = None

    @model_validator(mode="after")
    def _activity_id_only_on_activities(self):
        if self.activity_id is not None and self.kind != "BusinessActivity":
            raise ValueError("activity_id belongs on a BusinessActivity node")
        return self


class EdgeIn(_Proposal):
    relation: str  # a plain string: the store checks it against the ontology and answers `unknown relation`
    from_node_id: str
    to_node_id: str
    specificity: Literal["dedicated", "specialised", "multi_use", "generic"] | None = None
    dependency: Band | None = None
    substitutability: Band | None = None
    geography: list[str] = []


class _BoundaryCaseBody(_Request):
    statement: str
    verdict: Literal["in", "out"]
    reason: str


class _MetricPatternBody(_Request):
    metric: str
    unit: str
    where_reported: str


class _ReferenceCompanyBody(_Request):
    company_uuid: UUID
    expected: Literal["in", "borderline", "out"]
    reason: str


_ENTRY_BODIES = {"boundary_case": _BoundaryCaseBody, "metric_pattern": _MetricPatternBody,
                 "reference_company": _ReferenceCompanyBody}
EntryKind = Literal["boundary_case", "metric_pattern", "reference_company"]


class EntryIn(_Proposal):
    kind: EntryKind
    node_id: str | None = None
    body: dict

    @model_validator(mode="after")
    def _body_fits_the_kind(self):
        try:
            self.body = _ENTRY_BODIES[self.kind].model_validate(self.body).model_dump(mode="json")
        except ValidationError as e:
            raise ValueError(f"bad {self.kind} body: {e.errors(include_url=False, include_context=False)}") from e
        if self.kind == "metric_pattern" and self.node_id is None:
            raise ValueError("a metric_pattern entry needs a node_id")
        return self


class ReviewIn(_Request):
    item_id: str
    decision: Literal["approve", "reject"]
    reason: str


class _Item(_Record):
    sources: list[Source]
    status: Status
    proposer: Proposer
    proposed_at: datetime
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_reason: str | None
    methodology_version: str
    effective_from: date | None
    effective_to: date | None


class GraphNode(_Item):
    node_id: str
    kind: NodeKind
    name: str
    definition: str
    synonyms: list[str]
    abbreviations: list[str]
    translations: dict[str, str]
    industry_codes: list[IndustryCode]
    external_ids: list[ExternalId]
    activity_id: str | None


class GraphEdge(_Item):
    edge_id: str
    relation: str
    from_node_id: str
    to_node_id: str
    specificity: str | None
    dependency: str | None
    substitutability: str | None
    geography: list[str]


class GraphEntry(_Item):
    entry_id: str
    kind: EntryKind
    node_id: str | None
    body: dict


class QueueItem(BaseModel):
    item_type: Literal["node", "edge", "entry"]
    item: GraphNode | GraphEdge | GraphEntry


class Graph(BaseModel):
    taxonomy_id: str
    version: int
    taxonomy_status: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    entries: list[GraphEntry]


class InitResult(BaseModel):
    created_nodes: list[str]
    removed_nodes: list[str]
    copied_from_version: int | None


class ThemeGraphNode(GraphNode):
    """A node as an agent reads it: `distance` is the least weight to the theme node, `path_to_theme` its edge ids."""

    distance: int | None
    path_to_theme: list[str]


class QueryThemeGraphResponse(BaseModel):
    taxonomy_id: str
    version: int
    taxonomy_status: str
    nodes: list[ThemeGraphNode]
    edges: list[GraphEdge]
    entries: list[GraphEntry]
    provenance: ProvenanceEnvelope


class TraceNode(ThemeGraphNode):
    """A node of a trace: `step` is negative upstream of the focus, positive downstream, 0 the focus."""

    step: int


class TraceResponse(BaseModel):
    """`more` maps `str(step)` to how many nodes of that step the 50-per-step cap left out."""

    taxonomy_id: str
    version: int
    taxonomy_status: str
    focus: str
    nodes: list[TraceNode]
    edges: list[GraphEdge]
    more: dict[str, int]


class PreviewField(BaseModel):
    field_id: str
    name: str
    data_type: str


class PreviewActivity(BaseModel):
    node_id: str
    name: str
    field_count: int
    words: list[str]
    fields: list[PreviewField]


class LeftOut(BaseModel):
    node_id: str
    name: str


class SchemaPreview(BaseModel):
    """What the approved graph would give an extraction schema. Nothing is saved."""

    taxonomy_id: str
    version: int
    activities: list[PreviewActivity]
    left_out: list[LeftOut]
