"""Company classifications and relations (spec company-data-model, slice 1): the CSV rules behind
`arp db companies classify`, the lines of `arp db companies show`, and the relation version in force."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.company_view import resolve_ref

COLUMNS = ("ref", "scheme", "code", "share_pct", "basis", "source")


@dataclass(frozen=True)
class ClassRow:
    company_id: UUID
    scheme: str
    code: str
    share_pct: Decimal | None
    basis: str
    source: str


def parse_classification_csv(session: Session, path: Path) -> list[ClassRow]:
    """Every row, or ValueError naming the first bad one ("row n" counts data rows from 1)."""
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = [h.strip() for h in reader.fieldnames or []]
        for c in COLUMNS:
            if c not in header:
                raise ValueError(f"missing column: {c}")
        reader.fieldnames = header
        raw_rows = list(reader)
    rows: list[ClassRow] = []
    seen: set[tuple[UUID, str, str]] = set()
    for n, raw in enumerate(raw_rows, start=1):
        v = {c: (raw.get(c) or "").strip() for c in COLUMNS}
        if (company_id := resolve_ref(session, v["ref"])) is None:
            raise ValueError(f"row {n}: unknown company {v['ref']}")
        if v["scheme"] not in m.CLASSIFICATION_SCHEMES:
            raise ValueError(f"row {n}: unknown scheme {v['scheme']}")
        if v["basis"] not in m.CLASSIFICATION_BASES:
            raise ValueError(f"row {n}: unknown basis {v['basis']}")
        share = _share(n, v["share_pct"])
        for c in ("code", "source"):
            if not v[c]:
                raise ValueError(f"row {n}: {c} is required")
        if (company_id, v["scheme"], v["code"]) in seen:
            raise ValueError(f"row {n}: duplicate {v['scheme']} {v['code']}")
        seen.add((company_id, v["scheme"], v["code"]))
        rows.append(ClassRow(company_id, v["scheme"], v["code"], share, v["basis"], v["source"]))
    return rows


def _share(n: int, text: str) -> Decimal | None:
    if not text:
        return None
    try:
        share = Decimal(text)
        if 0 < share <= 100:
            return share
    except InvalidOperation:
        pass
    raise ValueError(f"row {n}: share_pct must be greater than 0 and at most 100")


def write_classifications(session: Session, rows: list[ClassRow], today: date) -> tuple[int, int]:
    """(new, changed): an unchanged row is skipped, a changed one closes the current row and adds a new one."""
    new = changed = 0
    for r in rows:
        current = session.scalar(select(m.CompanyClassification).where(
            m.CompanyClassification.company_id == r.company_id, m.CompanyClassification.scheme == r.scheme,
            m.CompanyClassification.code == r.code, m.CompanyClassification.valid_to.is_(None)))
        if current is not None:
            if (current.share_pct, current.basis, current.source) == (r.share_pct, r.basis, r.source):
                continue
            current.valid_to = today
            session.flush()  # closes the row before its replacement takes the unique (company, scheme, code) slot
            changed += 1
        else:
            new += 1
        session.add(m.CompanyClassification(
            company_id=r.company_id, scheme=r.scheme, code=r.code, share_pct=r.share_pct, basis=r.basis,
            source=r.source, valid_from=today))
    session.flush()
    return new, changed


def relations_at(session: Session, as_of: date, *, kind: str | None = None, company_id: UUID | None = None) -> list[m.CompanyRelation]:
    """Per (subject, object, kind) the version known at `as_of` with the latest effective_date, then the latest
    published_at; only the relations that touch `company_id` when given."""
    q = select(m.CompanyRelation).where(m.CompanyRelation.effective_date <= as_of, m.CompanyRelation.published_at <= as_of)
    if kind:
        q = q.where(m.CompanyRelation.kind == kind)
    if company_id:
        q = q.where(or_(m.CompanyRelation.subject_id == company_id, m.CompanyRelation.object_id == company_id))
    best: dict[tuple, m.CompanyRelation] = {}
    for r in session.scalars(q.order_by(m.CompanyRelation.effective_date.desc(), m.CompanyRelation.published_at.desc())):
        best.setdefault((r.subject_id, r.object_id, r.kind), r)
    return list(best.values())


def company_names(session: Session, ids: set[UUID]) -> dict[UUID, str]:
    return dict(session.execute(select(m.Company.id, m.Company.name).where(m.Company.id.in_(ids))).all()) if ids else {}


def show_lines(session: Session, company_id: UUID, today: date) -> list[str]:
    lines = [session.get(m.Company, company_id).name]
    for c in session.scalars(select(m.CompanyClassification).where(
            m.CompanyClassification.company_id == company_id, m.CompanyClassification.valid_to.is_(None)
    ).order_by(m.CompanyClassification.scheme, m.CompanyClassification.code)):
        share = "-" if c.share_pct is None else format(c.share_pct.normalize(), "f")
        lines.append(f"{c.scheme} {c.code} {share}% {c.basis} ({c.source})")
    rels = relations_at(session, today, company_id=company_id)
    names = company_names(session, {i for r in rels for i in (r.subject_id, r.object_id)})
    outgoing = sorted(f"{r.kind} {names[r.object_id]} ({r.source})" for r in rels if r.subject_id == company_id)
    incoming = sorted(f"<- {r.kind} {names[r.subject_id]} ({r.source})" for r in rels if r.object_id == company_id)
    return lines + outgoing + incoming
