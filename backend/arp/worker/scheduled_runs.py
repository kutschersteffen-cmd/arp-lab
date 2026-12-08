"""The worker's `scheduled_runs` job: every minute it starts the Argus runs whose schedule is due (spec
argus-run-backend, slice 5)."""

from __future__ import annotations

import asyncio
import logging

from arp.argus.scheduled_runs import run_due
from arp.argus.scheduled_start import start_scheduled_run
from arp.config import Settings
from arp.storage.factories import get_run_store

logger = logging.getLogger(__name__)


def _tick(settings: Settings) -> None:
    run_store = get_run_store()
    run_due(run_store, lambda req, row: start_scheduled_run(req, row, settings, run_store))


async def scheduled_runs(settings: Settings, interval_seconds: float = 60) -> None:
    while True:
        try:
            _tick(settings)  # on the loop thread: launching a run creates its task here
        except Exception:  # noqa: BLE001 - a failed tick (database away) must not end the worker
            logger.exception("scheduled runs tick failed")
        await asyncio.sleep(interval_seconds)
