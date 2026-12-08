"""The agent turn router's shared parts (spec agent-turn-router): the routing model output, its prompts, the read
dispatch over the capability catalog and the stored turns and threads. The routes that need the API's helpers (code,
documents, plan, edit) live in `arp/api/routers/agent.py`."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from arp.agent.skills import ROUTE_ORDER, Skill
from arp.core.auth import Principal
from arp.db.companies import company_for
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.platform.agent.catalog import Capability, catalog
from arp.platform.semantic.metrics import InvalidAggregationError
from arp.platform.semantic.query_engine import (
    SemanticAccessError,
    SemanticQueryError,
    UnknownEntityError,
    UnknownMetricError,
    UnresolvedEntityReference,
    check_company_ids,
)

HISTORY_TURNS = 5
READ_LANES = ("sandbox", "router")
# What `POST /api/semantic/query/<name>` answers with a 403, 404 or 422: a failed turn carries the same text.
READ_ERRORS = (SemanticAccessError, InvalidAggregationError, UnresolvedEntityReference, UnknownMetricError,
               SemanticQueryError, UnknownEntityError)

SYSTEM = """\
You route one question about an investment research tool's data to one route. You never answer the question.

{routes}

read: one capability below answers the question; prefer it whenever one does. Set capability and args (leave out
company_ids and taxonomy_id when the context holds them).
code: new analysis that no capability answers; Python code is written and run for it.
documents: what a company's reports or filings say (needs a company in the context).
plan: new data must be produced first (extraction, documents); a plan is drafted for a person to approve.
edit: change the open document (only when the context has one).
{analyst}
standalone_question: the question rewritten so it reads on its own, using the context and the thread's earlier
questions. reason: one sentence on why this route.

Read capabilities, one per line as `<id>: <summary> <input JSON schema>`:
{capabilities}
"""


class TurnRouting(BaseModel):
    """The model's whole output: which route, for `read` which capability and its arguments."""

    route: Literal["read", "code", "documents", "plan", "edit", "analyst"]
    capability: str | None = None
    args: dict[str, Any] | None = None
    standalone_question: str
    reason: str


ANALYST_ROUTE = "analyst: build, screen or rate a universe of companies for a theme.\n"


def system_prompt(has_document: bool, skill: Skill | None = None) -> str:
    """With a skill: only its routes and read capabilities, and its instructions at the end (spec agent-skills D4).
    The `analyst` route (spec analyst-agent-lab D7) is named in the routes line and described in its own line, without a skill or when the skill lists it."""
    if skill is None:
        routes = "Routes: read, code, documents, plan, analyst" + (", edit" if has_document else "")
    else:
        routes = "Routes: " + ", ".join(r for r in ROUTE_ORDER if r in skill.routes)
    reads = [f"{c.id}: {c.summary} {json.dumps(c.input_model.model_json_schema())}"
             for c in catalog() if _is_read(c) and (skill is None or c.id in skill.capabilities)]
    offered = skill is None or "analyst" in skill.routes
    prompt = SYSTEM.format(routes=routes, analyst=ANALYST_ROUTE if offered else "", capabilities="\n".join(reads))
    return prompt if skill is None else prompt + skill.prompt_block()


def user_prompt(question: str, context: dict, history: list[str]) -> str:
    return (f"Question: {question}\nContext: {json.dumps(context)}\n"
            f"Thread, oldest first:\n{chr(10).join(history) or '(none)'}")


def _is_read(cap: Capability | None) -> bool:
    return cap is not None and cap.effect == "read" and cap.lane in READ_LANES and cap.handler is not None


def failed(error: str) -> dict:
    """The outcome of a turn that did not run; `AgentTurn` defaults the other fields to None."""
    return {"status": "failed", "error": error}


def read_company_id(value: str) -> str:
    """The company id a read gets for the page's company (spec agent-turn-router D7): a UUID or typed id as it is, an
    Argus universe id as its company's UUID, anything else as it is (the capability then refuses it)."""
    try:
        check_company_ids([value])
        return value
    except UnresolvedEntityReference:
        pass
    with transaction() as session:
        found = company_for(session, universe_id=value.strip())
    return str(found) if found else value


def run_read(routing: TurnRouting, context: dict, trust_floor: str, who: Principal) -> dict:
    """Runs the routed read as the caller: `{status, result, error}`. The turn's company, taxonomy and trust floor
    fill the arguments the model left out."""
    cap = next((c for c in catalog() if c.id == routing.capability), None)
    if not _is_read(cap):
        return failed(f"{routing.capability} is not a read capability")
    args = dict(routing.args or {})
    fields = cap.input_model.model_fields
    if context.get("company_id") and "company_ids" in fields and args.get("company_ids") is None:
        args["company_ids"] = [read_company_id(context["company_id"])]
    if context.get("taxonomy_id") and "taxonomy_id" in fields and args.get("taxonomy_id") is None:
        args["taxonomy_id"] = context["taxonomy_id"]
    if "trust_floor" in fields:
        args["trust_floor"] = trust_floor
    try:
        req = cap.input_model.model_validate(args)
    except ValidationError as exc:
        first = exc.errors()[0]
        return failed(f"{cap.id}: {'.'.join(str(p) for p in first['loc'])}: {first['msg']}")
    try:
        return {"status": "done", "result": cap.handler(req, who)}
    except READ_ERRORS as exc:
        return failed(str(exc))


class TurnStore:
    """Turns by id and the ordered turn ids of each thread, in `app_documents` (spec agent-turn-router D6)."""

    def __init__(self, dsn: str) -> None:
        self._turns = JsonDocumentRepo(dsn, "agent_turn")
        self._threads = JsonDocumentRepo(dsn, "agent_thread")

    def history(self, thread_id: str, user_id: str) -> list[str] | None:
        """The thread's last 5 turns as `Q: <question> -> <route>: <standalone question>`, oldest first; None when the
        user has no such thread."""
        thread = self._threads.get(thread_id)
        if thread is None or thread["asked_by"] != user_id:
            return None
        turns = [self._turns.get(i) for i in thread["turn_ids"][-HISTORY_TURNS:]]
        return [f"Q: {t['question']} -> {t['route']}: {t['standalone_question']}" for t in turns]

    def add(self, turn: dict, user_id: str, context: dict) -> None:
        stored = {**turn, "asked_by": user_id, "context": context, "created_at": datetime.now(UTC).isoformat()}
        self._turns.put(turn["turn_id"], stored)
        self._threads.update(turn["thread_id"], lambda cur: {
            "asked_by": user_id, "turn_ids": [*(cur["turn_ids"] if cur else []), turn["turn_id"]]})

    def get(self, turn_id: str, user_id: str) -> dict | None:
        turn = self._turns.get(turn_id)
        return turn if turn is not None and turn["asked_by"] == user_id else None
