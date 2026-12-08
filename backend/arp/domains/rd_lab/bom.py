"""The bill-of-materials store of a theme graph: import a file, list, show, review a line (spec
strata-electrolyser-pilot, slice 2).

A BoM belongs to one `ProductTechnology` node; each line is a sourced number that is approved or rejected on its own.
Errors are the theme graph's, so the API answers them the same way.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import NamedTuple

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.postgres_models import BomLineModel, BomModel, ThemeGraphNodeModel
from arp.db.session import transaction
from arp.domains.rd_lab.bom_models import FORMAT, Bom, BomIn, BomLine, LineIn
from arp.domains.rd_lab.theme_graph import Conflict, Invalid, NotFound, in_graph, require_graph, require_writable
from arp.domains.rd_lab.theme_graph_models import ReviewIn
from arp.domains.rd_lab.theme_graph_review import _RESULT_STATUS, _check_transition
from arp.schemas.common import new_id
from arp.schemas.taxonomy import Taxonomy


class ImportCounts(NamedTuple):
    boms: int
    lines: int


def parse_file(data: object) -> list[BomIn]:
    """The BoMs of an `arp-bom/1` file; anything else is `unsupported format`."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise Invalid("unsupported format")
    try:
        return [BomIn.model_validate(b) for b in data.get("boms") or []]
    except ValidationError as e:
        first = e.errors(include_url=False)[0]
        raise Invalid(f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}") from e


def _node(session: Session, taxonomy: Taxonomy, kind: str, name: str) -> ThemeGraphNodeModel:
    """The one non-rejected node of a kind and name in the graph."""
    node = ThemeGraphNodeModel
    found = list(session.scalars(select(node).where(
        in_graph(node, taxonomy), node.kind == kind, node.name == name, node.status != "rejected")))
    what = "product" if kind == "ProductTechnology" else "material"
    if not found:
        raise Invalid(f"unknown {what} {name}")
    if len(found) > 1:
        raise Invalid(f"ambiguous {what} {name}")
    return found[0]


def _check_numbers(prefix: str, line: LineIn) -> None:
    given = [v for v in (line.low, line.central, line.high) if v is not None]
    if not given:
        raise Invalid(f"{prefix}: no number")
    if given != sorted(given):
        raise Invalid(f"{prefix}: low, central and high are not in order")


def _insert_line(session: Session, taxonomy: Taxonomy, bom: BomModel, product: str, position: int, line: LineIn) -> None:
    prefix = f"{product}: line {position}"
    if not line.source.quote.strip():
        raise Invalid(f"{prefix}: blank quote")
    _check_numbers(prefix, line)
    material = _node(session, taxonomy, "InputMaterial", line.component or "") if line.kind == "material" else None
    session.add(BomLineModel(
        line_id=new_id("bml"), bom_id=bom.bom_id, position=position, component_node_id=material.node_id if material else None,
        proposed_by=bom.created_by, **line.model_dump(exclude={"source"}), source=line.source.model_dump()))


def import_boms(taxonomy: Taxonomy, boms: list[BomIn], created_by: str) -> ImportCounts:
    """Adds every BoM and line as `proposed`, or nothing: the first problem stops the import."""
    with transaction() as session:
        require_graph(session, taxonomy)
        require_writable(taxonomy)
        for body in boms:
            node = _node(session, taxonomy, "ProductTechnology", body.product)
            if session.scalar(select(BomModel.bom_id).where(in_graph(BomModel, taxonomy), BomModel.node_id == node.node_id)):
                raise Invalid(f"bom exists for {body.product}")
            bom = BomModel(bom_id=new_id("bom"), taxonomy_id=taxonomy.taxonomy_id, taxonomy_version=taxonomy.version,
                           node_id=node.node_id, label=body.label, created_by=created_by)
            session.add(bom)
            session.flush()
            for position, line in enumerate(body.lines, 1):
                _insert_line(session, taxonomy, bom, body.product, position, line)
            session.flush()
    return ImportCounts(len(boms), sum(len(b.lines) for b in boms))


def list_boms(taxonomy: Taxonomy, status: str | None = None) -> list[Bom]:
    """BoMs sorted by label, lines in file order; with `status`, only those lines and the BoMs that have any."""
    with transaction() as session:
        require_graph(session, taxonomy)
        rows = session.execute(
            select(BomModel, ThemeGraphNodeModel.name)
            .join(ThemeGraphNodeModel, (ThemeGraphNodeModel.taxonomy_id == BomModel.taxonomy_id)
                  & (ThemeGraphNodeModel.taxonomy_version == BomModel.taxonomy_version)
                  & (ThemeGraphNodeModel.node_id == BomModel.node_id))
            .where(in_graph(BomModel, taxonomy)).order_by(BomModel.label, BomModel.bom_id)).all()
        result = []
        for bom, product in rows:
            query = select(BomLineModel).where(BomLineModel.bom_id == bom.bom_id).order_by(BomLineModel.position)
            if status:
                query = query.where(BomLineModel.status == status)
            lines = [BomLine.model_validate(line) for line in session.scalars(query)]
            if lines or not status:
                result.append(Bom(bom_id=bom.bom_id, node_id=bom.node_id, product=product, label=bom.label, lines=lines))
        return result


def show_bom(taxonomy: Taxonomy, product: str) -> Bom:
    """The BoM of the product node of that name."""
    with transaction() as session:
        require_graph(session, taxonomy)
        node_id = _node(session, taxonomy, "ProductTechnology", product).node_id
    found = [b for b in list_boms(taxonomy) if b.node_id == node_id]
    if not found:
        raise Invalid(f"no bom for {product}")
    return found[0]


def _check_nodes_approved(session: Session, taxonomy: Taxonomy, line: BomLineModel, bom: BomModel) -> None:
    ids = {bom.node_id, line.component_node_id} - {None}
    node = ThemeGraphNodeModel
    open_ids = sorted(session.scalars(select(node.node_id).where(
        in_graph(node, taxonomy), node.node_id.in_(ids), node.status != "approved")))
    if open_ids:
        raise Conflict(f"line needs approved nodes: {', '.join(open_ids)}")


def review_line(taxonomy: Taxonomy, body: ReviewIn, reviewer: str) -> BomLine:
    """Approve or reject one line; `reviewer` is the authenticated user, checked by the router."""
    require_writable(taxonomy)
    with transaction() as session:
        require_graph(session, taxonomy)
        line = session.get(BomLineModel, body.item_id, with_for_update=True)
        bom = line and session.get(BomModel, line.bom_id)
        if bom is None or (bom.taxonomy_id, bom.taxonomy_version) != (taxonomy.taxonomy_id, taxonomy.version):
            raise NotFound("unknown item")
        _check_transition(line.status, body.decision)
        if body.decision == "approve":
            _check_nodes_approved(session, taxonomy, line, bom)
        elif not body.reason.strip():
            raise Invalid("reject needs a reason")
        line.status, line.reviewed_by, line.reviewed_at, line.review_reason = (
            _RESULT_STATUS[body.decision], reviewer, datetime.now(UTC), body.reason)
        session.flush()
        return BomLine.model_validate(line)
