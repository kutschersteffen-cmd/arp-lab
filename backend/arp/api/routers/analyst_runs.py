"""Analyst runs (spec analyst-agent-lab, slice C): start a run for a confirmed brief and poll it. The run executes as a
background task of this process; its package is saved after every step, so a poll shows the steps so far."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.analyst.brief import BriefStore
from arp.analyst.models import AnalystBrief, AnalystPackage, RunBudget
from arp.analyst.run import run_package
from arp.analyst.steps import default_steps
from arp.api.deps import get_llm_client, settings_dep
from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.platform.llm.base import LLMClient
from arp.schemas.common import new_id

router = APIRouter(prefix="/api/analyst/runs", tags=["analyst"])


class StartRun(BaseModel):
    brief_id: str
    time_budget_s: float = Field(default=RunBudget().time_budget_s, gt=0)
    cost_budget_usd: float = Field(default=RunBudget().cost_budget_usd, gt=0)


def _runs(settings: Settings) -> JsonDocumentRepo:
    return JsonDocumentRepo(require_dsn(settings), "analyst_runs")


async def _execute(package: AnalystPackage, llm: LLMClient, settings: Settings) -> None:
    repo = _runs(settings)
    steps = default_steps(RunStore(require_dsn(settings), settings.runs_dir), settings)
    await run_package(package, steps, llm, lambda p: repo.put(p.run_id, p.model_dump(mode="json")))


@router.post("", status_code=202)
def start_run(
    body: StartRun, background: BackgroundTasks, llm: LLMClient = Depends(get_llm_client), settings: Settings = Depends(settings_dep)
) -> dict:
    stored = JsonDocumentRepo(require_dsn(settings), "analyst_briefs").get(body.brief_id)
    if stored is None:
        raise HTTPException(404, f"Unknown brief: {body.brief_id}")
    brief = AnalystBrief.model_validate(stored)
    if not brief.confirmed:
        raise HTTPException(409, "The brief is not confirmed yet")
    if not BriefStore(require_dsn(settings)).claim_prep(brief.brief_id):  # the first run of a brief carries its model calls
        brief = brief.model_copy(update={"prep_calls": 0, "prep_cost_usd": 0.0})
    package = AnalystPackage(
        run_id=new_id("arun"), brief=brief, status="running",
        budget=RunBudget(time_budget_s=body.time_budget_s, cost_budget_usd=body.cost_budget_usd))
    _runs(settings).put(package.run_id, package.model_dump(mode="json"))
    background.add_task(_execute, package, llm, settings)
    return {"run_id": package.run_id, "status": package.status}


@router.get("/{run_id}")
def get_run(run_id: str, settings: Settings = Depends(settings_dep)) -> dict:
    stored = _runs(settings).get(run_id)
    if stored is None:
        raise HTTPException(404, f"Unknown run: {run_id}")
    return _view(stored)


@router.get("")
def list_runs(brief_id: str | None = None, settings: Settings = Depends(settings_dep)) -> list[dict]:
    """The runs, newest first; `brief_id` keeps those of one brief."""
    runs = [_view(payload) for _, payload in _runs(settings).list_items()]
    return sorted((r for r in runs if brief_id in (None, r["brief_id"])), key=lambda r: r["started_at"], reverse=True)


def _view(stored: dict) -> dict:
    """The stored package plus `brief_id`; a run still `running` after twice its time budget lost its process, so it reads as
    failed (not stored: a poller must stop)."""
    run = {**stored, "brief_id": stored["brief"]["brief_id"]}
    age = (datetime.now(UTC) - datetime.fromisoformat(stored["started_at"])).total_seconds()
    if stored["status"] == "running" and age > 2 * stored["budget"]["time_budget_s"]:
        run |= {"status": "failed", "partial_reason": "stale"}
    return run
