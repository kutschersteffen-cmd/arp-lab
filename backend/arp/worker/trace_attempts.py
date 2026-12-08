"""The worker's attempt check: every minute, an attempt that still says `running` while no worker holds its run's lease
is marked `interrupted` (spec argus-run-backend, slice 2). A resume does the same for the attempt it follows."""

from __future__ import annotations

import asyncio
import logging

from arp.db import trace_store
from arp.job_runtime.jobs import run_alive
from arp.storage.run_store import RunStore

logger = logging.getLogger(__name__)

ONE_MINUTE_SECONDS = 60


def interrupt_dead_attempts(run_store: RunStore) -> int:
    """Marks the attempts of runs nobody is running `interrupted`; returns how many."""
    dead = [(run_id, attempt_no) for run_id, attempt_no in trace_store.running_attempts()
            if not run_alive(run_store, run_id)]
    for run_id, attempt_no in dead:
        trace_store.interrupt_attempt(run_id, attempt_no)
    return len(dead)


async def trace_attempts(run_store: RunStore, interval_seconds: float = ONE_MINUTE_SECONDS) -> None:
    while True:
        try:
            if interrupted := await asyncio.to_thread(interrupt_dead_attempts, run_store):
                logger.info("marked %d attempts of stopped runs as interrupted", interrupted)
        except Exception:  # noqa: BLE001 - a failed pass (database away) must not end the worker
            logger.exception("attempt check failed")
        await asyncio.sleep(interval_seconds)
