"""The worker's `trace_retention` job: once a day it deletes the model calls (and their chunk rows) older than
`trace_retention_days` (spec argus-run-backend, slice 1)."""

from __future__ import annotations

import asyncio
import logging

from arp.config import Settings
from arp.db.trace_store import delete_expired_calls

logger = logging.getLogger(__name__)

ONE_DAY_SECONDS = 24 * 3600


async def trace_retention(settings: Settings, interval_seconds: float = ONE_DAY_SECONDS) -> None:
    while True:
        try:
            deleted = await asyncio.to_thread(delete_expired_calls, settings.trace_retention_days)
            if deleted:
                logger.info("trace retention deleted %d model calls", deleted)
        except Exception:  # noqa: BLE001 - a failed pass (database away) must not end the worker
            logger.exception("trace retention failed")
        await asyncio.sleep(interval_seconds)
