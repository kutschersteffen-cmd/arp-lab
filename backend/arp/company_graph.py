"""Supply edges between companies: one `company_relations` row of kind `supplier_of` per edge version
(supplier -> customer, spec company-data-model, slice 1). Filled from CSV by `arp theme edges import`; read by
the theme exposure layers and the semantic layer. Edge versions are never overwritten: a correction is a new row
with a later `published_at`."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.companies import company_for
from arp.db.company_data import company_names, relations_at
from arp.db.company_view import resolve_ref

# supplier_name and customer_name are accepted for the old file layout but ignored: names live in `companies`.
COLUMNS = (
    "supplier_key", "supplier_name", "customer_key", "customer_name", "revenue_share",
    "source_doc", "source_passage", "effective_date", "published_at",
)
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class Edge:
    """The version of one supplier -> customer edge in force at `as_of`; keys are registry company ids."""

    supplier_key: str
    customer_key: str
    revenue_share: float


@dataclass(frozen=True)
class EdgeRow:
    supplier_key: str
    supplier_name: str
    customer_key: str
    customer_name: str
    revenue_share: float
    source_doc: str
    source_passage: str
    effective_date: date
    published_at: date

    @property
    def version(self) -> tuple[str, str, date, date]:
        return self.supplier_key, self.customer_key, self.effective_date, self.published_at

    @property
    def values(self) -> tuple[float, str, str]:
        return self.revenue_share, self.source_doc, self.source_passage


def _conflict(n: int) -> ValueError:
    return ValueError(f"row {n}: an edge with this supplier, customer, effective_date and published_at is already stored with different values")


def _parse_row(n: int, raw: dict[str, str]) -> EdgeRow:
    v = {c: (raw.get(c) or "").strip() for c in COLUMNS}
    for c in ("supplier_key", "customer_key", "source_passage"):
        if not v[c]:
            raise ValueError(f"row {n}: {c} is required")
    if v["supplier_key"] == v["customer_key"]:
        raise ValueError(f"row {n}: a company cannot supply itself")
    try:
        share = float(v["revenue_share"])
    except ValueError:
        raise ValueError(f"row {n}: revenue_share must be a number") from None
    if not 0 < share <= 1:
        raise ValueError(f"row {n}: revenue_share must be greater than 0 and at most 1")
    dates = {}
    for c in ("effective_date", "published_at"):
        try:
            if not _DATE.match(v[c]):
                raise ValueError
            dates[c] = date.fromisoformat(v[c])
        except ValueError:
            raise ValueError(f"row {n}: {c} must be a date in YYYY-MM-DD form") from None
    return EdgeRow(
        v["supplier_key"], v["supplier_name"], v["customer_key"], v["customer_name"], share,
        v["source_doc"], v["source_passage"], dates["effective_date"], dates["published_at"],
    )


def parse_edge_csv(path: Path) -> list[EdgeRow]:
    """Every row, or ValueError naming the first bad one ("row n" counts data rows from 1)."""
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = [h.strip() for h in reader.fieldnames or []]
        for c in COLUMNS:
            if c not in header:
                raise ValueError(f"missing column: {c}")
        reader.fieldnames = header
        rows = [_parse_row(n, raw) for n, raw in enumerate(reader, start=1)]
    seen: dict[tuple, tuple] = {}
    for n, r in enumerate(rows, start=1):
        if seen.setdefault(r.version, r.values) != r.values:
            raise _conflict(n)
    return rows


def _company_id(session: Session, key: str) -> UUID | None:
    """A company id or `SCHEME:value` ref, else a 20-character LEI, else a universe key."""
    return resolve_ref(session, key) or company_for(session, issuer_key=key, issuer_scheme="LEI", universe_id=key)


def import_edges(session: Session, rows: list[EdgeRow]) -> int:
    """Stores the rows' new edge versions and returns how many; an unknown company, a company supplying itself
    or a version stored with different values raises ValueError, and the caller's transaction is not committed."""
    pending: dict[tuple, tuple] = {}
    known: dict[str, UUID | None] = {}  # keys repeat across rows; look each one up once
    for n, r in enumerate(rows, start=1):
        ids = []
        for key in (r.supplier_key, r.customer_key):
            if key not in known:
                known[key] = _company_id(session, key)
            if (cid := known[key]) is None:
                raise ValueError(f"row {n}: unknown company {key}")
            ids.append(cid)
        if ids[0] == ids[1]:
            raise ValueError(f"row {n}: a company cannot supply itself")
        version = (*ids, r.effective_date, r.published_at)
        values = (Decimal(str(r.revenue_share)) * 100, r.source_doc or None, r.source_passage)
        stored = pending.get(version) or _stored(session, *version)
        if stored is not None and stored != values:
            raise _conflict(n)
        if stored is None:
            pending[version] = values
    for (supplier, customer, effective, published), (share, doc, quote) in pending.items():
        session.add(m.CompanyRelation(
            subject_id=supplier, object_id=customer, kind="supplier_of", share_pct=share, source="csv", source_doc=doc,
            quote=quote, effective_date=effective, published_at=published))
    session.flush()
    return len(pending)


def _stored(session: Session, supplier: UUID, customer: UUID, effective: date, published: date) -> tuple | None:
    row = session.scalar(select(m.CompanyRelation).where(
        m.CompanyRelation.subject_id == supplier, m.CompanyRelation.object_id == customer,
        m.CompanyRelation.kind == "supplier_of", m.CompanyRelation.effective_date == effective,
        m.CompanyRelation.published_at == published))
    return None if row is None else (row.share_pct, row.source_doc, row.quote)


def edges_at(session: Session, as_of: date) -> tuple[list[Edge], dict[str, str]]:
    """Per supplier-customer pair, the version known at `as_of` with the latest effective_date, then
    the latest published_at; plus the name of every company those edges touch."""
    rels = relations_at(session, as_of, kind="supplier_of")
    names = company_names(session, {i for r in rels for i in (r.subject_id, r.object_id)})
    edges = [Edge(str(r.subject_id), str(r.object_id), float(r.share_pct or 0) / 100) for r in rels]
    return edges, {str(k): v for k, v in names.items()}
