"""JSON export and import of a theme graph (spec theme-knowledge-graph, slice 6, format `arp-theme-graph/1`).

Export is the complete graph, every status. Import adds a file's nodes, edges and entries to a draft version as
`proposed` with new ids, through the same checks as the API, in one transaction: if any item fails nothing is written.
"""

from __future__ import annotations

from typing import NamedTuple

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.postgres_models import ThemeGraphModel, ThemeGraphNodeModel
from arp.db.session import transaction
from arp.domains.rd_lab.theme_graph import (
    Invalid,
    in_graph,
    insert_edge,
    insert_node,
    read_graph,
    require_writable,
)
from arp.domains.rd_lab.theme_graph_models import EdgeIn, EntryIn, NodeIn
from arp.domains.rd_lab.theme_graph_review import insert_entry
from arp.schemas.taxonomy import Taxonomy

FORMAT = "arp-theme-graph/1"


class ImportCounts(NamedTuple):
    nodes: int
    edges: int
    entries: int


def export_json(taxonomy: Taxonomy) -> dict:
    """The whole graph as the `arp-theme-graph/1` document: every status, sorted by id."""
    graph = read_graph(taxonomy)
    return {"format": FORMAT, "taxonomy_id": graph.taxonomy_id, "version": graph.version,
            **graph.model_dump(mode="json", include={"nodes", "edges", "entries"})}


def _proposal(model: type[BaseModel], item: dict, **changes) -> BaseModel:
    """The request model of a file item: only the fields a caller may send, so status and review fields are ignored."""
    fields = {k: v for k, v in item.items() if k in model.model_fields}
    try:
        return model.model_validate(fields | changes)
    except ValidationError as e:
        first = e.errors(include_url=False)[0]
        raise Invalid(f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}") from e


def _theme_node_id(session: Session, taxonomy: Taxonomy) -> str | None:
    return session.scalar(select(ThemeGraphNodeModel.node_id).where(
        in_graph(ThemeGraphNodeModel, taxonomy), ThemeGraphNodeModel.kind == "Theme"))


def _import_nodes(session: Session, taxonomy: Taxonomy, nodes: list[dict]) -> tuple[dict[str, str], int]:
    """Adds the file's nodes; returns the new id of each file node id and how many nodes were added. A file Theme
    node becomes the graph's theme node when it has none, else it maps onto the existing one."""
    new_ids: dict[str, str] = {}
    added = 0
    theme_id = _theme_node_id(session, taxonomy)
    for item in nodes:
        body = _proposal(NodeIn, item)
        if body.kind == "Theme" and theme_id:
            new_ids[item["node_id"]] = theme_id
            continue
        new_ids[item["node_id"]] = insert_node(session, taxonomy, body).node_id
        added += 1
        if body.kind == "Theme":
            theme_id = new_ids[item["node_id"]]
    return new_ids, added


def _repoint(new_ids: dict[str, str], node_id: str | None) -> str | None:
    """The new id of a file node id (None stays None); a node the file does not define is an error."""
    if node_id is None:
        return None
    if node_id not in new_ids:
        raise Invalid("unknown node")
    return new_ids[node_id]


def import_json(taxonomy: Taxonomy, data: dict, created_by: str) -> ImportCounts:
    """Adds the file's graph to a draft taxonomy version, creating the graph row when there is none (no seeding)."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise Invalid("unsupported format")
    require_writable(taxonomy)
    nodes, edges, entries = (data.get(k) or [] for k in ("nodes", "edges", "entries"))
    with transaction() as session:
        if session.get(ThemeGraphModel, (taxonomy.taxonomy_id, taxonomy.version)) is None:
            session.add(ThemeGraphModel(taxonomy_id=taxonomy.taxonomy_id, taxonomy_version=taxonomy.version,
                                        created_by=created_by))
            session.flush()
        new_ids, added = _import_nodes(session, taxonomy, nodes)
        for item in edges:
            changes = {k: _repoint(new_ids, item[k]) for k in ("from_node_id", "to_node_id")}
            insert_edge(session, taxonomy, _proposal(EdgeIn, item, **changes))
        for item in entries:
            insert_entry(session, taxonomy, _proposal(EntryIn, item, node_id=_repoint(new_ids, item.get("node_id"))))
    return ImportCounts(added, len(edges), len(entries))
