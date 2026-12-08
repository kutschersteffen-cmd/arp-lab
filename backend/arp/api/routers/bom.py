"""Bill-of-materials API (spec strata-electrolyser-pilot, slice 2): list the BoMs of a theme graph, review a line.
Router auth is `authorize` (viewer reads, analyst writes); a review also needs role `approver`; errors are
`ThemeGraphError`s."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from arp.api.auth import Principal, require_role
from arp.api.routers.theme_graph import taxonomy_version
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.public import Bom, BomLine, ReviewIn, Status
from arp.schemas.taxonomy import Taxonomy

router = APIRouter(prefix="/api/boms/{taxonomy_id}/{version}", tags=["boms"])


@router.get("", response_model=list[Bom])
def read(status: Status | None = Query(None), taxonomy: Taxonomy = Depends(taxonomy_version)) -> list[Bom]:
    return rd_lab.list_boms(taxonomy, status)


@router.post("/review", response_model=BomLine)
def review(
    body: ReviewIn, user: Principal = Depends(require_role("approver")), taxonomy: Taxonomy = Depends(taxonomy_version)
) -> BomLine:
    return rd_lab.review_line(taxonomy, body, user.user_id)
