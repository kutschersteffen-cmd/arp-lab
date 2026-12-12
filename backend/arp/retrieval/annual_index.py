"""The full-text index of every universe company's latest annual report (analyst-agent-lab, slice G).

A data job over the existing stored document index (`arp/retrieval/index.py`): for each company of a named universe
(`msci_world`: the ledger companies the STRATA import registered) it picks the latest annual report in the
documents registry, cuts it into sections and chunks and stores them for full-text search. Only a report published in the
year and a half before `as_of` counts; an older one is listed as missing, with its date. Vectors (MiniLM) are opt-in
(`embed=True`): about 1,000 chunks per report and, on a 4-core cloud container, about 6 chunks a second (CATL: 1,451 chunks in 4 minutes). An HTML filing
(SEC) has no pages, so its chunks carry numbered text pages of about 3,000 characters. Safe to re-run; an indexed report
is skipped, and one indexed with every chunk on page 1 gets its text pages.

A universe is either a named one (`UNIVERSES`) or a file of companies (`universe_file`: an index holdings .xlsx such as
`data/holdings/MSCI_EM.xlsx`, or a universe .csv/.json with name, isin, cik, country). File companies are registered in the
ledger when it does not know them yet, because a registry document needs a company row. File order is kept, so
`--limit` takes the heaviest holdings first.

`fetch=True` first asks the configured document sources (SEC EDGAR, ESEF, local files) for companies that have no
recent annual report registered. Companies no source can serve show up in `coverage(...).missing`.
"""

from __future__ import annotations

import asyncio
import csv
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from arp.config import Settings
from arp.db import models as m
from arp.db.companies import identifiers_of, normalise_identifier, resolve, resolve_company
from arp.db.company_universe import ANNUAL_DOC_TYPES, identifiers, recent_annual_filing
from arp.db.postgres_models import ChunkEmbeddingModel, DocumentChunkModel
from arp.db.session import require_dsn, transaction
from arp.db.strata_import import CLASSIFICATION_SOURCE
from arp.retrieval.index import EMBED_MODEL, index_rows, repage_row
from arp.retrieval.sections import CHUNKER_VERSION
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.storage.document_store import DocumentContentStore
from arp.universe import load_company_universe

logger = logging.getLogger(__name__)

UNIVERSES = {"msci_world": CLASSIFICATION_SOURCE}  # universe name -> the classification source that lists its companies
FETCH_CONCURRENCY = 4


class UnknownUniverse(ValueError):
    """`str(e)` is the user-facing message."""

    def __init__(self, name: str) -> None:
        super().__init__(f"unknown universe {name}; known: {', '.join(sorted(UNIVERSES))}")


@dataclass(frozen=True)
class MissingCompany:
    name: str
    isin: str
    country: str
    reason: str = ""  # why it is not covered: no report registered, too old, not indexed yet, not in the ledger


@dataclass
class Coverage:
    indexed: int
    missing: list[MissingCompany] = field(default_factory=list)  # no recent annual report indexed, or not in the ledger yet

    @property
    def total(self) -> int:
        return self.indexed + len(self.missing)


@dataclass
class JobReport:
    indexed: int = 0
    unchanged: int = 0
    unreadable: int = 0
    repaged: int = 0  # chunks of earlier indexed HTML reports that got their text page
    no_report: int = 0
    failed: list[str] = field(default_factory=list)  # "<company name>: <why>"

    def summary(self) -> str:
        repaged = f", {self.repaged} chunks got text pages" if self.repaged else ""
        return (f"{self.indexed} indexed, {self.unchanged} unchanged, {self.unreadable} unreadable, "
                f"{self.no_report} without a recent annual report, {len(self.failed)} failed{repaged}")


def universe_companies(session: Session, universe: str) -> list[m.Company]:
    """The ledger companies of the universe, ordered by name."""
    source = UNIVERSES.get(universe)
    if source is None:
        raise UnknownUniverse(universe)
    listed = select(m.CompanyClassification.company_id).where(
        m.CompanyClassification.source == source, m.CompanyClassification.valid_to.is_(None))
    return list(session.scalars(select(m.Company).where(m.Company.id.in_(listed)).order_by(m.Company.name, m.Company.id)))


SHARE_TYPES = ("Aktien", "Depository Receipts", "Preferred Stock")  # "Type of Security" values of a company's listed shares


def read_universe_file(path: Path) -> list[CompanyRef]:
    """The companies of an index holdings .xlsx (header row with Name, ISIN, Country; only the rows whose Type of Security
    is a share, not cash, futures, rights or funds) or a universe .csv/.json, in file order."""
    if path.suffix.lower() != ".xlsx":
        return load_company_universe(path)
    import openpyxl

    sheet = openpyxl.load_workbook(path, read_only=True).active
    rows = sheet.iter_rows(values_only=True)
    header = next((r for r in rows if r and "ISIN" in r and "Name" in r), None)
    if header is None:
        raise ValueError(f"{path.name}: no header row with Name and ISIN")
    col = {name: i for i, name in enumerate(header)}
    kind = col.get("Type of Security")
    return [CompanyRef(company_id=str(r[col["ISIN"]]), name=str(r[col["Name"]]), isin=str(r[col["ISIN"]]),
                       country=str(r[col["Country"]]) if "Country" in col and r[col["Country"]] else None)
            for r in rows if r and r[col["ISIN"]] and (kind is None or r[kind] in SHARE_TYPES)]


def register_universe_file(session: Session, path: Path) -> list[m.Company]:
    """The ledger companies of the file's rows, created where the ledger does not know them; file order."""
    found = []
    for ref in read_universe_file(path):
        resolved = resolve_company(session, ref)
        if resolved.company_id is not None:  # None: the row's identifiers name two different ledger companies
            found.append(session.get(m.Company, resolved.company_id))
    return found


def find_universe_file_companies(session: Session, path: Path) -> tuple[list[m.Company], list[CompanyRef]]:
    """The file's companies the ledger already knows, and the rest; creates nothing."""
    known, unknown = [], []
    for ref in read_universe_file(path):
        found = resolve(session, identifiers_of(ref), name=ref.name, allow_create=False).company_id
        company = session.get(m.Company, found) if found is not None else None
        (known if company is not None else unknown).append(company or ref)
    return known, unknown


def latest_annual_reports(session: Session, companies: list[m.Company], as_of: date) -> dict:
    """company id -> the registry row of its latest annual report published within the window before `as_of`."""
    rows = session.scalars(
        select(m.Document).where(m.Document.company_id.in_([c.id for c in companies]), recent_annual_filing(as_of))
        .order_by(m.Document.published_at.desc(), m.Document.last_seen_at.desc(), m.Document.doc_id))
    latest: dict = {}
    for row in rows:
        latest.setdefault(row.company_id, row)
    return latest


def _indexed_doc_ids(session: Session, rows: list[m.Document], *, embedded: bool = False) -> set[str]:
    """The documents with chunks; with `embedded`, only those whose chunks all have their vector."""
    ids = [row.doc_id for row in rows]
    done = set(session.scalars(
        select(DocumentChunkModel.doc_id).where(
            DocumentChunkModel.doc_id.in_(ids), DocumentChunkModel.chunker_version == CHUNKER_VERSION).distinct()))
    if not embedded:
        return done
    e, c = ChunkEmbeddingModel, DocumentChunkModel
    bare = select(c.doc_id).outerjoin(e, (e.chunk_id == c.chunk_id) & (e.embed_model == EMBED_MODEL)).where(
        c.doc_id.in_(done), c.chunker_version == CHUNKER_VERSION, e.chunk_id.is_(None)).distinct()
    return done - set(session.scalars(bare))


def _why_missing(session: Session, companies: list[m.Company], latest: dict, as_of: date) -> dict:
    """company id -> the reason it has no indexed recent annual report."""
    newest = dict(session.execute(
        select(m.Document.company_id, func.max(m.Document.published_at)).where(
            m.Document.company_id.in_([c.id for c in companies]), m.Document.doc_type.in_(ANNUAL_DOC_TYPES),
            m.Document.published_at <= as_of).group_by(m.Document.company_id)).all())

    def why(c: m.Company) -> str:
        if c.id in latest:
            return "registered, not indexed"
        return f"latest annual report too old ({newest[c.id]})" if newest.get(c.id) else "no annual report registered"

    return {c.id: why(c) for c in companies}


def coverage(session: Session, universe: str, as_of: date, universe_file: Path | None = None) -> Coverage:
    """How many of the universe's companies have their latest annual report in the full-text index. Only reads: a file
    company the ledger does not know yet counts as missing."""
    if universe_file:
        companies, unknown = find_universe_file_companies(session, universe_file)
    else:
        companies, unknown = universe_companies(session, universe), []
    latest = latest_annual_reports(session, companies, as_of)
    indexed = _indexed_doc_ids(session, list(latest.values()))
    done = {cid for cid, row in latest.items() if row.doc_id in indexed}
    left = [c for c in companies if c.id not in done]
    isin = {cid: v for (cid, scheme), v in identifiers(session, [c.id for c in left]).items() if scheme == "ISIN"}
    why = _why_missing(session, left, latest, as_of)
    missing = [MissingCompany(c.name, isin.get(c.id, ""), c.country or "", why[c.id]) for c in left]
    missing += [MissingCompany(ref.name, ref.isin or "", ref.country or "", "not in the ledger") for ref in unknown]
    return Coverage(len(done), missing)


def write_missing(missing: list[MissingCompany], out: Path) -> None:
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(("name", "isin", "country", "reason"))
        writer.writerows((c.name, c.isin, c.country, c.reason) for c in missing)


def index_latest_annual_reports(
    settings: Settings, store: DocumentContentStore, universe: str, as_of: date, *,
    universe_file: Path | None = None, registry=None, limit: int | None = None, embed: bool = False,
    progress: Callable[[int, int], None] | None = None,
) -> JobReport:
    """Indexes each universe company's latest annual report; with a `registry`, fetches the missing ones first.
    One company failing never stops the others: it is listed in `JobReport.failed`."""
    with transaction(require_dsn(settings)) as session:
        companies = (register_universe_file(session, universe_file) if universe_file else universe_companies(session, universe))[:limit]
        session.expunge_all()  # the rows are read after the session closes
    return index_companies(settings, store, companies, as_of, registry=registry, embed=embed, progress=progress)


def index_companies(
    settings: Settings, store: DocumentContentStore, companies: list[m.Company], as_of: date, *,
    registry=None, embed: bool = False, progress: Callable[[int, int], None] | None = None,
) -> JobReport:
    """The job for ledger companies the caller picked (detached rows): the same fetch and index as a universe run."""
    dsn, report = require_dsn(settings), JobReport()
    with transaction(dsn) as session:
        latest = latest_annual_reports(session, companies, as_of)
        if registry is not None:
            refs = _company_refs(session, [c for c in companies if c.id not in latest])
        session.expunge_all()
    if registry is not None and refs:
        report.failed += asyncio.run(_fetch(dsn, registry, [c for c in companies if c.id in refs], refs))
        with transaction(dsn) as session:
            latest = latest_annual_reports(session, companies, as_of)
            session.expunge_all()
    with transaction(dsn) as session:
        already = _indexed_doc_ids(session, list(latest.values()), embedded=embed)
    for i, company in enumerate(companies, 1):
        _index_company(settings, store, company, latest.get(company.id), already, report, embed)
        if progress:
            progress(i, len(companies))
    return report


def _index_company(
    settings: Settings, store: DocumentContentStore, company: m.Company, row: m.Document | None, already: set[str], report: JobReport,
    embed: bool,
) -> None:
    if row is None:
        report.no_report += 1
        return
    try:
        if row.doc_id in already:  # not loaded again for indexing: a re-run over 1,200 reports stays cheap
            report.repaged += repage_row(settings, store, row)
            report.unchanged += 1
            return
        counts = index_rows(settings, store, [row], embed=embed)
    except Exception as exc:  # noqa: BLE001 - one company's parser or database failure must not stop 1,200 others
        logger.warning("Annual report of %s not indexed", company.name, exc_info=True)
        report.failed.append(f"{company.name}: {exc!r:.200}")
        return
    report.indexed += counts.documents
    report.unchanged += counts.unchanged
    report.unreadable += counts.unreadable


async def _fetch(dsn: str, registry, companies: list[m.Company], refs: dict) -> list[str]:
    """Asks the sources for each company's annual report (they register what they fetch); returns the failures."""
    sem, failed = asyncio.Semaphore(FETCH_CONCURRENCY), []

    async def one(company: m.Company) -> None:
        async with sem:
            try:
                docs, failed_sources = await registry.fetch_each(refs[company.id], [DocType.ANNUAL_REPORT_10K])  # fetch_all would also build document trees
            except Exception as exc:  # noqa: BLE001 - a source failing for one company is that company's problem only
                failed.append(f"{company.name}: fetch {exc!r:.200}")
                return
        if failed_sources:
            failed.append(f"{company.name}: sources failed: {', '.join(failed_sources)}")
        _stamp_published(dsn, docs)

    await asyncio.gather(*(one(c) for c in companies))
    return failed


def _stamp_published(dsn: str, docs: list[SourceDocument]) -> None:
    """EDGAR and ESEF register their documents without `published_at`, which the recency window reads: the filing
    date (EDGAR) or the period end (ESEF) stands in for it."""
    with transaction(dsn) as session:
        for doc in docs:
            try:
                day = date.fromisoformat((doc.published_at or doc.fiscal_period or "")[:10])
            except ValueError:
                continue
            session.execute(update(m.Document).where(m.Document.doc_id == doc.doc_id, m.Document.published_at.is_(None))
                            .values(published_at=day))


def _company_refs(session: Session, companies: list[m.Company]) -> dict:
    """The sources' view of each company. `company_id` is its UNIVERSE id: that is the key `register_document` resolves
    a document's company by, so a document lands on the ledger company, not on a new one named after the key."""
    ids = identifiers(session, [c.id for c in companies])
    return {c.id: CompanyRef(
        company_id=universe_key(session, c), entity_id=c.id, name=c.name, country=c.country, sector=c.sector,
        ticker=ids.get((c.id, "TICKER")) or None, cik=ids.get((c.id, "CIK")) or None,
        lei=ids.get((c.id, "LEI")) or None, isin=ids.get((c.id, "ISIN")) or None) for c in companies}


def universe_key(session: Session, company: m.Company) -> str:
    """The company's UNIVERSE id; a company without one (a STRATA import registers ISIN, CIK and ticker only) gets its
    own UUID recorded as that id, so every later fetch files its documents on it."""
    scheme = str(m.IdScheme.UNIVERSE)
    current = select(m.CompanyIdentifier.value).where(
        m.CompanyIdentifier.company_id == company.id, m.CompanyIdentifier.scheme == scheme, m.CompanyIdentifier.valid_to.is_(None))
    found = session.scalar(current.order_by(m.CompanyIdentifier.value).limit(1))
    if found is not None:
        return found
    key = normalise_identifier(scheme, str(company.id))
    session.add(m.CompanyIdentifier(company_id=company.id, scheme=scheme, value=key))
    session.flush()
    return key
