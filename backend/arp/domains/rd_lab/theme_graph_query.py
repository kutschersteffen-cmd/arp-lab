"""What an agent reads of a theme graph: approved items, valid on a date, with each node's distance to the theme.

Spec theme-knowledge-graph, slice 4 (`query_theme_graph`) and slice 5 (`activity_pathways`, for `query_themes`).
`query_graph` picks the version and reads the graph; the rest takes plain records and returns plain records.
"""

from __future__ import annotations

import heapq
from collections import defaultdict
from datetime import date

from arp.db.postgres_models import ThemeGraphModel
from arp.db.session import transaction
from arp.domains.rd_lab.theme_graph import NotFound, load_taxonomy, read_graph
from arp.domains.rd_lab.theme_graph_models import (
    Graph,
    GraphEdge,
    GraphEntry,
    GraphNode,
    QueryThemeGraphResponse,
    ThemeGraphNode,
)
from arp.platform.semantic.ontology import THEME_GRAPH_EDGE_STORE, build_ontology
from arp.platform.semantic.query_engine import QueryThemeGraphRequest, ThemePathway
from arp.platform.semantic.trust import DEFAULT_TRUST_FLOOR, ProvenanceEnvelope
from arp.schemas.taxonomy import Taxonomy, TaxonomyStatus
from arp.storage.taxonomy_store import TaxonomyStore

NodePath = tuple[int, list[str]]  # (distance, edge ids from the node to the theme node)

_FREE_RELATION = "HAS_SUBTHEME"  # a sub-theme is the theme itself, one step down: distance 0
_NEGATIVE_RELATIONS = {
    r.kind.value for r in build_ontology(value_chain_built=False).relation_kinds
    if r.store == THEME_GRAPH_EDGE_STORE and r.family == "negative"
}


def _in_window(item: GraphNode | GraphEdge | GraphEntry, as_of: date) -> bool:
    return (item.effective_from is None or item.effective_from <= as_of) and (
        item.effective_to is None or item.effective_to >= as_of)


def theme_paths(theme_id: str, edges: list[GraphEdge]) -> dict[str, NodePath]:
    """The least-weight path from every node to the theme node over `edges`, undirected, leaving out negative
    relations. `HAS_SUBTHEME` weighs 0, any other edge 1. Among equal weights the path with fewer edges wins, then the
    one whose edge-id list compares smallest. A node with no path is not in the result."""
    neighbours: dict[str, list[tuple[str, str, int]]] = defaultdict(list)
    for e in edges:
        if e.relation in _NEGATIVE_RELATIONS:
            continue
        weight = 0 if e.relation == _FREE_RELATION else 1
        neighbours[e.from_node_id].append((e.to_node_id, e.edge_id, weight))
        neighbours[e.to_node_id].append((e.from_node_id, e.edge_id, weight))
    found: dict[str, NodePath] = {}
    queue: list[tuple[int, int, list[str], str]] = [(0, 0, [], theme_id)]  # weight, edge count, edge ids, node
    while queue:
        weight, count, edge_ids, node = heapq.heappop(queue)
        if node in found:
            continue
        found[node] = (weight, edge_ids)
        for other, edge_id, step in neighbours[node]:
            if other not in found:
                heapq.heappush(queue, (weight + step, count + 1, [edge_id, *edge_ids], other))
    return found


def select_items(graph: Graph, include_proposed: bool, as_of: date) -> Graph:
    """The items an agent may see: approved (and proposed, if asked), never rejected, valid on `as_of`. An edge needs
    both its nodes, an entry with a node needs that node."""
    shown = {"approved", "proposed"} if include_proposed else {"approved"}
    nodes = [n for n in graph.nodes if n.status in shown and _in_window(n, as_of)]
    ids = {n.node_id for n in nodes}
    edges = [e for e in graph.edges if e.status in shown and _in_window(e, as_of)
             and e.from_node_id in ids and e.to_node_id in ids]
    entries = [e for e in graph.entries if e.status in shown and _in_window(e, as_of)
               and (e.node_id is None or e.node_id in ids)]
    return graph.model_copy(update={"nodes": nodes, "edges": edges, "entries": entries})


def _with_distances(graph: Graph) -> list[ThemeGraphNode]:
    theme = next((n.node_id for n in graph.nodes if n.kind == "Theme"), None)
    paths = theme_paths(theme, graph.edges) if theme else {}
    nodes = []
    for n in graph.nodes:
        distance, path = paths.get(n.node_id, (None, []))
        nodes.append(ThemeGraphNode(**n.model_dump(), distance=distance, path_to_theme=path))
    return nodes


def activity_pathways(store: TaxonomyStore, taxonomy_id: str, version: int, today: date) -> dict[str, ThemePathway]:
    """Per activity id, the approved activity node's path to the theme on `today`. Raises `NotFound` without a graph."""
    graph = select_items(read_graph(load_taxonomy(store, taxonomy_id, version)), include_proposed=False, as_of=today)
    return {n.activity_id: ThemePathway(activity_id=n.activity_id, node_id=n.node_id, distance=n.distance, path=n.path_to_theme)
            for n in _with_distances(graph) if n.activity_id}


def _taxonomy_to_read(store: TaxonomyStore, req: QueryThemeGraphRequest) -> Taxonomy:
    """The requested version, else the highest ratified version that has a graph."""
    if req.version is not None:
        return load_taxonomy(store, req.taxonomy_id, req.version)
    for taxonomy in reversed(store.list_versions(req.taxonomy_id)):
        if taxonomy.status == TaxonomyStatus.RATIFIED and _has_graph(taxonomy):
            return taxonomy
    raise NotFound(f"no ratified graph for {req.taxonomy_id}")


def _has_graph(taxonomy: Taxonomy) -> bool:
    with transaction() as session:
        return session.get(ThemeGraphModel, (taxonomy.taxonomy_id, taxonomy.version)) is not None


def query_graph(store: TaxonomyStore, req: QueryThemeGraphRequest, today: date) -> QueryThemeGraphResponse:
    as_of = req.as_of or today
    taxonomy = _taxonomy_to_read(store, req)
    graph = select_items(read_graph(taxonomy), req.include_proposed, as_of)
    warnings = [f"graph of draft taxonomy v{taxonomy.version}"] if taxonomy.status == TaxonomyStatus.DRAFT else []
    return QueryThemeGraphResponse(
        taxonomy_id=graph.taxonomy_id, version=graph.version, taxonomy_status=graph.taxonomy_status,
        nodes=_with_distances(graph), edges=graph.edges, entries=graph.entries,
        provenance=ProvenanceEnvelope(trust_floor=DEFAULT_TRUST_FLOOR, as_of=as_of.isoformat(), coverage_by_tier={},
                                      missing_count=0, warnings=warnings))
