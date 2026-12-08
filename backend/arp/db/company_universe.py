"""A portfolio's companies as a universe CSV and as a filings-coverage count (spec company-data-model,
slice 4: `arp db companies export-universe` and `filings-coverage`)."""

from __future__ import annotations

import csv
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db import postgres_models as pm

UNIVERSE_COLUMNS = ("company_id", "entity_id", "name", "ticker", "cik", "lei", "isin", "country", "sector")
ANNUAL_DOC_TYPES = ("10-K", "20-F", "40-F", "annual_report", "esef")
ANNUAL_DOC_MAX_AGE_DAYS = 548


class UnknownPortfolio(ValueError):
    """No `holdings` row has this portfolio id; `str(e)` is the user-facing message."""

    def __init__(self, portfolio_id: str) -> None:
        super().__init__(f"unknown portfolio {portfolio_id}")


def portfolio_companies(session: Session, portfolio_id: str) -> list[m.Company]:
    """The registry companies held on the portfolio's latest `as_of_date`, ordered by name."""
    latest = session.scalar(select(func.max(pm.HoldingModel.as_of_date)).where(pm.HoldingModel.portfolio_id == portfolio_id))
    if latest is None:
        raise UnknownPortfolio(portfolio_id)
    held = select(pm.HoldingModel.company_id).where(
        pm.HoldingModel.portfolio_id == portfolio_id, pm.HoldingModel.as_of_date == latest,
        pm.HoldingModel.company_id.is_not(None))
    return list(session.scalars(select(m.Company).where(m.Company.id.in_(held)).order_by(m.Company.name, m.Company.id)))


def identifiers(session: Session, company_ids: list) -> dict[tuple, str]:
    """(company id, scheme) -> the first active value; one lookup for all companies."""
    rows = session.execute(
        select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.scheme, m.CompanyIdentifier.value)
        .where(m.CompanyIdentifier.company_id.in_(company_ids), m.CompanyIdentifier.valid_to.is_(None))
        .order_by(m.CompanyIdentifier.value.desc()))
    return {(cid, scheme): value for cid, scheme, value in rows}  # later rows win, so the smallest value stays


def write_universe(session: Session, portfolio_id: str, out: Path) -> int:
    companies = portfolio_companies(session, portfolio_id)
    ids = identifiers(session, [c.id for c in companies])
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(UNIVERSE_COLUMNS)
        for c in companies:
            ident = {scheme: ids.get((c.id, scheme), "") for scheme in ("TICKER", "CIK", "LEI", "ISIN")}
            writer.writerow([c.id, c.id, c.name, ident["TICKER"], ident["CIK"], ident["LEI"], ident["ISIN"],
                             c.country or "", c.sector or ""])
    return len(companies)


def recent_annual_filing(as_of: date) -> ColumnElement[bool]:
    """Matches a registry document that is an annual report published in the window before `as_of`."""
    return and_(m.Document.doc_type.in_(ANNUAL_DOC_TYPES),
                m.Document.published_at >= as_of - timedelta(days=ANNUAL_DOC_MAX_AGE_DAYS), m.Document.published_at <= as_of)


def filings_coverage(session: Session, portfolio_id: str, as_of: date) -> tuple[list[str], list[m.Company]]:
    """The per-country lines and the companies with no recent annual filing (ordered by name)."""
    companies = portfolio_companies(session, portfolio_id)
    covered = set(session.scalars(
        select(m.Document.company_id).where(m.Document.company_id.in_([c.id for c in companies]), recent_annual_filing(as_of))))
    totals, with_filing = Counter(), Counter()
    for c in companies:
        country = c.country or "unknown"
        totals[country] += 1
        with_filing[country] += c.id in covered
    lines = [f"{country}: {with_filing[country]}/{n}" for country, n in sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))]
    lines.append(f"total: {len(covered)}/{len(companies)}")
    return lines, [c for c in companies if c.id not in covered]


def write_missing(session: Session, companies: list[m.Company], out: Path) -> None:
    isin = {cid: v for (cid, scheme), v in identifiers(session, [c.id for c in companies]).items() if scheme == "ISIN"}
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(("name", "isin", "country"))
        for c in companies:
            writer.writerow([c.name, isin.get(c.id, ""), c.country or ""])
