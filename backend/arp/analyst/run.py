"""Runs a confirmed brief through the fixed step order under a time and a cost budget (spec analyst-agent-lab, AC-9..12).

A step is `async (package, llm) -> None` that fills its part of the package. The runner owns the order, the clock and the
money: it starts no step once either budget is used up, cuts a step that outlives the time budget, and counts the model
calls and cost of each step through the client it hands over. What each step does lives in `steps.py`.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from arp.analyst.models import AnalystPackage, TraceStep
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMClient

STEP_NAMES = ("theme_resolve", "universe", "fill_gaps", "rating", "check", "deck")

Step = Callable[[AnalystPackage, LLMClient], Awaitable[None]]


class StopRun(Exception):
    """A step ends the run early: `reason` becomes the package's `partial_reason`, `open_point` is shown to the person."""

    def __init__(self, reason: str, open_point: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.open_point = open_point


@dataclass
class Meter:
    calls: int = 0
    cost_usd: float = 0.0


class MeteredLLM:
    """The client steps get: counts calls and their list-price cost, and refuses a call once the cost budget is spent."""

    def __init__(self, inner: LLMClient, meter: Meter, cost_budget_usd: float) -> None:
        self._inner, self._meter, self._cost_budget_usd = inner, meter, cost_budget_usd

    async def complete_structured(self, **kwargs):
        if self._meter.cost_usd >= self._cost_budget_usd:
            raise StopRun("cost_budget")
        result, usage = await self._inner.complete_structured(**kwargs)
        self._meter.calls += 1
        self._meter.cost_usd += estimate_cost_usd(usage.model, usage)
        return result, usage


async def run_package(
    package: AnalystPackage, steps: Mapping[str, Step], llm: LLMClient, save: Callable[[AnalystPackage], None]
) -> AnalystPackage:
    """Runs the steps in `STEP_NAMES` order on `package`, calling `save` after each; returns it with its final status.

    A name missing from `steps` is recorded as `skipped` and the run ends `partial` ("not_wired"). The first reason to stop
    wins (and ends the run): `time_budget`, `cost_budget`, what a step raised through `StopRun` (such as `cold_theme`) or `error:<step>`.
    """
    budget, unwired = package.budget, False
    meter = Meter(calls=package.brief.prep_calls, cost_usd=package.brief.prep_cost_usd)  # what the brief already spent
    metered = MeteredLLM(llm, meter, budget.cost_budget_usd)
    started = time.monotonic()
    for name in STEP_NAMES:
        remaining = budget.time_budget_s - (time.monotonic() - started)
        if remaining <= 0:
            _stop(package, "time_budget")
        elif meter.cost_usd >= budget.cost_budget_usd:
            _stop(package, "cost_budget")
        elif name not in steps:
            package.trace.steps.append(TraceStep(name=name, status="skipped", seconds=0.0, model_calls=0, cost_usd=0.0))
            unwired = True
            continue
        else:
            await _run_step(package, name, steps[name], metered, meter, remaining)
        save(package)
        if package.partial_reason:
            break
    if unwired:
        _stop(package, "not_wired")
    package.trace.seconds = round(time.monotonic() - started, 3)
    package.trace.cost_usd = round(meter.cost_usd, 6)
    package.status = _final_status(package)
    save(package)
    return package


async def _run_step(package: AnalystPackage, name: str, step: Step, llm: LLMClient, meter: Meter, remaining: float) -> None:
    calls, cost, began = meter.calls, meter.cost_usd, time.monotonic()
    status = "done"
    limit = asyncio.timeout(remaining)
    try:
        async with limit:
            await step(package, llm)
    except TimeoutError as exc:
        if limit.expired():
            status = "time_budget"
            _stop(package, status)
        else:  # a timeout the step raised itself (a slow service) is an error, not the run's budget
            status = _fail(package, name, exc)
    except StopRun as stop:
        status = stop.reason
        _stop(package, stop.reason)
        if stop.open_point:
            package.open_points.append(stop.open_point)
    except Exception as exc:  # one broken step ends this run as `failed`; the API process and other runs go on
        status = _fail(package, name, exc)
    package.trace.steps.append(TraceStep(
        name=name, status=status, seconds=round(time.monotonic() - began, 3),
        model_calls=meter.calls - calls, cost_usd=round(meter.cost_usd - cost, 6)))


def _fail(package: AnalystPackage, name: str, exc: Exception) -> str:
    package.open_points.append(f"Schritt {name} fehlgeschlagen: {str(exc) or type(exc).__name__}")
    _stop(package, f"error:{name}")
    return "error"


def _stop(package: AnalystPackage, reason: str) -> None:
    package.partial_reason = package.partial_reason or reason


def _final_status(package: AnalystPackage) -> str:
    if package.partial_reason is None:
        return "complete"
    return "failed" if package.partial_reason.startswith("error:") else "partial"
