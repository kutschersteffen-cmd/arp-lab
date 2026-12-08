"""`PortfolioChartSpec` -> Vega-Lite v5 -> SVG/PNG (spec D9). `vl-convert-python` comes from the `reporting` extra."""

from __future__ import annotations

import re
from typing import Any

from arp.domains.stewardiq.portfolio_monitor.chart_spec import PortfolioChartSpec

VEGA_LITE_SCHEMA = "https://vega.github.io/schema/vega-lite/v5.json"
MISSING_EXTRA = 'install the reporting extra: pip install -e ".[reporting]"'
_ACCENT = "#0f766e"


class RendererMissing(RuntimeError):
    pass


def _vlc():
    try:
        import vl_convert as vlc
    except ImportError as exc:
        raise RendererMissing(MISSING_EXTRA) from exc
    return vlc


def _title(spec: PortfolioChartSpec) -> dict[str, str]:
    sub = spec.subtitle
    if not sub.endswith("Currency: EUR"):
        sub = f"{sub} · Currency: EUR" if sub else "Currency: EUR"
    return {"text": spec.title, "subtitle": sub}


def _y_title(spec: PortfolioChartSpec) -> str:
    return f"{spec.metric} ({spec.unit})"


def to_vega_lite(spec: PortfolioChartSpec) -> dict[str, Any]:
    rows = [r.model_dump(exclude_none=True) for r in spec.data]
    base: dict[str, Any] = {"$schema": VEGA_LITE_SCHEMA, "width": 640, "height": 340, "title": _title(spec),
                            "data": {"values": rows}}
    if not rows:
        return {**base, "data": {"values": [{"msg": "No data for this selection"}]},
                "mark": {"type": "text", "fontSize": 14}, "encoding": {"text": {"field": "msg", "type": "nominal"}}}
    x = {"field": "label", "type": "nominal", "sort": None, "title": spec.group_by}
    y = {"field": "value", "type": "quantitative", "title": _y_title(spec)}
    if spec.chart_type == "pareto":
        cum = {"field": "cumulative_pct", "type": "quantitative", "scale": {"domain": [0, 100]}, "title": "Cumulative %"}
        return {**base, "layer": [
            {"mark": {"type": "bar", "color": _ACCENT}, "encoding": {"x": x, "y": y}},
            {"mark": {"type": "line", "point": True, "color": "#dc2626"}, "encoding": {"x": x, "y": cum}},
        ], "resolve": {"scale": {"y": "independent"}}}
    if spec.chart_type == "donut":
        return {**base, "mark": {"type": "arc", "innerRadius": 55},
                "encoding": {"theta": {"field": "value", "type": "quantitative"},
                             "color": {"field": "label", "type": "nominal", "sort": None}}}
    if spec.chart_type == "trend":
        return {**base, "mark": {"type": "line", "point": True},
                "encoding": {"x": {**x, "type": "ordinal"}, "y": y}}
    return {**base, "mark": {"type": "bar", "color": _ACCENT}, "encoding": {"x": x, "y": y}}


def _renumber_ids(svg: str) -> str:
    mapping: dict[tuple[str, str], str] = {}
    counts: dict[str, int] = {}

    def repl(m: re.Match[str]) -> str:
        key = (m.group(2), m.group(3))
        if key not in mapping:
            counts[key[0]] = counts.get(key[0], 0) + 1
            mapping[key] = str(counts[key[0]])
        return f"{m.group(1)}{key[0]}{mapping[key]}"

    return re.sub(r'(id="|#)(clip|gradient_)(\d+)', repl, svg)


def render_svg(spec: PortfolioChartSpec) -> str:
    return _renumber_ids(str(_vlc().vegalite_to_svg(to_vega_lite(spec))))


def render_png(spec: PortfolioChartSpec) -> bytes:
    return bytes(_vlc().vegalite_to_png(to_vega_lite(spec), scale=2.0))
