"""Transition Intel workbench API (spec transition-intel-workbench §4): projects, overlays, company inputs and
the scorecard store. Reads need any signed-in user, edits role `analyst` (router-level `authorize`), every
`.../ratify` role `approver`. Domain errors map to their status in arp/api/main.py."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Body, Depends, Form, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import read_capped, settings_dep
from arp.domains.transition import public as transition

router = APIRouter(prefix="/api/transition-projects", tags=["transition-projects"])
P = "/{project_id}"
approver = require_role("approver")


class NewProject(BaseModel):
    name: str = Field(min_length=1)
    theme: transition.Theme


class CellProposal(BaseModel):
    rating: Literal["H", "M", "L"]
    confidence: Literal["high", "medium", "low"] | None = None
    evidence: str | None = None
    rationale: str | None = None


class NewCriterion(BaseModel):
    code: str
    sector: str = ""
    category: str = ""
    criterion: str = ""
    pillar: str | None = None


class PathwayProposal(BaseModel):
    low_carbon_capex_pct: float | None = None
    rd_tests: list[dict] | None = None
    redlines: list[dict] | None = None
    delivery_kpis: list[dict] | None = None
    scenario_prices: list[dict] | None = None


class IndicatorProposal(BaseModel):
    category: Literal["target", "governance", "strategy", "tracking"] | None = None
    classification: Literal["walk", "talk"] | None = None
    data_type: Literal["boolean", "percentage", "number", "currency_amount", "enum"] | None = None
    question: str | None = None
    guideline: str | None = None
    rules: list[dict] | None = None


class NewIndicator(IndicatorProposal):
    id: str = Field(min_length=1)


@router.get("")
def list_projects() -> list[dict]:
    return transition.list_projects()


@router.post("", status_code=201)
def create_project(body: NewProject, user: Principal = Depends(current_user)) -> dict:
    return transition.create_project(body.name, body.theme, user.user_id)


@router.get(P)
def get_project(project_id: str) -> dict:
    return transition.get_project(project_id)


@router.get(P + "/analysis")
def plan_analysis(project_id: str) -> dict:
    return transition.plan_analysis(project_id)


@router.get(P + "/companies/{ref}/detail")
def company_detail(project_id: str, ref: str) -> dict:
    return transition.company_detail(project_id, ref)


@router.get(P + "/barriers/matrix")
def barrier_matrix(project_id: str) -> dict:
    return transition.barrier_matrix(project_id)


@router.post(P + "/barriers/criteria", status_code=201)
def propose_criterion(project_id: str, body: NewCriterion, user: Principal = Depends(current_user)) -> dict:
    value = body.model_dump()
    value["pillar"] = value["pillar"] or value["category"]
    return transition.propose_criterion(project_id, value, user.user_id)


@router.post(P + "/barriers/criteria/{code}/ratify")
def ratify_criterion(project_id: str, code: str, user: Principal = Depends(approver)) -> dict:
    return transition.ratify_criterion(project_id, code, user.user_id)


@router.put(P + "/barriers/cells/{code}/{region}")
def propose_cell(project_id: str, code: str, region: str, body: CellProposal,
                 user: Principal = Depends(current_user)) -> dict:
    return transition.propose_cell(project_id, code, region, body.model_dump(), user.user_id)


@router.post(P + "/barriers/cells/{code}/{region}/ratify")
def ratify_cell(project_id: str, code: str, region: str, user: Principal = Depends(approver)) -> dict:
    return transition.ratify_cell(project_id, code, region, user.user_id)


@router.get(P + "/barriers/cells/{code}/{region}/history")
def cell_history(project_id: str, code: str, region: str) -> list[dict]:
    return transition.cell_history(project_id, code, region)


@router.get(P + "/pathways")
def pathways(project_id: str) -> list[dict]:
    return transition.pathways(project_id)


@router.put(P + "/pathways/{sector}")
def propose_pathway(project_id: str, sector: str, body: PathwayProposal,
                    user: Principal = Depends(current_user)) -> dict:
    return transition.propose_pathway(project_id, sector, body.model_dump(), user.user_id)


@router.post(P + "/pathways/{sector}/ratify")
def ratify_pathway(project_id: str, sector: str, user: Principal = Depends(approver)) -> dict:
    return transition.ratify_pathway(project_id, sector, user.user_id)


@router.get(P + "/indicators")
def indicators(project_id: str) -> list[dict]:
    return transition.indicators(project_id)


@router.post(P + "/indicators", status_code=201)
def add_indicator(project_id: str, body: NewIndicator, user: Principal = Depends(current_user)) -> dict:
    value = body.model_dump(exclude={"id"})
    return transition.propose_indicator(project_id, body.id, value, user.user_id, new=True)


@router.put(P + "/indicators/{indicator_id}")
def propose_indicator(project_id: str, indicator_id: str, body: IndicatorProposal,
                      user: Principal = Depends(current_user)) -> dict:
    return transition.propose_indicator(project_id, indicator_id, body.model_dump(), user.user_id)


@router.post(P + "/indicators/{indicator_id}/ratify")
def ratify_indicator(project_id: str, indicator_id: str, user: Principal = Depends(approver)) -> dict:
    return transition.ratify_indicator(project_id, indicator_id, user.user_id)


@router.put(P + "/companies/{ref}/inputs")
def save_inputs(project_id: str, ref: str, body: transition.CompanyInputs,
                user: Principal = Depends(current_user)) -> dict:
    return transition.save_inputs(project_id, ref, body, user.user_id)


@router.get(P + "/scorecards")
def list_scorecards(project_id: str) -> list[dict]:
    transition.get_project(project_id)
    return transition.list_scorecards(project_id)


@router.post(P + "/scorecards", status_code=201)
def create_scorecard(project_id: str, body: dict = Body(...), user: Principal = Depends(current_user)) -> dict:
    transition.get_project(project_id)
    return transition.create_scorecard(project_id, body, user.user_id)


@router.post(P + "/scorecards/preview")
def preview_scorecard(project_id: str, body: dict = Body(...)) -> dict:
    return transition.preview(project_id, body)


@router.get(P + "/scorecards/{scorecard_id}")
def get_scorecard(project_id: str, scorecard_id: str) -> dict:
    transition.get_project(project_id)
    return transition.get_scorecard(project_id, scorecard_id)


@router.post(P + "/scorecards/{scorecard_id}/versions", status_code=201)
def new_version(project_id: str, scorecard_id: str, body: dict | None = Body(None),
                user: Principal = Depends(current_user)) -> dict:
    transition.get_project(project_id)
    return transition.new_version(project_id, scorecard_id, body, user.user_id)


@router.put(P + "/scorecards/{scorecard_id}/versions/{version}")
def update_version(project_id: str, scorecard_id: str, version: int, body: dict = Body(...),
                   user: Principal = Depends(current_user)) -> dict:
    transition.get_project(project_id)
    return transition.update_version(project_id, scorecard_id, version, body, user.user_id)


@router.post(P + "/scorecards/{scorecard_id}/versions/{version}/ratify")
def ratify_version(project_id: str, scorecard_id: str, version: int, user: Principal = Depends(approver)) -> dict:
    transition.get_project(project_id)
    return transition.ratify_version(project_id, scorecard_id, version, user.user_id)


# --- research agents and the document stream (slice 2, D27–D30) -------------------------------------------


class SearchBody(BaseModel):
    session_id: str
    query: str = Field(min_length=1)


class ExtractBody(BaseModel):
    session_id: str
    source_ids: list[str] = []
    quote: str = Field(min_length=1)


class DraftBody(BaseModel):
    session_id: str
    source_ids: list[str] = []
    target: dict


@router.post(P + "/research/sessions", status_code=201)
def create_research_session(project_id: str, user: Principal = Depends(current_user)) -> dict:
    return transition.create_session(project_id, user.user_id)


@router.get(P + "/research/sessions/latest")
def latest_research_session(project_id: str) -> dict:
    return transition.latest_session(project_id)


@router.post(P + "/research/sessions/{session_id}/sources/{source_id}/approve")
async def approve_source(project_id: str, session_id: str, source_id: str,
                         user: Principal = Depends(current_user)) -> dict:
    return await transition.approve_source(project_id, session_id, source_id, user.user_id)


@router.post(P + "/research/search")
async def research_search(project_id: str, body: SearchBody) -> dict:
    return await transition.search(project_id, body.session_id, body.query)


@router.post(P + "/research/upload", status_code=201)
async def research_upload(project_id: str, file: UploadFile, session_id: str | None = Form(None),
                          user: Principal = Depends(current_user), settings=Depends(settings_dep)) -> dict:
    data = await read_capped(file, settings)
    return await run_in_threadpool(transition.upload, project_id, file.filename or "", data, user.user_id, session_id)


@router.get(P + "/research/documents/{doc_id}")
def research_document(project_id: str, doc_id: str) -> Response:
    data, content_type, _ = transition.document(project_id, doc_id)
    return Response(content=data, media_type=content_type,
                    headers={"Content-Disposition": f'inline; filename="{doc_id}.pdf"'})


@router.post(P + "/research/extract")
def research_extract(project_id: str, body: ExtractBody) -> dict:
    return transition.extract(project_id, body.session_id, body.source_ids, body.quote)


async def _draft(kind: str, project_id: str, body: DraftBody, user: Principal) -> dict:
    return await transition.draft_for_session(project_id, kind, body.session_id, body.source_ids, body.target,
                                              user.user_id)


@router.post(P + "/research/draft-barrier")
async def draft_barrier(project_id: str, body: DraftBody, user: Principal = Depends(current_user)) -> dict:
    return await _draft("barrier", project_id, body, user)


@router.post(P + "/research/draft-benchmark")
async def draft_benchmark(project_id: str, body: DraftBody, user: Principal = Depends(current_user)) -> dict:
    return await _draft("benchmark", project_id, body, user)


@router.post(P + "/research/draft-indicator")
async def draft_indicator(project_id: str, body: DraftBody, user: Principal = Depends(current_user)) -> dict:
    return await _draft("indicator", project_id, body, user)


# --- evidence audit, assessments and handoffs (slice 3) ----------------------------------------------------


class OverrideBody(BaseModel):
    issuer_ref: str
    letter_rating: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    evidence_url: str | None = None


class GradesHandoff(BaseModel):
    issuer_ids: list[str] | None = None


class ProgrammeHandoff(BaseModel):
    issuer_ids: list[str] = Field(min_length=1)
    programme_id: str | None = None
    programme_name: str | None = None


A = P + "/assessments/{assessment_id}"


@router.get(P + "/companies/{ref}/evidence-audit")
def evidence_audit(project_id: str, ref: str) -> dict:
    return transition.evidence_audit(project_id, ref)


@router.post(P + "/assessments", status_code=201)
def run_assessment(project_id: str, body: dict | None = Body(None), user: Principal = Depends(current_user)) -> dict:
    return transition.run_assessment(project_id, user.user_id)


@router.get(P + "/assessments")
def list_assessments(project_id: str) -> list[dict]:
    return transition.list_assessments(project_id)


@router.get(A)
def get_assessment(project_id: str, assessment_id: str) -> dict:
    return transition.get_assessment(project_id, assessment_id)


@router.post(A + "/overrides", status_code=201)
def propose_override(project_id: str, assessment_id: str, body: OverrideBody,
                     user: Principal = Depends(current_user)) -> dict:
    return transition.propose_override(project_id, assessment_id, body.model_dump(), user.user_id)


@router.post(A + "/overrides/{override_id}/ratify")
def ratify_override(project_id: str, assessment_id: str, override_id: str,
                    user: Principal = Depends(approver)) -> dict:
    return transition.ratify_override(project_id, assessment_id, override_id, user.user_id)


@router.get(A + "/export.csv")
def export_csv(project_id: str, assessment_id: str) -> Response:
    return Response(content=transition.export_csv(project_id, assessment_id), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{assessment_id}.csv"'})


@router.post(A + "/handoff/stewardship-grades", status_code=201)
def handoff_grades(project_id: str, assessment_id: str, body: GradesHandoff | None = None,
                   user: Principal = Depends(current_user)) -> dict:
    return transition.handoff_grades(project_id, assessment_id, user.user_id, body.issuer_ids if body else None)


@router.post(A + "/handoff/stewardship-programme", status_code=201)
def handoff_programme(project_id: str, assessment_id: str, body: ProgrammeHandoff,
                      user: Principal = Depends(current_user)) -> dict:
    return transition.handoff_programme(project_id, assessment_id, body.model_dump(), user.user_id)


@router.get(P + "/handoffs/{handoff_id}")
def get_handoff(project_id: str, handoff_id: str) -> dict:
    return transition.get_handoff(project_id, handoff_id)


@router.get(P + "/schemas/compose")
def compose_schema(project_id: str) -> dict:
    return transition.compose_schema(project_id)


@router.post(P + "/schemas/publish-preset", status_code=201)
def publish_preset(project_id: str, body: dict = Body(...), user: Principal = Depends(current_user)) -> dict:
    return transition.publish_preset(project_id, body, user.user_id)
