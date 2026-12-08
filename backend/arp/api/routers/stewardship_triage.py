"""Triage Inbox routes (spec `stewardiq-triage-inbox-design`): the four-eyes queue and one-click ratification."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.public import AlreadyRatified, ApprovalRefused, UnknownTriageItem, triage_queue, triage_ratify

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


class TriageItem(BaseModel):
    id: str
    category: Literal["voice_l3_validation", "e6_outreach_advocacy", "zero_form_capture", "broken_commitment"]
    category_label: str
    status: Literal["pending", "ratified"]
    title: str
    issuer_name: str
    engagement_id: str
    proposed_by: str | None
    ratified_by: str | None


class TriageQueue(BaseModel):
    status: Literal["pending", "ratified", "all"]
    count: int
    pending_count: int
    ratified_count: int
    items: list[TriageItem]


class TriageRatifyRequest(BaseModel):
    comment: str = ""


@router.get("/triage", response_model=TriageQueue)
def get_triage(
    status: Literal["pending", "ratified", "all"] = "pending",
    settings: Settings = Depends(settings_dep),
) -> dict:
    with transaction(require_dsn(settings)) as session:
        return triage_queue(session, status)


@router.post(
    "/triage/{item_id}/ratify",
    response_model=TriageItem,
    responses={403: {"description": "Not allowed to ratify"}, 404: {"description": "Unknown item"}, 409: {"description": "Already ratified"}},
)
def post_triage_ratify(
    item_id: str,
    body: TriageRatifyRequest | None = None,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(current_user),
) -> dict:
    try:
        with transaction(require_dsn(settings)) as session:
            return triage_ratify(session, item_id, user_id=principal.user_id, role=principal.role, comment=body.comment if body else "")
    except UnknownTriageItem as exc:
        raise HTTPException(404, f"Unknown triage item {item_id}") from exc
    except ApprovalRefused as exc:
        raise HTTPException(403, str(exc)) from exc
    except AlreadyRatified as exc:
        raise HTTPException(409, f"Triage item {item_id} is already ratified") from exc
