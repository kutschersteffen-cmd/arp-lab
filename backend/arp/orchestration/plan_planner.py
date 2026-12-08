"""The planner: one LLM call turns a research brief into plan steps (JSON, see plan_spec); one retry with the
checker's errors."""
from __future__ import annotations

import asyncio
import json
from typing import Any

from pydantic import BaseModel

from arp.config import get_settings
from arp.core.errors import ClientInputError
from arp.orchestration import plan_spec
from arp.orchestration.plan_api import steps
from arp.orchestration.plan_spec import MAX_STEPS, StepCheck
from arp.orchestration.plan_store import PlanNotReplannable, PlanStore
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMClient, LLMUsage


class PlanStepDraft(BaseModel):
    id: str
    kind: str
    args: dict[str, Any]


class PlanSteps(BaseModel):
    """No length, pattern or uniqueness rules here: plan_spec checks them, so its error lines reach the retry."""

    steps: list[PlanStepDraft]


class PlanRejected(ClientInputError):
    """Both attempts failed the checker; the message is the second attempt's errors."""


def step_schemas() -> str:
    """The steps and their args as JSON schemas, the way the planner sees them."""
    return "\n".join(f"- {kind}: {json.dumps(model.model_json_schema(), separators=(',', ':'))}"
                     for kind, model in steps().items())


SYSTEM = f"""You write plans for ARP, an investment research pipeline. A plan chains ARP's existing run types to
answer a research brief. It is JSON: {{"steps": [step, ...]}}, 1 to {MAX_STEPS} steps run in order. A step is
{{"id": "u", "kind": "universe_build", "args": {{...}}}}: id is a short name (lowercase letters, digits and
underscores, starting with a letter, unique), kind one of the step kinds below, args the kind's arguments.
An argument is a literal, or it reads an earlier step's result:
- {{"ref": "<id>.run_id"}} or {{"ref": "<id>.id"}}: that field of an earlier step's result; it may also stand as one
  element of a list argument;
- {{"companies_of": "<id>", "exposure": ["pure_play", "significant"], "included": true}}: the ids of that step's
  companies that match (exposure and included are optional); it must be the whole value of a list argument.
Never compute numbers: every number comes from a step.

Example, a universe, then discovery on it:
{{"steps": [{{"id": "u", "kind": "universe_build", "args": {{"taxonomy_id": "tax_x", "source": "eu.csv"}}}},
  {{"id": "d", "kind": "document_discovery", "args": {{"universe_run_id": {{"ref": "u.run_id"}}}}}}]}}

Step kinds, each with its args as a JSON schema:
{{schemas}}

Every step returns a result with: id (str), run_id (str or None), companies (a list; each company has id, name,
included (bool), exposure: one of "pure_play", "significant", "minor", "none").
universe_build starts every plan; pass its run_id on. Its source must be one of the saved universes' file names
listed below.
Return only the plan."""


def planner_context(taxonomies, universes=()) -> str:
    """What the planner may name: ratified taxonomies (universe_build),
    saved universes (universe_build source, by file name)."""
    tax = [f"- {t.taxonomy_id}: {t.theme.name}" for t in taxonomies if t.status == "ratified"]
    return ("Ratified taxonomies (universe_build taxonomy_id):\n" + ("\n".join(tax) or "- none") +
            "\n\nSaved universes (universe_build source):\n" + ("\n".join(f"- {u}" for u in universes)
                                                              or "- none saved yet"))


def _cost(usage: LLMUsage) -> float:
    return estimate_cost_usd(usage.model or get_settings().llm_model, usage)


def _text(out: PlanSteps) -> str:
    return plan_spec.dump([step.model_dump() for step in out.steps])


def _retry_prompt(base: str, previous: str, errors: list[str]) -> str:
    return f"{base}\n\nYour previous plan:\n{previous}\n\nIt was rejected:\n" + "\n".join(errors) + "\nFix every error."


async def draft_plan(brief: str, llm: LLMClient, store: PlanStore, context: str = "",
                     check: StepCheck | None = None, source_ask_id: str | None = None,
                     source_exploration_id: str | None = None) -> str:
    """Store the planner's steps as a draft plan and return its id. Raises PlanRejected."""
    system = SYSTEM.replace("{schemas}", step_schemas())
    base = f"Research brief:\n{brief}" + (f"\n\n{context}" if context else "")
    prompt = base
    errors: list[str] = []
    cost = 0.0  # every attempt's model call, stored on the plan once one is accepted
    for _ in range(2):
        out, usage = await llm.complete_structured(system=system, prompt=prompt, output_model=PlanSteps)
        cost += _cost(usage)
        try:  # checks the plan, then dry-runs it off the event loop
            return await asyncio.to_thread(store.create, brief, _text(out), check=check, planner_cost_usd=cost,
                                           source_ask_id=source_ask_id, source_exploration_id=source_exploration_id)
        except ValueError as exc:
            errors = str(exc).splitlines()
        prompt = _retry_prompt(base, _text(out), errors)
    raise PlanRejected("\n".join(errors))


def replan_prompt(plan: dict, calls: list[dict], context: str = "") -> str:
    """What the planner sees when it re-plans a failed plan: the brief, the failed plan and its error, and the
    finished steps (kept, their ids usable in refs)."""
    ids = {entry["seq"]: entry["id"] for entry in plan["dry_run"]}
    kept = "\n".join(
        f"- {ids[c['seq']]}: step {c['seq']} {c['kind']} {c['params']} run_id={c['run_id']} "
        f"companies={len((c['result'] or {}).get('companies') or [])}"
        for c in calls if c["status"] == "done") or "- none"
    return (f"Research brief:\n{plan['brief']}" + (f"\n\n{context}" if context else "") +
            f"\n\nThis plan failed:\n{plan['script']}\n\nError:\n{plan['error'] or ''}\n\n"
            "Finished steps (they are kept and never run again):\n" + kept +
            "\n\nWrite only the steps for the remaining work: do not repeat the finished steps, and do not reuse "
            "their ids. Read their results with refs to their ids (e.g. {\"ref\": \"<id>.run_id\"}).")


async def replan_plan(plan_id: str, llm: LLMClient, store: PlanStore, context: str = "",
                      user: str | None = None, check: StepCheck | None = None) -> None:
    """Have the planner write the remaining work of a failed plan; the plan becomes a draft at the next version.
    Raises RetiredPlanFormat for a plan from before declarative plans and PlanNotReplannable unless the plan is
    failed (both before any model call), PlanRejected after two rejected plans (the plan is left unchanged)."""
    plan = store.get(plan_id)
    plan_spec.require_plan(plan["script"])
    if plan["status"] != "failed":
        raise PlanNotReplannable("only a failed plan can be re-planned")
    system = SYSTEM.replace("{schemas}", step_schemas())
    base = replan_prompt(plan, store.calls(plan_id), context)
    prompt = base
    errors: list[str] = []
    for _ in range(2):
        out, usage = await llm.complete_structured(system=system, prompt=prompt, output_model=PlanSteps)
        await asyncio.to_thread(store.add_planner_cost, plan_id, _cost(usage))
        try:  # checks the whole plan (kept steps first), then dry-runs it, off the event loop
            return await asyncio.to_thread(store.replan, plan_id, _text(out), user, check)
        except ValueError as exc:
            errors = str(exc).splitlines()
        prompt = _retry_prompt(base, _text(out), errors)
    raise PlanRejected("\n".join(errors))
