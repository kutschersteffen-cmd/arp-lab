"""The agent register: every place where a model decides what happens next (spec agent-register D1).

`wire()` registers the entries (`arp.runtime.container`); readers call `agents()` when they run, never at import, so
`agents()` is empty until `wire()` has run.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

HumanGate = Literal["accept", "approve", "storyline_review"]


@dataclass(frozen=True)
class AgentSpec:
    id: str
    name: str
    summary: str
    routes: tuple[str, ...]  # "METHOD /path": the routes whose own handler makes one of this agent's model calls
    model_setting: str  # name of the `Settings` field that holds the model
    output_models: tuple[str, ...]  # class names of the structured outputs the model returns
    capabilities: tuple[str, ...]  # catalog ids, or the selectors `lane:sandbox`, `lane:plan`, `reads`
    human_gate: HumanGate | None  # where a person has to accept or approve the output


_AGENTS: dict[str, AgentSpec] = {}


def register_agents(*specs: AgentSpec) -> None:
    """Add agents; an id that is already registered raises `ValueError` naming it (nothing is added then)."""
    seen: set[str] = set()
    for spec in specs:
        if spec.id in _AGENTS or spec.id in seen:
            raise ValueError(f"agent already registered: {spec.id}")
        seen.add(spec.id)
    _AGENTS.update((spec.id, spec) for spec in specs)


def agents() -> list[AgentSpec]:
    return list(_AGENTS.values())
