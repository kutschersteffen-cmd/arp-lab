"""Analyst-entered company inputs (D21): live on save, not overlays, so no propose/ratify."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, field_validator
from sqlalchemy import select

from arp.db.postgres_models import CompanyInputModel
from arp.domains.transition.projects import get_project
from arp.domains.transition.store import now, tx

RegionName = Literal["European Union", "United States", "China"]
_SHORT_REGION = {"EU": "European Union", "US": "United States", "CN": "China"}
COMPANY_FIELDS = ("redlines_breached", "consistency_flags", "walk_pct", "talk_pct", "coverage_pct")


def _long_region(v):
    return _SHORT_REGION.get(v, v) if isinstance(v, str) else v


class Lever(BaseModel):
    name: str | None = None
    status: str | None = None
    region: RegionName | None = None
    promised_abatement_share: float | None = None
    capex_allocated: float | None = None
    capex_needed: float | None = None
    criterion_code: str | None = None

    _region = field_validator("region", mode="before")(_long_region)


class CompanyInputs(BaseModel):
    company: str | None = None
    sector: str | None = None
    region: RegionName | None = None
    indicators: dict[str, bool | float | str | None] = {}
    levers: list[Lever] = []
    redlines_breached: int | None = None
    consistency_flags: int | None = None
    walk_pct: float | None = None
    talk_pct: float | None = None
    coverage_pct: float | None = None

    _region = field_validator("region", mode="before")(_long_region)


def save_inputs(project_id: str, ref: str, inputs: CompanyInputs, by: str) -> dict:
    get_project(project_id)
    payload = {**inputs.model_dump(mode="json"), "origin": "analyst_assessment", "updated_by": by, "updated_at": now()}
    with tx() as session:
        row = session.get(CompanyInputModel, (project_id, ref))
        if row is None:
            session.add(CompanyInputModel(project_id=project_id, issuer_ref=ref, payload=payload, updated_by=by))
        else:
            row.payload, row.updated_by = payload, by
    return {"issuer_ref": ref, **payload}


def stored_inputs(project_id: str) -> dict[str, dict]:
    """issuer_ref -> the saved payload, for every company with inputs in the project."""
    with tx() as session:
        rows = session.scalars(select(CompanyInputModel).where(CompanyInputModel.project_id == project_id))
        return {r.issuer_ref: dict(r.payload) for r in rows}
