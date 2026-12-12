"""ISIN -> LEI for the ledger companies, from GLEIF (analyst-agent-lab, slice G).

The ESEF source looks a company up by LEI, and the STRATA import registers ISIN, CIK and ticker only. `resolve_leis` asks the
GLEIF API (free, no key) for the LEI of each company that has an ISIN and no LEI yet, and records it as the company's LEI
identifier. Safe to re-run: a company with a LEI is skipped, and a lookup that failed is tried again. Two ledger companies
can share an issuer (A and B shares); the identifier is unique, so the first one gets it and the others count as `shared`.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.company_universe import identifiers
from arp.db.session import transaction

logger = logging.getLogger(__name__)

GLEIF_URL = "https://api.gleif.org/api/v1/lei-records"
TRIES = 3
PAUSE_SECONDS = 1.0  # between lookups, under GLEIF's 60 requests a minute


@dataclass
class LeiReport:
    found: int = 0
    already: int = 0  # had a LEI before
    unknown: int = 0  # GLEIF has no record for the ISIN, or the company has no ISIN
    shared: int = 0  # the LEI belongs to another ledger company already (another share class)
    failed: list[str] = field(default_factory=list)  # "<company name>: <why>"

    def summary(self) -> str:
        return (f"{self.found} LEIs found, {self.already} already known, {self.unknown} without a GLEIF record, "
                f"{self.shared} shared with another company, {len(self.failed)} failed")


def lei_for_isin(http: httpx.Client, isin: str) -> str | None:
    """The LEI GLEIF lists for the ISIN; None when it lists none. A connection reset is tried again (TRIES times)."""
    for attempt in range(TRIES):
        try:
            resp = http.get(GLEIF_URL, params={"filter[isin]": isin, "page[size]": 1})
            resp.raise_for_status()
            data = resp.json().get("data") or []
            return str(data[0]["id"]).upper() if data else None
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            limited = isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429  # GLEIF allows 60 requests a minute
            if attempt == TRIES - 1 or (isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500 and not limited):
                raise
            time.sleep((20 if limited else 1.5) * (attempt + 1))
    return None  # unreachable: the last attempt returns or raises


def resolve_leis(dsn: str, companies: list[m.Company], http: httpx.Client) -> LeiReport:
    """Records the LEI of every company that has an ISIN and no LEI. One company failing never stops the others."""
    report = LeiReport()
    with transaction(dsn) as session:
        ids = identifiers(session, [c.id for c in companies])
    for company in companies:
        if ids.get((company.id, "LEI")):
            report.already += 1
            continue
        isin = ids.get((company.id, "ISIN"))
        if not isin:
            report.unknown += 1
            continue
        time.sleep(PAUSE_SECONDS)
        try:
            lei = lei_for_isin(http, isin)
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            report.failed.append(f"{company.name}: {exc!r:.150}")
            continue
        if lei is None:
            report.unknown += 1
        elif _record(dsn, company, lei):
            report.found += 1
        else:
            report.shared += 1
    return report


def _record(dsn: str, company: m.Company, lei: str) -> bool:
    """Files the LEI on the company; False when another company holds it."""
    with transaction(dsn) as session:
        return _add_lei(session, company, lei)


def _add_lei(session: Session, company: m.Company, lei: str) -> bool:
    scheme = str(m.IdScheme.LEI)
    holder = session.scalar(select(m.CompanyIdentifier.company_id).where(
        m.CompanyIdentifier.scheme == scheme, m.CompanyIdentifier.value == lei, m.CompanyIdentifier.valid_to.is_(None)))
    if holder is not None:
        return holder == company.id
    session.add(m.CompanyIdentifier(company_id=company.id, scheme=scheme, value=lei))
    return True
