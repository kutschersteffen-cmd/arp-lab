from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import get_engagement_store, get_stream_store
from arp.domains.stewardiq.public import ApprovalRefused, check_approval
from arp.schemas.engagement import CorrespondenceType, InteractionType, IssueStatus
from arp.stewardship import case_study, drafting
from arp.stewardship.config_store import PolicyStore, StreamStore
from arp.stewardship.style import check as style_check
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


# --- Outreach drafts (E6 tags, E8 style check, four-eyes approval) ---


def _drafts(streams: StreamStore) -> drafting.DraftStore:
    return drafting.DraftStore(streams.root)


def _blocklist(streams: StreamStore) -> dict:
    return PolicyStore(streams.root).active("phrase_blocklist")


class StyleCheckRequest(BaseModel):
    text: str


@router.post("/style/check")
def post_style_check(body: StyleCheckRequest, streams: StreamStore = Depends(get_stream_store)) -> dict:
    """E8: blocklisted phrases in a text, with where they are. Flags only."""
    return {"flags": style_check(body.text, _blocklist(streams))}


@router.get("/drafts")
def list_drafts(streams: StreamStore = Depends(get_stream_store)) -> dict:
    return {"drafts": _drafts(streams).list()}


class CreateDraftRequest(BaseModel):
    company_id: str
    issue_id: str
    type: CorrespondenceType = CorrespondenceType.LETTER
    text: str
    interaction_type: InteractionType | None = None


@router.post("/drafts")
def create_draft(
    body: CreateDraftRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    try:
        return drafting.create(_drafts(streams), engagements, _blocklist(streams), **body.model_dump(), created_by=principal.user_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown engagement") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class UpdateDraftRequest(BaseModel):
    text: str | None = None
    interaction_type: InteractionType | None = None


@router.put("/drafts/{draft_id}")
def update_draft(
    draft_id: str,
    body: UpdateDraftRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    try:
        return drafting.update(_drafts(streams), engagements, _blocklist(streams), draft_id, **body.model_dump(), updated_by=principal.user_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown draft or engagement") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class ApproveDraftRequest(BaseModel):
    note: str = ""


@router.post("/drafts/{draft_id}/approve", responses={403: {"description": "Not allowed to approve"}})
def approve_draft(
    draft_id: str,
    body: ApproveDraftRequest,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Four-eyes checkpoint for outreach: nothing is sent before a second person approves it."""
    try:
        draft = _drafts(streams).get(draft_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown draft") from exc
    authors = [h.get("by", "") for h in draft.get("history", []) if h.get("action") in ("created", "edited")]
    try:
        check_approval(authors=authors, approver_id=principal.user_id, approver_role=principal.role, action="outreach approval")
    except ApprovalRefused as exc:
        raise HTTPException(403, str(exc)) from exc
    try:
        return drafting.approve(_drafts(streams), draft_id, principal.user_id, body.note)
    except KeyError as exc:
        raise HTTPException(404, "Unknown draft") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class SentRequest(BaseModel):
    pass


@router.post("/drafts/{draft_id}/sent")
def mark_draft_sent(
    draft_id: str,
    body: SentRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Records that an approved draft went out: it is logged as correspondence with its interaction type."""
    try:
        return drafting.mark_sent(_drafts(streams), engagements, draft_id, principal.user_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown draft or engagement") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# --- Closing engagements & E7 case studies ---


class CloseRequest(BaseModel):
    company_id: str
    issue_id: str
    status: Literal["resolved", "closed"]
    outcome: str


@router.post("/close")
def close_engagement(
    body: CloseRequest,
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    try:
        case_study.close(engagements, body.company_id, body.issue_id, IssueStatus(body.status), body.outcome, principal.name)
    except KeyError as exc:
        raise HTTPException(404, "Unknown engagement") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"issue_id": body.issue_id, "status": body.status}


@router.get("/case-study/{company_id}/{issue_id}")
def get_case_study(
    company_id: str,
    issue_id: str,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    """E7: a case study compiled from a closed engagement's records, with its E8 style flags."""
    record = engagements.get(company_id)
    if record is None:
        raise HTTPException(404, "Unknown engagement")
    try:
        return case_study.case_study(record, issue_id, _blocklist(streams))
    except KeyError as exc:
        raise HTTPException(404, "Unknown engagement") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
