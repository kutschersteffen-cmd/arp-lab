"""Knowledge entries and the review queue of a theme graph (spec theme-knowledge-graph, slice 3).

Everything enters as `proposed`. `review_item` is the only way to `approved` or `rejected`; the caller's role is checked
by the router, so `reviewer` here is the authenticated user's id and never anything from a request body.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.models import Company
from arp.db.postgres_models import ThemeGraphEdgeModel, ThemeGraphNodeModel, ThemeKnowledgeEntryModel
from arp.db.session import transaction
from arp.domains.rd_lab.theme_graph import Conflict, Invalid, NotFound, in_graph, require_graph, require_writable
from arp.domains.rd_lab.theme_graph_models import (
    EntryIn,
    GraphEdge,
    GraphEntry,
    GraphNode,
    QueueItem,
    ReviewIn,
)
from arp.schemas.common import new_id
from arp.schemas.taxonomy import Taxonomy


class _ItemKind(NamedTuple):
    model: type  # the table row
    id_column: str
    record: type  # what the API returns
    item_type: str  # the queue's name for it


# keyed by the prefix of an item id
_ITEMS = {
    "tgn": _ItemKind(ThemeGraphNodeModel, "node_id", GraphNode, "node"),
    "tge": _ItemKind(ThemeGraphEdgeModel, "edge_id", GraphEdge, "edge"),
    "tgk": _ItemKind(ThemeKnowledgeEntryModel, "entry_id", GraphEntry, "entry"),
}
_RESULT_STATUS = {"approve": "approved", "reject": "rejected"}


def insert_entry(session: Session, taxonomy: Taxonomy, body: EntryIn) -> ThemeKnowledgeEntryModel:
    """The checks and the row of an entry proposal, inside the caller's transaction (also used by the JSON import)."""
    _check_entry_target(session, taxonomy, body)
    entry = ThemeKnowledgeEntryModel(
        entry_id=new_id("tgk"), taxonomy_id=taxonomy.taxonomy_id, taxonomy_version=taxonomy.version,
        status="proposed", proposed_at=datetime.now(UTC), **body.model_dump())
    session.add(entry)
    session.flush()
    return entry


def add_entry(taxonomy: Taxonomy, body: EntryIn) -> GraphEntry:
    require_writable(taxonomy)
    with transaction() as session:
        require_graph(session, taxonomy)
        return GraphEntry.model_validate(insert_entry(session, taxonomy, body))


def _check_entry_target(session: Session, taxonomy: Taxonomy, body: EntryIn) -> None:
    """The node an entry hangs on must exist (and be an activity for a metric pattern); a reference company must exist."""
    if body.node_id is not None:
        node = session.get(ThemeGraphNodeModel, (taxonomy.taxonomy_id, taxonomy.version, body.node_id))
        if node is None:
            raise Invalid("unknown node")
        if body.kind == "metric_pattern" and node.kind != "BusinessActivity":
            raise Invalid("a metric_pattern entry needs a BusinessActivity node")
    if body.kind == "reference_company" and session.get(Company, UUID(body.body["company_uuid"])) is None:
        raise Invalid("unknown company")


def review_queue(taxonomy: Taxonomy) -> list[QueueItem]:
    """Every proposed node, edge and entry, oldest first, ties by id."""
    with transaction() as session:
        require_graph(session, taxonomy)
        queue = []
        for kind in _ITEMS.values():
            rows = session.scalars(select(kind.model).where(in_graph(kind.model, taxonomy), kind.model.status == "proposed"))
            queue += [(row.proposed_at, getattr(row, kind.id_column),
                       QueueItem(item_type=kind.item_type, item=kind.record.model_validate(row))) for row in rows]
        return [item for _, _, item in sorted(queue, key=lambda q: q[:2])]


def review_item(taxonomy: Taxonomy, body: ReviewIn, reviewer: str) -> GraphNode | GraphEdge | GraphEntry:
    require_writable(taxonomy)
    with transaction() as session:
        require_graph(session, taxonomy)
        kind = _ITEMS.get(body.item_id.split("_", 1)[0])
        # Locked until the transaction ends, so two reviews of one item run one after the other.
        row = kind and session.get(kind.model, (taxonomy.taxonomy_id, taxonomy.version, body.item_id), with_for_update=True)
        if row is None:
            raise NotFound("unknown item")
        _check_transition(row.status, body.decision)
        if isinstance(row, ThemeGraphEdgeModel) and body.decision == "approve":
            _check_edge_ends_approved(session, taxonomy, row)
        if isinstance(row, ThemeGraphNodeModel) and body.decision == "reject":
            _check_no_approved_edges(session, taxonomy, row)
        _check_evidence(row.sources, body)
        row.status, row.reviewed_by, row.reviewed_at, row.review_reason = (
            _RESULT_STATUS[body.decision], reviewer, datetime.now(UTC), body.reason)
        session.flush()
        return kind.record.model_validate(row)


def _check_transition(status: str, decision: str) -> None:
    """proposed -> approved or rejected, approved -> rejected; nothing leaves `rejected`."""
    if status == "rejected" or status == _RESULT_STATUS[decision]:
        raise Conflict(f"already {status}")


def _check_edge_ends_approved(session: Session, taxonomy: Taxonomy, edge: ThemeGraphEdgeModel) -> None:
    ends = [edge.from_node_id, edge.to_node_id]
    node = ThemeGraphNodeModel
    open_ends = sorted(session.scalars(select(node.node_id).where(
        in_graph(node, taxonomy), node.node_id.in_(ends), node.status != "approved")))
    if open_ends:
        raise Conflict(f"edge needs approved nodes: {', '.join(open_ends)}")


def _check_no_approved_edges(session: Session, taxonomy: Taxonomy, node: ThemeGraphNodeModel) -> None:
    edge = ThemeGraphEdgeModel
    live = sorted(session.scalars(select(edge.edge_id).where(
        in_graph(edge, taxonomy), edge.status == "approved",
        (edge.from_node_id == node.node_id) | (edge.to_node_id == node.node_id))))
    if live:
        raise Conflict(f"node has approved edges: {', '.join(live)}")


def _check_evidence(sources: list[dict], body: ReviewIn) -> None:
    """A reject needs a reason; an approve needs a source with a quote."""
    if body.decision == "reject" and not body.reason.strip():
        raise Invalid("reject needs a reason")
    if body.decision == "approve" and not any(s["quote"].strip() for s in sources):
        raise Invalid("approve needs a source quote")
