"""Theme catalog API (spec theme-catalog, slice 6): the candidates, filtered by status, and the EXIOBASE sectors no
taxonomy covers yet. Read-only; the router needs a logged-in user (`authorize`)."""

from __future__ import annotations

from enum import StrEnum

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from arp.api.deps import get_taxonomy_store, settings_dep
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.public import TaxonomyStore

router = APIRouter(prefix="/api/theme-catalog", tags=["theme-catalog"])

CatalogStatus = StrEnum("CatalogStatus", {s: s for s in rd_lab.CATALOG_STATUSES})


class CatalogSource(BaseModel):
    source: str
    url: str


class CatalogCandidate(BaseModel):
    candidate_id: str
    name: str
    description: str
    wikidata_id: str | None
    sources: list[CatalogSource]
    status: CatalogStatus
    taxonomy_id: str | None
    merged_into: str | None
    error: str | None
    created_at: str
    tracked: bool = False


class CatalogCandidateList(BaseModel):
    candidates: list[CatalogCandidate]


class UncoveredSector(BaseModel):
    sector: str
    nace2_codes: list[str]


class SectorGapReport(BaseModel):
    uncovered: list[UncoveredSector]
    covered: int
    total: int


@router.get("", response_model=CatalogCandidateList)
def list_candidates(status: CatalogStatus | None = None, settings: Settings = Depends(settings_dep)) -> CatalogCandidateList:
    records = rd_lab.load_records(require_dsn(settings))
    return CatalogCandidateList.model_validate({"candidates": rd_lab.listed(records, status.value if status else None)})


@router.get("/gaps", response_model=SectorGapReport)
def sector_gaps(store: TaxonomyStore = Depends(get_taxonomy_store)) -> SectorGapReport:
    report = rd_lab.sector_gaps(store.list_all())
    uncovered = [UncoveredSector(sector=s, nace2_codes=codes) for s, codes in report.uncovered.items()]
    return SectorGapReport(uncovered=uncovered, covered=report.covered, total=report.total)
