"""Plan JSON for tests (spec declarative-plans D1): `plan(universe(), step("e", "extraction", ...))`."""
from __future__ import annotations

from typing import Any

from arp.orchestration.plan_spec import dump


def step(id: str, kind: str, **args: Any) -> dict:
    return {"id": id, "kind": kind, "args": args}


def universe(id: str = "u", taxonomy_id: str = "t", source: str = "u.csv") -> dict:
    return step(id, "universe_build", taxonomy_id=taxonomy_id, source=source)


def ref(id: str, field: str = "run_id") -> dict:
    return {"ref": f"{id}.{field}"}


def plan(*steps: dict) -> str:
    return dump(list(steps))


def planned(*steps: dict):
    """What the planner model answers: the `PlanSteps` output of `fake_llm({"PlanSteps": [...]})`."""
    from arp.orchestration.plan_planner import PlanSteps

    return PlanSteps(steps=list(steps))
