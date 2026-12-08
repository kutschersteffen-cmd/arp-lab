from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import (
    get_document_content_store,
    get_llm_client,
    get_registry,
    get_run_store,
    get_xbrl_source,
    settings_dep,
)
from arp.api.run_scheduling import schedule_llm_run
from arp.api.saved_universe import load_saved_universe
from arp.argus.profiles import RunParams
from arp.argus.run_review import review_after_run
from arp.argus.start_request import StartRequest
from arp.config import Settings
from arp.db.company_view import results_by_company
from arp.db.fields import SchemaRegistry, SchemaVersionConflict
from arp.db.session import transaction
from arp.domains.transition.public import RULEBOOK_SCHEMA_ID
from arp.extraction.pipeline import create_extraction_run, execute_extraction_run
from arp.extraction.run_outputs import RunOutput
from arp.extraction.schema_builder import RuleSuggestions, draft_schema, suggest_rules
from arp.extraction.steps import MODES, ExtractionProfile, StepSettings, pipeline_shape, restart_overrides
from arp.ingestion.registry import ONLY_DOCUMENTS, DocumentSourceRegistry, for_run
from arp.job_runtime.batches import batch_runs, cancel_batch
from arp.job_runtime.job_manager import BATCH_SLOT, BatchSlot
from arp.job_runtime.jobs import get_job_launcher
from arp.job_runtime.review_queue import effective_decisions, item_states, public_decision, record_cosign
from arp.job_runtime.step_tally import step_counts
from arp.llm.factory import batch_settings
from arp.platform.hooks import get_preset_provider
from arp.presets.green import green_summary
from arp.presets.registry import PRESETS, install_preset
from arp.presets.transition_plan import SCHEMA_ID as TRANSITION_PLAN_SCHEMA_ID
from arp.review.context import run_field_names, similar_decisions, visible_history
from arp.review.decide import DecisionError, bulk_accept
from arp.review.items import get_item
from arp.schemas.common import CompanyRef, new_id
from arp.schemas.datapoints import DataPointSchema, FieldQuality, SchemaRef
from arp.schemas.review import BulkAcceptRequest
from arp.storage.document_store import DocumentContentStore
from arp.storage.run_store import RunStore

router = APIRouter(prefix="/api/extraction", tags=["extraction"])

RULEBOOK_READ_ONLY = "The rule book schema is read-only; change rule_book.json and sign it."


def _refuse_rulebook_body(schema: DataPointSchema | None) -> None:
    if schema is not None and schema.schema_id == RULEBOOK_SCHEMA_ID:
        raise HTTPException(409, RULEBOOK_READ_ONLY)


class DraftSchemaRequest(BaseModel):
    criteria_text: str


@router.post("/schemas/draft", response_model=DataPointSchema)
async def draft_schema_endpoint(req: DraftSchemaRequest) -> DataPointSchema:
    """Drafts a DataPointSchema from a plain-language ask (e.g. "green
    capex"). The user reviews/edits fields, instructions, and keywords
    before any run uses this schema; a schema can also be built entirely by
    hand and posted straight to /runs, bypassing this endpoint."""
    llm = get_llm_client()
    schema, _usage = await draft_schema(req.criteria_text, llm)
    return schema


@router.post("/schemas/suggest-rules", response_model=RuleSuggestions)
async def suggest_rules_endpoint(schema: DataPointSchema) -> RuleSuggestions:
    """Proposes rules and the helper fields they need for a drafted schema. Saves nothing: the user
    accepts, edits or drops each suggestion in the UI."""
    llm = get_llm_client()
    suggestions, _usage = await suggest_rules(schema, llm)
    return suggestions


def _registry_for(settings: Settings = Depends(settings_dep)) -> SchemaRegistry:
    return SchemaRegistry(settings.postgres_dsn)


@router.post("/schemas", response_model=DataPointSchema)
def register_schema(
    schema: DataPointSchema, registry: SchemaRegistry = Depends(_registry_for),
    principal: Principal = Depends(require_role("analyst")),
    base_version: Annotated[int | None, Query(ge=1)] = None,
) -> DataPointSchema:
    _refuse_rulebook_body(schema)
    try:
        return registry.save(schema, base_version=base_version)
    except SchemaVersionConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/schemas")
def list_schemas(registry: SchemaRegistry = Depends(_registry_for)) -> list[dict]:
    return registry.list_index()


@router.get("/schemas/{schema_id}", response_model=DataPointSchema)
def get_schema(schema_id: str, version: int | None = None, registry: SchemaRegistry = Depends(_registry_for)) -> DataPointSchema:
    try:
        return registry.get(schema_id, version)
    except KeyError:
        raise HTTPException(404, "Schema not found") from None


def _published() -> dict[str, DataPointSchema]:
    """Presets published from Transition Intel (the provider `wire()` registers), by schema id, bundled ids left out."""
    provider = get_preset_provider()
    return {sch.schema_id: sch for sch in (provider() if provider else []) if sch.schema_id not in PRESETS}


def _preset(preset_id: str) -> DataPointSchema:
    if preset_id in PRESETS:
        return PRESETS[preset_id]()
    if (published := _published().get(preset_id)) is not None:
        return published
    raise HTTPException(404, "Preset not found")


@router.get("/presets")
def list_presets() -> list[dict]:
    """The bundled presets in `PRESETS` order, then the published ones."""
    schemas = [(pid, build()) for pid, build in PRESETS.items()] + list(_published().items())
    return [{"preset_id": pid, "name": s.name, "field_count": len(s.fields)} for pid, s in schemas]


@router.get("/presets/{preset_id}", response_model=DataPointSchema)
def get_preset(preset_id: str) -> DataPointSchema:
    """The preset's schema as the code builds it now (or as published); nothing is saved."""
    return _preset(preset_id)


@router.post("/presets/{preset_id}/install")
def install_preset_endpoint(
    preset_id: str, registry: SchemaRegistry = Depends(_registry_for),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:
    saved = install_preset(preset_id, registry) if preset_id in PRESETS else registry.save(_preset(preset_id))
    return {"schema_id": saved.schema_id, "version": saved.version}


@router.post("/schemas/{schema_id}/versions/{version}/release", response_model=DataPointSchema)
def release_schema(
    schema_id: str, version: int, registry: SchemaRegistry = Depends(_registry_for),
    principal: Principal = Depends(require_role("approver")),
) -> DataPointSchema:
    try:
        return registry.release(schema_id, version, released_by=principal.user_id)
    except KeyError:
        raise HTTPException(404, "Schema not found") from None


@router.post("/fields/{field_id}/versions/{version}/first-audit", response_model=FieldQuality)
def first_audit(
    field_id: str, version: int, registry: SchemaRegistry = Depends(_registry_for),
    principal: Principal = Depends(require_role("approver")),
) -> FieldQuality:
    try:
        return registry.record_first_audit(field_id, version, audited_by=principal.user_id)
    except KeyError:
        raise HTTPException(404, "Field version not found") from None


class RunRequest(BaseModel):
    batch: bool = Field(default=False, description="Run through the Message Batches API: 50% cheaper, slower.")
    datapoint_schema: DataPointSchema | None = None
    schema_ref: SchemaRef | None = None
    trial: bool = Field(default=False, description="Allow a schema with draft fields; the run is marked as a trial.")
    companies: list[CompanyRef] | None = None
    universe_path: str | None = None
    profile_params: RunParams | None = Field(default=None, description="Argus: the settings profile the run was started with.")
    outputs: list[RunOutput] = Field(
        default=["database"], description="What the run writes: facts to the database, an Excel file, a CSV file.",
    )


@router.post("/runs")
async def start_extraction_run(
    req: RunRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    registry: DocumentSourceRegistry = Depends(get_registry),
    xbrl_source=Depends(get_xbrl_source),
    principal: Principal = Depends(current_user),
) -> dict:
    settings = batch_settings(settings, req.batch)
    companies = req.companies or (load_saved_universe(req.universe_path, settings) if req.universe_path else None)
    if not companies:
        raise HTTPException(400, "Provide either `companies` or `universe_path`.")

    schema = req.datapoint_schema
    _refuse_rulebook_body(schema)
    if req.schema_ref is not None:
        if schema is not None:
            raise HTTPException(400, "Provide one of datapoint_schema or schema_ref.")
        try:
            schema = _registry_for(settings).get(req.schema_ref.schema_id, req.schema_ref.version)
        except KeyError:
            raise HTTPException(404, "Schema version not found.") from None
    if schema is None:
        raise HTTPException(400, "Provide one of datapoint_schema or schema_ref.")

    params = req.profile_params.model_dump() if req.profile_params else {}
    params["outputs"] = req.outputs

    def _create() -> str:
        return create_extraction_run(schema, companies, settings, run_store, trial=req.trial,
                                     already_registered=req.schema_ref is not None, extra_params=params)

    async def _run(run_id: str, llm, verifier_llm) -> None:
        await execute_extraction_run(
            run_id,
            schema,
            companies,
            llm=llm,
            verifier_llm=verifier_llm,
            registry=registry,
            settings=settings,
            run_store=run_store,
            xbrl_source=xbrl_source,
        )
        review_after_run(run_store, run_id, settings)

    run_id = schedule_llm_run(create_fn=_create, run=_run, settings=settings, run_store=run_store, started_by=principal)
    return {"run_id": run_id, "company_count": len(companies)}


@router.post("/start")
async def start_extraction(
    req: StartRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    registry: DocumentSourceRegistry = Depends(get_registry),
    xbrl_source=Depends(get_xbrl_source),
    principal: Principal = Depends(current_user),
) -> dict:
    """The single entry point for the extraction pipelines: custom schema,
    financials, TNFD and transition plan, over a batch or a single company.
    It hands the request to that pipeline's own start endpoint, which stays
    available for existing callers. Returns `run_type` so a caller knows
    which results to read."""
    if req.mode:
        settings = MODES[req.mode].apply(settings)
    if req.step_settings:
        settings = req.step_settings.apply(settings)
    return await _dispatch(req, settings, run_store, registry, xbrl_source, principal)


class BatchStartRequest(StartRequest):
    batch_size: int = Field(default=50, ge=1, le=500, description="Companies per sub-run.")


@router.post("/batches")
async def start_extraction_batch(
    req: BatchStartRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    registry: DocumentSourceRegistry = Depends(get_registry),
    xbrl_source=Depends(get_xbrl_source),
    principal: Principal = Depends(current_user),
) -> dict:
    """Splits one start request into sub-runs of at most `batch_size` companies, in request order. All are
    created now (`pending`); they run one after another, each started when the one before has ended."""
    if req.mode:
        settings = MODES[req.mode].apply(settings)
    if req.step_settings:
        settings = req.step_settings.apply(settings)
    companies = req.companies or (load_saved_universe(req.universe_path, settings) if req.universe_path else None)
    if not companies:
        raise HTTPException(400, "Provide either `companies` or `universe_path`.")
    batch_id = new_id("bat")
    run_ids: list[str] = []
    try:
        for index, start in enumerate(range(0, len(companies), req.batch_size)):
            token = BATCH_SLOT.set(BatchSlot(batch_id, index, req.batch_size))
            try:
                sub = req.model_copy(update={"companies": companies[start:start + req.batch_size]})
                run_ids.append((await _dispatch(sub, settings, run_store, registry, xbrl_source, principal))["run_id"])
            finally:
                BATCH_SLOT.reset(token)
    except Exception:
        cancel_batch(run_store, batch_id)  # no half-made batch is left waiting
        raise
    get_job_launcher().start_next(batch_id)
    return {"batch_id": batch_id, "run_ids": run_ids}


@router.post("/batches/{batch_id}/cancel")
async def cancel_extraction_batch(batch_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    """Cancels the running sub-run (as `/runs/{id}/cancel`) and every pending one."""
    if not batch_runs(run_store, batch_id):
        raise HTTPException(404, "Batch not found")
    return cancel_batch(run_store, batch_id)


async def _dispatch(req: StartRequest, settings: Settings, run_store: RunStore, registry, xbrl_source, principal) -> dict:
    companies = req.companies or (load_saved_universe(req.universe_path, settings) if req.universe_path else None)
    if not companies:
        raise HTTPException(400, "Provide either `companies` or `universe_path`.")
    common = {
        "companies": companies,
        "batch": req.batch,
    }
    stores = {"settings": settings, "run_store": run_store, "registry": registry, "principal": principal}
    schema = req.datapoint_schema
    if req.profile == "transition_plan":  # the preset, installed (a no-op when saved) and run like a custom schema
        if req.schema_ref is not None:
            raise HTTPException(400, "schema_ref is for the custom profile.")
        schema = install_preset(TRANSITION_PLAN_SCHEMA_ID, _registry_for(settings))
    elif schema is None and req.schema_ref is None:
        raise HTTPException(400, "The custom profile needs `datapoint_schema`.")
    started = await start_extraction_run(
        RunRequest(datapoint_schema=schema, schema_ref=req.schema_ref, trial=req.trial,
                   profile_params=req.profile_params, outputs=req.outputs, **common),
        **stores, xbrl_source=xbrl_source,
    )
    run_dir = run_store.run_dir(started["run_id"])
    # What the run used, overrides or not, for its step view; and what it
    # was started with, companies resolved, so it can be restarted.
    (run_dir / "step_settings.json").write_text(StepSettings.effective(settings).model_dump_json())
    saved = req.model_copy(update={"companies": companies, "universe_path": None, "step_settings": StepSettings.effective(settings)})
    (run_dir / "start_request.json").write_text(saved.model_dump_json())
    if req.universe_path:  # the saved universe it read: the output catalog's "used by" link
        (run_dir / "inputs.json").write_text(json.dumps({"universe_path": req.universe_path}))
    return {**started, "run_type": "extraction"}


@router.get("/pipeline")
def get_pipeline(profile: ExtractionProfile, settings: Settings = Depends(settings_dep)) -> dict:
    """The profile's steps for the node editor: nodes, edges, the settings
    each node exposes, and the app's current values for them."""
    return pipeline_shape(profile, settings)


def _manifest_or_404(run_store: RunStore, run_id: str):
    manifest = run_store.load_manifest(run_id)
    if manifest is None:
        raise HTTPException(404, "Run not found")
    return manifest


def _saved(run_store: RunStore, run_id: str, name: str) -> str | None:
    path = run_store.run_dir(run_id) / name
    return path.read_text() if path.exists() else None


@router.get("/runs/{run_id}/steps")
def get_run_steps(run_id: str, company_id: str | None = None, run_store: RunStore = Depends(get_run_store)) -> dict:
    """How many items went through each step and the seconds they spent
    there, for the run or one company, live while the run executes; the
    step settings it was started with (null for runs started before the
    node editor, or not through /start); and the run it restarted, if any."""
    _manifest_or_404(run_store, run_id)
    view, live = step_counts(run_store, run_id, company_id)
    settings = _saved(run_store, run_id, "step_settings.json")
    restarted = _saved(run_store, run_id, "restarted_from.json")
    return {
        **view,
        "live": live,
        "settings": StepSettings.model_validate_json(settings) if settings else None,
        "restarted_from": json.loads(restarted) if restarted else None,
        "restartable": _saved(run_store, run_id, "start_request.json") is not None,
    }


@router.get("/runs/{run_id}/companies")
def get_run_companies(run_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    """Every company in the run with where it stands: done, failed, in
    review (a step before extraction stopped it, with an error report in
    the review queue), or still waiting (queued or in flight)."""
    _manifest_or_404(run_store, run_id)
    return {"companies": run_companies(run_store, run_id, run_store.read_results(run_id), run_store.read_errors(run_id))}


def run_companies(run_store: RunStore, run_id: str, results: list[dict], errors: list[dict]) -> list[dict]:
    """`get_run_companies`' rows from results and errors the caller already read."""
    saved = _saved(run_store, run_id, "start_request.json")
    done = {r.get("company_id") for r in results}
    review = {r.get("key") for r in errors if r.get("review")} - done
    failed = {r.get("key") for r in errors} - done - review
    if saved:
        companies = StartRequest.model_validate_json(saved).companies or []
        # entity_id: the central id the company was matched to, so its company link opens that record
        rows = [{"company_id": c.company_id, "name": c.name, "entity_id": str(c.entity_id) if c.entity_id else None} for c in companies]
    else:  # a run started before /start saved its companies: only those with an outcome
        rows = [{"company_id": r.get("company_id"), "name": r.get("name")} for r in results]
        rows += [{"company_id": k, "name": k} for k in failed | review]
    for row in rows:
        cid = row["company_id"]
        row["status"] = "done" if cid in done else "review" if cid in review else "failed" if cid in failed else "waiting"
    return rows


class RestartRequest(BaseModel):
    from_step: str = Field(description="A node id from /pipeline: steps before it are reused, it and those after run afresh.")
    company_ids: list[str] | None = Field(default=None, description="Only these companies; all of the run's when left out.")


@router.post("/runs/{run_id}/restart")
async def restart_run(
    run_id: str,
    req: RestartRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    xbrl_source=Depends(get_xbrl_source),
    principal: Principal = Depends(current_user),
) -> dict:
    """Starts the run again from one of its steps, as a new run with the
    same inputs and step settings. What comes before the step is reused
    from the document and LLM caches; the step and everything after it run
    afresh (see arp.extraction.steps.restart_overrides)."""
    manifest = _manifest_or_404(run_store, run_id)
    if manifest.run_type == "transition_plan":  # its pipeline is gone; preset runs are "extraction" runs
        raise HTTPException(400, "Transition-plan runs can no longer be restarted: start a new transition-plan assessment.")
    if manifest.status in ("running", "pending"):
        raise HTTPException(409, "Stop the run first, or wait for it to finish.")
    saved = _saved(run_store, run_id, "start_request.json")
    if saved is None:
        raise HTTPException(400, "This run was not started from the Extraction screen, so there is nothing to restart it from.")
    original = StartRequest.model_validate_json(saved)
    if "trial" not in original.model_fields_set:  # saved before the release gate existed: it ran ungated
        original = original.model_copy(update={"trial": True})
    if req.from_step not in {n["id"] for n in pipeline_shape(original.profile, settings)["nodes"]}:
        raise HTTPException(400, f"`{req.from_step}` is not a step of the {original.profile} pipeline.")
    companies = original.companies or []
    if req.company_ids is not None:
        wanted = set(req.company_ids)
        companies = [c for c in companies if c.company_id in wanted]
        if not companies:
            raise HTTPException(400, "None of those companies are in this run.")

    overrides = restart_overrides(req.from_step)
    run_settings = (original.step_settings or StepSettings()).apply(settings).model_copy(update=overrides)
    registry = get_registry()
    if overrides.get("document_cache_enabled") is False:
        from arp.api.deps import build_registry
        from arp.db.session import require_dsn
        from arp.storage.document_store import DocumentContentStore

        registry = build_registry(run_settings, DocumentContentStore(run_settings.document_store_dir, enabled=False, dsn=require_dsn(run_settings)))
    old_dir = run_store.run_dir(run_id)
    started = await _dispatch(
        original.model_copy(update={"companies": companies}), run_settings, run_store, for_run(registry, old_dir), xbrl_source, principal
    )
    if (old_dir / ONLY_DOCUMENTS).is_file():  # an Argus run's kept files carry over to the restarted run
        (run_store.run_dir(started["run_id"]) / ONLY_DOCUMENTS).write_bytes((old_dir / ONLY_DOCUMENTS).read_bytes())
    (run_store.run_dir(started["run_id"]) / "restarted_from.json").write_text(
        json.dumps({"run_id": run_id, "step": req.from_step, "company_count": len(companies)})
    )
    return started


@router.get("/runs/{run_id}/results")
def get_extraction_results(
    run_id: str, offset: int = 0, limit: int = 200, run_store: RunStore = Depends(get_run_store)
) -> dict:
    rows = run_store.read_results(run_id)
    names = run_field_names(run_store, run_id)
    for r in rows[offset : offset + limit]:
        for f in r.get("fields", []):
            f.setdefault("corrections", [])  # rows stored before auto-corrections
        if names:
            r["field_names"] = names  # a planned_move correction names a field the row may not hold
    return {"total": len(rows), "results": rows[offset : offset + limit]}


@router.get("/runs/{run_id}/green-summary")
def get_green_summary(
    run_id: str, eu_taxonomy_run_id: str | None = None, run_store: RunStore = Depends(get_run_store)
) -> dict:
    """Per company, metric and period of a sch_green_lowcarbon run: green total, EU-aligned part,
    share and green beyond the Taxonomy (negative values are flagged, never clipped). With
    `eu_taxonomy_run_id` (a sch_eu_taxonomy run) the reported aligned amount fills in where the green run has none."""
    _manifest_or_404(run_store, run_id)
    rows = run_store.read_results(run_id)
    eu: dict = {}
    if eu_taxonomy_run_id:
        _manifest_or_404(run_store, eu_taxonomy_run_id)
        eu = {r.get("company_id"): r.get("fields", []) for r in run_store.read_results(eu_taxonomy_run_id)}
    return {"rows": [{"company_id": r.get("company_id"), "name": r.get("name"), **s.model_dump()}
                     for r in rows for s in green_summary(r.get("fields", []), eu.get(r.get("company_id")))]}


@router.get("/companies/{company_id}/results")
def get_extraction_results_for_company(company_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    """The company-centric complement to /runs/{run_id}/results -- every
    result this company has ever had across every extraction run, not just
    one run's, for the Data Library's "By company" view."""
    with transaction() as s:
        rows = results_by_company(s, "extraction", company_id)
    for r in rows:
        for f in r.get("fields", []):
            f.setdefault("corrections", [])  # rows stored before auto-corrections
    names = {run_id: run_field_names(run_store, run_id) for run_id in {r["run_id"] for r in rows if r.get("run_id")}}
    return {"results": [r | {"field_names": names[r["run_id"]]} if names.get(r.get("run_id")) else r for r in rows]}


@router.get("/runs/{run_id}/review-decisions")
def get_extraction_review_decisions(
    run_id: str, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
) -> dict:
    """Public effective decision per final item_key, plus every decided key's state -- one call
    so the results table can show every field's review status without a request per field."""
    effective = effective_decisions(run_store, run_id)
    return {
        "decisions": {k: public_decision(d, principal) for k, d in effective.items()},
        "states": {k: {"state": s.state, "escalated": s.escalated}
                   for k, s in item_states(run_store, run_id).items()},
    }


@router.get("/runs/{run_id}/review-history")
def get_extraction_review_history(
    run_id: str, item_key: str, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
) -> dict:
    item = get_item(run_store, run_id, item_key, principal)
    high_risk = item is not None and item.high_risk
    return {"item_key": item_key, "history": visible_history(run_store, run_id, item_key, principal, high_risk=high_risk)}


@router.get("/items/{item_key}/similar")
def get_similar_decisions(
    item_key: str, run_id: str, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
) -> dict:
    items = similar_decisions(run_store, run_id=run_id, item_key=item_key)
    if items is None:
        raise HTTPException(404, "Run or item not found")
    return {"items": items}


@router.post("/items/bulk-accept", dependencies=[Depends(require_role("analyst"))])
def bulk_accept_items(
    req: BulkAcceptRequest, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep), content_store: DocumentContentStore = Depends(get_document_content_store),
) -> dict:
    try:
        return bulk_accept(run_store, req, principal, settings=settings, content_store=content_store)
    except DecisionError as exc:
        raise HTTPException(exc.status, exc.message) from None


class CosignRequest(BaseModel):
    item_key: str


@router.post("/runs/{run_id}/cosign")
def cosign_extraction_review(
    run_id: str, req: CosignRequest, run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(require_role("approver")),
) -> dict:
    try:
        record_cosign(run_store, run_id, req.item_key, principal)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"ok": True}
