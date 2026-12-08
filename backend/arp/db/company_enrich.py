"""`arp db companies enrich` (spec company-data-model, slice 5): SIC codes from SEC submissions, ISIC Rev 5 codes mapped
from NACE 2.1, GLEIF parent relations and STRATA supply edges that a stored filing confirms. Each function takes its
input as arguments and returns how many rows it wrote; the caller owns the transaction."""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.companies import lookup
from arp.db.company_data import ClassRow, write_classifications
from arp.db.company_view import resolve_ref

GLEIF_PARENT = "IS_DIRECTLY_CONSOLIDATED_BY"
# STRATA relation -> (relation kind, whether the edge's source is the subject)
STRATA_KINDS = {
    "CUSTOMER_LINK": ("supplier_of", True),
    "SUPPLIER_FOUNDRY": ("supplier_of", False),
    "PPA_CUSTOMER": ("ppa_supplier_of", True),
}
_NACE_CLASS = re.compile(r"^(\d\d)\.(\d\d)$")


def enrich_sic(session: Session, submissions: Path, today: date) -> int:
    """Each company with an active CIK gets the `sic` of its `CIK<10 digits>.json` file; a missing file is skipped."""
    rows: list[ClassRow] = []
    for company_id, cik in session.execute(select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.value).where(
            m.CompanyIdentifier.scheme == m.IdScheme.CIK, m.CompanyIdentifier.valid_to.is_(None))):
        path = submissions / f"CIK{int(cik):010d}.json"
        if path.is_file() and (sic := str(json.loads(path.read_text(encoding="utf-8")).get("sic") or "").strip()):
            rows.append(ClassRow(company_id, "SIC", sic, None, "reported", "sec_sic"))
    new, changed = write_classifications(session, rows, today)
    return new + changed


def enrich_isic5(session: Session, isic_csv: Path, today: date) -> int:
    """`CC.CD` of a current NACE 2.1 class becomes ISIC Rev 5 class `CCCD` when the structure file holds that code."""
    with isic_csv.open(newline="", encoding="latin-1") as f:  # the UN file is not UTF-8
        known = {row["ISIC Rev 5 Code"].strip() for row in csv.DictReader(f)}
    rows: dict[tuple[UUID, str], ClassRow] = {}
    for company_id, nace in session.execute(select(m.CompanyClassification.company_id, m.CompanyClassification.code).where(
            m.CompanyClassification.scheme == "NACE2.1", m.CompanyClassification.valid_to.is_(None))):
        if (match := _NACE_CLASS.match(nace)) and (isic := "".join(match.groups())) in known:
            rows[(company_id, isic)] = ClassRow(company_id, "ISIC5", isic, None, "mapped", "nace_isic5")
    new, changed = write_classifications(session, list(rows.values()), today)
    return new + changed


def _stored(session: Session, subject: UUID, obj: UUID, kind: str, source: str) -> bool:
    """Any version of this relation from this source: a later run adds no second copy of the same fact."""
    return session.scalar(select(m.CompanyRelation.id).where(
        m.CompanyRelation.subject_id == subject, m.CompanyRelation.object_id == obj,
        m.CompanyRelation.kind == kind, m.CompanyRelation.source == source).limit(1)) is not None


def enrich_parents(session: Session, gleif_csv: Path, today: date) -> int:
    """`parent_of` relations from GLEIF rows `child_lei,parent_lei,relationship_type` whose two LEIs are registry companies."""
    written = 0
    with gleif_csv.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["relationship_type"].strip() != GLEIF_PARENT:
                continue
            child = lookup(session, m.IdScheme.LEI, row["child_lei"])
            parent = lookup(session, m.IdScheme.LEI, row["parent_lei"])
            if child and parent and child != parent and not _stored(session, parent, child, "parent_of", "gleif"):
                session.add(m.CompanyRelation(
                    subject_id=parent, object_id=child, kind="parent_of", source="gleif", effective_date=today,
                    published_at=today))
                written += 1
    session.flush()
    return written


def _edge_company(session: Session, live_ids: dict[str, str], live_id: str, ticker: str) -> UUID | None:
    """The constituent with that `live_company_id` by its ISIN, else the ticker."""
    isin = live_ids.get(live_id)
    return (isin and lookup(session, m.IdScheme.ISIN, isin)) or resolve_ref(session, f"TICKER:{ticker}")


def _grounding(session: Session, company_id: UUID, snippet: str, text_of: Callable[[str], str | None]) -> tuple[m.Document, str] | None:
    """The newest dated document of the company whose parsed text holds the snippet (whitespace and case ignored),
    with the passage as the document writes it."""
    pattern = re.compile(r"\s+".join(re.escape(word) for word in snippet.split()), re.IGNORECASE)
    for doc in session.scalars(select(m.Document).where(m.Document.company_id == company_id, m.Document.published_at.is_not(None))
                               .order_by(m.Document.published_at.desc())):
        if (text := text_of(doc.content_key)) and (found := pattern.search(text)):
            return doc, found.group(0)
    return None


def _grounded_edge(session: Session, edge: dict, live_ids: dict[str, str], text_of: Callable[[str], str | None]):
    """(source, target, document, passage) when both companies resolve and a filing of the source confirms the edge."""
    source = _edge_company(session, live_ids, edge["source_company_id"], edge["source_ticker"])
    target = _edge_company(session, live_ids, edge["target_company_id"], edge["target_ticker"])
    if not source or not target or source == target or not edge.get("evidence_snippet"):
        return None
    grounding = _grounding(session, source, edge["evidence_snippet"], text_of)
    return grounding and (source, target, *grounding)


def enrich_edges(session: Session, extract: dict, text_of: Callable[[str], str | None]) -> tuple[int, int]:
    """(written, dropped): a STRATA supply edge is stored only when both companies resolve and a stored filing of the
    source company contains its evidence snippet. `text_of(content_key)` is the document's parsed text, or None."""
    live_ids = {c["live_company_id"]: c["isin"] for c in extract["msci_world"]["constituents"]
                if c.get("live_company_id") and c.get("isin")}
    written = dropped = 0
    for edge in extract.get("l2_supply_chain", {}).get("edges", []):
        kind, source_supplies = STRATA_KINDS[edge["relation"]]
        if not (grounded := _grounded_edge(session, edge, live_ids, text_of)):
            dropped += 1
            continue
        source, target, doc, quote = grounded
        subject, obj = (source, target) if source_supplies else (target, source)
        if not _stored(session, subject, obj, kind, "strata"):
            session.add(m.CompanyRelation(
                subject_id=subject, object_id=obj, kind=kind, source="strata", source_doc=doc.doc_id, quote=quote,
                grounded=True, effective_date=doc.published_at, published_at=doc.published_at))
            written += 1
    session.flush()
    return written, dropped
