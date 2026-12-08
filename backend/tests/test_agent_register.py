"""The agent register (spec agent-register: AC-9 to AC-12, AC-15)."""
from __future__ import annotations

import importlib
import re
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.platform.agent import agents as reg
from arp.platform.agent import catalog as cat
from arp.runtime import container
from arp.runtime.container import wire
from arp.runtime.platform_agents import PLATFORM_AGENTS

BACKEND = Path(__file__).resolve().parents[1]

HOME = {"AskRouting": "arp.ask", "TurnRouting": "arp.agent.router", "PythonExplorationCode": "arp.agent.explorations",
        "MiniApp": "arp.agent.explorations", "QuantTurnAction": "arp.agent.quant_loop",
        "PlanSteps": "arp.orchestration.plan_planner", "GatherPlan": "arp.agent.presentation.gather",
        "Storyline": "arp.schemas.reporting", "DeskSubQuestions": "arp.research_desk.check",
        "DeskAnswer": "arp.research_desk.check", "AnalystBrief": "arp.analyst.models", "AnalystPackage": "arp.analyst.models"}
CODE = {"ask_arp": ["arp/api/routers/ask.py"], "turn_router": ["arp/api/routers/agent.py"],
        "explore": ["arp/agent/explorations.py"], "quant_loop": ["arp/agent/quant_loop.py"],
        "plan_drafter": ["arp/orchestration/plan_planner.py"],
        "present": ["arp/agent/presentation/gather.py", "arp/reporting/storyline.py"],
        "research_desk": ["arp/research_desk/turn.py"], "analyst": ["arp/api/routers/analyst_runs.py"]}


def _spec(id: str) -> reg.AgentSpec:
    return reg.AgentSpec(id, id, "s", ("GET /x",), "llm_model", ("M",), (), None)


@pytest.fixture
def empty(monkeypatch):
    monkeypatch.setattr(reg, "_AGENTS", {})
    monkeypatch.setattr(cat, "_CATALOG", {})
    monkeypatch.setattr(container, "_capabilities_registered", False)


def test_a_viewer_can_list_the_agents():  # AC-9
    wire()
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="v", role="viewer")
    try:
        assert TestClient(app).get("/api/agents").status_code == 200
    finally:
        app.dependency_overrides.pop(current_user)


def test_registering_a_known_id_raises_and_adds_none(empty):  # AC-10
    reg.register_agents(_spec("explore"))
    with pytest.raises(ValueError, match="^agent already registered: explore$"):
        reg.register_agents(_spec("explore"), _spec("x"))
    assert [a.id for a in reg.agents()] == ["explore"]


def test_an_unknown_capability_stops_wire_before_anything_is_registered(empty, monkeypatch):  # AC-11
    monkeypatch.setattr(container, "PLATFORM_CAPABILITIES",
                        tuple(c for c in container.PLATFORM_CAPABILITIES if c.id != "query_facts"))
    with pytest.raises(ValueError, match="^agent present: unknown capability query_facts$"):
        wire()
    assert reg.agents() == [] and cat.catalog() == []


def test_a_mistyped_selector_stops_wire(empty, monkeypatch):
    typo = replace(PLATFORM_AGENTS[1], capabilities=("lane:sandbx",))
    monkeypatch.setattr(container, "PLATFORM_AGENTS", (PLATFORM_AGENTS[0], typo))
    with pytest.raises(ValueError, match="^agent explore: unknown capability lane:sandbx$"):
        wire()
    assert reg.agents() == [] and cat.catalog() == []


def test_wire_twice_registers_each_agent_once(empty):  # AC-15
    wire()
    wire()
    assert [a.id for a in reg.agents()] == [a.id for a in PLATFORM_AGENTS] and len(reg.agents()) == 8


def test_every_output_model_exists_and_is_named_in_the_agents_code():  # AC-12
    for agent in PLATFORM_AGENTS:
        source = "\n".join((BACKEND / path).read_text() for path in CODE[agent.id])
        for name in agent.output_models:
            model = getattr(importlib.import_module(HOME[name]), name)
            assert isinstance(model, type) and issubclass(model, BaseModel), name
            assert re.search(rf"\b{name}\b", source), f"{agent.id}: {name} not in {CODE[agent.id]}"
