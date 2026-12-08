"""Gathering for Present decks (spec presentation-agent, slice 1): sources, Board blocks and read calls into one request."""
from __future__ import annotations

import pytest

from arp.agent import sandbox
from arp.agent.presentation.gather import GatherPlan, PresentationIn, brief_title, gather
from arp.agent.presentation.sources import Source
from arp.core.auth import Principal
from arp.schemas.reporting import OutputFormat

ALICE = Principal(user_id="alice", name="alice", role="analyst")


def _plan(*reads) -> GatherPlan:
    return GatherPlan.model_validate({"reads": [{"capability_id": c, "args": a} for c, a in reads]})


@pytest.fixture
def fake_reads(monkeypatch):
    calls = []

    async def fake(capability_id, args, principal):
        calls.append(capability_id)
        return {"rows": [{"a": 1}]} if capability_id == "query_operations" else {"value": 1.0}

    monkeypatch.setattr(sandbox, "call_capability", fake)
    return calls


async def test_only_the_first_four_allowed_reads_run(fake_llm, fake_reads):  # AC-4b
    ops, agg = {"target": "issues"}, {"metric_id": "m"}
    plan = _plan(*[("query_operations", ops)] * 3, *[("aggregate_holdings", agg)] * 3)
    request, _ = await gather(PresentationIn(prompt="x"), None, fake_llm({"GatherPlan": [plan]}), ALICE)
    assert fake_reads == ["query_operations"] * 3 + ["aggregate_holdings"]
    assert [(d.dataset_id, len(d.rows)) for d in request.datasets] == [(f"query_operations_{n}", 1) for n in (1, 2, 3)]
    assert "Source: aggregate_holdings 1" in request.qualitative_notes.splitlines()


async def test_heavy_capabilities_are_never_run(fake_llm, fake_reads):  # AC-5
    plan = _plan(("universe_build", {}), ("extraction", {}), ("portfolio_exposure", {"question": "q"}))
    request, _ = await gather(PresentationIn(prompt="x"), None, fake_llm({"GatherPlan": [plan]}), ALICE)
    assert fake_reads == [] and request.datasets == [] and request.qualitative_notes == ""


async def test_request_shape_from_the_brief(fake_llm):  # AC-1b
    body = PresentationIn(prompt="Q3 climate update\nmore detail", theme="dark", profile="executive", max_slides=5)
    request, _ = await gather(body, None, fake_llm({"GatherPlan": [GatherPlan()]}), ALICE)
    assert request.title == "Q3 climate update" and request.goal == body.prompt
    assert request.layout.output_format == OutputFormat.HOUSE_DECK and request.layout.theme == "dark"
    assert (request.deck.profile, request.deck.max_slides, request.deck.purpose) == ("executive", 5, "recommendation")


def test_title_is_the_first_line_cut_to_80_characters():
    assert brief_title("a" * 100 + "\nb") == "a" * 80


async def test_board_blocks_in_position_order(fake_llm):  # AC-4c
    blocks = [
        {"id": "b1", "kind": "table", "source": {"columns": ["n", "v"], "rows": [["A", 10], ["B", 20]]}},
        {"id": "b2", "kind": "note", "source": "Scope 1 fell"},
        {"id": "b3", "kind": "table", "source": {"columns": ["n"], "live": "/runs/x"}},
        {"id": "b4", "kind": "chart", "source": {"data": {"values": [{"x": 1}]}}},
        {"id": "b5", "kind": "flow", "source": {"steps": ["a"]}},
    ]
    source = Source("exploration", "e1", result={"rows": [{"k": "v"}]}, blocks=blocks)
    request, _ = await gather(PresentationIn(prompt="x"), source, fake_llm({"GatherPlan": [GatherPlan()]}), ALICE)
    by_id = {d.dataset_id: d for d in request.datasets}
    assert list(by_id) == ["exploration_e1", "board_b1", "board_b4"]
    assert by_id["board_b1"].name == "board_b1" and by_id["board_b1"].rows == [{"n": "A", "v": 10}, {"n": "B", "v": 20}]
    lines = request.qualitative_notes.splitlines()
    assert "Source: board b2" in lines and "Scope 1 fell" in lines
    assert "Source: board b3 (live table, not imported)" in lines
    assert 'Source: board b5' in lines and '{"steps": ["a"]}' in lines


async def test_exploration_result_without_rows_is_text(fake_llm):
    source = Source("exploration", "e1", result={"answer": 3})
    request, _ = await gather(PresentationIn(prompt="x"), source, fake_llm({"GatherPlan": [GatherPlan()]}), ALICE)
    assert request.datasets == [] and request.qualitative_notes == 'Source: exploration e1\n{"answer": 3}'


async def test_ask_answer_and_plan_runs(fake_llm):  # AC-4d, AC-4e
    llm = fake_llm({"GatherPlan": [GatherPlan(), GatherPlan()]})
    ask, _ = await gather(PresentationIn(prompt="x"), Source("ask", "a1", answer="Scope 1 fell 12%"), llm, ALICE)
    assert ask.qualitative_notes == "Source: ask a1\nScope 1 fell 12%"
    plan, _ = await gather(PresentationIn(prompt="x", run_refs=[{"kind": "run", "ref_id": "run_1"}]),
                           Source("plan", "pl_1", run_ids=["run_1", "run_2"]), llm, ALICE)
    assert [r.ref_id for r in plan.run_refs] == ["run_1", "run_2"]
