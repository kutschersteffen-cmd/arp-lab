"""Where slices D (rating), E (claim check) and F (deck) plug into the run (spec analyst-agent-lab).

Each slice registers its function from `wire()`; until then the run records that step as `skipped` ("not_wired").
A port may be sync or async and may declare an `llm` parameter to get the metered client (see `call_port`).
"""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from arp.platform.llm.base import LLMClient


@dataclass
class Ports:
    rate: Callable[..., Any] | None = None  # (brief, universe) -> Rating
    check: Callable[..., Any] | None = None  # (claims) -> list[ClaimVerdict]
    deck: Callable[..., Any] | None = None  # (package) -> report id


PORTS = Ports()


def register_ports(*, rate: Callable | None = None, check: Callable | None = None, deck: Callable | None = None) -> None:
    for name, fn in (("rate", rate), ("check", check), ("deck", deck)):
        if fn is not None:
            setattr(PORTS, name, fn)


async def call_port(fn: Callable[..., Any], *args: Any, llm: LLMClient) -> Any:
    """Calls a port: `llm` (the metered client) is passed only if the function declares it, a sync function runs in a
    thread so the event loop stays free and the run's time budget can cut in, an async one is awaited.

    Model calls count against the cost budget only if they go through that `llm`; a port that builds its own client is
    not metered, so a port that calls a model must declare `llm`."""
    kwargs = {"llm": llm} if "llm" in inspect.signature(fn).parameters else {}
    if inspect.iscoroutinefunction(fn):
        return await fn(*args, **kwargs)
    result = await asyncio.to_thread(fn, *args, **kwargs)
    return await result if inspect.isawaitable(result) else result
