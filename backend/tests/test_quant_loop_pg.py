"""The multi-turn exploration loop (spec hardened-execution-sandbox, Slice 3) with stand-in turns and a stand-in
sandbox service. Each stand-in turn's `code` is a small command the fake sandbox acts on: `rows:<n>` returns an n-row
table, `calls:<n>` spends n tool calls, `fail`, `breach`, or `value:<json>` returns that JSON."""
from __future__ import annotations

import json
import uuid

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from arp.agent import quant_loop, sandbox
from arp.agent.explorations import ExplorationStore
from arp.agent.narrative_check import unverified_numbers
from arp.agent_board import checks
from arp.agent_board.store import BoardStore
from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.api.routers import agent
from arp.config import Settings

REAL_CLIENT = httpx.AsyncClient


def _rows(n: int) -> list[dict]:
    return [{"company": f"c{i}", "value": i * 1.5} for i in range(n)]


@pytest.fixture
def standins(tmp_path):
    folder = tmp_path / "standins"
    (folder / "model").mkdir(parents=True)
    return folder


@pytest.fixture
def sent(monkeypatch):
    """The fake sandbox: answers /execute from the code's command and records each request body."""
    bodies: list[dict] = []

    def reply(body: dict) -> dict:
        cmd, _, arg = body["code"].partition(":")
        if cmd == "rows":
            return {"status": "done", "result": _rows(int(arg)), "error": None}
        if cmd == "calls":
            execution = sandbox.execution_for(body["token"])
            for _ in range(int(arg)):
                sandbox.reserve_call(execution, "resolve_entities", {"query": "x"})
            return {"status": "done", "result": _rows(1), "error": None}
        if cmd == "breach":
            return {"status": "failed", "result": None, "error": "universe_build is not available in the sandbox",
                    "breach": "unlisted_operation:universe_build"}
        if cmd == "value":
            return {"status": "done", "result": json.loads(arg), "error": None}
        return {"status": "failed", "result": None, "error": "aggregate_holdings: sum is not allowed for waci"}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        return httpx.Response(200, json=reply(body))

    monkeypatch.setattr(sandbox.httpx, "AsyncClient",
                        lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(handler), **kw))
    return bodies


@pytest.fixture
def client(pg, standins):
    settings = Settings(standins_dir=standins, anthropic_api_key=None, gemini_api_key=None,
                        sandbox_url="http://sandbox.test")
    app = FastAPI()
    app.include_router(agent.router)
    app.dependency_overrides[agent.exploration_store] = lambda: ExplorationStore(pg)
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[current_user] = lambda: Principal(user_id="alice", name="alice", role="analyst")
    return TestClient(app)


def _run(client, standins, actions: list[dict], **req):
    (standins / "model" / "QuantTurnAction.json").write_text(json.dumps(actions))
    return client.post("/api/agent/explorations", json={"question": "q", **req})


def _code(code: str, tier: str | None = None, cost: float = 0.0) -> dict:
    out = {"action": "run_code", "code": code, **({"tier": tier} if tier else {})}
    return {"output": out, "usage": {"cost_usd": cost}}


FINISH = {"action": "finish"}


def _prompts(standins) -> list[str]:
    lines = [json.loads(line) for line in (standins / "calls.jsonl").read_text().splitlines()]
    return [e["prompt"] for e in lines if e["name"] == "QuantTurnAction"]


def _artifact(pg, artifact_id: str) -> dict:
    with ExplorationStore(pg).engine.connect() as conn:
        row = conn.execute(text("SELECT *, octet_length(summary_json::text) AS summary_bytes FROM agent_artifacts "
                                "WHERE artifact_id = :a"), {"a": artifact_id}).mappings().one()
    return dict(row)


def test_a_failed_turn_is_fixed_and_finish_names_the_last_good_one(pg, client, standins, sent):  # AC-8
    body = _run(client, standins, [_code("fail"), _code("rows:3"), FINISH], max_turns=4).json()
    assert body["status"] == "done"
    assert [t["status"] for t in body["turns"]] == ["failed", "done"]
    assert body["final_artifact_id"] == body["turns"][1]["artifact_id"]
    assert (body["code"], body["result"], body["tool_calls"]) == ("rows:3", _rows(3), [])
    assert body["turns"][0]["artifact_id"] is None


def test_the_model_sees_the_summary_not_the_rows(pg, client, standins, sent):  # AC-9
    body = _run(client, standins, [_code("rows:500"), FINISH], max_turns=2).json()
    art = _artifact(pg, body["turns"][0]["artifact_id"])
    assert len(art["payload_json"]["rows"]) == 500
    assert art["payload_json"]["columns"] == [{"name": "company", "type": "string"}, {"name": "value", "type": "number"}]
    assert art["summary_bytes"] <= 16384
    assert art["summary_json"]["row_count"] == 500 and len(art["summary_json"]["sample_rows"]) <= 10
    second = _prompts(standins)[1]
    assert json.dumps(art["summary_json"], sort_keys=True) in second
    assert '"c10"' not in second


def test_turn_limit(pg, client, standins, sent):  # AC-10
    body = _run(client, standins, [_code("rows:1")], max_turns=4).json()
    assert (body["status"], body["error"], len(body["turns"])) == ("stopped", "turn limit reached (4)", 4)


def test_call_26_fails_the_turn_and_the_loop_goes_on(pg, client, standins, sent):  # AC-37
    body = _run(client, standins, [_code("calls:26"), _code("rows:1"), FINISH], max_turns=2).json()
    first = body["turns"][0]
    assert (first["status"], first["error"], body["breach"]) == ("failed", "capability call limit 25 exceeded", None)
    assert len(first["tool_calls"]) == 25 and len(body["turns"]) == 2


def test_the_session_stops_at_50_calls(pg, client, standins, sent):  # AC-38
    body = _run(client, standins, [_code("calls:25")], max_turns=4).json()
    assert (body["status"], body["breach"], body["error"]) == (
        "stopped", "session_call_limit", "session call limit reached (50)")
    assert len(sent) == 2  # turn 3 never ran
    assert sandbox.exploration_call_count(uuid.UUID(body["id"])) == 50


def test_a_turn_that_would_pass_the_50th_call_stops_the_session(pg, client, standins, sent):
    body = _run(client, standins, [_code("calls:20"), _code("calls:20"), _code("calls:20")], max_turns=4).json()
    assert (body["status"], body["breach"]) == ("stopped", "session_call_limit")
    assert [len(t["tool_calls"]) for t in body["turns"]] == [20, 20, 10]


def test_cost_cap(pg, client, standins, sent):  # AC-39
    body = _run(client, standins, [_code("rows:1", cost=0.30)], max_turns=4).json()
    assert (body["status"], body["error"], len(body["turns"])) == ("stopped", "cost limit reached ($0.50)", 2)
    assert body["turns"][1]["status"] == "stopped" and body["turns"][1]["artifact_id"] is None
    assert len(sent) == 1


@pytest.mark.parametrize("n", [0, 6])
def test_max_turns_out_of_range_is_422(client, standins, sent, n):  # AC-40
    res = _run(client, standins, [FINISH], max_turns=n)
    assert (res.status_code, res.json()["detail"]) == (422, "max_turns must be between 1 and 5")
    assert sent == []


def test_an_unlisted_operation_ends_the_exploration(pg, client, standins, sent):  # AC-41 (proxy side in sandbox/test)
    body = _run(client, standins, [_code("breach", tier="python"), _code("rows:1")], max_turns=3).json()
    assert (body["status"], body["breach"], len(body["turns"])) == ("failed", "unlisted_operation:universe_build", 1)
    with ExplorationStore(pg).engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM research_plans")).scalar_one() == 0


def test_narrative_numbers_are_checked_against_the_final_artifact(pg, client, standins, sent):  # AC-43
    finish = {"action": "finish", "narrative": "Total 1,234.50 in 2025, outlier 99999"}
    body = _run(client, standins, [_code('value:{"total": 1234.5}'), finish], max_turns=2).json()
    assert body["narrative_unverified"] == [99999.0]
    assert client.get(f"/api/agent/explorations/{body['id']}").json()["narrative_unverified"] == [99999.0]


def test_every_turn_runs_in_python(pg, client, standins, sent):  # AC-64, AC-17
    body = _run(client, standins, [_code("rows:1"), _code("rows:2", tier="python"), FINISH], max_turns=3).json()
    assert [t["tier"] for t in body["turns"]] == ["python", "python"]
    assert [b["tier"] for b in sent] == ["python", "python"]
    assert [_artifact(pg, t["artifact_id"])["sandbox_tier"] for t in body["turns"]] == ["python", "python"]
    assert all(b["max_result_bytes"] == 2 * 1024 * 1024 for b in sent)


def test_a_turn_that_asks_for_js_is_refused_before_anything_runs(client, standins, sent):
    assert _run(client, standins, [_code("rows:1", tier="js")], max_turns=3).status_code == 502
    assert sent == []


def test_a_board_live_table_renders_the_artifact_rows(pg, client, standins, sent):  # AC-11
    body = _run(client, standins, [_code("rows:3"), FINISH], max_turns=2).json()
    final = body["final_artifact_id"]
    data = BoardStore(pg).thread_data("exploration", body["id"])
    view = checks.view("table", {"columns": ["company", "value"], "live": f"/artifacts/{final}/rows"}, data)
    assert view["live_error"] is None
    assert view["rendered"]["rows"] == _artifact(pg, final)["payload_json"]["rows"]


def test_single_turn_requests_stay_on_the_single_turn_path(pg, client, standins, sent):  # AC-22 / AC-65 shape
    (standins / "explore.json").write_text(json.dumps({"q": [{"code": "rows:2"}]}))
    body = client.post("/api/agent/explorations", json={"question": "q"}).json()
    assert (body["status"], body["final_artifact_id"], body["turns"]) == ("done", None, [])
    assert "max_result_bytes" not in sent[0]
    with ExplorationStore(pg).engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM agent_artifacts")).scalar_one() == 0


def test_summary_size_rule_drops_rows_then_columns():
    payload = {"columns": [{"name": f"c{i}", "type": "string"} for i in range(80)],
               "rows": [["x" * 300] * 80 for _ in range(20)]}
    summary = quant_loop.summarize("art_1", "table", payload, {"capabilities": [], "tool_calls": 0})
    assert len(json.dumps(summary, sort_keys=True).encode()) <= 16384
    assert summary["truncated"] is True and summary["row_count"] == 20
    assert all(len(v) == 200 for r in summary["sample_rows"] for v in r)


def test_unverified_numbers():
    assert unverified_numbers("Total 1,234.50 in 2025, outlier 99999", {"rows": [[1234.5]]}) == [99999.0]
    assert unverified_numbers("12% of -3.456 and 1900", [12, -3.46]) == []
    assert unverified_numbers("true is not 1", [True]) == [1.0]


def test_a_single_turn_breach_is_reported(pg, client, standins, sent):  # AC-41 on the single-turn path
    (standins / "explore.json").write_text(json.dumps({"q": [{"code": "breach"}]}))
    body = client.post("/api/agent/explorations", json={"question": "q", "tier": "python"}).json()
    assert (body["status"], body["breach"]) == ("failed", "unlisted_operation:universe_build")
    assert client.get(f"/api/agent/explorations/{body['id']}").json()["breach"] == "unlisted_operation:universe_build"


@pytest.mark.parametrize("payload", [
    {"value": "企" * 5000},  # json kind: the preview is ASCII-escaped in the prompt, 6 bytes per character
    {"columns": [{"name": f"{i:02d}" + "n" * 400, "type": "string"} for i in range(50)], "rows": [["x"] * 50]},
])
def test_the_summary_never_passes_16384_bytes(payload):
    kind, stored, _ = quant_loop.to_payload(payload)
    summary = quant_loop.summarize("art_1", kind, stored, {"capabilities": [], "tool_calls": 0})
    assert len(json.dumps(summary, sort_keys=True).encode()) <= 16384
    assert summary["truncated"] is True


def test_a_model_failure_after_turn_1_stores_what_ran(pg, client, standins, sent):
    res = _run(client, standins, [_code("rows:2"), {"error": "model overloaded"}], max_turns=3)
    assert res.status_code == 200
    body = res.json()
    assert (body["status"], body["error"]) == ("failed", "model call for turn 2 failed: model overloaded")
    assert len(body["turns"]) == 1 and body["turns"][0]["artifact_id"]
    assert body["result"] is None and body["code"] == "rows:2"
    assert _artifact(pg, body["turns"][0]["artifact_id"])["row_count"] == 2


def test_a_model_failure_on_turn_1_is_502(client, standins, sent):
    assert _run(client, standins, [{"error": "model overloaded"}], max_turns=3).status_code == 502


def test_a_failed_turn_summary_never_passes_16384_bytes():
    summary = quant_loop.failure_summary("failed", "\U0001F600" * 5000)
    assert len(json.dumps(summary, sort_keys=True).encode()) <= 16384
    assert summary["status"] == "failed" and summary["error"] and summary["truncated"] is True
    assert quant_loop.failure_summary("failed", "boom") == {"status": "failed", "error": "boom"}


def test_the_quant_system_prompt_carries_the_sdk_rules(fake_llm):  # AC-11
    import asyncio

    from arp.agent.explorations import PYTHON_SYSTEM
    from arp.agent.quant_loop import QUANT_SYSTEM, QuantTurnAction, next_action

    llm = fake_llm({"QuantTurnAction": [QuantTurnAction(action="finish", final_artifact_id="a", narrative="n")]})
    asyncio.run(next_action(Settings(standins_dir=None, llm_model="claude-sonnet-5-5"), "p", llm))
    [system] = llm.systems
    assert system == QUANT_SYSTEM
    for want in ["am_sdk.<name>(...)", "limit=5000", "SUPPLIES_TO", "FLOWS_TO", 'filters={"company_id": <uuid>}', "severity", "ambiguous",
                 "- holding_count: Holding count, aggregation count", "- market_value_eur: Market value (EUR), aggregation sum"]:
        assert want in system and want in PYTHON_SYSTEM
