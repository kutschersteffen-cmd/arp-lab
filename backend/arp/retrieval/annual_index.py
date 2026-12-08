"""The full-text index of every universe company's latest annual report (analyst-agent-lab, slice G).

A data job over the existing stored document index (`arp/retrieval/index.py`): for each company of a named universe
(today `msci_world`, the ledger companies the STRATA import registered) it picks the latest annual report in the
documents registry, cuts it into sections and chunks and stores them for full-text search. No vectors: the
`fulltext` evidence profile ranks by Postgres full-text search alone. Safe to re-run; an indexed report is skipped.

`fetch=True` first asks the configured document sources (SEC EDGAR, ESEF, local files) for companies that have no
recent annual report registered. Companies no source can serve show up in `coverage(...).missing`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.config import Settings
from arp.db import models as m
from arp.db.company_universe import identifiers, recent_annual_filing
from arp.db.postgres_models import DocumentChunkModel
from arp.db.session import require_dsn, transaction
from arp.db.strata_import import CLASSIFICATION_SOURCE
from arp.retrieval.index import index_rows
from arp.retrieval.sections import CHUNKER_VERSION
from arp.schemas.common import CompanyRef, DocType
from arp.storage.document_store import DocumentContentStore

logger = logging.getLogger(__name__)

UNIVERSES = {"msci_world": CLASSIFICATION_SOURCE}  # universe name -> the classification source that lists its companies
FETCH_CONCURRENCY = 4


class UnknownUniverse(ValueError):
    """`str(e)` is the user-facing message."""

    def __init__(self, name: str) -> None:
        super().__init__(f"unknown universe {name}; known: {', '.join(sorted(UNIVERSES))}")


@dataclass
class Coverage:
    indexed: int
    missing: list[m.Company] = field(default_factory=list)  # no recent annual report registered, or not indexed yet

    @property
    def total(self) -> int:
        return self.indexed + len(self.missing)


@dataclass
class JobReport:
    indexed: int = 0
    unchanged: int = 0
    unreadable: int = 0
    no_report: int = 0
    failed: list[str] = field(default_factory=list)  # "<company name>: <why>"

    def summary(self) -> str:
        return (f"{self.indexed} indexed, {self.unchanged} unchanged, {self.unreadable} unreadable, "
                f"{self.no_report} without a recent annual report, {len(self.failed)} failed")


def universe_companies(session: Session, universe: str) -> list[m.Company]:
    """The ledger companies of the universe, ordered by name."""
    source = UNIVERSES.get(universe)
    if source is None:
        raise UnknownUniverse(universe)
    listed = select(m.CompanyClassification.company_id).where(
        m.CompanyClassification.source == source, m.CompanyClassification.valid_to.is_(None))
    return list(session.scalars(select(m.Company).where(m.Company.id.in_(listed)).order_by(m.Company.name, m.Company.id)))


def latest_annual_reports(session: Session, companies: list[m.Company], as_of: date) -> dict:
    """company id -> the registry row of its latest annual report published within the window before `as_of`."""
    rows = session.scalars(
        select(m.Document).where(m.Document.company_id.in_([c.id for c in companies]), recent_annual_filing(as_of))
        .order_by(m.Document.published_at.desc(), m.Document.last_seen_at.desc(), m.Document.doc_id))
    latest: dict = {}
    for row in rows:
        latest.setdefault(row.company_id, row)
    return latest


def _indexed_doc_ids(session: Session, rows: list[m.Document]) -> set[str]:
    return set(session.scalars(
        select(DocumentChunkModel.doc_id).where(
            DocumentChunkModel.doc_id.in_([row.doc_id for row in rows]),
            DocumentChunkModel.chunker_version == CHUNKER_VERSION).distinct()))


def coverage(session: Session, universe: str, as_of: date) -> Coverage:
    """How many of the universe's companies have their latest annual report in the full-text index."""
    companies = universe_companies(session, universe)
    latest = latest_annual_reports(session, companies, as_of)
    indexed = _indexed_doc_ids(session, list(latest.values()))
    done = {cid for cid, row in latest.items() if row.doc_id in indexed}
    return Coverage(len(done), [c for c in companies if c.id not in done])


def index_latest_annual_reports(
    settings: Settings, store: DocumentContentStore, universe: str, as_of: date, *,
    registry=None, limit: int | None = None, progress: Callable[[int, int], None] | None = None,
) -> JobReport:
    """Indexes each universe company's latest annual report; with a `registry`, fetches the missing ones first.
    One company failing never stops the others: it is listed in `JobReport.failed`."""
    dsn, report = require_dsn(settings), JobReport()
    with transaction(dsn) as session:
        companies = universe_companies(session, universe)[:limit]
        latest = latest_annual_reports(session, companies, as_of)
        if registry is not None:
            refs = _company_refs(session, [c for c in companies if c.id not in latest])
        session.expunge_all()  # the rows are read after the session closes
    if registry is not None and refs:
        report.failed += asyncio.run(_fetch(registry, [c for c in companies if c.id in refs], refs))
        with transaction(dsn) as session:
            latest = latest_annual_reports(session, companies, as_of)
            session.expunge_all()
    with transaction(dsn) as session:
        already = _indexed_doc_ids(session, list(latest.values()))
    for i, company in enumerate(companies, 1):
        _index_company(settings, store, company, latest.get(company.id), already, report)
        if progress:
            progress(i, len(companies))
    return report


def _index_company(
    settings: Settings, store: DocumentContentStore, company: m.Company, row: m.Document | None, already: set[str], report: JobReport,
) -> None:
    if row is None:
        report.no_report += 1
        return
    if row.doc_id in already:  # skip before loading the parsed text: a re-run over 1,200 reports stays cheap
        report.unchanged += 1
        return
    try:
        counts = index_rows(settings, store, [row], embed=False)
    except Exception as exc:  # noqa: BLE001 - one company's parser or database failure must not stop 1,200 others
        logger.warning("Annual report of %s not indexed", company.name, exc_info=True)
        report.failed.append(f"{company.name}: {exc!r:.200}")
        return
    report.indexed += counts.documents
    report.unchanged += counts.unchanged
    report.unreadable += counts.unreadable


async def _fetch(registry, companies: list[m.Company], refs: dict) -> list[str]:
    """Asks the sources for each company's annual report (they register what they fetch); returns the failures."""
    sem = asyncio.Semaphore(FETCH_CONCURRENCY)

    async def one(company: m.Company) -> None:
        async with sem:
            await registry.fetch_each(refs[company.id], [DocType.ANNUAL_REPORT_10K])  # fetch_all would also build document trees

    results = await asyncio.gather(*(one(c) for c in companies), return_exceptions=True)
    return [f"{c.name}: fetch {r!r:.200}" for c, r in zip(companies, results, strict=True) if isinstance(r, BaseException)]


def _company_refs(session: Session, companies: list[m.Company]) -> dict:
    ids = identifiers(session, [c.id for c in companies])
    return {c.id: CompanyRef(
        company_id=str(c.id), entity_id=c.id, name=c.name, country=c.country, sector=c.sector,
        ticker=ids.get((c.id, "TICKER")) or None, cik=ids.get((c.id, "CIK")) or None,
        lei=ids.get((c.id, "LEI")) or None, isin=ids.get((c.id, "ISIN")) or None) for c in companies}
