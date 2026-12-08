"""Research Orchestrator API: draft, edit, approve, run and cancel plans (JSON steps, see plan_spec); save them as
templates and instantiate those on another universe."""
from __future__ import annotations

import asyncio
import math

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user
from arp.config import get_settings
from arp.orchestration import plan_spec
from arp.orchestration.plan_executor import PlanNotRunnable, cancel_plan, claim_plan
from arp.orchestration.plan_planner import PlanRejected, draft_plan, replan_plan
from arp.orchestration.plan_spec import RetiredPlanFormat
from arp.orchestration.plan_store import PlanNotFound, PlanNotReplannable, PlanNotTemplatable, PlanStore, TemplateNotFound
from arp.orchestration.plan_worker import plan_store

router = APIRouter(prefix="/api/plans", tags=["plans"])
templates_router = APIRouter(prefix="/api/plan-templates", tags=["plans"])


class DraftRequest(BaseModel):
    brief: str
    source_ask_id: str | None = None  # the ask whose `Draft a plan` sent this brief


class ScriptRequest(BaseModel):
    script: str | None = None
    budget_usd: float | None = None  # null removes the budget; leaving the key out keeps it


class TemplateRequest(BaseModel):
    name: str = Field(min_length=1)


class InstantiateRequest(BaseModel):
    source: str
    version: int | None = None  # None: the newest


def _get(store: PlanStore, plan_id: str) -> dict:
    try:
        return store.get(plan_id)
    except PlanNotFound as exc:
        raise HTTPException(404, f"Unknown plan: {plan_id}") from exc


def _current(store: PlanStore, plan_id: str) -> dict:
    """The plan; HTTP 409 when it is in the retired script format (checked before any status)."""
    plan = _get(store, plan_id)
    if not plan_spec.is_plan(plan["script"]):
        raise HTTPException(409, plan_spec.RETIRED)
    return plan


def _context() -> str:
    from arp.orchestration.plan_planner import planner_context
    from arp.storage.taxonomy_store import TaxonomyStore
    from arp.universe import saved_universes

    settings = get_settings()
    return planner_context(
        TaxonomyStore(settings.taxonomies_dir, dsn=settings.postgres_dsn).list_all(),
        saved_universes(settings.runs_dir),
    )


def _check_sources(steps: list[dict]) -> list[str]:
    """A plan may only name a saved universe."""
    from arp.universe import universe_source_errors

    return universe_source_errors(get_settings().runs_dir, steps)


@router.post("")
async def create_plan(req: DraftRequest, store: PlanStore = Depends(plan_store)) -> dict:
    from arp.api.deps import get_llm_client
    from arp.orchestration.ask_store import AskStore

    if req.source_ask_id is not None and not await asyncio.to_thread(AskStore(store.dsn).exists, req.source_ask_id):
        raise HTTPException(404, "ask not found")
    try:
        plan_id = await draft_plan(req.brief, get_llm_client(), store, await asyncio.to_thread(_context),
                                 check=_check_sources, source_ask_id=req.source_ask_id)
    except PlanRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    return _get(store, plan_id)


@router.get("")
def list_plans(store: PlanStore = Depends(plan_store)) -> list[dict]:
    return store.list()


@router.get("/{plan_id}")
def get_plan(plan_id: str, store: PlanStore = Depends(plan_store)) -> dict:
    return {**_get(store, plan_id), "calls": store.audited_calls(plan_id), "spent_usd": store.spent_usd(plan_id)}


@router.put("/{plan_id}")
def edit_plan(plan_id: str, req: ScriptRequest, store: PlanStore = Depends(plan_store)) -> dict:
    """New steps or a budget return the plan to draft for a new approval. A budget alone keeps every stored call."""
    if _get(store, plan_id)["status"] in {"running", "awaiting_review"}:
        raise HTTPException(409, "plan is already running")
    if req.script is None and "budget_usd" not in req.model_fields_set:
        raise HTTPException(422, "send script or budget_usd")
    if req.budget_usd is not None and not (math.isfinite(req.budget_usd) and req.budget_usd >= 0):
        raise HTTPException(422, "budget_usd must be a finite number >= 0, or null for no budget")
    if req.script is not None:
        try:
            store.update_script(plan_id, req.script, check=_check_sources)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    if "budget_usd" in req.model_fields_set:
        store.set_budget(plan_id, req.budget_usd)
    return _get(store, plan_id)


@router.post("/{plan_id}/approve")
def approve_plan(plan_id: str, store: PlanStore = Depends(plan_store),
                 principal: Principal = Depends(current_user)) -> dict:
    if _current(store, plan_id)["status"] != "draft":
        raise HTTPException(409, "only a draft plan can be approved")
    store.approve(plan_id, principal.user_id)
    return _get(store, plan_id)


@router.post("/{plan_id}/replan")
async def replan(plan_id: str, store: PlanStore = Depends(plan_store),
                 principal: Principal = Depends(current_user)) -> dict:
    """The planner writes the steps for the failed plan's remaining work; it comes back as a draft to approve."""
    from arp.api.deps import get_llm_client

    if _current(store, plan_id)["status"] != "failed":
        raise HTTPException(409, "only a failed plan can be re-planned")
    try:
        await replan_plan(plan_id, get_llm_client(), store, await asyncio.to_thread(_context),
                          principal.user_id, check=_check_sources)
    except PlanNotReplannable as exc:
        raise HTTPException(409, str(exc)) from exc
    except PlanRejected as exc:
        raise HTTPException(422, str(exc).splitlines()) from exc
    return _get(store, plan_id)


@router.post("/{plan_id}/run", status_code=202)
async def start_plan(plan_id: str, store: PlanStore = Depends(plan_store)) -> dict:
    """Claims the plan; the plan worker runs it on its next scan."""
    _current(store, plan_id)
    try:
        await asyncio.to_thread(claim_plan, store, plan_id, take_over=False)  # the worker takes over orphans
    except PlanNotRunnable as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"plan_id": plan_id, "status": "running"}


@router.post("/{plan_id}/cancel")
def cancel(plan_id: str, store: PlanStore = Depends(plan_store)) -> dict:
    _get(store, plan_id)
    try:
        cancel_plan(plan_id, store)
    except PlanNotRunnable as exc:
        raise HTTPException(409, str(exc)) from exc
    return _get(store, plan_id)


@router.post("/{plan_id}/template")
def save_template(plan_id: str, req: TemplateRequest, store: PlanStore = Depends(plan_store),
                  principal: Principal = Depends(current_user)) -> dict:
    _current(store, plan_id)
    try:
        return store.save_template(plan_id, req.name, principal.user_id)
    except PlanNotTemplatable as exc:
        raise HTTPException(409, str(exc)) from exc


@templates_router.get("/{name}")
def get_template(name: str, version: int | None = None, store: PlanStore = Depends(plan_store)) -> dict:
    try:
        return store.template(name, version)
    except TemplateNotFound as exc:
        raise HTTPException(404, "template not found") from exc


@templates_router.post("/{name}/instantiate")
def instantiate_template(name: str, req: InstantiateRequest, store: PlanStore = Depends(plan_store)) -> dict:
    """A draft plan from the template, with `source` in every `universe_build` step; it runs only after approval."""
    try:
        plan_id = store.instantiate(name, req.source, req.version, check=_check_sources)
    except TemplateNotFound as exc:
        raise HTTPException(404, "template not found") from exc
    except RetiredPlanFormat as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _get(store, plan_id)
