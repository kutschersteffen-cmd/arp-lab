"""Cross-portfolio EUR monitor over the latest holdings snapshots and `v_portfolio_issuer_risk_hotspots`
(spec stewardiq-portfolio-monitor-design, D2 to D5 and D7). Every number is computed here, never by a model."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy import bindparam, text

from arp.db.session import transaction
from arp.domains.stewardiq.portfolio_monitor.chart_spec import CHART_TYPES, ChartRow, PortfolioChartSpec

FIXED_INCOME_CLASSES = ("corporate_bond", "government_bond", "fixed_income", "fixed income", "bond")
ASSET_CLASSES = ("equity", "fixed_income")
HOTSPOT_RISK = 72.0
HOTSPOT_EUR_ALL = 105_000_000.0
HOTSPOT_EUR_ONE_FUND = 28_000_000.0
STATUS_SCORE = {"Met": 0.0, "Partial": 40.0, "Gap": 75.0, "Broken": 100.0}
FLAG_SCORE = 60.0

# metric -> (title label, unit, issuer field, how groups combine)
METRICS: dict[str, tuple[str, str, str, str]] = {
    "exposure_eur": ("Exposure", "EUR", "exposure_eur", "sum"),
    "financed_emissions": ("Financed emissions", "ktCO2e", "financed_emissions_ktco2e", "sum"),
    "waci": ("WACI", "tCO2e/EUR m", "waci_tco2e_per_eur_m", "weighted"),
    "composite_risk": ("Composite risk", "score", "composite_risk_score", "weighted"),
    "walk_talk_gap": ("Walk-talk gap", "score", "walk_talk_gap", "weighted"),
}
GROUPS: dict[str, tuple[str, str]] = {"issuer": ("Issuer", "issuer_name"), "sector": ("Sector", "sector"),
                                      "region": ("Region", "region")}


class MonitorInputError(ValueError):
    """A filter or chart option the monitor refuses; the message is the user-facing detail."""


@dataclass(frozen=True)
class MonitorFilters:
    portfolio_id: str | None = None
    asset_class: str | None = None
    sector: str | None = None
    region: str | None = None
    hotspots_only: bool = False


class Issuer(BaseModel):
    company_id: str
    issuer_name: str
    sector: str
    region: str
    exposure_eur: float
    equity_eur: float
    fixed_income_eur: float
    portfolios_holding: int
    portfolio_ids: list[str]
    waci_tco2e_per_eur_m: float | None
    financed_emissions_ktco2e: float
    walk_talk_gap: float
    composite_risk_score: float | None
    active_engagement_id: str | None
    is_hotspot: bool
    programme_gaps: dict[str, float | None]
    as_of: str | None = None


class Kpis(BaseModel):
    exposure_eur: float
    equity_eur: float
    fixed_income_eur: float
    financed_emissions_ktco2e: float
    waci_tco2e_per_eur_m: float | None
    waci_coverage_pct: float
    issuer_count: int
    hotspot_count: int
    engaged_exposure_pct: float


class Breakdown(BaseModel):
    label: str
    exposure_eur: float
    weight_pct: float
    financed_emissions_ktco2e: float
    issuer_count: int


class ProgrammeGap(BaseModel):
    programme_id: str
    label: str
    assessed_issuers: int
    flagged_issuers: int
    avg_gap_score: float | None


class PortfolioRef(BaseModel):
    portfolio_id: str
    name: str


class MonitorEcho(BaseModel):
    portfolio_id: str | None
    asset_class: str | None
    sector: str | None
    region: str | None
    hotspots_only: bool
    top_n: int


class MonitorResponse(BaseModel):
    currency: str = "EUR"
    as_of_date: str | None
    filters: MonitorEcho
    portfolios: list[PortfolioRef]
    kpis: Kpis
    issuers: list[Issuer]
    by_sector: list[Breakdown]
    by_region: list[Breakdown]
    programme_gaps: list[ProgrammeGap]
    charts: list[PortfolioChartSpec]


def _f(v: Any) -> float | None:
    return None if v is None else float(v)


def _pct(part: float, whole: float) -> float:
    """Share in 0..100; negative positions (shorts) can't push it past either end."""
    return min(100.0, max(0.0, round(part / whole * 100.0, 2))) if whole > 0 else 0.0


_ROLLUP_SQL = """
WITH latest AS (
    SELECT portfolio_id, MAX(as_of_date) AS as_of_date
    FROM holdings WHERE kind = 'portfolio' GROUP BY portfolio_id
),
rollup AS (
    SELECT
        COALESCE(h.company_id, s.company_uuid) AS company_id,
        MAX(h.as_of_date) AS as_of,
        SUM(COALESCE(h.market_value_eur, 0)) AS exposure_eur,
        SUM(CASE WHEN lower(s.asset_class) = 'equity' THEN COALESCE(h.market_value_eur, 0) ELSE 0 END) AS equity_eur,
        SUM(CASE WHEN lower(s.asset_class) IN :fi THEN COALESCE(h.market_value_eur, 0) ELSE 0 END) AS fixed_income_eur,
        ARRAY_AGG(DISTINCT h.portfolio_id ORDER BY h.portfolio_id) AS portfolio_ids
    FROM holdings h
    JOIN latest l ON l.portfolio_id = h.portfolio_id AND l.as_of_date = h.as_of_date
    JOIN securities s ON s.security_id = h.security_id
    WHERE h.kind = 'portfolio' AND COALESCE(h.company_id, s.company_uuid) IS NOT NULL {where}
    GROUP BY COALESCE(h.company_id, s.company_uuid)
)
SELECT r.company_id::text AS company_id, r.as_of, co.name AS issuer_name, co.sector, co.country AS region,
       r.exposure_eur, r.equity_eur, r.fixed_income_eur, r.portfolio_ids,
       v.aggregated_eur AS view_eur, v.financed_emissions_ktco2e AS view_emissions,
       v.waci_tco2e_per_eur_m, v.walk_talk_gap, v.composite_risk_score, v.active_engagement_id
FROM rollup r
JOIN companies co ON co.id = r.company_id
LEFT JOIN v_portfolio_issuer_risk_hotspots v ON v.company_id = r.company_id
"""

_ASSESSMENTS_SQL = """
SELECT company_id, programme_id, status FROM (
    SELECT a.company_uuid::text AS company_id, e.programme_id, a.status,
           ROW_NUMBER() OVER (PARTITION BY a.company_uuid, a.expectation_id
                              ORDER BY a.assessed_at DESC, a.assessment_id DESC) AS rn
    FROM stw_programme_assessments a
    JOIN stw_programme_expectations e ON e.expectation_id = a.expectation_id
    WHERE e.active
) ranked WHERE rn = 1
"""


def _rollup(session, f: MonitorFilters) -> list[dict[str, Any]]:
    where, params = "", {"fi": FIXED_INCOME_CLASSES}
    if f.portfolio_id:
        where += " AND h.portfolio_id = :portfolio_id"
        params["portfolio_id"] = f.portfolio_id
    if f.asset_class == "equity":
        where += " AND lower(s.asset_class) = 'equity'"
    elif f.asset_class == "fixed_income":
        where += " AND lower(s.asset_class) IN :fi"
    sql = text(_ROLLUP_SQL.format(where=where)).bindparams(bindparam("fi", expanding=True))
    return [dict(r) for r in session.execute(sql, params).mappings().all()]


def _programme_scores(session) -> dict[str, dict[str, float]]:
    buckets: dict[tuple[str, str], list[float]] = defaultdict(list)
    for cid, prog, status in session.execute(text(_ASSESSMENTS_SQL)).fetchall():
        if status in STATUS_SCORE:
            buckets[(str(cid), str(prog))].append(STATUS_SCORE[status])
    out: dict[str, dict[str, float]] = defaultdict(dict)
    for (cid, prog), scores in buckets.items():
        out[cid][prog] = round(sum(scores) / len(scores), 2)
    return out


def _issuer(raw: dict[str, Any], scores: dict[str, float], programme_ids: list[str], threshold: float) -> Issuer:
    exposure = round(float(raw["exposure_eur"] or 0), 2)
    view_eur = float(raw["view_eur"] or 0)
    emissions = round(float(raw["view_emissions"] or 0) * exposure / view_eur, 2) if view_eur > 0 else 0.0
    composite = _f(raw["composite_risk_score"])
    waci = _f(raw["waci_tco2e_per_eur_m"])
    ids = list(raw["portfolio_ids"] or [])
    as_of = raw["as_of"]
    return Issuer(
        company_id=str(raw["company_id"]),
        issuer_name=str(raw["issuer_name"]),
        sector=raw["sector"] or "Unclassified",
        region=raw["region"] or "Unclassified",
        exposure_eur=exposure,
        equity_eur=round(float(raw["equity_eur"] or 0), 2),
        fixed_income_eur=round(float(raw["fixed_income_eur"] or 0), 2),
        portfolios_holding=len(ids),
        portfolio_ids=ids,
        waci_tco2e_per_eur_m=None if waci is None else round(waci, 2),
        financed_emissions_ktco2e=emissions,
        walk_talk_gap=round(float(raw["walk_talk_gap"] or 0), 2),
        composite_risk_score=None if composite is None else round(composite, 2),
        active_engagement_id=raw["active_engagement_id"],
        is_hotspot=composite is not None and composite >= HOTSPOT_RISK and exposure >= threshold,
        programme_gaps={k: scores.get(k) for k in programme_ids},
        as_of=str(as_of)[:10] if as_of is not None else None,
    )


def load_issuers(dsn: str, f: MonitorFilters) -> tuple[list[Issuer], list[PortfolioRef], list[tuple[str, str]]]:
    """D2/D3: the filtered issuer rows, every portfolio, and the active programmes `(id, label)`."""
    if f.asset_class is not None and f.asset_class not in ASSET_CLASSES:
        raise MonitorInputError("asset_class must be equity or fixed_income")
    with transaction(dsn) as session:
        portfolios = [PortfolioRef(portfolio_id=str(p), name=str(n)) for p, n in session.execute(
            text("SELECT portfolio_id, name FROM portfolios ORDER BY portfolio_id")).fetchall()]
        if f.portfolio_id and f.portfolio_id not in {p.portfolio_id for p in portfolios}:
            raise MonitorInputError(f"unknown portfolio_id '{f.portfolio_id}'")
        raw = _rollup(session, f)
        scores = _programme_scores(session)
        programmes = [(str(p), str(label)) for p, label in session.execute(
            text("SELECT programme_id, label FROM stw_programmes WHERE active ORDER BY programme_id")).fetchall()]
    threshold = HOTSPOT_EUR_ONE_FUND if f.portfolio_id else HOTSPOT_EUR_ALL
    ids = [p for p, _ in programmes]
    issuers = [_issuer(r, scores.get(str(r["company_id"]), {}), ids, threshold) for r in raw]
    if f.sector:
        issuers = [i for i in issuers if i.sector.lower() == f.sector.lower()]
    if f.region:
        issuers = [i for i in issuers if i.region.lower() == f.region.lower()]
    if f.hotspots_only:
        issuers = [i for i in issuers if i.is_hotspot]
    issuers.sort(key=lambda i: (-i.exposure_eur, i.issuer_name))
    return issuers, portfolios, programmes


def _weighted(pairs: list[tuple[float, float]]) -> float | None:
    """Exposure-weighted mean of `(value, exposure)` pairs with exposure > 0, or None."""
    pairs = [(v, w) for v, w in pairs if w > 0]
    total = sum(w for _, w in pairs)
    return round(sum(v * w for v, w in pairs) / total, 2) if total > 0 else None


def kpis(issuers: list[Issuer]) -> Kpis:
    exposure = round(sum(i.exposure_eur for i in issuers), 2)
    covered = [(i.waci_tco2e_per_eur_m, i.exposure_eur) for i in issuers
               if i.waci_tco2e_per_eur_m is not None and i.exposure_eur > 0]
    return Kpis(
        exposure_eur=exposure,
        equity_eur=round(sum(i.equity_eur for i in issuers), 2),
        fixed_income_eur=round(sum(i.fixed_income_eur for i in issuers), 2),
        financed_emissions_ktco2e=round(sum(i.financed_emissions_ktco2e for i in issuers), 2),
        waci_tco2e_per_eur_m=_weighted(covered),  # type: ignore[arg-type]
        waci_coverage_pct=_pct(sum(w for _, w in covered), exposure),
        issuer_count=len(issuers),
        hotspot_count=sum(i.is_hotspot for i in issuers),
        engaged_exposure_pct=_pct(sum(i.exposure_eur for i in issuers if i.active_engagement_id), exposure),
    )


def breakdown(issuers: list[Issuer], field: str) -> list[Breakdown]:
    total = sum(i.exposure_eur for i in issuers)
    groups: dict[str, list[Issuer]] = defaultdict(list)
    for i in issuers:
        groups[getattr(i, field)].append(i)
    rows = [Breakdown(label=label, exposure_eur=round(sum(i.exposure_eur for i in g), 2),
                      weight_pct=_pct(sum(i.exposure_eur for i in g), total),
                      financed_emissions_ktco2e=round(sum(i.financed_emissions_ktco2e for i in g), 2),
                      issuer_count=len(g)) for label, g in groups.items()]
    return sorted(rows, key=lambda r: (-r.exposure_eur, r.label))


def programme_gaps(issuers: list[Issuer], programmes: list[tuple[str, str]]) -> list[ProgrammeGap]:
    out = []
    for pid, label in programmes:
        scores = [s for i in issuers if (s := i.programme_gaps.get(pid)) is not None]
        out.append(ProgrammeGap(programme_id=pid, label=label, assessed_issuers=len(scores),
                                flagged_issuers=sum(s >= FLAG_SCORE for s in scores),
                                avg_gap_score=round(sum(scores) / len(scores), 2) if scores else None))
    return out


def cli_command(chart_type: str, group_by: str, metric: str, top: int, f: MonitorFilters) -> str:
    """D7: the exact `arp portfolio chart` command that rebuilds a chart."""
    parts = [f"arp portfolio chart --type {chart_type} --group-by {group_by} --metric {metric} --top {top}"]
    if f.portfolio_id:
        parts.append(f"--portfolio {f.portfolio_id}")
    if f.asset_class:
        parts.append(f"--asset-class {f.asset_class}")
    for flag, value in (("--sector", f.sector), ("--region", f.region)):
        if value:
            escaped = value.replace('"', '\\"')
            parts.append(f'{flag} "{escaped}"')
    if f.hotspots_only:
        parts.append("--hotspots-only")
    return " ".join(parts)


def _chart_rows(issuers: list[Issuer], group_by: str, metric: str) -> list[tuple[str, float]]:
    _, _, field, combine = METRICS[metric]
    label_field = GROUPS[group_by][1]
    # Issuers group by company_id so two companies sharing a name stay two rows.
    groups: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for i in issuers:
        value = getattr(i, field)
        if value is not None:
            key = i.company_id if group_by == "issuer" else getattr(i, label_field)
            groups[(key, getattr(i, label_field))].append((float(value), i.exposure_eur))
    rows = []
    for (_, label), pairs in groups.items():
        if group_by == "issuer" or combine == "sum":
            rows.append((label, round(sum(v for v, _ in pairs), 2)))
        elif (w := _weighted(pairs)) is not None:
            rows.append((label, w))
    return rows


def subtitle_for(as_of_date: str | None) -> str:
    return f"As of {as_of_date or '–'} · Currency: EUR"


def check_chart_options(chart_type: str, group_by: str, metric: str, top: int) -> None:
    if chart_type not in CHART_TYPES:
        raise MonitorInputError(f"--type must be one of {', '.join(CHART_TYPES)}")
    if group_by not in GROUPS:
        raise MonitorInputError(f"--group-by must be one of {', '.join(GROUPS)}")
    if metric not in METRICS:
        raise MonitorInputError(f"--metric must be one of {', '.join(METRICS)}")
    if top < 1:
        raise MonitorInputError("--top must be at least 1")


def build_chart(issuers: list[Issuer], *, chart_type: str, group_by: str, metric: str, top: int,
                f: MonitorFilters, as_of_date: str | None, chart_id: str | None = None) -> PortfolioChartSpec:
    """D7: one chart over already-filtered issuers."""
    check_chart_options(chart_type, group_by, metric, top)
    rows = sorted(_chart_rows(issuers, group_by, metric), key=lambda r: (-r[1], r[0]))[:top]
    data = [ChartRow(label=label, value=value) for label, value in rows]
    if chart_type == "pareto":
        total, running = sum(r.value for r in data), 0.0
        for n, r in enumerate(data):
            running += r.value
            r.cumulative_pct = 0.0 if total == 0 else (100.0 if n == len(data) - 1 else round(running / total * 100, 2))
    label, unit, _, _ = METRICS[metric]
    return PortfolioChartSpec(
        chart_id=chart_id or f"{metric}_{group_by}_{chart_type}",
        chart_type=chart_type,  # type: ignore[arg-type]
        title=f"{label} by {GROUPS[group_by][0]}",
        subtitle=subtitle_for(as_of_date),
        metric=metric,
        group_by=group_by,
        unit=unit,
        as_of_date=as_of_date,
        coverage_pct=kpis(issuers).waci_coverage_pct if metric == "waci" else None,
        cli_command=cli_command(chart_type, group_by, metric, top, f),
        data=data,
    )


def _as_of(issuers: list[Issuer]) -> str | None:
    return max((i.as_of for i in issuers if i.as_of), default=None)


def chart_from_db(dsn: str, f: MonitorFilters, *, chart_type: str, group_by: str, metric: str,
                  top: int) -> PortfolioChartSpec:
    """`arp portfolio chart`: D3 filters, then D7."""
    check_chart_options(chart_type, group_by, metric, top)
    issuers, _, _ = load_issuers(dsn, f)
    return build_chart(issuers, chart_type=chart_type, group_by=group_by, metric=metric, top=top, f=f,
                       as_of_date=_as_of(issuers))


def compute_monitor(dsn: str, f: MonitorFilters, top_n: int = 10) -> MonitorResponse:
    """D5: the whole `GET /api/portfolio/monitor` body."""
    issuers, portfolios, programmes = load_issuers(dsn, f)
    as_of = _as_of(issuers)
    charts = [
        build_chart(issuers, chart_type="bar", group_by="sector", metric="exposure_eur", top=top_n, f=f,
                    as_of_date=as_of, chart_id="exposure_by_sector"),
        build_chart(issuers, chart_type="pareto", group_by="issuer", metric="financed_emissions", top=top_n, f=f,
                    as_of_date=as_of, chart_id="emissions_pareto"),
    ]
    return MonitorResponse(
        as_of_date=as_of,
        filters=MonitorEcho(portfolio_id=f.portfolio_id, asset_class=f.asset_class, sector=f.sector,
                            region=f.region, hotspots_only=f.hotspots_only, top_n=top_n),
        portfolios=portfolios,
        kpis=kpis(issuers),
        issuers=issuers,
        by_sector=breakdown(issuers, "sector"),
        by_region=breakdown(issuers, "region"),
        programme_gaps=programme_gaps(issuers, programmes),
        charts=charts,
    )
