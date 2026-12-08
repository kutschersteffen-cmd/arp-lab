from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from anyio import from_thread
from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import (
    get_document_content_store,
    get_edgar_source,
    get_flow_store,
    get_identifier_map,
    get_registry,
    get_run_store,
    get_xbrl_source,
    settings_dep,
)
from arp.api.routers import extraction
from arp.api.routers.universe_workbench import MAX_COMPANIES
from arp.api.run_scheduling import keep_task
from arp.argus import assist as assist_cards
from arp.argus.assist import AssistAction
from arp.argus.assist_text import assist_message
from arp.argus.companies import Refused, add_companies, parse_rows, register, reregister, ticker_ciks, with_register_ids
from arp.argus.documents import FlowFile, decide, expected_year, flow_files, passes_check, store_upload
from arp.argus.flows import ArgusFlow, DeskOrigin, FlowSettings, FlowStore, SchemaChoice, SkippedUpload, is_starting
from arp.argus.ledger import Ledger, LedgerCompany, build_ledger, search_companies
from arp.argus.profiles import ProfileMissing, ProfileStore, resolve
from arp.argus.progress import CompanyProgress, FlowProgress, company_stages, company_status, minutes_left
from arp.argus.repeat import RepeatRow, kept_content, repeat_rows
from arp.argus.rows import FlowRow, flow_rows
from arp.argus.run_list import RunListStatus, run_list
from arp.argus.run_walkthrough import run_walkthrough
from arp.argus.source_view import search_document, source_passages
from arp.argus.start import StartError, start_request
from arp.config import Settings
from arp.core.safe_path import UnsafeIdentifierError
from arp.db import models as db_models
from arp.db.fields import FieldVersionError, SchemaRegistry
from arp.db.session import require_dsn, transaction
from arp.discovery.identity_pipeline import enriched_universe
from arp.discovery.pipeline import create_discovery_run, execute_discovery_run
from arp.domains.transition.public import RULEBOOK_SCHEMA_ID
from arp.extraction.model_roles import ModelRole, model_roles
from arp.ingestion.edgar import EdgarDocumentSource
from arp.ingestion.registry import (
    KEPT_NAMES,
    ONLY_DOCUMENTS,
    DocumentSourceRegistry,
    KeptDocuments,
    read_kept_names,
    read_only_documents,
)
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import RunBusy, get_job_launcher, run_lease
from arp.job_runtime.run_events import read_events
from arp.job_runtime.step_tally import running_cost, step_counts
from arp.orchestration.resume import NotResumable, check_resumable, resume_run
from arp.review.context import build_context
from arp.review.items import list_open_items
from arp.schemas.common import CompanyRef, DocType, JobStatus, now_iso
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.storage.document_store import DocumentContentStore
from arp.storage.identifier_map import IdentifierMapStore
from arp.storage.run_store import RunStore
from arp.storage.xbrl_store import XbrlStore
from arp.universe_workbench.availability import availability
from arp.walkthrough.view import build_walkthrough

router = APIRouter(prefix="/api/argus", tags=["argus"])
# A discovery run with no progress for this long is taken as dead (its worker was restarted), so it can be started again.
DISCOVERY_STALE_AFTER = timedelta(minutes=30)


CONFLICT_IN_RUN = "Identifiers match more than one company. Correct them in a new extraction."


class DiscoveryStatus(BaseModel):
    run_id: str
    status: str


class ArgusFlowView(ArgusFlow):
    rows: list[FlowRow] = []
    files: list[FlowFile] = []
    discovery: DiscoveryStatus | None = None
    identity: DiscoveryStatus | None = None  # the flow's identity run, so step 1 can say how it ended
    repeat_rows: list[RepeatRow] = []


class FlowList(BaseModel):
    flows: list[ArgusFlow]


class FlowPatch(BaseModel):
    identity_run_id: str | None = None
    reporting_year: int | None = Field(default=None, ge=1990, le=2100)
    source: Literal["upload", "import", "filings", "filings_web"] | None = None
    step: int | None = Field(default=None, ge=1, le=5)
    schema_choice: SchemaChoice | None = None
    settings: FlowSettings | None = None
    repeat: dict[str, Literal["skip", "run"]] | None = None


class FileDecision(BaseModel):
    keys: list[str] = []
    state: Literal["kept", "removed"] | None = None
    all_that_pass: bool = False
    all: bool = False


class CompanyInput(BaseModel):
    name: str
    ticker: str | None = None
    isin: str | None = None
    lei: str | None = None
    cik: str | None = None


class AddCompanies(BaseModel):
    universe_path: str | None = None
    company: CompanyInput | None = None


class FindDocuments(BaseModel):
    company_id: str | None = None


class AssistIn(BaseModel):
    step: Literal[1, 2, 5]


class AssistOut(BaseModel):
    message: str
    template: str
    issues: int
    actions: list[AssistAction]
    quick_keys: list[str] = []  # step 5: the open values that only need a yes, by item key


class WalkCell(BaseModel):
    field: str | None
    field_id: str | None
    company_id: str | None
    company: str | None
    period_end: str | None
    seconds: float
    steps: dict[str, float]


class RunWalkthroughOut(BaseModel):
    run_id: str
    values: int
    seconds: int
    tokens: int
    cost_usd: float
    disagreed: int
    cells: list[WalkCell]
    reads: dict[str, float | None]  # the step tally's read-node seconds per company; None where it kept none


class PassagePage(BaseModel):
    page: int
    score: float | None
    used: bool
    quote: str


class ItemPassagesOut(BaseModel):
    doc_id: str
    doc_type: str | None
    company_id: str | None
    source_filename: str | None
    title: str | None
    pages: int | None
    used_page: int | None
    passages: list[PassagePage]


class SearchMatch(BaseModel):
    page: int
    offset: int


class ItemSearchOut(BaseModel):
    matches: list[SearchMatch]


class ItemAssistOut(BaseModel):
    definition: str | None
    suggestion: Literal["Approve", "Correct", "Reject"]
    message: str
    template: str


class Viewer:
    """Turns a flow into its view: the flow plus step 1's rows, read fresh from the stores."""

    def __init__(
        self, settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
        content_store: DocumentContentStore = Depends(get_document_content_store),
        idmap: IdentifierMapStore = Depends(get_identifier_map), principal: Principal = Depends(current_user),
    ) -> None:
        self.settings, self.run_store, self.content_store, self.idmap, self.principal = settings, run_store, content_store, idmap, principal

    def __call__(self, flow: ArgusFlow | None, *, count_pages: bool = True) -> ArgusFlowView:
        if flow is None:
            raise HTTPException(404, "Extraction not found")
        with transaction(require_dsn(self.settings)) as session:
            rows = flow_rows(flow, session=session, run_store=self.run_store, content_store=self.content_store,
                             xbrl_store=XbrlStore(self.settings.xbrl_dir), idmap=self.idmap, principal=self.principal,
                             documents_dir=self.settings.documents_dir)
        def status_of(run_id: str | None) -> DiscoveryStatus | None:
            m = self.run_store.load_manifest(run_id) if run_id else None
            return DiscoveryStatus(run_id=m.run_id, status=str(getattr(m.status, "value", m.status))) if m else None

        files = self.files(flow, count_pages)
        view = ArgusFlowView(**flow.model_dump(), rows=rows, files=files, discovery=status_of(flow.discovery_run_id),
                             identity=status_of(flow.identity_run_id), repeat_rows=self.repeats(flow, files))
        run = self.run_store.load_manifest(flow.run_id) if flow.run_id else None
        if run and str(getattr(run.status, "value", run.status)) not in ("pending", "running"):
            view.step = 5  # the run is over: its results are the flow's furthest step
        return view

    @property
    def checks_dir(self) -> Path:
        return self.settings.runs_dir / "_flows" / "_checks"

    def repeats(self, flow: ArgusFlow, files: list[FlowFile]) -> list[RepeatRow]:
        if not flow.schema_choice or flow.step < 3:  # not while step 2 polls a discovery run
            return []
        # shortcut: scans every run's results on each read of step 3; add a company -> latest run index if runs pile up
        avail = availability(flow.companies, run_store=self.run_store, content_store=self.content_store,
                             xbrl_store=XbrlStore(self.settings.xbrl_dir), documents_dir=self.settings.documents_dir)
        last = {cid: a.extraction.last_run_id for cid, a in avail.items() if a.extraction.last_run_id}
        return repeat_rows(flow, files, last, run_store=self.run_store, principal=self.principal)

    def files(self, flow: ArgusFlow, count_pages: bool = True) -> list[FlowFile]:
        # Counting the pages of a PDF the parser has not seen costs up to PRE_READ_SECONDS per read, and only step 2
        # shows the count: a flow past step 2 (or a step change itself) must not wait for it.
        return flow_files(flow, documents_dir=self.settings.documents_dir, content_store=self.content_store,
                          checks_dir=self.checks_dir, discovery_state_dir=self.settings.discovery_state_dir,
                          count_pages=count_pages and flow.step <= 2)


@router.post("/flows")
def create_flow(
    principal: Principal = Depends(require_role("analyst")), store: FlowStore = Depends(get_flow_store), view: Viewer = Depends(),
) -> ArgusFlowView:
    return view(store.create(principal))


class DeskField(BaseModel):
    field_id: str
    name: str
    description: str = ""
    type: FieldDataType = FieldDataType.NUMBER
    unit: str | None = None


class FromDesk(BaseModel):
    chat_id: int
    fields: list[DeskField] = Field(min_length=1)


@router.post("/flows/from-desk", status_code=201)
def flow_from_desk(
    req: FromDesk, principal: Principal = Depends(require_role("analyst")), store: FlowStore = Depends(get_flow_store),
    settings: Settings = Depends(settings_dep), view: Viewer = Depends(),
) -> ArgusFlowView:
    """A Research Desk answer handed over: a new flow whose step 3 already holds a released schema, named after the
    chat, with the fields of that answer. Only the chat's owner can hand it over."""
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        chat = session.get(db_models.DeskChat, req.chat_id)
        if chat is None or chat.owner_id != principal.user_id:
            raise HTTPException(404, "Chat not found")
        title = chat.title

    def schema(keep_ids: bool) -> DataPointSchema:
        return DataPointSchema(name=title, fields=[
            FieldDefinition(**({"field_id": f.field_id} if keep_ids else {}), name=f.name, description=f.description, data_type=f.type, unit=f.unit,
                            extraction_instructions=f.description or f"Find {f.name} in the report.")
            for f in req.fields])

    registry = SchemaRegistry(dsn)
    try:
        saved = registry.save(schema(True))
    except FieldVersionError:  # an id the registry already holds with other content: the fields get ids of their own
        saved = registry.save(schema(False))
    released = registry.release(saved.schema_id, saved.version, principal.user_id)
    flow = store.create(principal)

    def start(f: ArgusFlow) -> None:
        f.started_from = "Research Desk"
        f.schema_choice = SchemaChoice(schema_id=released.schema_id, version=released.version)
        f.desk_chat = DeskOrigin(chat_id=req.chat_id, title=title, fields=len(req.fields))

    return view(store.update(flow.flow_id, start))


@router.delete("/flows/{flow_id}", status_code=204, dependencies=[Depends(require_role("analyst"))])
def delete_flow(flow_id: str, store: FlowStore = Depends(get_flow_store)) -> None:
    """Undo a hand-over that failed after creating its flow: only an unused draft can go."""
    deleted = store.delete(flow_id, only_empty=True)
    if deleted is None:
        raise HTTPException(404, "Extraction not found")
    if not deleted:
        raise HTTPException(409, "Only an empty draft can be deleted.")


@router.post("/flows/{flow_id}/discard", status_code=204, dependencies=[Depends(require_role("analyst"))])
def discard_flow(flow_id: str, store: FlowStore = Depends(get_flow_store)) -> None:
    """Delete a draft with whatever it holds. Its documents stay on the companies."""
    deleted = store.delete(flow_id, only_empty=False)
    if deleted is None:
        raise HTTPException(404, "Extraction not found")
    if not deleted:
        raise HTTPException(409, "An extraction that has started cannot be deleted.")


@router.get("/flows", dependencies=[Depends(current_user)])
def list_flows(store: FlowStore = Depends(get_flow_store)) -> FlowList:
    return FlowList(flows=store.list())


@router.get("/flows/{flow_id}", dependencies=[Depends(current_user)])
def get_flow(flow_id: str, store: FlowStore = Depends(get_flow_store), view: Viewer = Depends()) -> ArgusFlowView:
    return view(_with_identity_result(store.get(flow_id), store, view))


def _with_identity_result(flow: ArgusFlow | None, store: FlowStore, view: Viewer) -> ArgusFlow | None:
    """Once the flow's identity run has ended, each unmatched company it resolved (and did not flag for review) is
    registered with the identifiers found. Once per run, and never after the extraction has started."""
    run_id = flow.identity_run_id if flow else None
    if not run_id or flow.identity_applied == run_id or flow.run_id or is_starting(flow):
        return flow
    m = view.run_store.load_manifest(run_id)
    if m is None or m.run_type != "identity" or m.status in ("pending", "running"):
        return flow
    found = {c.company_id: c for c in enriched_universe(view.run_store, run_id)}
    with_files = {x.company_id for x in view.files(flow) if x.duplicate_of is None} if found else set()  # before the update holds a connection

    def apply(f: ArgusFlow) -> None:
        if f.identity_applied == run_id or f.run_id or is_starting(f):
            return
        with transaction(require_dsn(view.settings)) as session:
            for i, old in enumerate(f.companies):
                hit = found.get(old.company_id)
                if old.entity_id or hit is None:
                    continue
                ids = {k: v for k in ("website", "cik", "lei", "isin") if (v := getattr(hit, k))}
                try:
                    with session.begin_nested():  # a refused row leaves nothing behind in the register
                        _replace(f, i, reregister(session, f, old, ids, has_files=old.company_id in with_files))
                except Refused:
                    pass  # the row stays unmatched: the user removes it and adds it again
        f.identity_applied = run_id

    return store.update(flow.flow_id, apply)


def _replace(flow: ArgusFlow, index: int, new: CompanyRef) -> None:
    old = flow.companies[index].company_id
    flow.companies[index] = new
    flow.problems.pop(old, None)
    if new.company_id != old:  # only for a row without files, so no file choice is keyed by the old id
        flow.repeat.pop(old, None)


@router.patch("/flows/{flow_id}", dependencies=[Depends(require_role("analyst"))])
def patch_flow(flow_id: str, req: FlowPatch, store: FlowStore = Depends(get_flow_store), view: Viewer = Depends()) -> ArgusFlowView:
    changes = req.model_dump(exclude_unset=True)
    if req.repeat:
        flow = store.get(flow_id)
        if flow and set(req.repeat) - {c.company_id for c in flow.companies}:
            raise HTTPException(400, "That company is not in this extraction.")

    def apply(f: ArgusFlow) -> None:
        for k, v in changes.items():
            if k == "step":
                if v is not None:
                    f.step = max(f.step, v)  # step is the furthest reached
            elif k in ("schema_choice", "settings"):
                setattr(f, k, getattr(req, k) if v is not None else (FlowSettings() if k == "settings" else None))
            elif k == "repeat":
                f.repeat = v or {}
            else:
                setattr(f, k, v)

    flow = store.update(flow_id, apply)
    if flow and "reporting_year" in changes:  # a file kept for the old year may fail for the new one
        failing = {x.key for x in view.files(flow) if not x.passes}

        def unkeep(f: ArgusFlow) -> None:
            f.decisions = {k: v for k, v in f.decisions.items() if not (v == "kept" and k in failing)}

        flow = store.update(flow_id, unkeep)
    return view(flow, count_pages="step" not in changes)


@router.post("/flows/{flow_id}/documents/find", dependencies=[Depends(require_role("analyst"))])
async def find_documents(
    flow_id: str, req: FindDocuments | None = None, store: FlowStore = Depends(get_flow_store),
    settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(current_user), view: Viewer = Depends(),
) -> ArgusFlowView:
    """One discovery run for the flow's companies (or the one in `company_id`): filings only, or filings plus the
    companies' websites."""
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    if flow.source not in ("filings", "filings_web"):
        raise HTTPException(400, "Choose Official filings or Filings + company websites first.")
    if not flow.companies:
        raise HTTPException(400, "Add companies in step 1 first.")
    only = req.company_id if req else None
    if only is not None and only not in {c.company_id for c in flow.companies}:
        raise HTTPException(400, "That company is not in this extraction.")
    m = run_store.load_manifest(flow.discovery_run_id) if flow.discovery_run_id else None
    if m and m.status in ("pending", "running") and datetime.now(UTC) - datetime.fromisoformat(m.updated_at) < DISCOVERY_STALE_AFTER:
        raise HTTPException(409, "Documents are still being searched for.")
    with transaction(require_dsn(settings)) as session:
        companies = [with_register_ids(session, c) for c in flow.companies if only is None or c.company_id == only]
    run_id = create_discovery_run(companies, None, "argus", run_store)
    JobManager(run_store).set_started_by(run_id, principal.user_id, principal.name)
    keep_task(execute_discovery_run(run_id, companies, settings=settings, run_store=run_store,
                                    web=flow.source == "filings_web", expected_year=expected_year(flow)))
    return view(store.update(flow_id, lambda f: setattr(f, "discovery_run_id", run_id)))


@router.post("/flows/{flow_id}/assist", dependencies=[Depends(require_role("analyst"))])
async def flow_assist(
    flow_id: str, req: AssistIn, store: FlowStore = Depends(get_flow_store), view: Viewer = Depends(),
    run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> AssistOut:
    """The Ask ARP card of step 1, 2 or 5: the buttons and counts are computed here, the paragraph is the model's
    (steps 1 and 2) or the template (step 5), and the template alone when the model cannot answer."""
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    seen = await run_in_threadpool(view, flow)
    if req.step == 1:
        card = assist_cards.step_one(seen.rows)
    elif req.step == 2:
        card = assist_cards.step_two(seen.rows, seen.files)
    else:
        items = list_open_items(run_store, principal, run_id=flow.run_id) if flow.run_id else []
        values = [i for i in items if i.kind == "value"]
        card = assist_cards.step_five([i.payload.get("field") or {} for i in values], [i.item_key for i in values])
    message = card.template if req.step == 5 or not card.issues else await assist_message(settings, card.facts, card.template)
    return AssistOut(message=message, template=card.template, issues=card.issues, actions=card.actions, quick_keys=card.facts.get("keys", []))


def _item_bundle(run_store: RunStore, run_id: str, item_key: str, principal: Principal, settings: Settings, content_store: DocumentContentStore) -> dict:
    bundle = build_context(run_store, run_id, item_key, principal, settings=settings, content_store=content_store)
    if bundle is None:
        raise HTTPException(404, "Review item not found")
    return bundle


@router.get("/runs", dependencies=[Depends(current_user)])
def list_argus_runs(
    status: RunListStatus | None = None, limit: int = Query(50, ge=1, le=200), cursor: int = Query(0, ge=0),
    run_store: RunStore = Depends(get_run_store),
) -> dict:
    """Extraction runs and batches, newest first. A batch row sums its sub-runs' counts and lists them as `children`.
    `cursor` is the `next_cursor` of the page before."""
    rows = run_list(run_store.list_runs("extraction"), status)
    end = cursor + limit
    return {"runs": rows[cursor:end], "next_cursor": end if end < len(rows) else None}


@router.get("/runs/{run_id}/walkthrough")
async def run_wide_walkthrough(run_id: str, run_store: RunStore = Depends(get_run_store)) -> RunWalkthroughOut:
    """The whole run on one page: values, time, tokens, cost, how many values the second model disagreed on, and
    the seconds each value spent."""
    walk = await run_in_threadpool(run_walkthrough, run_store, run_id)
    if walk is None:
        raise HTTPException(404, "Run not found")
    return RunWalkthroughOut(**walk)


@router.get("/runs/{run_id}/items/{item_key}/passages")
async def item_passages(
    run_id: str, item_key: str, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep), content_store: DocumentContentStore = Depends(get_document_content_store),
) -> ItemPassagesOut:
    """The full-page source viewer's list: the document one open value was read from and the pages the run found
    passages on, best first, with the page the value was read from marked `used`."""
    def read() -> dict | None:
        bundle = _item_bundle(run_store, run_id, item_key, principal, settings, content_store)
        item = bundle["item"]["payload"]
        try:
            walk = build_walkthrough(run_store, content_store, settings, run_id=run_id, company_id=item.get("company_id") or "",
                                     item=item.get("field_id") or "", period_end=item.get("period_end"), basis=None)["passages"]
        except (LookupError, ValueError):
            walk = []  # a run with no trace still has its cited page
        return source_passages(bundle, walk, content_store)

    found = await run_in_threadpool(read)
    if found is None:
        raise HTTPException(404, "This value has no stored document")
    return ItemPassagesOut(**found)


@router.get("/runs/{run_id}/items/{item_key}/search")
async def item_search(
    run_id: str, item_key: str, doc_id: str, q: str, run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(current_user), settings: Settings = Depends(settings_dep),
    content_store: DocumentContentStore = Depends(get_document_content_store),
) -> ItemSearchOut:
    """Every match of a word in one of the value's documents, as (page, offset in the page)."""
    def read() -> list[dict] | None:
        return search_document(_item_bundle(run_store, run_id, item_key, principal, settings, content_store), doc_id, q, content_store)

    matches = await run_in_threadpool(read)
    if matches is None:
        raise HTTPException(404, "Document not found for this value")
    return ItemSearchOut(matches=[SearchMatch(**m) for m in matches])


@router.post("/runs/{run_id}/items/{item_key}/assist", dependencies=[Depends(require_role("analyst"))])
async def item_assist(
    run_id: str, item_key: str, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep), content_store: DocumentContentStore = Depends(get_document_content_store),
) -> ItemAssistOut:
    """The Ask ARP card on an open value's Detail page: the field's definition, the decision the evidence points to
    and a sentence about it (the model's, the template when it cannot answer)."""
    bundle = await run_in_threadpool(build_context, run_store, run_id, item_key, principal, settings=settings, content_store=content_store)
    if bundle is None:
        raise HTTPException(404, "Review item not found")
    card = assist_cards.item_card(bundle)
    return ItemAssistOut(definition=card.definition, suggestion=card.suggestion, template=card.template,
                         message=await assist_message(settings, card.facts, card.template))


@router.post("/flows/{flow_id}/documents/upload", dependencies=[Depends(require_role("analyst"))])
async def upload_flow_document(
    flow_id: str, file: UploadFile, company_id: str = Form(...), doc_type: DocType = Form(...),
    store: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep), view: Viewer = Depends(),
) -> ArgusFlowView:
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    if company_id not in {c.company_id for c in flow.companies}:
        raise HTTPException(400, "That company is not in this extraction.")
    if (file.filename or "").startswith("."):  # the file list skips dot files, so the upload would vanish
        raise HTTPException(400, "File names cannot start with a dot.")
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
    try:
        path, duplicate_of = store_upload(settings.documents_dir, company_id, doc_type.value, file.filename or "", data)
    except UnsafeIdentifierError as exc:
        raise HTTPException(400, str(exc)) from exc
    key = f"{company_id}/{path.parent.name}/{path.name}"
    company = next(c for c in flow.companies if c.company_id == company_id)
    passes = await asyncio.to_thread(passes_check, flow, company, path, view.checks_dir)  # parses the PDF

    def apply(f: ArgusFlow) -> None:
        f.source = f.source or "upload"
        if not duplicate_of or f.decisions.get(key) == "removed":  # a new file, or one removed here and uploaded again
            if passes:
                f.decisions[key] = "kept"
            else:
                f.decisions.pop(key, None)  # not decided: the user sees why it fails
            return
        if passes and key not in f.decisions:  # already on file from another extraction: the user just chose it
            f.decisions[key] = "kept"
        skipped = SkippedUpload(company_id=company_id, filename=file.filename or "", duplicate_of=duplicate_of)
        if all((x.company_id, x.filename) != (company_id, skipped.filename) for x in f.skipped_uploads):  # one row per key
            f.skipped_uploads.append(skipped)

    return view(store.update(flow_id, apply))


@router.post("/flows/{flow_id}/files", dependencies=[Depends(require_role("analyst"))])
def decide_files(
    flow_id: str, req: FileDecision, store: FlowStore = Depends(get_flow_store), view: Viewer = Depends(),
) -> ArgusFlowView:
    """Keep or remove files in this flow only; the files themselves stay on the company."""
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    if not req.all_that_pass and req.state is None:
        raise HTTPException(400, "Say kept or removed.")
    files = view.files(flow)
    return view(store.update(flow_id, lambda f: decide(f, files, keys=req.keys, state=req.state,
                                                        all_that_pass=req.all_that_pass, every=req.all)))


@router.post("/flows/{flow_id}/start")
async def start_flow(
    flow_id: str, store: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store), registry: DocumentSourceRegistry = Depends(get_registry),
    xbrl_source=Depends(get_xbrl_source),
    principal: Principal = Depends(require_role("analyst")), view: Viewer = Depends(),
) -> ArgusFlowView:
    """Starts the flow's run through the same path as `/api/extraction/start`, reading only the kept files."""
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    m = run_store.load_manifest(flow.run_id) if flow.run_id else None
    if m and m.status in ("pending", "running"):
        raise HTTPException(409, "This extraction is already running.")
    files = view.files(flow)
    schema = None
    if flow.schema_choice and flow.schema_choice.kind == "schema":
        choice = flow.schema_choice
        if choice.pinned and (not choice.schema_id or not choice.version):
            raise HTTPException(400, "A pinned selection needs a schema ID and version.")
        registry_s = SchemaRegistry(settings.postgres_dsn)
        try:
            schema = registry_s.get(choice.schema_id, choice.version)
            newest = schema.version if choice.pinned else registry_s.get(choice.schema_id).version
        except KeyError:
            raise HTTPException(400, "That schema version does not exist.") from None
        if schema.version != newest:  # a run saves its schema: an older body would be stored as a new version
            raise HTTPException(400, f"Pick the newest version of {schema.name}.")
    try:
        chosen = resolve(ProfileStore(require_dsn(settings)), flow.settings.profile, flow.settings.overrides) if flow.settings.profile else None
    except ProfileMissing:
        raise HTTPException(400, f"The settings profile {flow.settings.profile} no longer exists. Choose another in step 3.") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    try:
        by_reference = bool(flow.schema_choice and (
            flow.schema_choice.pinned or flow.schema_choice.schema_id == RULEBOOK_SCHEMA_ID))
        body, only = start_request(flow, files, view.repeats(flow, files), schema, chosen, by_reference=by_reference)
    except StartError as exc:
        raise HTTPException(400, str(exc)) from exc

    def claim(f: ArgusFlow) -> None:  # under the flow's lock: a second Start meanwhile gets a 409
        if is_starting(f):
            raise HTTPException(409, "This extraction is already starting.")
        f.starting, f.starting_at = True, now_iso()

    store.update(flow_id, claim)
    try:
        started = await extraction.start_extraction(
            extraction.StartRequest(**body), settings=settings, run_store=run_store, registry=KeptDocuments(registry, only, kept_names(files)),
            xbrl_source=xbrl_source, principal=principal)
    except BaseException:
        store.update(flow_id, lambda f: setattr(f, "starting", False))
        raise

    def apply(f: ArgusFlow) -> None:
        f.run_id, f.step, f.starting = started["run_id"], max(f.step, 4), False

    flow = store.update(flow_id, apply)  # first: if a write below fails, the flow still points at its run
    (run_store.run_dir(started["run_id"]) / ONLY_DOCUMENTS).write_text(json.dumps({k: sorted(v) for k, v in only.items()}))
    (run_store.run_dir(started["run_id"]) / KEPT_NAMES).write_text(json.dumps(kept_names(files)))
    return view(flow)


@router.get("/flows/{flow_id}/progress", dependencies=[Depends(current_user)])
def flow_progress(
    flow_id: str, store: FlowStore = Depends(get_flow_store), run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(current_user),
) -> FlowProgress:
    """Step 4: the flow's run as a whole and per company."""
    flow = store.get(flow_id)
    m = run_store.load_manifest(flow.run_id) if flow and flow.run_id else None
    if m is None:
        raise HTTPException(404, "This extraction has not started.")
    status = str(getattr(m.status, "value", m.status))
    active = status in ("pending", "running")
    error_rows = run_store.read_errors(m.run_id)
    errors = {r.get("key"): r for r in error_rows if r.get("key")}
    # a company the run left out because its identifiers name two companies: recorded without a `key`
    conflicts = {r.get("company_id") for r in error_rows if r.get("kind") == "identity_conflict"}
    retrying = m.params.get("retrying", [])
    open_items = Counter(str(i.payload.get("company_id")) for i in list_open_items(run_store, principal, run_id=m.run_id))
    companies = []
    for row in extraction.run_companies(run_store, m.run_id, run_store.read_results(m.run_id), error_rows):
        cid = row["company_id"]
        if cid in conflicts and row["status"] == "waiting":
            companies.append(CompanyProgress(company_id=cid, name=row["name"], status="Failed", percent=0, reason=CONFLICT_IN_RUN))
            continue
        steps = step_counts(run_store, m.run_id, cid)[0]["counts"]  # live while it runs, else the saved step_counts.json
        raw = "waiting" if active and row["status"] == "failed" and cid in retrying else row["status"]
        # a Retry runs one company: the ones that never started are not waiting for it
        label, percent = company_status(raw, "stopped" if retrying and cid not in retrying else status, steps)
        stages = company_stages(label, steps)
        error = errors.get(cid) if raw in ("failed", "review") else None  # a review stop says why too
        companies.append(CompanyProgress(
            company_id=cid, name=row["name"], status=label, percent=percent, needs_you=open_items.get(cid, 0), stages=stages,
            reason=error.get("error") if error else None, retryable=label == "Failed",
            document_problem=bool(error and label == "Failed" and error.get("document_problem"))))
    done = m.completed_count + m.failed_count
    since = m.params.get("done_at_restart", 0)  # a Retry or resume: count from its start, not the run's
    started = datetime.fromisoformat(m.params.get("restarted_at") or m.created_at)
    # a Retry runs only the companies it names: the never-started ones read Stopped and are not left to do
    total = len(retrying) if retrying else m.company_count - since
    left = minutes_left(started, datetime.now(UTC), done=done - since, total=total,
                        # the stages of the companies in progress; a finished one is in `done` (or was before the restart)
                        reached=sum(c.percent for c in companies if c.percent < 100) / 100 if active else 0.0)
    return FlowProgress(run_id=m.run_id, started_at=m.created_at, done=done, total=m.company_count, minutes_left=left,
                        finished=sum(c.status in ("Done", "Failed") for c in companies),
                        cost_usd=m.estimated_cost_usd + running_cost(m.run_id), status=status,
                        stopping=active and m.cancel_requested, companies=companies,
                        tokens=m.input_tokens + m.output_tokens, stop_reason=m.params.get("stop_reason"))


class RunLog(BaseModel):
    events: list[dict]
    next: int


@router.get("/flows/{flow_id}/log", dependencies=[Depends(current_user)])
def flow_log(flow_id: str, after: int = 0, store: FlowStore = Depends(get_flow_store), run_store: RunStore = Depends(get_run_store)) -> RunLog:
    """Step 4's live log: the run's events after the first `after`, in file order, and the count to ask from next."""
    flow = store.get(flow_id)
    if flow is None or not flow.run_id:
        raise HTTPException(404, "This extraction has not started.")
    events, nxt = read_events(run_store, flow.run_id, after)
    return RunLog(events=events, next=nxt)


@router.post("/flows/{flow_id}/companies/{company_id}/retry", dependencies=[Depends(require_role("analyst"))])
async def retry_company(
    flow_id: str, company_id: str, store: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store), registry: DocumentSourceRegistry = Depends(get_registry), view: Viewer = Depends(),
) -> FlowProgress:
    """Re-runs one failed company inside the flow's run, on the files kept for it now (a file replaced in step 2 is used).
    Async: the launcher starts the job on this event loop. Nothing changes until the job holds the run."""
    flow = store.get(flow_id)
    m = run_store.load_manifest(flow.run_id) if flow and flow.run_id else None
    if m is None:
        raise HTTPException(404, "This extraction has not started.")
    run_id = m.run_id
    if m.status in ("pending", "running"):
        raise HTTPException(409, "Retry once the other companies have finished.")
    statuses = {c["company_id"]: c["status"] for c in extraction.get_run_companies(run_id, run_store)["companies"]}
    if statuses.get(company_id) != "failed":
        raise HTTPException(400, "Only a failed company can be retried.")
    try:
        check_resumable(run_store, run_id)
    except NotResumable as exc:
        raise HTTPException(400, str(exc)) from exc
    try:
        with run_lease(run_store, run_id):  # another worker on it (a resume from Run History): 409 now, not a lost job
            pass
    except RunBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    files = view.files(flow)
    kept = kept_content(files).get(company_id, set())
    # As Start refuses it: files are there but none is kept (a replacement was uploaded and not kept yet), so the
    # run would read zero documents and finish as Done with nothing found.
    if not kept and any(f.company_id == company_id for f in files):
        raise HTTPException(400, "Keep at least one file in step 2.")
    errors = [r for r in run_store.read_errors(run_id) if r.get("key") == company_id]

    with run_store.lock(run_id):  # a second Retry before the job starts sees `pending` and gets a 409
        current = run_store.load_manifest(run_id)
        if current.status in ("pending", "running"):
            raise HTTPException(409, "This company is already being retried.")
        previous, current.status = current.status, JobStatus.PENDING
        current.params = {**current.params, "retrying": [company_id]}  # step 4 shows it Waiting, not Failed, from now on
        run_store.save_manifest(current)

    async def job() -> None:  # runs under the run's lease (LocalJobLauncher)
        run_dir = run_store.run_dir(run_id)
        only = read_only_documents(run_dir) or {}
        only[company_id] = kept
        (run_dir / ONLY_DOCUMENTS).write_text(json.dumps({k: sorted(v) for k, v in only.items()}))
        (run_dir / KEPT_NAMES).write_text(json.dumps({**read_kept_names(run_dir), **kept_names(files)}))
        run_store.clear_errors(run_id, [company_id])
        try:
            await resume_run(run_id, settings=settings, run_store=run_store, registry=registry, lease=False, company_ids=[company_id])
        except Exception:
            # failed before the company ran again (model setup, a crash): put its error back, so it reads Failed, not Stopped
            if company_id not in run_store.done_keys(run_id, include_errors=True) and not any(
                    r.get("key") == company_id for r in run_store.read_errors(run_id)):
                for r in errors:
                    run_store.append_error(run_id, r)
            raise
        finally:
            with run_store.lock(run_id):  # the run is no longer retrying this company, however the job ended
                current = run_store.load_manifest(run_id)
                current.params = {k: v for k, v in current.params.items() if k != "retrying"}
                run_store.save_manifest(current)

    try:
        get_job_launcher().launch(run_id, job, run_store=run_store)
    except Exception:
        with run_store.lock(run_id):
            current = run_store.load_manifest(run_id)
            current.status = previous
            current.params = {k: v for k, v in current.params.items() if k != "retrying"}
            run_store.save_manifest(current)
        raise
    return flow_progress(flow_id, store=store, run_store=run_store, principal=view.principal)


def kept_names(files: list[FlowFile]) -> dict[str, str]:
    """Content key -> file name of the kept files: the run's error names a file it could not read."""
    return {f.content_key: f.filename for f in files if f.state == "kept" and f.content_key}


def _add(flow_id: str, rows: list[dict], ticker_problems: dict[int, str], store: FlowStore, settings: Settings,
         view: Viewer, started_from: Literal["Saved universe", "Upload", "Typed"] = "Typed") -> ArgusFlowView:
    if store.get(flow_id) is None:
        raise HTTPException(404, "Extraction not found")
    if len(rows) > MAX_COMPANIES:
        raise HTTPException(400, f"At most {MAX_COMPANIES} companies per list.")
    with transaction(require_dsn(settings)) as session:
        registered = [(register(session, r), ticker_problems.get(i)) for i, r in enumerate(rows)]
    companies = [c for c, _ in registered if c is not None]

    def apply(f: ArgusFlow) -> None:
        if not f.companies:
            f.started_from = started_from
        add_companies(f, companies)
        f.problems.update({c.company_id: why for c, why in registered if c is not None and why and not c.entity_id})

    return view(store.update(flow_id, apply))


def _unstarted(flow: ArgusFlow | None, company_id: str) -> ArgusFlow:
    """The flow, if its company list may still change and holds this company."""
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    if flow.run_id or is_starting(flow):
        raise HTTPException(409, "Companies cannot be changed once the extraction has started.")
    if company_id not in {c.company_id for c in flow.companies}:
        raise HTTPException(400, "That company is not in this extraction.")
    return flow


@router.put("/flows/{flow_id}/companies/{company_id}", dependencies=[Depends(require_role("analyst"))])
def edit_company(
    flow_id: str, company_id: str, req: CompanyInput, store: FlowStore = Depends(get_flow_store),
    settings: Settings = Depends(settings_dep), edgar: EdgarDocumentSource = Depends(get_edgar_source), view: Viewer = Depends(),
) -> ArgusFlowView:
    """Registers the row again with the form's values and replaces it in place."""
    current = _unstarted(store.get(flow_id), company_id)
    has_files = any(x.company_id == company_id and x.duplicate_of is None for x in view.files(current))  # before the update holds a connection
    changes = req.model_dump()
    # on the app's event loop: the shared SEC source has one lock, and a loop of this thread's own could wait on it for ever
    ticker_problem = from_thread.run(ticker_ciks, [changes], edgar).get(0)

    def apply(f: ArgusFlow) -> None:
        _unstarted(f, company_id)
        index = next(i for i, c in enumerate(f.companies) if c.company_id == company_id)
        try:
            with transaction(require_dsn(settings)) as session:
                new = reregister(session, f, f.companies[index], changes, has_files=has_files)
        except Refused as exc:
            raise HTTPException(exc.status, exc.detail) from exc
        _replace(f, index, new)
        if ticker_problem and not new.entity_id:
            f.problems[new.company_id] = ticker_problem

    return view(store.update(flow_id, apply))


@router.delete("/flows/{flow_id}/companies/{company_id}", dependencies=[Depends(require_role("analyst"))])
def remove_company(
    flow_id: str, company_id: str, store: FlowStore = Depends(get_flow_store), view: Viewer = Depends(),
) -> ArgusFlowView:
    """Drops the row and its file choices in this flow. The documents stay on the company."""
    gone = {f.key for f in view.files(_unstarted(store.get(flow_id), company_id)) if f.company_id == company_id}

    def apply(f: ArgusFlow) -> None:
        _unstarted(f, company_id)
        f.companies = [c for c in f.companies if c.company_id != company_id]
        f.decisions = {k: v for k, v in f.decisions.items() if k not in gone}
        f.skipped_uploads = [s for s in f.skipped_uploads if s.company_id != company_id]
        f.repeat.pop(company_id, None)
        f.problems.pop(company_id, None)

    return view(store.update(flow_id, apply))


@router.post("/flows/{flow_id}/companies/upload", dependencies=[Depends(require_role("analyst"))])
async def upload_companies(
    flow_id: str, file: UploadFile, store: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
    edgar: EdgarDocumentSource = Depends(get_edgar_source), view: Viewer = Depends(),
) -> ArgusFlowView:
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
    try:
        rows = parse_rows(file.filename or "", data)
    except (ValueError, UnicodeDecodeError) as exc:  # JSONDecodeError is a ValueError
        raise HTTPException(400, f"Could not read the list: {exc}") from exc
    return _add(flow_id, rows, await ticker_ciks(rows, edgar), store, settings, view, "Upload")


@router.post("/flows/{flow_id}/companies", dependencies=[Depends(require_role("analyst"))])
def add_flow_companies(
    flow_id: str, req: AddCompanies, store: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
    edgar: EdgarDocumentSource = Depends(get_edgar_source), view: Viewer = Depends(),
) -> ArgusFlowView:
    rows: list[dict] = []
    if req.company:
        rows.append(req.company.model_dump(exclude_none=True))
    if req.universe_path:
        try:
            path = Path(req.universe_path).resolve()
        except (OSError, ValueError) as exc:  # ValueError: NUL byte in the path
            raise HTTPException(400, "Universe file must be a saved universe.") from exc
        if not path.is_relative_to((settings.runs_dir / "_universes").resolve()) or not path.is_file():
            raise HTTPException(400, "Universe file must be a saved universe.")
        try:
            rows += parse_rows(path.name, path.read_bytes())
        except (ValueError, UnicodeDecodeError) as exc:
            raise HTTPException(400, f"Could not read the universe file: {exc}") from exc
    if not rows:
        raise HTTPException(400, "Provide a company or a saved universe.")
    return _add(flow_id, rows, from_thread.run(ticker_ciks, rows, edgar), store, settings, view,  # as edit_company
                "Saved universe" if req.universe_path else "Typed")


@router.get("/model-roles", dependencies=[Depends(current_user)])
def list_model_roles(settings: Settings = Depends(settings_dep)) -> list[ModelRole]:
    """The model roles of an extraction run and the model each would use now."""
    return model_roles(settings)


@router.get("/ledger", dependencies=[Depends(current_user)])
def search_ledger_companies(q: str = "", run_store: RunStore = Depends(get_run_store)) -> list[LedgerCompany]:
    # shortcut: reads every extraction run's companies per call; index by company if runs pile up
    return search_companies(run_store, q)


@router.get("/ledger/{company_id}", dependencies=[Depends(current_user)])
def get_ledger(company_id: str, run_store: RunStore = Depends(get_run_store)) -> Ledger:
    """One company's approved values by year across all extraction runs (a value counts once a person approved or
    corrected it, or when it never needed review); the newer run wins a year."""
    ledger = build_ledger(run_store, company_id)
    if ledger is None:
        raise HTTPException(404, "Company not found")
    return ledger
