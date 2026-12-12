"""POST /api/agent/turns: one question with context, routed to a typed read, code, the Research Desk, a plan or an edit
(spec agent-turn-router). The routing model is scripted; the reads run against the empty test database."""
from __future__ import annotations

import json
import uuid
from dataclasses import replace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.agent.explorations import ExplorationStore
from arp.agent.router import TurnRouting, TurnStore, system_prompt
from arp.agent.skills import skills
from arp.analyst.brief import BriefStore
from arp.api.auth import Principal, authorize, current_user
from arp.api.deps import get_llm_client, settings_dep
from arp.api.main import app as main_app
from arp.api.routers import agent, plans
from arp.config import Settings
from arp.db.engine import get_engine
from arp.db.models import AppDocument
from arp.orchestration.plan_store import PlanStore
from arp.platform.agent import catalog as cat
from arp.platform.semantic import query_engine as qe
from tests.analyst_fixtures import QUESTION, seed_catalog
from tests.plan_fixtures import planned, ref, step, universe
from tests.test_agent_explorations_pg import sandbox_service, standins  # noqa: F401  (fixtures)

FACTS = {"field_ids": ["scope1_emissions"]}


def routing(route="read", capability=None, args=None, standalone="s") -> TurnRouting:
    return TurnRouting(route=route, capability=capability, args=args, standalone_question=standalone, reason="r")


class ScriptedRouter:
    """Answers TurnRouting from a queue and PlanSteps from `plans`; keeps every routing call's system and prompt."""

    def __init__(self) -> None:
        self.routings: list[TurnRouting] = []
        self.plans: list = []
        self.calls: list[tuple[str, str]] = []

    async def complete_structured(self, *, system, prompt, output_model, **_kw):
        from arp.platform.llm.base import LLMUsage

        if output_model is TurnRouting:
            self.calls.append((system, prompt))
            if not self.routings:
                raise RuntimeError("no routing scripted")
            return self.routings.pop(0), LLMUsage(input_tokens=1, output_tokens=1, provider="fake")
        return self.plans.pop(0), LLMUsage(input_tokens=1, output_tokens=1, provider="fake")


@pytest.fixture
def llm():
    return ScriptedRouter()


@pytest.fixture
def client(pg, standins, llm, monkeypatch):  # noqa: F811
    settings = Settings(standins_dir=standins, anthropic_api_key=None, gemini_api_key=None, sandbox_url="http://sandbox.test")
    monkeypatch.setattr(plans, "_context", lambda: "")
    monkeypatch.setattr(plans, "_check_sources", lambda steps: [])
    app = FastAPI()
    app.include_router(agent.router)
    app.dependency_overrides[agent.exploration_store] = lambda: ExplorationStore(pg)
    app.dependency_overrides[agent.turn_store] = lambda: TurnStore(pg)
    app.dependency_overrides[agent.plan_store] = lambda: PlanStore(pg)
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[get_llm_client] = lambda: llm
    app.dependency_overrides[current_user] = lambda: Principal(user_id="alice", name="alice", role="analyst")
    return TestClient(app)


def ask(client, question="q", context=None, **extra):
    return client.post("/api/agent/turns", json={"question": question, "context": context or {"workspace": "home"}, **extra})


def test_a_read_returns_what_the_typed_endpoint_returns(client, llm):
    llm.routings = [routing(capability="query_facts", args=FACTS)]
    turn = ask(client, "scope 1?").json()
    assert (turn["route"], turn["capability"], turn["status"], turn["error"]) == ("read", "query_facts", "done", None)
    assert turn["thread_id"] == turn["turn_id"]
    expected = qe.query_facts(qe.QueryFactsRequest(**FACTS), Principal(user_id="alice", name="alice", role="analyst"))
    assert turn["result"] == expected.model_dump(mode="json")


def test_the_context_company_and_the_trust_floor_fill_the_arguments(client, llm, monkeypatch):
    seen = []
    facts = next(c for c in cat.catalog() if c.id == "query_facts")
    monkeypatch.setitem(cat._CATALOG, "query_facts", replace(facts, handler=lambda req, who: seen.append(req.model_dump()) or {}))
    llm.routings = [routing(capability="query_facts", args=FACTS), routing(capability="query_facts", args={**FACTS, "company_ids": ["X"]})]
    ask(client, context={"workspace": "argus", "company_id": "C1"}, trust_floor="published")
    ask(client, context={"workspace": "argus", "company_id": "C1"})
    assert [(s["company_ids"], s["trust_floor"]) for s in seen] == [(["C1"], "published"), (["X"], "accepted")]


@pytest.mark.parametrize("capability, error", [
    ("universe_build", "universe_build is not a read capability"),
    (None, "None is not a read capability"),
    ("nope", "nope is not a read capability"),
])
def test_only_read_capabilities_run(client, llm, capability, error):
    llm.routings = [routing(capability=capability, args={})]
    turn = ask(client).json()
    assert (turn["status"], turn["error"], turn["result"]) == ("failed", error, None)


def test_invalid_arguments_name_the_first_field(client, llm):
    llm.routings = [routing(capability="aggregate_holdings", args={})]
    turn = ask(client).json()
    assert turn["status"] == "failed"
    assert turn["error"].startswith("aggregate_holdings: metric_id:")


def test_a_refused_read_fails_with_the_endpoints_detail(client, llm):
    llm.routings = [routing(capability="aggregate_holdings", args={"portfolio_ids": ["p"], "metric_id": "no_such_metric"})]
    turn = ask(client).json()
    assert turn["status"] == "failed" and turn["error"]


def test_a_transition_plan_read_without_a_plan_says_so(client, llm):
    token = uuid.uuid4().hex
    llm.routings = [routing(capability="query_transition_plan", args={"company": f"zzz-{token}"})]
    turn = ask(client).json()
    assert turn["result"] == {"answer_text": f"No completed transition plan assessment includes zzz-{token}."}


def test_the_transition_plan_handler_returns_the_card_and_the_sentence(monkeypatch):  # AC-10
    from arp.ask import TransitionPlanCard
    from arp.platform.agent.catalog import catalog
    from arp.runtime.container import wire
    from arp.runtime.platform_capabilities import TransitionPlanQuery
    from arp.storage import factories

    wire()
    card = TransitionPlanCard.model_construct(company="Acme", run_id="r1")
    monkeypatch.setattr(factories, "get_run_store", lambda: "store")
    monkeypatch.setattr("arp.ask.newest_transition_plan",
                        lambda store, who, company: (card, f"{company}: newest transition plan assessment from x ({store})."))
    handler = next(c for c in catalog() if c.id == "query_transition_plan").handler
    got = handler(TransitionPlanQuery(company="Acme"), Principal(user_id="a", name="a", role="analyst"))
    assert (got["company"], got["run_id"]) == ("Acme", "r1")
    assert got["answer_text"].startswith("Acme: newest transition plan assessment")


def test_a_code_route_runs_the_standalone_question(client, llm, standins, sandbox_service):  # noqa: F811
    (standins / "explore.json").write_text(json.dumps({"s": [{"code": 'RESULT = {"n": 1}'}]}))
    sandbox_service["reply"] = lambda body: {"status": "done", "result": {"n": 1}, "error": None}
    llm.routings = [routing("code")]
    turn = ask(client, "how many?").json()
    assert (turn["route"], turn["capability"], turn["status"], turn["result"]) == ("code", None, "done", {"n": 1})
    assert client.get(f"/api/agent/explorations/{turn['exploration_id']}").json()["result"] == {"n": 1}


def test_a_code_route_without_code_fails_the_turn(client, llm, standins):  # noqa: F811
    (standins / "explore.json").write_text("{}")
    llm.routings = [routing("code")]
    turn = ask(client).json()
    assert turn["status"] == "failed" and turn["exploration_id"] is None
    assert turn["error"].startswith("no code was written for this question:")


def test_documents_needs_a_company_and_an_unknown_one_fails_with_the_desks_detail(client, llm):
    llm.routings = [routing("documents"), routing("documents")]
    assert ask(client).json()["error"] == "documents needs context.company_id"
    turn = ask(client, context={"workspace": "argus", "company_id": "NoSuchCo"}).json()
    assert (turn["status"], turn["error"], turn["desk_turn_id"]) == ("failed", "Unknown company: NoSuchCo", None)


def test_a_plan_route_stores_a_draft_and_a_rejected_plan_fails(client, llm, pg):
    llm.routings = [routing("plan"), routing("plan")]
    llm.plans = [planned(universe())] + [planned(step("x", "no_such_kind"))] * 3
    ok = ask(client).json()
    assert ok["status"] == "draft" and PlanStore(pg).get(ok["plan_id"])["status"] == "draft"
    bad = ask(client).json()
    assert (bad["status"], bad["plan_id"]) == ("failed", None) and bad["error"]


def test_edit_needs_a_document_and_an_unknown_one_fails_with_refines_detail(client, llm):
    llm.routings = [routing("edit"), routing("edit")]
    assert ask(client).json()["error"] == "edit needs context.document"
    turn = ask(client, context={"workspace": "home", "document": {"kind": "deck", "id": "nope"}}).json()
    assert (turn["status"], turn["error"], turn["refine_turn_id"]) == ("failed", "Report not found", None)


def test_the_edit_route_is_offered_only_with_a_document(client, llm):
    llm.routings = [routing("code")] * 2
    ask(client)
    ask(client, context={"workspace": "home", "document": {"kind": "deck", "id": "d"}})
    first, second = (system.splitlines() for system, _ in llm.calls)
    assert "Routes: read, code, documents, plan, analyst" in first and "Routes: read, code, documents, plan, analyst, edit" not in first
    assert "Routes: read, code, documents, plan, analyst, edit" in second


def test_the_prompt_lists_read_capabilities_and_the_context(client, llm):
    llm.routings = [routing("code")]
    ask(client, "qR", context={"workspace": "argus", "company_id": "C-R"})
    [(system, prompt)] = llm.calls
    lines = system.splitlines()
    assert any(line.startswith("query_facts: ") for line in lines)
    assert any(line.startswith("query_transition_plan: ") for line in lines)
    assert not any(line.startswith("universe_build: ") for line in lines)
    assert "qR" in prompt and '"company_id": "C-R"' in prompt


def test_turns_are_stored_per_user_and_threads_carry_the_last_five(client, llm):
    llm.routings = [routing("code", standalone=f"s{i}") for i in range(1, 8)]
    first = ask(client, "q1 R").json()
    for i in range(2, 7):
        ask(client, f"q{i} R", thread_id=first["thread_id"])
    seventh = ask(client, "q7 R", thread_id=first["thread_id"]).json()
    assert seventh["thread_id"] == first["thread_id"]
    prompt = llm.calls[-1][1]
    assert all(f"Q: q{i} R ->" in prompt for i in range(2, 7)) and "Q: q1 R ->" not in prompt
    assert client.get(f"/api/agent/turns/{first['turn_id']}").json() == first


def test_another_user_sees_neither_the_turn_nor_the_thread(client, llm):
    llm.routings = [routing("code")]
    turn = ask(client).json()
    client.app.dependency_overrides[current_user] = lambda: Principal(user_id="bob", name="bob", role="analyst")
    assert client.get(f"/api/agent/turns/{turn['turn_id']}").json() == {"detail": "turn not found"}
    assert ask(client, thread_id=turn["thread_id"]).json() == {"detail": "thread not found"}
    assert ask(client, thread_id=str(uuid.uuid4())).status_code == 404
    assert client.get(f"/api/agent/turns/{uuid.uuid4()}").status_code == 404


def test_a_failing_routing_model_is_502_and_stores_nothing(client, llm, pg):
    turn = ask(client)
    assert (turn.status_code, turn.json()) == (502, {"detail": "router model failed"})
    with Session(get_engine(pg)) as s:
        assert s.scalar(select(func.count()).select_from(AppDocument).where(AppDocument.namespace.in_(["agent_turn", "agent_thread"]))) == 0


@pytest.mark.parametrize("body", [
    {"question": "x" * 1001, "context": {"workspace": "home"}},
    {"question": "q", "context": {"workspace": "x"}},
    {"question": "q", "context": {"workspace": "home"}, "trust_floor": "x"},
    {"question": "q", "context": {"workspace": "home"}, "foo": 1},
])
def test_bad_bodies_are_422(client, body):
    assert client.post("/api/agent/turns", json=body).status_code == 422


def test_a_viewer_is_refused_before_any_routing(pg, llm):
    main_app.dependency_overrides.pop(authorize, None)
    main_app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="v", role="viewer")
    main_app.dependency_overrides[get_llm_client] = lambda: llm
    try:
        res = TestClient(main_app).post("/api/agent/turns", json={"question": "q", "context": {"workspace": "home"}})
    finally:
        for dep in (current_user, get_llm_client):
            main_app.dependency_overrides.pop(dep, None)
    assert res.status_code == 403 and llm.calls == []


# --- Skills (spec agent-skills) ----------------------------------------------------------------------------------------

DISCOVERY = planned(universe(), step("d", "document_discovery", universe_run_id=ref("u")))


def test_the_skills_endpoint_lists_them_sorted_for_any_role(client):  # AC-1..3
    body = client.get("/api/agent/skills").json()
    assert [s["id"] for s in body] == ["disclosure-pipeline", "engagement-dossier", "theme-deep-dive"]
    dossier = body[1]
    assert dossier["routes"] == ["read", "documents"]
    assert dossier["capabilities"] == ["query_stewardship", "query_facts", "query_transition_plan", "resolve_entities"]
    assert set(dossier) == {"id", "description", "routes", "capabilities"}


def test_an_unknown_skill_is_404_before_any_routing(client, llm):  # AC-4
    res = ask(client, skill="nope")
    assert (res.status_code, res.json()) == (404, {"detail": "skill not found"}) and llm.calls == []


def test_a_skill_narrows_the_prompt_and_ends_it_with_its_instructions(client, llm):  # AC-5, AC-6
    llm.routings = [routing("code")] * 2
    ask(client, skill="engagement-dossier")
    ask(client)
    skilled, plain = (system for system, _ in llm.calls)
    lines = skilled.splitlines()
    assert "Routes: read, documents" in lines
    assert any(line.startswith("query_stewardship: ") for line in lines)
    assert not any(line.startswith("query_themes: ") for line in lines)
    head, _, instructions = skilled.partition("\n\nSkill engagement-dossier:\n")
    assert instructions.strip() and "Skill " not in head
    assert "Routes: read, code, documents, plan" in plain and "Skill " not in plain


def test_a_route_or_capability_outside_the_skill_fails_the_turn(client, llm):  # AC-7, AC-8
    llm.routings = [routing("code"), routing(capability="query_themes", args={}), routing("edit")]
    codes = [ask(client, skill="engagement-dossier").json() for _ in range(3)]
    assert [(t["status"], t["error"], t["skill"]) for t in codes] == [
        ("failed", "route code is not allowed by skill engagement-dossier", "engagement-dossier"),
        ("failed", "query_themes is not allowed by skill engagement-dossier", "engagement-dossier"),
        ("failed", "route edit is not allowed by skill engagement-dossier", "engagement-dossier")]
    assert codes[0]["exploration_id"] is None


def test_a_listed_read_runs_as_without_a_skill(client, llm):  # AC-9
    llm.routings = [routing(capability="query_facts", args=FACTS)] * 2
    skilled = ask(client, skill="engagement-dossier").json()
    plain = ask(client).json()
    assert (skilled["status"], skilled["result"]) == ("done", plain["result"])


def test_documents_under_a_skill_keeps_its_own_checks(client, llm):  # AC-12a
    llm.routings = [routing("documents")]
    assert ask(client, skill="engagement-dossier").json()["error"] == "documents needs context.company_id"


def test_a_plan_step_outside_the_skill_is_rejected_twice_and_fails(client, llm):  # AC-10
    llm.routings = [routing("plan")]
    llm.plans = [planned(step("r", "report_render", source_ids=["x"]))] * 2
    turn = ask(client, skill="disclosure-pipeline").json()
    assert (turn["status"], turn["plan_id"]) == ("failed", None)
    assert "step report_render is not allowed by skill disclosure-pipeline" in turn["error"]


def test_a_plan_with_listed_steps_is_drafted_and_the_planner_sees_the_skill(client, llm, pg):  # AC-11, AC-12
    seen = []
    complete = llm.complete_structured

    async def spy(*, system, prompt, output_model, **kw):
        seen.append(prompt)
        return await complete(system=system, prompt=prompt, output_model=output_model, **kw)

    llm.complete_structured = spy
    llm.routings = [routing("plan")]
    llm.plans = [DISCOVERY]
    turn = ask(client, skill="disclosure-pipeline").json()
    assert turn["status"] == "draft" and PlanStore(pg).get(turn["plan_id"])["status"] == "draft"
    assert "Skill disclosure-pipeline:" in seen[-1]


def test_the_stored_turn_keeps_its_skill(client, llm):  # AC-13, AC-14
    llm.routings = [routing("code")] * 2
    skilled = ask(client, skill="theme-deep-dive").json()
    plain = ask(client).json()
    assert client.get(f"/api/agent/turns/{skilled['turn_id']}").json()["skill"] == "theme-deep-dive"
    assert plain["skill"] is None


def _company_with_universe_alias(pg, universe_id="RWE"):
    from arp.db.companies import resolve
    from arp.db.models import IdScheme
    from arp.db.session import transaction

    with transaction() as s:
        return str(resolve(s, [(IdScheme.UNIVERSE, universe_id)], name="RWE AG", allow_create=True).company_id)


def _capture_facts(monkeypatch):
    seen = []
    facts = next(c for c in cat.catalog() if c.id == "query_facts")
    monkeypatch.setitem(cat._CATALOG, "query_facts", replace(facts, handler=lambda req, who: seen.append(req.model_dump()) or {}))
    return seen


def test_an_argus_universe_id_in_the_context_reaches_the_read_as_the_company_uuid(client, llm, pg, monkeypatch):  # AC-33
    uuid_ = _company_with_universe_alias(pg)
    seen = _capture_facts(monkeypatch)
    llm.routings = [routing(capability="query_facts", args=FACTS)] * 2
    ask(client, context={"workspace": "argus", "company_id": "RWE"})
    ask(client, context={"workspace": "argus", "company_id": "UNIVERSE:RWE"})
    assert [s["company_ids"] for s in seen] == [[uuid_], ["UNIVERSE:RWE"]]


def test_an_unknown_universe_id_still_fails_the_read(client, llm):  # AC-34
    llm.routings = [routing(capability="query_facts", args=FACTS)]
    turn = ask(client, context={"workspace": "argus", "company_id": "NOPE"}).json()
    assert turn["status"] == "failed" and "Pass a canonical company UUID or typed ID" in turn["error"]


def test_the_desk_scope_keeps_the_universe_id(client, llm, pg, monkeypatch):  # AC-35
    _company_with_universe_alias(pg)
    scopes = []

    async def fake_documents(question, company_id, user):
        scopes.append(company_id)
        return {"status": "done"}

    monkeypatch.setattr(agent, "_documents", fake_documents)
    llm.routings = [routing("documents")]
    ask(client, context={"workspace": "argus", "company_id": "RWE"})
    assert scopes == ["RWE"]


def test_the_stored_turn_keeps_the_universe_id(client, llm, pg, monkeypatch):  # AC-36
    _company_with_universe_alias(pg)
    _capture_facts(monkeypatch)
    llm.routings = [routing(capability="query_facts", args=FACTS)]
    turn_id = ask(client, context={"workspace": "argus", "company_id": "RWE"}).json()["turn_id"]
    with Session(get_engine(pg)) as s:
        doc = s.scalars(select(AppDocument).where(AppDocument.namespace == "agent_turn", AppDocument.doc_key == turn_id)).one()
    assert doc.payload["context"]["company_id"] == "RWE"


def test_company_ids_the_model_wrote_are_not_translated(client, llm, pg):  # AC-37
    _company_with_universe_alias(pg)
    llm.routings = [routing(capability="query_facts", args={**FACTS, "company_ids": ["RWE"]})]
    turn = ask(client, context={"workspace": "argus", "company_id": "RWE"}).json()
    assert turn["status"] == "failed" and "Pass a canonical company UUID or typed ID" in turn["error"]


# --- The analyst route (spec analyst-agent-lab D7, rows AC-23 and AC-24) -------------------------------------------------

ANALYST_LINE = "analyst: build, screen or rate a universe of companies for a theme"


def test_an_analyst_turn_stores_an_unconfirmed_brief_and_returns_its_id(client, llm, pg):  # AC-23
    seed_catalog("Grid-scale battery storage")
    llm.routings = [routing("analyst", standalone=QUESTION)]
    turn = ask(client, "q").json()
    assert (turn["route"], turn["status"], turn["error"], turn["capability"]) == ("analyst", "done", None, None)
    brief = BriefStore(pg).get(turn["brief_id"])
    assert brief is not None and brief.confirmed is False and brief.question == QUESTION  # the router's standalone question
    assert brief.theme.name == "Grid-scale battery storage"
    assert client.get(f"/api/agent/turns/{turn['turn_id']}").json()["brief_id"] == turn["brief_id"]


def test_the_brief_language_comes_from_what_was_typed_when_the_router_rewrites_it(client, llm, pg):
    seed_catalog("Grid-scale battery storage")
    llm.routings = [routing("analyst", standalone="Build a universe for grid-scale battery storage and rate it")]
    turn = ask(client, QUESTION).json()
    brief = BriefStore(pg).get(turn["brief_id"])
    assert (brief.language, brief.theme.name) == ("de", "Grid-scale battery storage")


def test_the_brief_keeps_the_typed_german_question_next_to_the_routers_english_rewrite(client, llm, pg):
    seed_catalog("Grid-scale battery storage")
    english = "Build a universe for grid-scale battery storage and rate it"
    llm.routings = [routing("analyst", standalone=english)]
    brief = BriefStore(pg).get(ask(client, QUESTION).json()["brief_id"])
    assert (brief.question, brief.original, brief.asked) == (english, QUESTION, QUESTION)


def test_other_routes_carry_no_brief_id(client, llm):  # AC-24, the backend half: the other routes behave as before
    llm.routings = [routing("code")]
    assert ask(client).json()["brief_id"] is None


def test_the_analyst_route_is_offered_without_a_skill_or_when_the_skill_lists_it(client, llm):
    assert ANALYST_LINE in system_prompt(False)
    assert ANALYST_LINE in system_prompt(True) and "Routes: read, code, documents, plan, analyst" in system_prompt(False).splitlines()
    assert "a universe" not in system_prompt(False).split("plan: ")[1].splitlines()[0]  # the plan line no longer draws it away
    assert ANALYST_LINE not in system_prompt(False, skill=next(s for s in skills() if s.id == "engagement-dossier"))  # lists read and documents only


def test_a_skill_that_does_not_list_analyst_refuses_the_route(client, llm):
    llm.routings = [routing("analyst")]
    turn = ask(client, skill="engagement-dossier").json()
    assert (turn["status"], turn["error"], turn["brief_id"]) == ("failed", "route analyst is not allowed by skill engagement-dossier", None)


# --- `routes`: the composer takes only some routes (spec analyst-agent-lab AC-17) --------------------------------------


def test_a_route_outside_routes_is_declined_and_runs_nothing(client, llm, pg):
    llm.routings = [routing("code"), routing("read", capability="query_facts", args=FACTS)]
    for _ in range(2):
        turn = ask(client, "how many?", routes=["analyst", "plan"]).json()
        assert (turn["status"], turn["error"], turn["result"], turn["exploration_id"]) == ("declined", None, None, None)
    assert client.get("/api/agent/explorations").json() == []


def test_a_route_inside_routes_runs(client, llm, pg):
    seed_catalog("Grid-scale battery storage")
    llm.routings = [routing("analyst", standalone=QUESTION)]
    turn = ask(client, "q", routes=["analyst", "plan"]).json()
    assert (turn["status"], BriefStore(pg).get(turn["brief_id"]) is not None) == ("done", True)


def test_without_routes_every_route_runs(client, llm, standins, sandbox_service):  # noqa: F811
    (standins / "explore.json").write_text(json.dumps({"s": [{"code": 'RESULT = {"n": 1}'}]}))
    sandbox_service["reply"] = lambda body: {"status": "done", "result": {"n": 1}, "error": None}
    llm.routings = [routing("code")]
    assert ask(client, "how many?").json()["status"] == "done"
