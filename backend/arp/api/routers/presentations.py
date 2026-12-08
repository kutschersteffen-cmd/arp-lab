"""Present mode on the Agent screen (spec presentation-agent, slice 1): start a house-deck report from a brief and its
sources, list Present reports, and show what a deck was gathered from."""
from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from arp.agent.presentation.gather import PresentationIn, brief_title, gather
from arp.agent.presentation.sources import NOT_ACCEPTED, NOT_FOUND, SourceNotAccepted, SourceNotFound, load_source
from arp.api.auth import ROLE_RANK, Principal, current_user
from arp.api.deps import get_reporting_store, get_run_store, settings_dep
from arp.api.run_scheduling import schedule_llm_run
from arp.config import Settings
from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.db.session import require_dsn
from arp.job_runtime.job_manager import JobManager
from arp.reporting.service import ReportingService
from arp.schemas.reporting import OutputFormat, PresentationOrigin, ReportManifest, ReportStatus
from arp.storage.reporting_store import ReportingStore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/agent/presentations", tags=["presentations"])
REPORT_NOT_FOUND = "Report not found"


async def _editor(user: Principal = Depends(current_user)) -> Principal:
    if ROLE_RANK[user.role] < ROLE_RANK["analyst"]:
        raise HTTPException(403, "Viewers cannot change documents.")
    return user


class PresentationStarted(BaseModel):
    report_id: str


class PresentationRow(BaseModel):
    report_id: str
    title: str
    status: str
    source_kind: Literal["brief", "ask", "exploration", "plan", "analyst_run"]
    source_id: str | None
    has_deck: bool
    deck_edited_since_render: bool
    input_tokens: int
    output_tokens: int
    updated_at: str


class SourceDataset(BaseModel):
    dataset_id: str
    name: str
    rows: int


class PresentationSources(BaseModel):
    run_refs: list[str]
    datasets: list[SourceDataset]
    notes: str
    images: list[str]
    theme: Literal["light", "dark"]


def _mark_failed(store: ReportingStore, report_id: str, error: str) -> None:
    manifest = store.load_manifest(report_id)
    if manifest is not None and manifest.status != ReportStatus.FAILED:
        manifest.status, manifest.error = ReportStatus.FAILED, error
        store.save_manifest(manifest)


@router.post("", status_code=202, response_model=PresentationStarted)
async def create_presentation(body: PresentationIn, user: Principal = Depends(_editor),
                              store: ReportingStore = Depends(get_reporting_store), run_store=Depends(get_run_store),
                              settings: Settings = Depends(settings_dep)) -> PresentationStarted:
    """Checks the source, saves a `pending` report and answers; gathering and the storyline draft run in the background
    and end in `storyline_ready`, or `failed` with `error` set."""
    source = None
    if body.source is not None:
        try:
            source = await run_in_threadpool(load_source, body.source.kind, body.source.id, require_dsn(settings))
        except SourceNotFound:
            raise HTTPException(404, NOT_FOUND) from None
        except SourceNotAccepted:
            raise HTTPException(422, NOT_ACCEPTED) from None
    origin = PresentationOrigin(created_by=user.user_id, source_kind=body.source.kind if body.source else "brief",
                                source_id=body.source.id if body.source else None)
    manifest = ReportManifest(title=brief_title(body.prompt), output_format=OutputFormat.HOUSE_DECK,
                              template_id=body.template_id, presentation=origin)
    report_id = manifest.report_id

    def create() -> str:  # called only once both model clients resolved, so a missing key leaves no pending report
        store.save_manifest(manifest)
        return JobManager(run_store).create_run("presentation", {"report_id": report_id}, 0).run_id

    async def run(run_id, llm, _verifier) -> None:
        try:
            request, usage = await gather(body, source, llm, user)
            await ReportingService(store).create_and_plan(request, llm, report_id=report_id, presentation=origin)
            done = store.load_manifest(report_id)
            done.input_tokens += usage.input_tokens
            done.output_tokens += usage.output_tokens
            store.save_manifest(done)
        except Exception as exc:  # noqa: BLE001 -- persisted on the report and its run, for the Agent screen to show
            logger.warning("Presentation %s failed: %s", report_id, exc)
            _mark_failed(store, report_id, str(exc))
            JobManager(run_store).finish_run(run_id, error=str(exc))
            return
        JobManager(run_store).finish_run(run_id)

    schedule_llm_run(create_fn=create, run=run)
    return PresentationStarted(report_id=report_id)


@router.get("", response_model=list[PresentationRow])
def list_presentations(store: ReportingStore = Depends(get_reporting_store)) -> list[PresentationRow]:
    """Every Present report, newest `created_at` first. Any signed-in role."""
    rows = sorted((m for m in store.list_reports() if m.presentation is not None),
                  key=lambda m: (m.created_at, m.report_id), reverse=True)
    return [PresentationRow(report_id=m.report_id, title=m.title, status=m.status, source_kind=m.presentation.source_kind,
                            source_id=m.presentation.source_id, has_deck=m.has_deck,
                            deck_edited_since_render=m.deck_edited_since_render, input_tokens=m.input_tokens,
                            output_tokens=m.output_tokens, updated_at=m.updated_at) for m in rows]


@router.get("/{report_id}", response_model=PresentationSources)
def get_presentation_sources(report_id: str, store: ReportingStore = Depends(get_reporting_store)) -> PresentationSources:
    """What the deck was gathered from (the Sources view); 404 for an unknown id or a report not made in Present."""
    try:
        folder = store.reports_dir / safe_id(report_id, label="report_id")
    except UnsafeIdentifierError:
        raise HTTPException(404, REPORT_NOT_FOUND) from None
    manifest = store.load_manifest(report_id) if (folder / "manifest.json").exists() else None  # never creates a folder
    if manifest is None or manifest.presentation is None:
        raise HTTPException(404, REPORT_NOT_FOUND)
    request = store.load_request(report_id)  # None while still pending
    if request is None:
        return PresentationSources(run_refs=[], datasets=[], notes="", images=[], theme="light")
    return PresentationSources(
        run_refs=[r.ref_id for r in request.run_refs],
        datasets=[SourceDataset(dataset_id=d.dataset_id, name=d.name, rows=len(d.rows)) for d in request.datasets],
        notes=request.qualitative_notes, images=[i.name for i in request.images], theme=request.layout.theme)
