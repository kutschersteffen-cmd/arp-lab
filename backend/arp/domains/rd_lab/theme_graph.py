"""The theme knowledge graph of one taxonomy version: `init`, read, propose a node, propose an edge.

Spec theme-knowledge-graph, slices 2 and 3. The vocabulary (node kinds, relations and which kind pairs they connect) is
owned by `arp.platform.semantic.ontology`; this module reads it and never lists a relation itself. Review and entries
are in `theme_graph_review.py`, the agent read tool comes in slice 4. Everything a caller proposes starts as
`proposed`; every write on a ratified taxonomy version is refused (`require_writable`).
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, func, inspect, or_, select
from sqlalchemy.orm import Session

from arp.db.postgres_models import (
    ThemeGraphEdgeModel,
    ThemeGraphModel,
    ThemeGraphNodeModel,
    ThemeKnowledgeEntryModel,
)
from arp.db.session import transaction
from arp.domains.rd_lab.theme_graph_models import (
    EdgeIn,
    Graph,
    GraphEdge,
    GraphEntry,
    GraphNode,
    InitResult,
    NodeIn,
)
from arp.platform.semantic.ontology import THEME_GRAPH_EDGE_STORE, build_ontology
from arp.schemas.common import new_id
from arp.schemas.taxonomy import Taxonomy, TaxonomyStatus
from arp.schemas.thematic import ActivityDefinition
from arp.storage.taxonomy_store import TaxonomyStore

_SYSTEM = {"kind": "user", "id": "system"}  # who proposes what `init` copies from the taxonomy


class ThemeGraphError(Exception):
    """An error the API returns as `status_code` with `str(self)` as the detail."""

    status_code = 400


class NotFound(ThemeGraphError):
    status_code = 404


class Conflict(ThemeGraphError):
    status_code = 409


class GraphExists(Conflict):
    """`init_graph` found a graph for this taxonomy version already."""


class Invalid(ThemeGraphError):
    status_code = 422


def _open_pairs() -> dict[str, set[tuple[str, str]]]:
    """Every theme graph relation, with the (from kind, to kind) pairs open in V1 (none: the relation is not in V1)."""
    pairs: dict[str, set[tuple[str, str]]] = {}
    for r in build_ontology(value_chain_built=False).relation_kinds:
        if r.store == THEME_GRAPH_EDGE_STORE:
            pairs.setdefault(r.kind.value, set())
            if r.available:
                pairs[r.kind.value].add((r.from_kind.value, r.to_kind.value))
    return pairs


OPEN_PAIRS = _open_pairs()


def _check_relation(relation: str) -> None:
    if relation not in OPEN_PAIRS:
        raise Invalid("unknown relation")
    if not OPEN_PAIRS[relation]:
        raise Invalid(f"relation {relation} is not in V1")


def _check_kinds(relation: str, from_kind: str, to_kind: str) -> None:
    if (from_kind, to_kind) not in OPEN_PAIRS[relation]:
        raise Invalid(f"{relation} does not allow {from_kind} -> {to_kind}")


def load_taxonomy(store: TaxonomyStore, taxonomy_id: str, version: int) -> Taxonomy:
    taxonomy = store.get(taxonomy_id, version)
    if taxonomy is None:
        raise NotFound("unknown taxonomy version")
    return taxonomy


def require_writable(taxonomy: Taxonomy) -> None:
    """Every write calls this first: the graph of a ratified taxonomy version is read-only."""
    if taxonomy.status == TaxonomyStatus.RATIFIED:
        raise Conflict(f"taxonomy {taxonomy.taxonomy_id} v{taxonomy.version} is ratified; its graph is read-only")


def _taxonomy_title(taxonomy: Taxonomy) -> str:
    return f"Taxonomy {taxonomy.taxonomy_id} v{taxonomy.version}"


def _seed_item(taxonomy: Taxonomy, now: datetime, quote_source: dict | None) -> dict:
    """The provenance columns of something `init` copies from the taxonomy; approved only with a source quote."""
    return {
        "taxonomy_id": taxonomy.taxonomy_id, "taxonomy_version": taxonomy.version,
        "sources": [quote_source] if quote_source else [], "status": "approved" if quote_source else "proposed",
        "proposer": _SYSTEM, "proposed_at": now, "methodology_version": "taxonomy",
    }


def _activity_source(taxonomy: Taxonomy, activity: ActivityDefinition) -> dict | None:
    """The quote that lets `init` approve an activity; the taxonomy requires one for every human-approved activity."""
    c = activity.source_citation
    if not (activity.human_approved and c):
        return None
    return {"title": _taxonomy_title(taxonomy), "url": None, "doc_id": c.doc_id, "page": c.page, "quote": c.quote}


def _theme_node(taxonomy: Taxonomy, now: datetime) -> ThemeGraphNodeModel:
    """The Theme node of a graph with no earlier version, approved by the taxonomy's own description."""
    theme = taxonomy.theme
    source = {"title": _taxonomy_title(taxonomy), "url": None, "doc_id": None, "page": None, "quote": theme.description}
    return ThemeGraphNodeModel(
        node_id=new_id("tgn"), kind="Theme", name=taxonomy.name, definition=theme.description,
        **_seed_item(taxonomy, now, source))


def _activity_rows(
    taxonomy: Taxonomy, activity: ActivityDefinition, theme_node_id: str, now: datetime
) -> tuple[ThemeGraphNodeModel, ThemeGraphEdgeModel]:
    """A BusinessActivity node for an activity of the taxonomy, with its INCLUDES_ACTIVITY edge from the theme."""
    item = _seed_item(taxonomy, now, _activity_source(taxonomy, activity))
    node = ThemeGraphNodeModel(
        node_id=new_id("tgn"), kind="BusinessActivity", name=activity.name, definition=activity.in_scope_description,
        activity_id=activity.activity_id,
        industry_codes=[{"scheme": c.system, "code": c.code} for c in activity.sector_codes], **item)
    edge = ThemeGraphEdgeModel(
        edge_id=new_id("tge"), relation="INCLUDES_ACTIVITY", from_node_id=theme_node_id, to_node_id=node.node_id, **item)
    return node, edge


def require_graph(session: Session, taxonomy: Taxonomy) -> None:
    if session.get(ThemeGraphModel, (taxonomy.taxonomy_id, taxonomy.version)) is None:
        raise NotFound("no graph")


def in_graph(model, taxonomy: Taxonomy):
    return (model.taxonomy_id == taxonomy.taxonomy_id) & (model.taxonomy_version == taxonomy.version)


def _copy_rows(session: Session, model, taxonomy_id: str, from_version: int, to_version: int) -> None:
    """Copies every row of one graph table to another version of the same taxonomy, with the same ids and statuses."""
    columns = [c.key for c in inspect(model).column_attrs]
    rows = session.scalars(select(model).where(model.taxonomy_id == taxonomy_id, model.taxonomy_version == from_version))
    session.add_all([model(**{c: getattr(row, c) for c in columns} | {"taxonomy_version": to_version}) for row in rows])
    session.flush()


def _drop_removed_activities(session: Session, taxonomy: Taxonomy) -> list[str]:
    """Deletes the activity nodes whose activity left the taxonomy, with their edges and entries; returns their ids."""
    kept = [a.activity_id for a in taxonomy.theme.activities]
    node = ThemeGraphNodeModel
    removed = sorted(session.scalars(select(node.node_id).where(
        in_graph(node, taxonomy), node.activity_id.is_not(None), node.activity_id.not_in(kept))))
    if removed:
        edge, entry = ThemeGraphEdgeModel, ThemeKnowledgeEntryModel
        session.execute(delete(edge).where(
            in_graph(edge, taxonomy), or_(edge.from_node_id.in_(removed), edge.to_node_id.in_(removed))))
        session.execute(delete(entry).where(in_graph(entry, taxonomy), entry.node_id.in_(removed)))
        session.execute(delete(node).where(in_graph(node, taxonomy), node.node_id.in_(removed)))
    return removed


def _add_missing_activities(session: Session, taxonomy: Taxonomy, now: datetime) -> list[ThemeGraphNodeModel]:
    """Adds a node and its theme edge for every activity of the taxonomy that has no live node; returns the nodes."""
    node = ThemeGraphNodeModel
    theme_id = session.scalar(select(node.node_id).where(in_graph(node, taxonomy), node.kind == "Theme"))
    has_node = set(session.scalars(select(node.activity_id).where(in_graph(node, taxonomy), node.status != "rejected")))
    rows = [_activity_rows(taxonomy, a, theme_id, now) for a in taxonomy.theme.activities if a.activity_id not in has_node]
    session.add_all([n for n, _ in rows])
    session.flush()
    session.add_all([e for _, e in rows])
    return [n for n, _ in rows]


def init_graph(taxonomy: Taxonomy, created_by: str) -> InitResult:
    """Starts the graph: copies the highest earlier version's graph, else creates the theme node; then adds a node for
    every activity that has none and removes the nodes of activities the taxonomy dropped."""
    require_writable(taxonomy)
    key = taxonomy.taxonomy_id
    with transaction() as session:
        if session.get(ThemeGraphModel, (key, taxonomy.version)):
            raise GraphExists("graph exists")
        earlier = session.scalar(select(func.max(ThemeGraphModel.taxonomy_version)).where(
            ThemeGraphModel.taxonomy_id == key, ThemeGraphModel.taxonomy_version < taxonomy.version))
        session.add(ThemeGraphModel(taxonomy_id=key, taxonomy_version=taxonomy.version, created_by=created_by,
                                    copied_from_version=earlier))
        session.flush()
        now, created = datetime.now(UTC), []
        if earlier is None:
            created = [_theme_node(taxonomy, now)]
            session.add_all(created)
            session.flush()
        else:
            for model in (ThemeGraphNodeModel, ThemeGraphEdgeModel, ThemeKnowledgeEntryModel):  # nodes first: foreign keys
                _copy_rows(session, model, key, earlier, taxonomy.version)
        created += _add_missing_activities(session, taxonomy, now)
        removed = _drop_removed_activities(session, taxonomy)
        return InitResult(created_nodes=[n.node_id for n in created], removed_nodes=removed, copied_from_version=earlier)


def _rows(session: Session, model, taxonomy: Taxonomy, order) -> list:
    return list(session.scalars(select(model).where(in_graph(model, taxonomy)).order_by(order)))


def read_graph(taxonomy: Taxonomy) -> Graph:
    with transaction() as session:
        require_graph(session, taxonomy)
        return Graph(
            taxonomy_id=taxonomy.taxonomy_id, version=taxonomy.version, taxonomy_status=taxonomy.status.value,
            nodes=[GraphNode.model_validate(n) for n in _rows(session, ThemeGraphNodeModel, taxonomy, ThemeGraphNodeModel.node_id)],
            edges=[GraphEdge.model_validate(e) for e in _rows(session, ThemeGraphEdgeModel, taxonomy, ThemeGraphEdgeModel.edge_id)],
            entries=[GraphEntry.model_validate(e) for e in _rows(session, ThemeKnowledgeEntryModel, taxonomy, ThemeKnowledgeEntryModel.entry_id)])


def _proposal_columns(taxonomy: Taxonomy) -> dict:
    """What the server adds to a proposal: the graph key, status `proposed` and the time."""
    return {"taxonomy_id": taxonomy.taxonomy_id, "taxonomy_version": taxonomy.version, "status": "proposed",
            "proposed_at": datetime.now(UTC)}


def _check_activity_id(session: Session, taxonomy: Taxonomy, activity_id: str) -> None:
    if activity_id not in {a.activity_id for a in taxonomy.theme.activities}:
        raise Invalid(f"unknown activity_id {activity_id}")
    taken = session.scalar(select(ThemeGraphNodeModel.node_id).where(
        in_graph(ThemeGraphNodeModel, taxonomy), ThemeGraphNodeModel.activity_id == activity_id,
        ThemeGraphNodeModel.status != "rejected"))
    if taken:
        raise Invalid("activity node exists")


def _check_external_ids(body: NodeIn) -> None:
    pairs = [(e.scheme, e.id) for e in body.external_ids]
    if len(set(pairs)) != len(pairs):
        raise Invalid("duplicate external id")


def insert_node(session: Session, taxonomy: Taxonomy, body: NodeIn) -> ThemeGraphNodeModel:
    """The checks and the row of a node proposal, inside the caller's transaction (also used by the JSON import)."""
    _check_external_ids(body)
    if body.activity_id is not None:
        _check_activity_id(session, taxonomy, body.activity_id)
    node = ThemeGraphNodeModel(node_id=new_id("tgn"), **_proposal_columns(taxonomy), **body.model_dump())
    session.add(node)
    session.flush()
    return node


def add_node(taxonomy: Taxonomy, body: NodeIn) -> GraphNode:
    require_writable(taxonomy)
    with transaction() as session:
        require_graph(session, taxonomy)
        if body.kind == "Theme":
            raise Invalid("graph has a theme node")
        return GraphNode.model_validate(insert_node(session, taxonomy, body))


def _end_node(session: Session, taxonomy: Taxonomy, node_id: str) -> ThemeGraphNodeModel:
    node = session.get(ThemeGraphNodeModel, (taxonomy.taxonomy_id, taxonomy.version, node_id))
    if node is None:
        raise Invalid("unknown node")
    return node


def insert_edge(session: Session, taxonomy: Taxonomy, body: EdgeIn) -> ThemeGraphEdgeModel:
    """The checks and the row of an edge proposal, inside the caller's transaction (also used by the JSON import)."""
    _check_relation(body.relation)
    start, end = _end_node(session, taxonomy, body.from_node_id), _end_node(session, taxonomy, body.to_node_id)
    if start.node_id == end.node_id:
        raise Invalid("self loop")
    _check_kinds(body.relation, start.kind, end.kind)
    twin = session.scalar(select(ThemeGraphEdgeModel.edge_id).where(
        in_graph(ThemeGraphEdgeModel, taxonomy), ThemeGraphEdgeModel.relation == body.relation,
        ThemeGraphEdgeModel.from_node_id == start.node_id, ThemeGraphEdgeModel.to_node_id == end.node_id))
    if twin:
        raise Conflict("edge exists")
    edge = ThemeGraphEdgeModel(edge_id=new_id("tge"), **_proposal_columns(taxonomy), **body.model_dump())
    session.add(edge)
    session.flush()
    return edge


def add_edge(taxonomy: Taxonomy, body: EdgeIn) -> GraphEdge:
    require_writable(taxonomy)
    with transaction() as session:
        require_graph(session, taxonomy)
        return GraphEdge.model_validate(insert_edge(session, taxonomy, body))
