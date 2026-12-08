from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from arp.api.auth import Principal, current_user
from arp.api.deps import get_engagement_store, get_stream_store, settings_dep
from arp.config import Settings
from arp.core.auth import ROLE_RANK
from arp.db.session import require_dsn
from arp.domains.stewardiq.public import ApprovalRefused, layer_a, layer_b, runs
from arp.stewardship.client_report import build_pptx, client_report
from arp.stewardship.config_store import PolicyStore, StreamStore
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


# --- Stewardship report (House Deck PPTX) ---


def _deck_response(build, data, filename: str, background: BackgroundTasks) -> FileResponse:
    """`build(data, path, pdf=False)` into a temp dir that is removed once the file is sent."""
    tmp = Path(tempfile.mkdtemp(prefix="arp_deck_"))
    try:
        path = build(data, tmp / filename, pdf=False)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    background.add_task(shutil.rmtree, tmp, ignore_errors=True)
    return FileResponse(
        path,
        filename=path.name,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )


@router.get("/report")
def get_house_report(
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    return client_report(streams.root, "House programme", engagements.list_all())


@router.get("/report.pptx")
def get_house_report_pptx(
    background: BackgroundTasks,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> FileResponse:
    """The house stewardship summary as a PowerPoint deck, rendered on request."""
    report = client_report(streams.root, "House programme", engagements.list_all())
    return _deck_response(build_pptx, report, "house-stewardship-report.pptx", background)


# --- FIR VOICE reporting: Layer A ledger and Layer B narrative (spec stewardiq-reporting-design) ---


class LayerAResponse(BaseModel):
    audience: layer_a.Audience
    view: str
    columns: list[str]
    column_count: int
    row_count: int
    masked_l3_count: int
    excluded_dialogues_count: int
    rows: list[dict[str, Any]]


class LayerBToggles(BaseModel):
    model_config = ConfigDict(extra="forbid")
    engagement: bool = True
    voting: bool = True
    evidence_triad: bool = True
    anonymise: bool = False


class LayerBRequest(BaseModel):
    framework: layer_b.Framework = "fir_voice"
    toggles: LayerBToggles = Field(default_factory=LayerBToggles)


class LayerBResponse(BaseModel):
    framework: str
    toggles: dict[str, bool]
    markdown: str
    row_count: int
    masked_l3_count: int
    e8_status: str
    e8_flags: list[dict[str, Any]]


class SaveRunRequest(LayerBRequest):
    markdown: str


class RunSummary(BaseModel):
    report_run_id: str
    framework: str | None
    status: str
    generated_by: str
    created_at: str | None
    ratified_by: str | None
    ratified_at: str | None
    e8_style_status: str
    flag_count: int
    anonymised: bool
    content_sha256: str | None


class RunDetail(RunSummary):
    markdown: str
    e8_flags: list[dict[str, Any]]


class RunList(BaseModel):
    runs: list[RunSummary]


def _ledger_for(audience: str, principal: Principal, settings: Settings) -> dict:
    if audience == "internal_audit" and ROLE_RANK[principal.role] < ROLE_RANK["analyst"]:
        raise HTTPException(403, "Requires role 'analyst' or higher")
    return layer_a.ledger(require_dsn(settings), audience)  # type: ignore[arg-type]


def _blocklist(streams: StreamStore) -> dict:
    return PolicyStore(streams.root).active("phrase_blocklist")


@router.get("/reporting/layer-a", response_model=LayerAResponse)
def get_layer_a(
    audience: layer_a.Audience = "external",
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(current_user),
) -> dict:
    return _ledger_for(audience, principal, settings)


@router.get("/reporting/layer-a.csv")
def get_layer_a_csv(
    audience: layer_a.Audience = "external",
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(current_user),
) -> Response:
    return Response(
        layer_a.to_csv(_ledger_for(audience, principal, settings)),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="voice_layer_a_{audience}.csv"'},
    )


@router.get("/reporting/layer-a.pdf")
def get_layer_a_pdf(
    audience: layer_a.Audience = "external",
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(current_user),
) -> Response:
    return Response(
        layer_a.to_pdf(_ledger_for(audience, principal, settings)),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="voice_layer_a_{audience}.pdf"'},
    )


@router.post("/reporting/layer-b", response_model=LayerBResponse)
def post_layer_b(
    body: LayerBRequest,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
) -> dict:
    """A deterministic narrative from the external ledger; writes nothing."""
    return layer_b.generate(require_dsn(settings), body.framework, body.toggles.model_dump(), _blocklist(streams))


@router.get("/reporting/layer-b/runs", response_model=RunList)
def get_layer_b_runs(settings: Settings = Depends(settings_dep)) -> dict:
    return {"runs": runs.list_runs(require_dsn(settings))}


@router.post("/reporting/layer-b/runs", response_model=RunDetail, status_code=201)
def post_layer_b_run(
    body: SaveRunRequest,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    if not body.markdown.strip():
        raise HTTPException(422, "markdown must not be empty")
    try:
        return runs.save_draft(
            require_dsn(settings), framework=body.framework, toggles=body.toggles.model_dump(),
            markdown=body.markdown, author=principal.user_id, blocklist=_blocklist(streams),
        )
    except ApprovalRefused as exc:
        raise HTTPException(403, str(exc)) from exc


@router.get("/reporting/layer-b/runs/{run_id}", response_model=RunDetail)
def get_layer_b_run(run_id: str, settings: Settings = Depends(settings_dep)) -> dict:
    try:
        return runs.get_run(require_dsn(settings), run_id)
    except runs.RunNotFound as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/reporting/layer-b/runs/{run_id}/ratify", response_model=RunSummary)
def post_layer_b_ratify(
    run_id: str,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Approver who is not the author; refused while the E8 check flags the text."""
    try:
        return runs.ratify(
            require_dsn(settings), run_id, approver_id=principal.user_id, approver_role=principal.role,
            blocklist=_blocklist(streams),
        )
    except runs.RunNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except runs.RunConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ApprovalRefused as exc:
        raise HTTPException(403, str(exc)) from exc
    except runs.StyleGateBlocked as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/reporting/layer-b/runs/{run_id}/export")
def get_layer_b_export(
    run_id: str, format: Literal["md", "pdf", "pptx"] = "md", settings: Settings = Depends(settings_dep)
) -> Response:
    try:
        body, media, filename = runs.export(require_dsn(settings), run_id, format)
    except runs.RunNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except runs.RunConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
