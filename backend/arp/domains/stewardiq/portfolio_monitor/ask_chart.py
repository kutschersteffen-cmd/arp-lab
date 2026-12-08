"""The chart attached to a resolvable `POST /api/portfolio/ask` answer (spec D10). It only re-shapes the
answer's deterministic `result` / `trend`; it computes no new figure and calls no model."""

from __future__ import annotations

from arp.domains.stewardiq.portfolio_monitor.chart_spec import ChartRow, PortfolioChartSpec, is_eur_safe_unit
from arp.domains.stewardiq.portfolio_monitor.monitor import subtitle_for
from arp.schemas.portfolio import AggregationResult, AggregationRow, AnalyticSpec, TrendPoint

ASK_TOP = 10


def _row_value(metric: str, row: AggregationRow) -> float:
    if metric == "market_value_sum":
        return float(row.market_value_eur or 0.0)
    if metric == "count":
        return float(row.holding_count)
    return float(row.weighted_avg_value) if row.weighted_avg_value is not None else 0.0


def _total(metric: str, result: AggregationResult) -> float:
    if metric == "market_value_sum":
        return float(result.total_market_value_eur)
    if metric == "count":
        return float(sum(r.holding_count for r in result.rows))
    pairs = [(r.weighted_avg_value, r.market_value_eur or 0.0) for r in result.rows if r.weighted_avg_value is not None]
    weight = sum(w for _, w in pairs)
    return sum(v * w for v, w in pairs) / weight if weight > 0 else 0.0  # type: ignore[operator]


def _unit(answer_unit: str, metric: str) -> str:
    if metric == "market_value_sum":
        return "EUR"
    if metric == "count":
        return "count"
    return answer_unit if answer_unit and is_eur_safe_unit(answer_unit) else "score"


def chart_for_answer(*, resolvable: bool, spec: AnalyticSpec | None, result: AggregationResult | None,
                     trend: list[TrendPoint] | None, unit: str) -> PortfolioChartSpec | None:
    """Takes the answer's fields, not `QAAnswer` itself: `arp.portfolio` belongs to another domain."""
    if not resolvable or spec is None:
        return None
    metric = str(spec.metric)
    common = {"title": (spec.name or metric)[:240], "metric": metric, "unit": _unit(unit, metric), "cli_command": None}
    if trend is not None:
        points = sorted(trend, key=lambda p: p.as_of)
        return PortfolioChartSpec(
            chart_id=f"ask_{metric}_trend", chart_type="trend", group_by="as_of", as_of_date=points[-1].as_of if points else None,
            subtitle=subtitle_for(points[-1].as_of if points else None),
            data=[ChartRow(label=p.as_of, value=round(_total(metric, p.result), 2)) for p in points], **common)
    if result is None:
        return None
    rows = sorted(((r.group_value, round(_row_value(metric, r), 2)) for r in result.rows),
                  key=lambda r: (-r[1], r[0]))[:ASK_TOP]
    return PortfolioChartSpec(
        chart_id=f"ask_{metric}_bar", chart_type="bar", group_by=spec.group_by, as_of_date=result.as_of,
        subtitle=subtitle_for(result.as_of),
        data=[ChartRow(label=label, value=value) for label, value in rows], **common)
