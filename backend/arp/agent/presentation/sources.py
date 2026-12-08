"""The thread a Present deck is seeded from: an ask thread, an accepted exploration or a plan, read before anything is
stored, so an unknown or unaccepted source is refused up front (spec presentation-agent, slice 1)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from arp.agent.explorations import ExplorationStore
from arp.agent_board.store import BoardStore
from arp.analyst.models import AnalystPackage
from arp.db.json_document_repo import JsonDocumentRepo
from arp.orchestration.ask_store import AskStore
from arp.orchestration.plan_store import PlanNotFound, PlanStore

SourceKind = Literal["ask", "exploration", "plan", "analyst_run"]
NOT_FOUND = "Source thread not found"
NOT_ACCEPTED = "Only an accepted exploration can seed a deck"


class SourceNotFound(LookupError):
    pass


class SourceNotAccepted(ValueError):
    pass


@dataclass
class Source:
    kind: SourceKind
    id: str
    answer: str | None = None  # ask: the newest answered ask's answer text
    result: Any = None  # exploration: its result
    run_ids: list[str] = field(default_factory=list)  # plan: each step's `run:<id>` result_ref
    blocks: list[dict] = field(default_factory=list)  # the exploration's or plan's Board blocks, in position order
    package: AnalystPackage | None = None  # analyst_run: the run's stored package


def _ask(dsn: str, thread_id: str) -> Source:
    store = AskStore(dsn)
    answered = [a for a in store.thread(thread_id) if a["error"] is None and a["response"]] \
        if store.is_thread(thread_id) else []
    if not answered:  # oldest first, so the last one is the newest
        raise SourceNotFound(thread_id)
    return Source("ask", thread_id, answer=str(answered[-1]["response"].get("answer_text") or ""))


def _exploration(dsn: str, exploration_id: str) -> Source:
    e = ExplorationStore(dsn).get(exploration_id)  # a non-UUID id reads as unknown
    if e is None:
        raise SourceNotFound(exploration_id)
    if e["accepted_at"] is None:
        raise SourceNotAccepted(exploration_id)
    return Source("exploration", exploration_id, result=e["result"], blocks=BoardStore(dsn).blocks("exploration", exploration_id))


def _plan(dsn: str, plan_id: str) -> Source:
    store = PlanStore(dsn)
    try:
        store.get(plan_id)
    except PlanNotFound:
        raise SourceNotFound(plan_id) from None
    refs = [c["result_ref"] for c in store.calls(plan_id)]
    return Source("plan", plan_id, run_ids=[r[len("run:"):] for r in refs if isinstance(r, str) and r.startswith("run:")],
                  blocks=BoardStore(dsn).blocks("plan", plan_id))


def _analyst_run(dsn: str, run_id: str) -> Source:
    stored = JsonDocumentRepo(dsn, "analyst_runs").get(run_id) if run_id.strip() else None
    if stored is None:
        raise SourceNotFound(run_id)
    return Source("analyst_run", run_id, package=AnalystPackage.model_validate(stored))


def load_source(kind: SourceKind, source_id: str, dsn: str) -> Source:
    """Raises SourceNotFound or SourceNotAccepted."""
    return {"ask": _ask, "exploration": _exploration, "plan": _plan, "analyst_run": _analyst_run}[kind](dsn, source_id)
