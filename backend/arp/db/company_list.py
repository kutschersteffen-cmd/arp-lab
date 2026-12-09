"""The company list and the figures its rows share with the ledger head (spec company-data-model, slice 6): revenue,
capex and R&D from the STRATA provider facts, the share of revenue they make, the largest segment, the newest annual
filing."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import Numeric, cast, func, or_, select, text
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db import postgres_models as pm
from arp.db.companies import normalise_identifier
from arp.db.company_ledger_models import CompanyList, CompanyListRow, Filing, Metrics, Money, SegmentShare
from arp.db.company_view import named_by_people

ANNUAL_DOC_TYPES = ("10-K", "20-F", "40-F", "annual_report", "esef")
HEAD_METRICS = ("revenue", "capex", "rnd")


def strata_like(metric: str) -> str:
    """LIKE pattern (escape `\\`) of the field `prov:strata_<source>:<metric>`."""
    return f"prov:strata\\_%:{metric}"


def metric_of(field_id: str) -> str | None:
    return field_id.rsplit(":", 1)[1] if field_id.startswith("prov:strata_") else None


class Point(NamedTuple):
    """The part of a current fact the figures are picked from; a `CompanyFactRow` has the same attributes."""

    field_id: str
    period_end: date | None
    basis: str
    value: object
    unit: str | None


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def total_of(points: Iterable[Point], metric: str, before: date | None = None) -> Point | None:
    """The metric's value without a breakdown for its latest period end (before `before`, if given)."""
    mine = [p for p in points if metric_of(p.field_id) == metric and p.basis == "" and p.period_end and _is_number(p.value)
            and (before is None or p.period_end < before)]
    return max(mine, key=lambda p: (p.period_end, p.field_id), default=None)


def pct(part: float, whole: float) -> float | None:
    return round(part / whole * 100, 1) if whole else None


def money(p: Point | None) -> Money | None:
    return None if p is None else Money(value=float(p.value), unit=p.unit, fy=p.period_end.year)


def revenue_items(points: Iterable[Point], revenue: Point) -> list[Point]:
    """The revenue breakdown items at the period end of `revenue`; the name of an item is `item.basis.partition(":")[2]`."""
    return [p for p in points if metric_of(p.field_id) == "revenue" and p.basis and p.period_end == revenue.period_end
            and _is_number(p.value)]


def top_segment(points: list[Point], revenue: Point | None) -> SegmentShare | None:
    """The largest revenue breakdown item at the period end of `revenue`, as a share of it."""
    items = revenue_items(points, revenue) if revenue else []
    if not items:
        return None
    best = max(items, key=lambda p: (p.value, p.basis))
    return SegmentShare(name=best.basis.partition(":")[2], share_pct=pct(best.value, revenue.value))


def metrics_of(points: list[Point], filing: Filing | None) -> Metrics:
    revenue, capex, rnd = (total_of(points, k) for k in HEAD_METRICS)
    return Metrics(
        latest_filing=filing, revenue=money(revenue), capex=money(capex), rnd=money(rnd),
        capex_pct=pct(capex.value, revenue.value) if capex and revenue else None,
        rnd_pct=pct(rnd.value, revenue.value) if rnd and revenue else None,
        top_segment=top_segment(points, revenue))


def strata_points(session: Session, company_ids: list[UUID]) -> dict[UUID, list[Point]]:
    """The current STRATA revenue, capex and R&D facts (totals and breakdowns) of each company."""
    f, o = m.CompanyFact, m.FieldObservation
    rows = session.execute(
        select(f.company_id, f.field_id, f.period_end, f.basis, f.value, o.unit)
        .join(o, o.id == f.observation_id)
        .where(f.company_id.in_(company_ids), f.valid_to.is_(None),
               or_(*(f.field_id.like(strata_like(k), escape="\\") for k in HEAD_METRICS))))
    out: dict[UUID, list[Point]] = defaultdict(list)
    for company_id, *point in rows:
        out[company_id].append(Point(*point))
    return out


def latest_filings(session: Session, company_ids: list[UUID]) -> dict[UUID, Filing]:
    """Each company's newest annual document; `fiscal_year` is the year before publication when that is in January to June."""
    d = m.Document
    docs = session.scalars(
        select(d).where(d.company_id.in_(company_ids), d.doc_type.in_(ANNUAL_DOC_TYPES))
        .distinct(d.company_id).order_by(d.company_id, d.published_at.desc().nulls_last(), d.doc_id))
    out = {}
    for doc in docs:
        p = doc.published_at
        year = None if p is None else p.year - 1 if p.month <= 6 else p.year
        out[doc.company_id] = Filing(doc_id=doc.doc_id, doc_type=doc.doc_type, fiscal_year=year, source_url=doc.source_url)
    return out


def tickers(session: Session, company_ids: list[UUID]) -> dict[UUID, str]:
    ci = m.CompanyIdentifier
    rows = session.execute(select(ci.company_id, ci.value).where(
        ci.company_id.in_(company_ids), ci.scheme == "TICKER", ci.valid_to.is_(None)).order_by(ci.value.desc()))
    return dict(rows.all())  # later rows win, so the smallest value stays


def _filters(q: str, country: str | None, nace: str | None, portfolio: str | None) -> list:
    c, k, h = m.Company, m.CompanyClassification, pm.HoldingModel
    where = [named_by_people()]
    if q.strip():
        alias = select(m.CompanyIdentifier.company_id).where(
            m.CompanyIdentifier.valid_to.is_(None), m.CompanyIdentifier.value.ilike(f"%{normalise_identifier('', q.strip())}%"))
        where.append(or_(c.name.ilike(f"%{q.strip()}%"), c.id.in_(alias)))
    if country:
        where.append(c.country == country)
    if nace:
        where.append(c.id.in_(select(k.company_id).where(
            k.scheme == "NACE2.1", k.valid_to.is_(None), k.code.startswith(nace, autoescape=True))))
    if portfolio:
        latest = select(func.max(h.as_of_date)).where(h.portfolio_id == portfolio).scalar_subquery()
        where.append(c.id.in_(select(h.company_id).where(
            h.portfolio_id == portfolio, h.as_of_date == latest, h.company_id.is_not(None))))
    return where


def _by_revenue():
    """Each company's latest revenue total (`revenue`), for ordering the list."""
    f = m.CompanyFact
    number = cast(f.value.op("#>>")(text("'{}'")), Numeric)
    return (select(f.company_id, number.label("revenue"))
            .where(f.valid_to.is_(None), f.basis == "", f.field_id.like(strata_like("revenue"), escape="\\"),
                   func.jsonb_typeof(f.value) == "number")
            .distinct(f.company_id).order_by(f.company_id, f.period_end.desc().nulls_last(), f.field_id).subquery())


def list_companies(
    session: Session, *, q: str = "", country: str | None = None, nace: str | None = None, portfolio: str | None = None,
    limit: int = 50, offset: int = 0,
) -> CompanyList:
    """Ordered by revenue, largest first, companies without one last, then by name."""
    c = m.Company
    where = _filters(q, country, nace, portfolio)
    total = session.scalar(select(func.count()).select_from(c).where(*where))
    revenue = _by_revenue()
    page = session.scalars(
        select(c).outerjoin(revenue, revenue.c.company_id == c.id).where(*where)
        .order_by(revenue.c.revenue.desc().nulls_last(), c.name, c.id).limit(limit).offset(offset)).all()
    ids = [x.id for x in page]
    points, filings, ticker = strata_points(session, ids), latest_filings(session, ids), tickers(session, ids)
    rows = [CompanyListRow(id=x.id, name=x.name, ticker=ticker.get(x.id), country=x.country, sector=x.sector,
                           **dict(metrics_of(points.get(x.id, []), filings.get(x.id))))
            for x in page]
    countries = session.scalars(select(c.country).where(*_filters(q, None, nace, portfolio), c.country.is_not(None)).distinct().order_by(c.country)).all()
    return CompanyList(total=total, rows=rows, countries=list(countries))
