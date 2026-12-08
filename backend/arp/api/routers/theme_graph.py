"""Theme knowledge graph API (spec theme-knowledge-graph, slices 2 and 3): start a graph for a taxonomy version, read
it, propose nodes, edges and entries, review them. Router auth is `authorize` (viewer reads, analyst writes); a review
also needs role `approver`; errors are `ThemeGraphError`s."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_taxonomy_store
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.public import (
    Direction,
    EdgeIn,
    EntryIn,
    Graph,
    GraphEdge,
    GraphEntry,
    GraphNode,
    InitResult,
    NodeIn,
    QueueItem,
    ReviewIn,
    SchemaPreview,
    TaxonomyStore,
    TraceResponse,
)
from arp.schemas.taxonomy import Taxonomy

router = APIRouter(prefix="/api/theme-graph/{taxonomy_id}/{version}", tags=["theme-graph"])


def taxonomy_version(taxonomy_id: str, version: int, store: TaxonomyStore = Depends(get_taxonomy_store)) -> Taxonomy:
    return rd_lab.load_taxonomy(store, taxonomy_id, version)


@router.post("/init", status_code=201, response_model=InitResult)
def init(taxonomy: Taxonomy = Depends(taxonomy_version), user: Principal = Depends(current_user)) -> InitResult:
    return rd_lab.init_graph(taxonomy, user.user_id)


@router.get("", response_model=Graph)
def read(taxonomy: Taxonomy = Depends(taxonomy_version)) -> Graph:
    return rd_lab.read_graph(taxonomy)


@router.get("/trace", response_model=TraceResponse)
def trace(
    node: str,
    direction: Direction = "both",
    depth: int = Query(2, ge=1, le=3),
    include_proposed: bool = True,
    taxonomy: Taxonomy = Depends(taxonomy_version),
) -> TraceResponse:
    return rd_lab.trace_graph(rd_lab.read_graph(taxonomy), node, direction, depth, include_proposed, datetime.now(UTC).date())


@router.get("/schema-preview", response_model=SchemaPreview)
def schema_preview(taxonomy: Taxonomy = Depends(taxonomy_version)) -> SchemaPreview:
    return rd_lab.preview_schema(rd_lab.read_graph(taxonomy), taxonomy.taxonomy_id, taxonomy.version, datetime.now(UTC).date())


@router.post("/nodes", status_code=201, response_model=GraphNode)
def propose_node(body: NodeIn, taxonomy: Taxonomy = Depends(taxonomy_version)) -> GraphNode:
    return rd_lab.add_node(taxonomy, body)


@router.post("/edges", status_code=201, response_model=GraphEdge)
def propose_edge(body: EdgeIn, taxonomy: Taxonomy = Depends(taxonomy_version)) -> GraphEdge:
    return rd_lab.add_edge(taxonomy, body)


@router.post("/entries", status_code=201, response_model=GraphEntry)
def propose_entry(body: EntryIn, taxonomy: Taxonomy = Depends(taxonomy_version)) -> GraphEntry:
    return rd_lab.add_entry(taxonomy, body)


@router.get("/queue", response_model=list[QueueItem])
def queue(taxonomy: Taxonomy = Depends(taxonomy_version)) -> list[QueueItem]:
    return rd_lab.review_queue(taxonomy)


@router.post("/review", response_model=GraphNode | GraphEdge | GraphEntry)
def review(
    body: ReviewIn, user: Principal = Depends(require_role("approver")), taxonomy: Taxonomy = Depends(taxonomy_version)
) -> GraphNode | GraphEdge | GraphEntry:
    return rd_lab.review_item(taxonomy, body, user.user_id)
