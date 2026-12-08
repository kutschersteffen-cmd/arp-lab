"""Selection Workbench API: programmes, expectations, lifecycle reviews (spec stewardiq-selection-workbench-design)."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import lifecycle
from arp.domains.stewardiq.public import ApprovalRefused, check_approval, normalize_actor_id

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])

Ambition = Literal["Transparency", "Operational", "Strategic"]
AssessmentStatus = Literal["Met", "Partial", "Gap", "Broken", "No Data"]
ActionKind = Literal["INCLUDE", "CONTINUE", "TERMINATE", "DECLINE_MONITOR"]
ReviewType = Literal["initial_inclusion", "periodic_continuation", "ad_hoc_trigger", "termination_review"]
CoalitionRole = Literal["N/A (Individual)", "Lead Engager", "Co-Lead", "Active Participant", "Passive Signatory"]


class SelExpectation(BaseModel):
    expectation_id: str
    programme_id: str
    title: str
    expectation_rule: str
    ambition_level: str
    display_order: int


class SelProgramme(BaseModel):
    programme_id: str
    label: str
    description: str | None
    expectations: list[SelExpectation]


class SelProgrammesResponse(BaseModel):
    programmes: list[SelProgramme]


class SelNewExpectationRequest(BaseModel):
    title: str
    expectation_rule: str
    ambition_level: Ambition = "Operational"


class SelReviewSummary(BaseModel):
    review_id: str
    review_status: str
    analyst_id: str
    four_eyes_required: bool
    action_count: int


class SelCandidate(BaseModel):
    company_uuid: str
    name: str | None
    sector: str | None
    country: str | None
    exposure_eur: float
    active_programmes: list[str]
    open_review: SelReviewSummary | None


class SelCandidatesResponse(BaseModel):
    queue: str
    count: int
    candidates: list[SelCandidate]


class SelAction(BaseModel):
    programme_id: str
    action: ActionKind
    exit_reason_code: str | None = None
    non_selection_rationale: str | None = None
    promoted_expectation_ids: list[str] = Field(default_factory=list)


class SelReview(BaseModel):
    review_id: str
    company_uuid: str
    review_type: str
    review_status: str
    analyst_id: str
    four_eyes_required: bool
    interaction_class: str
    coalition_role: str
    rationale_memo: str
    exposure_eur_snapshot: float
    actions: list[SelAction]
    created_at: str | None


class SelEvent(BaseModel):
    lifecycle_event_id: str
    programme_id: str
    action: str
    exit_reason_code: str | None
    actor_id: str
    validator_id: str | None
    review_id: str | None
    effective_at: str | None


class SelDossierExpectation(SelExpectation):
    status: str
    observed_value: str | None
    assessment_summary: str | None
    assessed_by: str | None
    assessed_at: str | None


class SelDossierProgramme(BaseModel):
    programme_id: str
    label: str
    active: bool
    expectations: list[SelDossierExpectation]


class SelDossier(BaseModel):
    company: SelCandidate
    programmes: list[SelDossierProgramme]
    history: list[SelEvent]
    open_review: SelReview | None


class SelAssessmentRequest(BaseModel):
    expectation_id: str
    status: AssessmentStatus
    observed_value: str | None = None
    assessment_summary: str | None = None


class SelAssessment(BaseModel):
    assessment_id: str
    expectation_id: str
    status: str
    source_kind: str
    observed_value: str | None
    assessment_summary: str | None
    assessed_by: str
    assessed_at: str | None


class SelStageRequest(BaseModel):
    actions: list[SelAction]
    review_type: ReviewType = "initial_inclusion"
    interaction_class: Literal["Engagement", "Dialogue"] = "Engagement"
    coalition_role: CoalitionRole = "N/A (Individual)"
    rationale_memo: str = ""


class SelWithdrawResponse(BaseModel):
    company_uuid: str
    withdrawn: int


class SelRatifyResponse(BaseModel):
    review_id: str
    review_status: str
    ratified_by: str
    events: list[SelEvent]


def _company(raw: str, s) -> uuid.UUID:
    try:
        cid = uuid.UUID(raw)
    except ValueError as exc:
        raise HTTPException(422, "company_uuid must be a UUID") from exc
    if not lifecycle.company_exists(s, cid):
        raise HTTPException(404, f"Unknown company {cid}")
    return cid


def _clean(a: SelAction) -> dict:
    """D5: an exit reason only on TERMINATE, a non-selection rationale only on DECLINE_MONITOR."""
    d = a.model_dump()
    if a.action != "TERMINATE":
        d["exit_reason_code"] = None
    if a.action != "DECLINE_MONITOR":
        d["non_selection_rationale"] = None
    return d


def _actor(principal: Principal) -> str:
    try:
        return normalize_actor_id(principal.user_id)
    except ApprovalRefused as exc:
        raise HTTPException(403, str(exc)) from exc


@router.get("/lifecycle/programmes", response_model=SelProgrammesResponse)
def get_programmes(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    with transaction(require_dsn(settings)) as s:
        return {"programmes": lifecycle.list_programmes(s)}


@router.post("/lifecycle/programmes/{programme_id}/expectations", response_model=SelExpectation)
def post_expectation(
    programme_id: str,
    body: SelNewExpectationRequest,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(require_role("approver")),
) -> dict:
    with transaction(require_dsn(settings)) as s:
        try:
            return lifecycle.add_expectation(s, programme_id, body.title, body.expectation_rule, body.ambition_level)
        except lifecycle.LifecycleError as exc:
            raise HTTPException(422, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404, exc.args[0]) from exc


@router.get("/lifecycle/candidates", response_model=SelCandidatesResponse)
def get_candidates(
    queue: str = "all",
    search: str = "",
    limit: int = Query(200, ge=1, le=1000),
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    with transaction(require_dsn(settings)) as s:
        try:
            rows = lifecycle.list_candidates(s, queue, search, limit)
        except lifecycle.LifecycleError as exc:
            raise HTTPException(422, str(exc)) from exc
    return {"queue": queue, "count": len(rows), "candidates": rows}


@router.get("/lifecycle/{company_uuid}/dossier", response_model=SelDossier)
def get_dossier(company_uuid: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    with transaction(require_dsn(settings)) as s:
        return lifecycle.dossier(s, _company(company_uuid, s))


@router.post("/lifecycle/{company_uuid}/assessments", response_model=SelAssessment)
def post_assessment(
    company_uuid: str,
    body: SelAssessmentRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:
    actor = _actor(principal)
    with transaction(require_dsn(settings)) as s:
        cid = _company(company_uuid, s)
        try:
            return lifecycle.record_assessment(
                s, cid, body.expectation_id, body.status, body.observed_value, body.assessment_summary, actor
            )
        except KeyError as exc:
            raise HTTPException(404, exc.args[0]) from exc


@router.put("/lifecycle/{company_uuid}/stage", response_model=SelReview)
def put_stage(
    company_uuid: str,
    body: SelStageRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:
    actor = _actor(principal)
    with transaction(require_dsn(settings)) as s:
        cid = _company(company_uuid, s)
        try:
            return lifecycle.stage_review(
                s, cid, actions=[_clean(a) for a in body.actions], analyst_id=actor,
                review_type=body.review_type, interaction_class=body.interaction_class,
                coalition_role=body.coalition_role, rationale_memo=body.rationale_memo,
            )
        except lifecycle.LifecycleError as exc:
            raise HTTPException(422, str(exc)) from exc


@router.delete("/lifecycle/{company_uuid}/stage", response_model=SelWithdrawResponse)
def delete_stage(
    company_uuid: str,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(require_role("analyst")),
) -> dict:
    with transaction(require_dsn(settings)) as s:
        cid = _company(company_uuid, s)
        return {"company_uuid": str(cid), "withdrawn": lifecycle.withdraw_review(s, cid)}


@router.post("/lifecycle/{company_uuid}/ratify", response_model=SelRatifyResponse)
def post_ratify(
    company_uuid: str,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:
    with transaction(require_dsn(settings)) as s:
        cid = _company(company_uuid, s)
        review = lifecycle.open_reviews(s, cid).get(str(cid))
        if review is None:
            raise HTTPException(409, f"No open review for company {cid}")
        try:
            if review["four_eyes_required"]:
                ratifier = check_approval(authors=[review["analyst_id"]], approver_id=principal.user_id,
                                          approver_role=principal.role, action="selection ratification")
            else:
                ratifier = normalize_actor_id(principal.user_id)
        except ApprovalRefused as exc:
            raise HTTPException(403, str(exc)) from exc
        try:
            return lifecycle.ratify_review(s, cid, review, ratifier)
        except lifecycle.LifecycleError as exc:
            raise HTTPException(409, str(exc)) from exc
