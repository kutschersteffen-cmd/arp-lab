"""`PortfolioChartSpec`: the EUR-only chart shared by the monitor, `arp portfolio chart` and the ask (spec D6)."""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ChartType = Literal["bar", "pareto", "donut", "trend"]
CHART_TYPES: tuple[str, ...] = ("bar", "pareto", "donut", "trend")
_FOREIGN_CURRENCY = ("$", "£", "USD", "GBP")


class ChartRow(BaseModel):
    label: str
    value: float
    cumulative_pct: float | None = Field(default=None, exclude_if=lambda v: v is None)

    @field_validator("value", mode="before")
    @classmethod
    def _finite(cls, v: object) -> object:
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return 0.0
        return v


class PortfolioChartSpec(BaseModel):
    chart_id: str
    chart_type: ChartType
    title: str = Field(min_length=1, max_length=240)
    subtitle: str = ""
    currency: Literal["EUR"] = "EUR"
    metric: str
    group_by: str
    unit: str
    as_of_date: str | None = None
    coverage_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    cli_command: str | None = None
    data: list[ChartRow] = Field(default_factory=list)

    @field_validator("unit")
    @classmethod
    def _eur_only(cls, value: str) -> str:
        if any(c in value.upper() for c in _FOREIGN_CURRENCY):
            raise ValueError("ChartSpec unit must be EUR-based: no $, £, USD or GBP")
        return value


def is_eur_safe_unit(unit: str) -> bool:
    return not any(c in unit.upper() for c in _FOREIGN_CURRENCY)
