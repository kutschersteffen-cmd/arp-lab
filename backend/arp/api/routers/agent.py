"""The Agent screen's routes: the inbox, what waits on a person in the agent lanes (spec agent-panel-code-mode,
Phase 3), explorations and the plans drafted from them (Phases 4 and 6), and ask threads (Phase 7)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.concurrency import run_in_threadpool

from arp import ask
from arp.agent import quant_loop
from arp.agent.explorations import ExplorationStore, NotDone, explore, plan_context, write_miniapp
from arp.agent.router import TurnRouting, TurnStore, failed, run_read, system_prompt, user_prompt
from arp.agent.skills import Skill, skills
from arp.analyst.brief import BriefStore, new_brief
from arp.api.auth import Principal, current_user
from arp.api.deps import get_llm_client, get_reporting_store, get_run_store, get_taxonomy_store, settings_dep
from arp.api.routers import desk, plans, refine
from arp.api.routers.ask import ERROR_DETAIL, AskDeps, answer, ask_deps
from arp.api.routers.plans import plan_store
from arp.config import Settings
from arp.core.errors import NotConfigured
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.public import TaxonomyStore
from arp.orchestration.ask_store import AskStore
from arp.orchestration.plan_planner import PlanRejected, draft_plan
from arp.orchestration.plan_store import PlanStore
from arp.platform.llm.base import LLMClient
from arp.platform.semantic.trust import TrustFloor
from arp.schemas.reporting import ReportStatus
from arp.storage.reporting_store import ReportingStore

router = APIRouter(prefix="/api/agent", tags=["agent"])


class InboxRow(BaseModel):
    kind: Literal["plan_approval", "step_review", "exploration", "storyline_review"]
    plan_id: str | None
    seq: int | None
    exploration_id: str | None
    report_id: str | None = None
    title: str
    href: str


def _step_href(call: dict, run_store: RunStore) -> str:
    """The review route for the call's run; a report's gate (its storyline) is on the Agent screen."""
    manifest = run_store.load_manifest(call["run_id"]) if call["run_id"] and call["kind"] != "report_render" else None
    if manifest is None:
        return f"#/agent/{call['plan_id']}"
    return f"#/review/{manifest.run_type}/{call['run_id']}"


def exploration_store(settings: Settings = Depends(settings_dep)) -> ExplorationStore:
    return ExplorationStore(require_dsn(settings))


@router.get("/inbox", response_model=list[InboxRow])
def inbox(store: PlanStore = Depends(plan_store), run_store: RunStore = Depends(get_run_store),
          explorations: ExplorationStore = Depends(exploration_store),
          reports: ReportingStore = Depends(get_reporting_store)) -> list[InboxRow]:
    """Draft plans, calls awaiting review, `done` explorations not yet accepted and Present storylines awaiting review,
    oldest first (a plan, an exploration or a report by its `created_at`, a call by its `started_at`). A plan's report
    has its `step_review` row only: one gate, one row."""
    rows = [(p["created_at"], InboxRow(kind="plan_approval", plan_id=p["id"], seq=None, exploration_id=None,
                                       title=p["brief"][:60], href=f"#/agent/{p['id']}"))
            for p in store.list() if p["status"] == "draft"]
    rows += [(c["started_at"], InboxRow(kind="step_review", plan_id=c["plan_id"], seq=c["seq"], exploration_id=None,
                                        title=f"{c['kind']} step {c['seq']}", href=_step_href(c, run_store)))
             for c in store.calls_awaiting_review()]
    rows += [(e["created_at"], InboxRow(kind="exploration", plan_id=None, seq=None, exploration_id=e["id"],
                                        title=e["question"][:60], href=f"#/agent/exploration/{e['id']}"))
             for e in explorations.list() if e["status"] == "done" and e["accepted_at"] is None]
    rows += [(datetime.fromisoformat(r.created_at), InboxRow(
        kind="storyline_review", plan_id=None, seq=None, exploration_id=None, report_id=r.report_id,
        title=f"Review storyline: {r.title}", href=f"#/agent/presentation/{r.report_id}"))
        for r in reports.list_reports() if r.presentation is not None and r.presentation.source_kind != "plan"
        and r.status == ReportStatus.STORYLINE_READY]
    return [row for _, row in sorted(rows, key=lambda r: r[0])]


THREAD_NOT_FOUND = "ask thread not found"


def ask_store(store: PlanStore = Depends(plan_store)) -> AskStore:
    return AskStore(store.dsn)


class AgentAskRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    thread_id: str | None = None


class AskPlanLink(BaseModel):
    plan_id: str
    brief: str
    status: str


class AskExplorationLink(BaseModel):
    exploration_id: str
    question: str
    status: str
    label: str


class AgentAsk(BaseModel):
    id: str
    thread_id: str
    question: str
    standalone_question: str | None
    tool: str | None
    response: ask.AskResponse | None
    error: str | None
    asked_by: str
    created_at: datetime
    plans: list[AskPlanLink]
    explorations: list[AskExplorationLink]


class AskThread(BaseModel):
    thread_id: str
    title: str
    status: Literal["answered", "failed"]
    created_at: datetime
    asks: int


@router.post("/asks", response_model=AgentAsk)
async def post_agent_ask(req: AgentAskRequest, asks: AskStore = Depends(ask_store), d: AskDeps = Depends(ask_deps)) -> dict:
    """One ask, stored in its thread (a new one without `thread_id`). A failed ask is stored and answered with 200."""
    if req.thread_id is not None and not await run_in_threadpool(asks.is_thread, req.thread_id):
        raise HTTPException(404, THREAD_NOT_FOUND)
    history = await run_in_threadpool(asks.history, req.thread_id) if req.thread_id else []
    try:
        response = await answer(ask.AskRequest(question=req.question, history=history), d)
        stored = {"tool": response.tool, "standalone_question": response.standalone_question,
                  "response": response.model_dump(mode="json")}
    except Exception:  # noqa: BLE001 - answer() logged it in the audit store; the thread keeps the turn
        stored = {"error": ERROR_DETAIL}
    return await run_in_threadpool(lambda: asks.add(thread_id=req.thread_id, question=req.question,
                                                    asked_by=d.principal.user_id, **stored))


@router.get("/asks", response_model=list[AgentAsk])
def list_thread_asks(thread_id: str, asks: AskStore = Depends(ask_store)) -> list[dict]:
    """The thread's asks, oldest first."""
    if not asks.is_thread(thread_id):
        raise HTTPException(404, THREAD_NOT_FOUND)
    return asks.thread(thread_id)


@router.get("/ask-threads", response_model=list[AskThread])
def list_ask_threads(asks: AskStore = Depends(ask_store)) -> list[dict]:
    return asks.threads()


class ExplorationRequest(BaseModel):
    question: str = Field(min_length=1)
    tier: Literal["python"] = "python"  # the only code mode (spec agent-catalog-python-code-mode); "js" answers 422
    source_ask_id: str | None = None  # the ask whose `Explore` sent this question
    max_turns: int = 1  # 1..5, checked in the route (hardened-execution-sandbox Phase 0); 1 is the single-turn path


class SourceAsk(BaseModel):
    question: str
    thread_id: str


class ToolCall(BaseModel):
    capability_id: str
    args: Any
    result_bytes: int


class Turn(BaseModel):
    turn_index: int
    tier: Literal["js", "python"]
    code: str
    status: Literal["done", "failed", "timeout", "stopped"]
    artifact_id: str | None
    summary: Any
    error: str | None
    tool_calls: list[ToolCall]
    cost_usd: float


class Exploration(BaseModel):
    id: str
    question: str
    code: str
    status: Literal["done", "failed", "timeout", "stopped"]
    result: Any
    error: str | None
    tool_calls: list[ToolCall]
    model: str | None
    cost_usd: float
    created_at: datetime
    accepted_by: str | None
    accepted_at: datetime | None
    label: Literal["exploratory", "accepted"]
    source_ask_id: str | None
    source_ask: SourceAsk | None
    miniapp_html: str | None
    miniapp_asks: list[str] | None
    final_artifact_id: str | None = None  # spec hardened-execution-sandbox Slice 3: the multi-turn loop
    breach: str | None = None
    warnings: list[str] = []  # the run's (or the final turn's), e.g. non_finite_values_coerced_to_null
    turns: list[Turn] = []
    narrative: str | None = None
    narrative_unverified: list[float] = []


@router.post("/explorations", response_model=Exploration)
async def create_exploration(req: ExplorationRequest, store: ExplorationStore = Depends(exploration_store),
                             settings: Settings = Depends(settings_dep),
                             principal: Principal = Depends(current_user)) -> dict:
    """Runs the question's code in the sandbox; answers 200 with the stored exploration whether it ran or failed.
    A `source_ask_id` that names no ask answers 404 and runs nothing."""
    if not 1 <= req.max_turns <= quant_loop.MAX_TURNS:
        raise HTTPException(422, f"max_turns must be between 1 and {quant_loop.MAX_TURNS}")
    if req.source_ask_id is not None and not await run_in_threadpool(AskStore(store.dsn).exists, req.source_ask_id):
        raise HTTPException(404, "ask not found")
    try:
        if req.max_turns > 1:
            return await quant_loop.explore(store, settings, req.question, principal, max_turns=req.max_turns,
                                            source_ask_id=req.source_ask_id)
        return await explore(store, settings, req.question, principal, source_ask_id=req.source_ask_id)
    except NotConfigured:
        raise
    except RuntimeError as exc:
        raise HTTPException(502, f"no code was written for this question: {exc}") from exc


@router.get("/explorations", response_model=list[Exploration])
def list_explorations(store: ExplorationStore = Depends(exploration_store)) -> list[dict]:
    """Every exploration, newest first."""
    return store.list()


@router.get("/explorations/{exploration_id}", response_model=Exploration)
def get_exploration(exploration_id: str, store: ExplorationStore = Depends(exploration_store)) -> dict:
    found = store.get(exploration_id)
    if found is None:
        raise HTTPException(404, "exploration not found")
    return found


@router.post("/explorations/{exploration_id}/accept", response_model=Exploration)
def accept_exploration(exploration_id: str, store: ExplorationStore = Depends(exploration_store),
                       principal: Principal = Depends(current_user)) -> dict:
    """A person accepts the exploration's result; its label becomes `accepted`. Only a `done` exploration has a result."""
    current = store.get(exploration_id)
    if current is None:
        raise HTTPException(404, "exploration not found")
    if current["status"] != "done":
        raise HTTPException(409, "only a done exploration can be accepted")
    found = store.accept(exploration_id, principal.user_id)
    if found is None:
        raise HTTPException(404, "exploration not found")
    return found


@router.post("/explorations/{exploration_id}/miniapp", response_model=Exploration)
async def create_miniapp(exploration_id: str, store: ExplorationStore = Depends(exploration_store),
                         settings: Settings = Depends(settings_dep)) -> dict:
    """"Show as mini-app" (and "Regenerate mini-app"): one model call writes a script-free page and follow-up questions
    for the done exploration's result, cleaned and stored on it."""
    try:
        found = await write_miniapp(store, settings, exploration_id)
    except NotDone:
        raise HTTPException(409, "only a done exploration can be shown as a mini-app") from None
    except NotConfigured:
        raise
    except RuntimeError as exc:
        raise HTTPException(500, str(exc)) from exc
    if found is None:
        raise HTTPException(404, "exploration not found")
    return found


class ExplorationPlanRequest(BaseModel):
    brief: str | None = None  # missing, null or blank: the exploration's question


@router.post("/explorations/{exploration_id}/plan")
async def plan_from_exploration(exploration_id: str, req: ExplorationPlanRequest | None = None,
                                store: ExplorationStore = Depends(exploration_store),
                                plan_store_: PlanStore = Depends(plan_store)) -> dict:
    """"Turn into a plan…" (D9): the planner drafts a plan from an accepted exploration. The plan stays a draft, so
    nothing runs until a person approves it. Answers the plan as `GET /api/plans/{id}` does."""
    from arp.api.deps import get_llm_client

    found = await run_in_threadpool(store.get, exploration_id)
    if found is None:
        raise HTTPException(404, "exploration not found")
    if found["status"] != "done" or found["accepted_at"] is None:
        raise HTTPException(409, "only an accepted exploration can become a plan")
    brief = req.brief if req and req.brief and req.brief.strip() else found["question"]
    context = await run_in_threadpool(plans._context) + "\n\n" + plan_context(found)
    try:
        plan_id = await draft_plan(brief, get_llm_client(), plan_store_, context, check=plans._check_sources,
                                   source_exploration_id=found["id"])
    except PlanRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    return await run_in_threadpool(plans.get_plan, plan_id, plan_store_)


# --- One turn with context: `POST /api/agent/turns` (spec agent-turn-router) -----------------------------------------


class TurnDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["deck", "rfp", "storyline"]
    id: str


class TurnContext(BaseModel):
    """What the person is looking at; ids are passed on as given, in the id space the screen uses."""

    model_config = ConfigDict(extra="forbid")
    workspace: Literal["home", "argus", "rd_lab", "transition", "stewardiq", "data_hub"]
    company_id: str | None = None
    run_id: str | None = None
    taxonomy_id: str | None = None
    document: TurnDocument | None = None


class AgentTurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    context: TurnContext
    thread_id: str | None = None
    trust_floor: TrustFloor = "accepted"
    skill: str | None = None  # a skill id from `GET /api/agent/skills` (spec agent-skills)
    routes: list[Literal["read", "code", "documents", "plan", "edit", "analyst"]] | None = None  # only these run; any other route is declined


class AgentTurn(BaseModel):
    turn_id: str
    thread_id: str
    route: Literal["read", "code", "documents", "plan", "edit", "analyst"]
    capability: str | None
    question: str
    standalone_question: str
    reason: str
    status: Literal["done", "running", "draft", "failed", "declined"]
    result: Any = None
    error: str | None = None
    exploration_id: str | None = None
    desk_chat_id: int | None = None
    desk_turn_id: int | None = None
    plan_id: str | None = None
    refine_turn_id: int | None = None
    brief_id: str | None = None
    skill: str | None = None


def turn_store(settings: Settings = Depends(settings_dep)) -> TurnStore:
    return TurnStore(require_dsn(settings))


async def _code(question: str, store: ExplorationStore, settings: Settings, principal: Principal) -> dict:
    try:
        found = await explore(store, settings, question, principal)
    except NotConfigured:
        raise
    except RuntimeError as exc:
        return failed(f"no code was written for this question: {exc}")
    if found["status"] != "done":
        return {**failed(found["error"]), "exploration_id": found["id"]}
    return {"status": "done", "result": found["result"], "exploration_id": found["id"]}


async def _documents(question: str, company_id: str | None, user: Principal) -> dict:
    """A Research Desk chat scoped to the company with a quick turn started; the caller is an analyst (`authorize`)."""
    if not company_id:
        return failed("documents needs context.company_id")
    try:
        chat = await run_in_threadpool(desk.create_chat, desk.DeskChatIn(title=question[:80]), user)
        scope = desk.DeskScopeIn(items=[desk.DeskScopeItemIn(kind="company", ref=company_id)])
        await run_in_threadpool(desk.put_scope, chat["id"], scope, user)
        started = await desk.post_turn(chat["id"], desk.DeskTurnIn(question=question, mode="quick"), user)
    except HTTPException as exc:
        return failed(str(exc.detail))
    return {"status": "running", "desk_chat_id": chat["id"], "desk_turn_id": started.turn_id}


async def _analyst(question: str, original: str, settings: Settings, taxonomies: TaxonomyStore, llm: LLMClient) -> dict:
    """An unconfirmed analyst brief (spec analyst-agent-lab D7); the person confirms it in the thread. The theme is looked up
    in the router's standalone question and in what the person typed, the language is read from what they typed."""
    dsn = require_dsn(settings)
    brief = await new_brief(question, await run_in_threadpool(rd_lab.load_records, dsn), taxonomies, llm, original)
    await run_in_threadpool(BriefStore(dsn).save, brief)
    return {"status": "done", "brief_id": brief.brief_id}


def _skill_or_404(skill_id: str | None) -> Skill | None:
    if skill_id is None:
        return None
    found = next((s for s in skills() if s.id == skill_id), None)
    if found is None:
        raise HTTPException(404, "skill not found")
    return found


def _steps_outside_skill(steps: list[dict], skill: Skill | None) -> list[str]:
    if skill is None:
        return []
    return [f"step {s['kind']} is not allowed by skill {skill.id}" for s in steps if s["kind"] not in skill.capabilities]


async def _plan(question: str, llm: LLMClient, store: PlanStore, skill: Skill | None) -> dict:
    """Drafts a plan; with a skill, the planner sees its instructions and a step the skill does not list is an error."""
    context = await run_in_threadpool(plans._context)
    if skill:
        context += skill.prompt_block()
    try:
        plan_id = await draft_plan(question, llm, store, context,
                                   check=lambda steps: [*plans._check_sources(steps), *_steps_outside_skill(steps, skill)])
    except PlanRejected as exc:
        return failed(str(exc))
    return {"status": "draft", "plan_id": plan_id}


async def _edit(message: str, document: TurnDocument | None, user: Principal, reports: ReportingStore,
                run_store: RunStore) -> dict:
    """Refine's own checks run: viewer, unknown document, a document that is not ready, a busy document."""
    if document is None:
        return failed("edit needs context.document")
    try:
        kind = refine._kind(document.kind)
        started = await refine.post_turn(refine.RefineTurnIn(message=message), kind=kind, user=await refine._editor(user),
                                         doc_id=refine._doc(document.id, kind), store=reports, run_store=run_store)
    except HTTPException as exc:
        return failed(str(exc.detail))
    return {"status": "running", "refine_turn_id": started.turn_id}


@router.post("/turns", response_model=AgentTurn)
async def post_agent_turn(req: AgentTurnRequest, turns: TurnStore = Depends(turn_store),
                          llm: LLMClient = Depends(get_llm_client), settings: Settings = Depends(settings_dep),
                          principal: Principal = Depends(current_user),
                          explorations: ExplorationStore = Depends(exploration_store),
                          plan_store_: PlanStore = Depends(plan_store), reports: ReportingStore = Depends(get_reporting_store),
                          run_store: RunStore = Depends(get_run_store),
                          taxonomies: TaxonomyStore = Depends(get_taxonomy_store)) -> dict:
    """Routes one question, with what the person is looking at, to a typed read, Python code, the Research Desk, a
    plan draft or an edit of the open document, and answers 200 with the stored turn whether it ran or failed."""
    skill = _skill_or_404(req.skill)
    history = []
    if req.thread_id is not None:
        history = await run_in_threadpool(turns.history, req.thread_id, principal.user_id)
        if history is None:
            raise HTTPException(404, "thread not found")
    context = req.context.model_dump(exclude_none=True)
    try:
        routing, _usage = await llm.complete_structured(
            system=system_prompt(req.context.document is not None, skill), prompt=user_prompt(req.question, context, history),
            output_model=TurnRouting)
    except Exception as exc:  # noqa: BLE001 - whatever the model call raised, nothing is stored
        raise HTTPException(502, "router model failed") from exc
    question = routing.standalone_question
    refusal = skill.refusal(routing.route, routing.capability) if skill else None
    if refusal:
        outcome = failed(refusal)
    elif req.routes is not None and routing.route not in req.routes:
        outcome = {"status": "declined"}  # routed but not run: the caller said which routes it takes (spec analyst-agent-lab AC-17)
    elif routing.route == "read":
        outcome = await run_in_threadpool(run_read, routing, context, req.trust_floor, principal)
    elif routing.route == "code":
        outcome = await _code(question, explorations, settings, principal)
    elif routing.route == "documents":
        outcome = await _documents(question, req.context.company_id, principal)
    elif routing.route == "plan":
        outcome = await _plan(question, llm, plan_store_, skill)
    elif routing.route == "analyst":
        outcome = await _analyst(question, req.question, settings, taxonomies, llm)
    else:
        outcome = await _edit(req.question, req.context.document, principal, reports, run_store)
    turn_id = str(uuid.uuid4())
    turn = AgentTurn(
        turn_id=turn_id, thread_id=req.thread_id or turn_id, route=routing.route,
        capability=routing.capability if routing.route == "read" else None, question=req.question,
        standalone_question=question, reason=routing.reason, skill=req.skill, **outcome).model_dump(mode="json")
    await run_in_threadpool(turns.add, turn, principal.user_id, context)
    return turn


class SkillOut(BaseModel):
    id: str
    description: str
    routes: list[str]
    capabilities: list[str]


@router.get("/skills", response_model=list[SkillOut])
def list_skills() -> list[Skill]:
    """The skills a turn may pick, sorted by id."""
    return skills()


@router.get("/turns/{turn_id}", response_model=AgentTurn)
def get_agent_turn(turn_id: str, turns: TurnStore = Depends(turn_store), principal: Principal = Depends(current_user)) -> dict:
    found = turns.get(turn_id, principal.user_id)
    if found is None:
        raise HTTPException(404, "turn not found")
    return found
