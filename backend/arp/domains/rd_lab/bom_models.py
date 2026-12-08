"""Records of the bill-of-materials store (spec strata-electrolyser-pilot, slice 2): the `arp-bom/1` file a caller
sends and the BoMs and lines the API returns. Nothing here touches the database."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from arp.domains.rd_lab.theme_graph_models import Status

LineKind = Literal["capex", "material", "cost_share"]
FORMAT = "arp-bom/1"


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BomSource(_File):
    title: str
    url: str | None = None
    page: int | None = None
    quote: str


class LineIn(_File):
    kind: LineKind
    component: str | None = None
    low: Decimal | None = None
    central: Decimal | None = None
    high: Decimal | None = None
    unit: str
    year: int
    note: str = ""
    source: BomSource


class BomIn(_File):
    product: str
    label: str
    lines: list[LineIn]


class BomLine(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    line_id: str
    position: int
    kind: LineKind
    component: str | None
    component_node_id: str | None
    low: float | None
    central: float | None
    high: float | None
    unit: str
    year: int
    note: str
    source: BomSource
    status: Status
    proposed_by: str | None
    proposed_at: datetime
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_reason: str | None


class Bom(BaseModel):
    bom_id: str
    node_id: str
    product: str
    label: str
    lines: list[BomLine]
