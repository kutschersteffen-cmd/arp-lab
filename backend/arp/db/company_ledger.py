"""The Company Ledger: one company's head and its ten tabs (spec company-data-model, slice 6). Reads only; every
number comes from facts, classifications, relations, documents and runs that other code wrote."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from arp.db import company_view as view
from arp.db import models as m
from arp.db.company_data import company_names, relations_at
from arp.db.company_ledger_models import (
    ActivitiesContent,
    ClassificationRow,
    CompanyBrief,
    Concentration,
    Content,
    DocumentLine,
    EngagementLine,
    HoldingsContent,
    LedgerHead,
    LedgerOut,
    ProfileContent,
    ProviderLoad,
    RelationRow,
    RelationsContent,
    RiskLine,
    RunLine,
    SegmentAxis,
    SegmentItem,
    SegmentsContent,
    SeriesContent,
    SourcesContent,
    StewardshipContent,
    Tab,
    ThemeRun,
    TransitionContent,
    TrendsContent,
    ValueRow,
    VoteMeetingLine,
)
from arp.db.company_list import HEAD_METRICS, latest_filings, metric_of, metrics_of, pct, strata_like, strata_points

TREND_METRICS = HEAD_METRICS
FINANCE_METRICS = ("operating_income", "free_cash_flow", "net_debt")
TREND_YEARS = 5
RISKS_SHOWN = 10
VOTES_SHOWN = 10
_ALL = 5000  # `facts()` needs a limit; no company has more current facts of one tab


@dataclass(frozen=True)
class Ctx:
    session: Session
    company_id: UUID
    today: date
    store: object  # the portfolio store, for the holdings tab
    questions: dict[str, str]  # field id -> the indicator question that labels it on the transition tab


def _labels(session: Session, field_ids: set[str]) -> dict[str, str]:
    rows = session.execute(select(m.FieldDefinition.field_id, m.FieldDefinition.name)
                           .where(m.FieldDefinition.field_id.in_(field_ids)).order_by(m.FieldDefinition.version))
    return dict(rows.all())  # later versions win


def _marks(f: view.CompanyFactRow) -> list[str]:
    return [mark for mark, on in (("simulated", f.source_kind == "simulated"), ("pending_review", f.status == m.FactStatus.PENDING_REVIEW)) if on]


def _value_rows(facts: list[view.CompanyFactRow], session: Session, labels: dict[str, str] | None = None) -> dict[int, ValueRow]:
    """fact id -> value row; `labels` (field id -> text) wins over the field definition's name."""
    names = _labels(session, {f.field_id for f in facts}) | (labels or {})
    return {f.fact_id: ValueRow(
        fact_id=f.fact_id, field_id=f.field_id, label=names.get(f.field_id, f.field_id),
        fy=f.period_end.year if f.period_end else None, period_end=f.period_end, value=f.value, unit=f.unit,
        basis=f.basis, source_kind=f.source_kind, source_label=f.source_label, status=f.status, marks=_marks(f))
        for f in facts}


def _facts_like(ctx: Ctx, *patterns: str) -> list[view.CompanyFactRow]:
    return view.facts(ctx.session, ctx.company_id, field_like=patterns, limit=_ALL)


def _is_total(f: view.CompanyFactRow, metric: str) -> bool:
    return metric_of(f.field_id) == metric and f.basis == "" and f.period_end is not None


def _by_year(facts: list[view.CompanyFactRow], metric: str) -> dict[int, view.CompanyFactRow]:
    """Per year the total whose period end is latest in that year."""
    best: dict[int, view.CompanyFactRow] = {}
    for f in sorted((f for f in facts if _is_total(f, metric)), key=lambda f: (f.period_end, f.field_id)):
        best[f.period_end.year] = f  # a later period end in the same year replaces the earlier one
    return best


def _head(ctx: Ctx) -> LedgerHead:
    s, cid = ctx.session, ctx.company_id
    company = s.get(m.Company, cid)
    identifiers = [i for i in view.identifiers_of(s, cid) if i.scheme != m.IdScheme.MERGED_INTO]
    parent_ids = [r.subject_id for r in relations_at(s, ctx.today, kind="parent_of", company_id=cid) if r.object_id == cid]
    parent = CompanyBrief(id=parent_ids[0], name=company_names(s, set(parent_ids[:1]))[parent_ids[0]]) if parent_ids else None
    figures = metrics_of(strata_points(s, [cid]).get(cid, []), latest_filings(s, [cid]).get(cid))
    return LedgerHead(
        id=cid, name=company.name, ticker=next((i.value for i in identifiers if i.scheme == "TICKER"), None),
        sector=company.sector, country=company.country, identifiers=identifiers, parent=parent,
        **{k: v for k, v in figures if k != "top_segment"})


def _profile(ctx: Ctx) -> ProfileContent:
    risks = view.risk_factors(ctx.session, ctx.company_id).risks
    figures = metrics_of(strata_points(ctx.session, [ctx.company_id]).get(ctx.company_id, []), None)
    return ProfileContent(risks=[RiskLine(title=r.heading, theme=r.theme) for r in risks[:RISKS_SHOWN]], risk_count=len(risks),
                          concentration=Concentration(top_segment=figures.top_segment))


def _activities(ctx: Ctx) -> ActivitiesContent:
    s, k = ctx.session, m.CompanyClassification
    classes = s.scalars(select(k).where(k.company_id == ctx.company_id, k.valid_to.is_(None)).order_by(k.scheme, k.code))
    runs = s.execute(
        select(m.Run.run_id, m.Run.created_at).join(m.RunCompany, m.RunCompany.run_id == m.Run.run_id)
        .where(m.Run.run_type == "theme", m.RunCompany.company_id == ctx.company_id).order_by(m.Run.created_at.desc(), m.Run.run_id))
    return ActivitiesContent(
        classifications=[ClassificationRow(
            scheme=c.scheme, code=c.code, share_pct=None if c.share_pct is None else float(c.share_pct), basis=c.basis,
            source=c.source, marks=["mapped"] if c.basis == "mapped" else []) for c in classes],
        themes=[ThemeRun(run_id=r, created_at=t) for r, t in runs])


Picked = dict[str, dict[int, view.CompanyFactRow]]  # metric -> year -> the fact shown for that year


def _picked(ctx: Ctx, metrics: tuple[str, ...]) -> Picked:
    facts = _facts_like(ctx, *(strata_like(k) for k in metrics))
    return {k: _by_year(facts, k) for k in metrics}


def _years(picked: Picked) -> list[int]:
    """The newest years that have a revenue, capex or R&D value, oldest first."""
    return sorted({y for k in TREND_METRICS for y in picked[k]})[-TREND_YEARS:]


def _aligned(ctx: Ctx, picked: Picked, years: list[int], metrics: tuple[str, ...]) -> dict[str, list[ValueRow | None]]:
    """For each metric one value row per year, None where it has none."""
    rows = _value_rows([f for k in metrics for y in years if (f := picked[k].get(y))], ctx.session)
    return {k: [rows[picked[k][y].fact_id] if y in picked[k] else None for y in years] for k in metrics}


def _trends(ctx: Ctx) -> TrendsContent:
    picked = _picked(ctx, TREND_METRICS)
    years = _years(picked)
    with_revenue = [y for y in years if y in picked["revenue"]]
    cagr = None
    if len(with_revenue) >= 2:
        first, last = (float(picked["revenue"][y].value) for y in (with_revenue[0], with_revenue[-1]))
        if first > 0:
            cagr = round(((last / first) ** (1 / (with_revenue[-1] - with_revenue[0])) - 1) * 100, 1)
    return TrendsContent(years=years, series=_aligned(ctx, picked, years, TREND_METRICS), cagr_pct=cagr)


def _finances(ctx: Ctx) -> SeriesContent:
    picked = _picked(ctx, (*TREND_METRICS, *FINANCE_METRICS))
    years = _years(picked)
    return SeriesContent(years=years, series=_aligned(ctx, picked, years, FINANCE_METRICS))


def _segments(ctx: Ctx) -> SegmentsContent:
    facts = _facts_like(ctx, strata_like("revenue"))
    parts = [f for f in facts if metric_of(f.field_id) == "revenue" and f.basis and f.period_end and isinstance(f.value, int | float)]
    if not parts:
        return SegmentsContent(fy=None, axes=[])
    end = max(f.period_end for f in parts)
    total = next((f.value for f in facts if _is_total(f, "revenue") and f.period_end == end), None)
    axes: dict[str, list[SegmentItem]] = {}
    for f in sorted((f for f in parts if f.period_end == end), key=lambda f: (-f.value, f.basis)):
        axis, _, name = f.basis.partition(":")
        axes.setdefault(axis, []).append(SegmentItem(name=name, value=f.value, share_pct=None if total is None else pct(f.value, total)))
    return SegmentsContent(fy=end.year, axes=[SegmentAxis(axis=a, items=i) for a, i in sorted(axes.items())])


def _relations(ctx: Ctx) -> RelationsContent:
    rels = relations_at(ctx.session, ctx.today, company_id=ctx.company_id)
    names = company_names(ctx.session, {i for r in rels for i in (r.subject_id, r.object_id)})

    def row(r: m.CompanyRelation, other: UUID) -> RelationRow:
        return RelationRow(
            kind=r.kind, company=CompanyBrief(id=other, name=names[other]), share_pct=None if r.share_pct is None else float(r.share_pct),
            source=r.source, quote=r.quote, grounded=r.grounded, effective_date=r.effective_date)

    def lines(rows: list[RelationRow]) -> list[RelationRow]:
        return sorted(rows, key=lambda x: (x.company.name, x.kind))

    return RelationsContent(
        out=lines([row(r, r.object_id) for r in rels if r.subject_id == ctx.company_id]),
        in_=lines([row(r, r.subject_id) for r in rels if r.object_id == ctx.company_id]))


def _transition(ctx: Ctx) -> TransitionContent:
    facts = _facts_like(ctx, "tp\\_%", "tc\\_%")
    rows = _value_rows(facts, ctx.session, ctx.questions)
    return TransitionContent(rows=[rows[f.fact_id] for f in facts])


def _stewardship(ctx: Ctx) -> StewardshipContent:
    s, params = ctx.session, {"id": ctx.company_id, "n": VOTES_SHOWN}
    engagements = s.execute(text("""SELECT engagement_id, status, theme FROM stw_engagements WHERE company_uuid = :id
        ORDER BY started_at DESC NULLS LAST, engagement_id"""), params)
    meetings = s.execute(text("""SELECT v.meeting_id, v.meeting_date, v.meeting_type,
        (SELECT count(*) FROM vote_items i WHERE i.meeting_id = v.meeting_id) FROM vote_meetings v WHERE v.company_uuid = :id
        ORDER BY v.meeting_date DESC NULLS LAST, v.meeting_id LIMIT :n"""), params)
    return StewardshipContent(engagements=[EngagementLine(engagement_id=a, status=b, theme=c) for a, b, c in engagements],
                              votes=[VoteMeetingLine(meeting_id=a, meeting_date=b, meeting_type=c, items=n) for a, b, c, n in meetings])


def _holdings(ctx: Ctx) -> HoldingsContent:
    holders = view.holders_of(ctx.session, ctx.company_id, ctx.store, ctx.today) if ctx.store is not None else []
    return HoldingsContent(holders=holders, holders_available=ctx.store is not None)


def _sources(ctx: Ctx) -> SourcesContent:
    s, cid = ctx.session, ctx.company_id
    docs = s.scalars(select(m.Document).where(m.Document.company_id == cid).order_by(m.Document.published_at.desc().nulls_last(), m.Document.doc_id))
    runs = s.execute(
        select(m.Run.run_id, m.Run.run_type, m.Run.status, m.Run.created_at).join(m.RunCompany, m.RunCompany.run_id == m.Run.run_id)
        .where(m.RunCompany.company_id == cid).order_by(m.Run.created_at.desc(), m.Run.run_id)).all()
    f, o, load, src = m.CompanyFact, m.FieldObservation, m.SourceLoad, m.DataSource
    loads = s.execute(
        select(src.name, func.max(load.as_of)).select_from(f).join(o, o.id == f.observation_id)
        .join(load, load.load_id == o.load_id).join(src, src.source_id == load.source_id)
        .where(f.company_id == cid, f.valid_to.is_(None)).group_by(src.name).order_by(src.name))
    extraction = next((r for r in runs if r.run_type == "extraction"), None)
    ref = None if extraction is None else s.scalar(select(m.RunCompany.ref).where(m.RunCompany.run_id == extraction.run_id, m.RunCompany.company_id == cid))
    return SourcesContent(
        documents=[DocumentLine(doc_id=d.doc_id, doc_type=d.doc_type, title=d.title, published_at=d.published_at) for d in docs],
        runs=[RunLine(run_id=r.run_id, run_type=r.run_type, status=str(r.status), created_at=r.created_at) for r in runs],
        provider_loads=[ProviderLoad(source_label=name, as_of=as_of) for name, as_of in loads],
        argus_ledger=None if ref is None else ref.get("company_id"))


TABS: dict[str, Callable[[Ctx], Content]] = {
    "profile": _profile, "activities": _activities, "trends": _trends, "finances": _finances, "segments": _segments,
    "relations": _relations, "transition": _transition, "stewardship": _stewardship, "holdings": _holdings, "sources": _sources,
}


def ledger(session: Session, company_id: UUID, tab: Tab, *, today: date, store=None, questions: dict[str, str] | None = None) -> LedgerOut:
    ctx = Ctx(session, company_id, today, store, questions or {})
    return LedgerOut(head=_head(ctx), tab=tab, content=TABS[tab](ctx))
