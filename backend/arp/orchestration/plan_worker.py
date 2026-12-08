"""The plan worker: finds plans that need a worker and runs them (spec agent-panel-code-mode, D1).

`POST /api/plans/{id}/run` only claims a plan; `scan()` runs it. `arp worker run` runs `scan()` every
`ARP_PLAN_WORKER_SECONDS` (`start_plan_worker` below), and `arp plan worker` runs the same loop on its own.
The plan lease keeps one worker per plan across both, so a plan left behind by a restart is picked up by the next scan.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from typing import Any

from arp.config import Settings, get_settings
from arp.db.session import require_dsn
from arp.orchestration import plan_spec
from arp.orchestration.plan_executor import PlanNotRunnable, ReviewedFn, run_plan
from arp.orchestration.plan_store import PlanStore

logger = logging.getLogger(__name__)
_running: set[asyncio.Task] = set()  # strong refs: the plan worker's task is never garbage-collected


def scan(store: PlanStore, steps: dict[str, Any], reviewed: ReviewedFn, *,
         run: Callable[..., Any] = run_plan) -> list[str]:
    """One pass: run every `running` plan nobody works on, and every `awaiting_review` plan whose waiting call
    `reviewed()` now accepts, each up to its next review gate or end. Returns the ids of the plans it ran.
    A plan in the retired script format is set `failed` instead, without waiting for a review.
    `run` is `run_plan` or a function that runs it elsewhere, as the API does so one long plan holds up no other."""
    advanced = []
    for plan_id, status in store.active():
        if not plan_spec.is_plan(store.get(plan_id)["script"]):  # a retired script: nothing to run or review
            store.set_status(plan_id, "failed", error=plan_spec.RETIRED)
            continue
        if status == "awaiting_review":
            waiting = [c for c in store.calls(plan_id) if c["status"] == "awaiting_review"]
            if waiting and not reviewed(waiting[0]):
                continue
        try:
            run(plan_id, store, steps, reviewed, return_at_gate=True, active_only=True)
        except PlanNotRunnable:
            continue  # another worker holds it, or it ended or was cancelled since the listing
        advanced.append(plan_id)
    return advanced


def plan_store() -> PlanStore:
    return PlanStore(require_dsn(get_settings()))


def build_runtime(settings: Settings):
    """The real step functions and review check; tests replace this."""
    from arp.db.runs import RunStore
    from arp.orchestration.plan_steps import build_reviewed, build_steps

    run_store = RunStore(require_dsn(settings), settings.runs_dir)
    return build_steps(settings, run_store), build_reviewed(run_store)


def start_plan_worker(settings: Settings) -> asyncio.Task:
    """Started by `arp worker run` when `plan_worker_seconds` is above 0; the caller cancels it on shutdown."""
    task = asyncio.create_task(plan_worker(settings))
    _running.add(task)
    task.add_done_callback(_done)
    return task


async def plan_worker(settings: Settings) -> None:
    """The worker process's plan worker: a scan every `plan_worker_seconds`. Each plan it picks up runs in its own thread, so a
    long plan never holds up a new one; the plan lease keeps two threads off the same plan."""
    store = plan_store()
    steps, reviewed = build_runtime(settings)
    while True:
        try:
            await asyncio.to_thread(scan, store, steps, reviewed, run=_in_thread)
        except Exception:  # noqa: BLE001 - a failed scan (database away) must not end the worker
            logger.exception("plan worker scan failed")
        await asyncio.sleep(settings.plan_worker_seconds)


def _in_thread(*args, **kwargs) -> None:
    def go():
        try:
            run_plan(*args, **kwargs)
        except PlanNotRunnable:
            pass  # another thread or process took it first
        except Exception:  # noqa: BLE001
            logger.exception("plan worker failed")

    threading.Thread(target=go, daemon=True).start()  # daemon: a restart drops it and the next scan resumes the plan


def _done(task: asyncio.Task) -> None:
    _running.discard(task)
    if not task.cancelled() and task.exception() is not None:
        logger.error("plan worker failed", exc_info=task.exception())
