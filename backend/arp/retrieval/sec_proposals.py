"""Annual reports for the US-listed companies the analyst proposes and the ledger does not know (analyst-agent-lab, slice G).

The analyst's proposal step names listed companies beyond the theme run's. One the ledger knows by ISIN or name is a ledger
member and gets evidence from its indexed report; one it does not know had none ("Kein Bericht"). For a proposal with a US
listing this module looks its ticker up in the SEC's `company_tickers.json` (CIK and registered name), keeps it only when
that name is the proposed company's, registers it in the ledger under its CIK (a company the ledger knows by CIK is found
instead) and has SEC EDGAR fetch its latest 10-K, 20-F or 40-F and the index cut it into chunks. The same job as
`arp documents annual-index --fetch`, for a handful of companies, so it fits into a run.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import date

import httpx

from arp.config import Settings
from arp.db import models as m
from arp.db.companies import resolve_company
from arp.db.session import require_dsn, transaction
from arp.ingestion.edgar import EdgarDocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.platform.storage.indexing_config import IndexingConfig
from arp.retrieval.annual_index import index_companies
from arp.schemas.common import CompanyRef
from arp.storage.document_store import DocumentContentStore

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
TABLE_TTL_SECONDS = 7 * 24 * 3600
US_COUNTRIES = {"us", "usa", "u.s.", "u.s.a.", "united states", "united states of america"}
US_EXCHANGES = ("NYSE", "NASDAQ", "AMEX", "CBOE")
_NOT_THE_NAME = {"inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "plc", "holdings", "holding",
                 "group", "the", "sa", "ag", "nv", "llc", "lp", "class", "a", "b", "c", "ads", "adr"}


@dataclass(frozen=True)
class Listing:
    """What a proposal says about where a company is listed."""

    name: str
    ticker: str | None = None
    country: str | None = None
    exchange: str | None = None


def is_us_listing(listing: Listing) -> bool:
    return bool(listing.ticker) and ((listing.country or "").strip().lower() in US_COUNTRIES
                                     or (listing.exchange or "").strip().upper().startswith(US_EXCHANGES))


def _words(name: str) -> list[str]:
    words = re.sub(r"[^a-z0-9 ]", " ", name.casefold().replace("&", " and ")).split()
    return [w for w in words if w not in _NOT_THE_NAME]


def same_company(proposed: str, registered: str) -> bool:
    """The first word agrees and the words of one name are all in the other: "Fluence Energy" is "FLUENCE ENERGY, INC.", but
    the Frankfurt ticker ENR of Siemens Energy is the SEC's Energizer."""
    a, b = _words(proposed), _words(registered)
    return bool(a and b and a[0] == b[0] and (set(a) <= set(b) or set(b) <= set(a)))


def sec_tickers(settings: Settings, http: httpx.Client | None = None) -> dict[str, tuple[str, str]]:
    """ticker -> (CIK, registered name) of the SEC's list; kept a week in the cache folder."""
    path = settings.cache_dir / "sec" / "company_tickers.json"
    if not path.exists() or time.time() - path.stat().st_mtime > TABLE_TTL_SECONDS:
        own = http or httpx.Client(timeout=60.0)
        try:
            resp = own.get(SEC_TICKERS_URL, headers={"User-Agent": settings.edgar_user_agent})
            resp.raise_for_status()
        finally:
            if http is None:
                own.close()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(resp.text, encoding="utf-8")
    rows = json.loads(path.read_text(encoding="utf-8")).values()
    return {str(r["ticker"]).upper(): (str(r["cik_str"]), str(r["title"])) for r in rows}


def sec_company(listing: Listing, table: dict[str, tuple[str, str]]) -> tuple[str, str] | None:
    """(CIK, registered name) when the proposal's ticker is in the SEC list under the proposed company's name."""
    words = (listing.ticker or "").strip().upper().split()
    hit = table.get(words[0].replace(".", "-")) if words else None
    return hit if hit and same_company(listing.name, hit[1]) else None


def edgar_registry(settings: Settings, store: DocumentContentStore) -> DocumentSourceRegistry:
    return DocumentSourceRegistry([EdgarDocumentSource(
        settings.edgar_user_agent, settings.cache_dir, content_store=store, submissions_ttl_hours=settings.edgar_submissions_ttl_hours,
        indexing_config=IndexingConfig.from_settings(settings))], settings=settings)


def index_us_proposals(
    settings: Settings, store: DocumentContentStore, listings: list[Listing], as_of: date, *,
    registry=None, http: httpx.Client | None = None,
) -> dict[str, str]:
    """proposal name -> ledger company UUID, for each proposal with a US listing the SEC knows under its name. The company
    is registered and its latest annual report fetched and indexed (a report SEC does not have leaves it without one)."""
    table = sec_tickers(settings, http)
    refs = {}
    for listing in listings:
        hit = sec_company(listing, table) if is_us_listing(listing) else None
        if hit:
            refs[listing.name] = CompanyRef(company_id=f"CIK{hit[0]}", name=listing.name, ticker=listing.ticker, cik=hit[0],
                                            country=listing.country or "US")
    if not refs:
        return {}
    with transaction(require_dsn(settings)) as session:
        ids = {name: resolve_company(session, ref).company_id for name, ref in refs.items()}
        companies = [session.get(m.Company, cid) for cid in dict.fromkeys(i for i in ids.values() if i is not None)]
        session.expunge_all()
    index_companies(settings, store, companies, as_of, registry=registry or edgar_registry(settings, store))
    return {name: str(cid) for name, cid in ids.items() if cid is not None}
