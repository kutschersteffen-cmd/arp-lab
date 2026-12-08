"""Client Overlay routes (spec stewardiq-client-overlay-design): mandates, one mandate's overlay, client exceptions.
Reads need `viewer`, changes `analyst` (the router-level `authorize`); a decision also passes the four-eyes check."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import get_engagement_store, settings_dep
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.stewardiq.public import ApprovalRefused, check_approval, overlay
from arp.storage.portfolio_store_factory import build_portfolio_store
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])

ExceptionType = Literal["exclusion_list", "programme_override", "threshold_override", "reporting_overlay"]


class Mandate(BaseModel):
    mandate_id: str
    label: str
    kind: Literal["house", "client"]
    portfolio_ids: list[str]
    aum_eur: float
    company_count: int


class MandateList(BaseModel):
    mandates: list[Mandate]


class ClientException(BaseModel):
    exception_id: str
    client_id: str
    company_id: str | None
    exception_type: str
    theme: str | None
    note: str
    status: str
    decision: str
    created_by: str | None
    decided_by: str | None
    decided_at: str | None
    created_at: str | None


class ClientExceptionList(BaseModel):
    exceptions: list[ClientException]


class OverlayHolding(BaseModel):
    company_id: str
    name: str
    exposure_eur: float
    weight_pct: float
    engaged: bool
    open_issues: int
    live_exceptions: int


class Overlay(Mandate):
    engaged_count: int
    live_exception_count: int
    house_view_pct: float
    holdings: list[OverlayHolding]
    exceptions: list[ClientException]


class ClientExceptionCreate(BaseModel):
    company_id: str
    exception_type: ExceptionType
    note: str
    theme: str | None = None


class ClientExceptionDecision(BaseModel):
    decision: Literal["adopt", "decline"]


def _unknown(mandate_id: str) -> HTTPException:
    return HTTPException(404, f"Unknown mandate {mandate_id}")


@router.get("/mandates", response_model=MandateList)
def get_mandates(settings: Settings = Depends(settings_dep)) -> dict:
    """The house first, then every client mandate (portfolios tagged `client:<id>`), in EUR."""
    return {"mandates": overlay.list_mandates(build_portfolio_store(settings))}


@router.get("/mandates/{mandate_id}/overlay", response_model=Overlay)
def get_overlay(
    mandate_id: str,
    settings: Settings = Depends(settings_dep),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    try:
        return overlay.overlay(build_portfolio_store(settings), require_dsn(settings), engagements.list_all(), mandate_id)
    except overlay.UnknownMandate as exc:
        raise _unknown(mandate_id) from exc


@router.get("/mandates/{mandate_id}/exceptions", response_model=ClientExceptionList)
def get_exceptions(mandate_id: str, settings: Settings = Depends(settings_dep)) -> dict:
    try:
        return {"exceptions": overlay.list_exceptions(build_portfolio_store(settings), require_dsn(settings), mandate_id)}
    except overlay.UnknownMandate as exc:
        raise _unknown(mandate_id) from exc


@router.post("/mandates/{mandate_id}/exceptions", response_model=ClientException, status_code=201)
def post_exception(
    mandate_id: str,
    body: ClientExceptionCreate,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(current_user),
) -> dict:
    """Record where a client departs from the house view for a company it holds."""
    try:
        return overlay.create_exception(
            build_portfolio_store(settings), require_dsn(settings), mandate_id, company_id=body.company_id,
            exception_type=body.exception_type, note=body.note, theme=body.theme, created_by=principal.user_id,
        )  # fmt: skip
    except overlay.UnknownMandate as exc:
        raise _unknown(mandate_id) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/mandates/{mandate_id}/exceptions/{exception_id}/decision", response_model=ClientException)
def post_exception_decision(
    mandate_id: str,
    exception_id: str,
    body: ClientExceptionDecision,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(current_user),
) -> dict:
    """Adopt or decline a pending exception: an approver who did not record it (four-eyes)."""
    store, dsn = build_portfolio_store(settings), require_dsn(settings)
    try:
        current = overlay.get_exception(store, dsn, mandate_id, exception_id)
    except overlay.UnknownMandate as exc:
        raise _unknown(mandate_id) from exc
    except overlay.UnknownException as exc:
        raise HTTPException(404, f"Unknown exception {exception_id}") from exc
    if current["decision"] != "pending":
        raise HTTPException(409, f"Exception {exception_id} is already decided")
    try:
        approver = check_approval(
            authors=[current["created_by"] or ""], approver_id=principal.user_id, approver_role=principal.role,
            action="client exception decision",
        )  # fmt: skip
    except ApprovalRefused as exc:
        raise HTTPException(403, str(exc)) from exc
    try:
        return overlay.decide_exception(dsn, exception_id, body.decision, approver)
    except overlay.AlreadyDecided as exc:
        raise HTTPException(409, str(exc)) from exc
