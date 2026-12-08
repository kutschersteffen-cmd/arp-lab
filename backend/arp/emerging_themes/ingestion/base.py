from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from datetime import datetime
from weakref import WeakKeyDictionary

import httpx

from arp.schemas.emerging_themes import RawMention

RETRY_DELAYS_SECONDS: tuple[float, ...] = (1.0, 2.0)

_SEC_MIN_INTERVAL_SECONDS = 0.1
_sec_last_start: float = 0.0
_sec_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()


def _is_sec_host(url: str) -> bool:
    host = (httpx.URL(url).host or "").lower()
    return host == "sec.gov" or host.endswith(".sec.gov")


async def _sleep_at_least(seconds: float) -> None:
    if seconds <= 0:
        return
    deadline = time.monotonic() + seconds
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        await asyncio.sleep(remaining)


async def _wait_for_sec_slot() -> None:
    global _sec_last_start
    loop = asyncio.get_running_loop()
    lock = _sec_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _sec_locks[loop] = lock
    async with lock:
        while True:
            wait = _sec_last_start + _SEC_MIN_INTERVAL_SECONDS - time.monotonic()
            if wait <= 0:
                break
            await asyncio.sleep(wait)
        _sec_last_start = time.monotonic()


async def get_with_retries(
    client: httpx.AsyncClient, url: str, *, params: dict[str, str] | None = None
) -> httpx.Response:
    """HTTP GET with up to 3 attempts on transport errors, 429, and 5xx, plus process-wide SEC rate limiting."""
    delays = RETRY_DELAYS_SECONDS
    for attempt in range(len(delays) + 1):
        if _is_sec_host(url):
            await _wait_for_sec_slot()
        try:
            resp = await client.get(url, params=params)
        except httpx.TransportError:
            if attempt < len(delays):
                await _sleep_at_least(delays[attempt])
                continue
            raise
        if (resp.status_code == 429 or 500 <= resp.status_code <= 599) and attempt < len(delays):
            await _sleep_at_least(delays[attempt])
            continue
        resp.raise_for_status()
        return resp


class MentionSource(ABC):
    """A universe-wide, keyword/firehose-driven source of raw mentions.

    Deliberately not shaped like `portfolio/news/mock_source.py`'s
    `fetch(company, since)`, which assumes the caller already knows which
    company to ask about. These sources are the opposite -- EDGAR
    full-text search, GDELT, and regulatory RSS all return whatever
    matches a query or feed across the whole market, with company
    identity resolved *after* ingestion (see
    `emerging_themes/entity_resolution.py`), not supplied up front.
    """

    name: str = "base"
    failed_requests: int = 0

    @abstractmethod
    async def fetch(self, since: datetime) -> list[RawMention]:
        raise NotImplementedError

