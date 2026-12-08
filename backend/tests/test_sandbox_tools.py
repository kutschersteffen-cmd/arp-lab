"""The sandbox's tool route and its Postgres-backed execution tokens (spec agent-panel-code-mode AC-46, AC-47 and
limits; agent-semantic-layer-ontology AC-31, AC-74 and the 10 semantic primitives)."""
from __future__ import annotations

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from arp.agent import sandbox
from arp.agent import tool_router as sandbox_tools
from arp.api.auth import Principal
from arp.config import Settings

ALICE = Principal(user_id="alice", name="alice", role="analyst", entitled_sources=["reported"])
TOKEN_ERROR = "Missing, invalid or expired execution token"


def _app() -> TestClient:
    app = FastAPI()
    app.include_router(sandbox_tools.router)
    return TestClient(app)


@pytest.fixture
def client(pg, monkeypatch):
    async def fake_call(capability_id, args, principal):
        return {"capability": capability_id, "args": args.model_dump(mode="json"), "user": principal.user_id,
                "entitled": principal.entitled_sources}

    monkeypatch.setattr(sandbox, "call_capability", fake_call)
    return _app()


def _token(seconds: float = 60) -> str:
    return sandbox.mint_token(sorted(sandbox.sandbox_capabilities()), ALICE, Settings(sandbox_py_token_seconds=seconds))


def _post(client, capability_id, token, body=None):
    return client.post(f"/api/sandbox/tools/{capability_id}", json=body or {}, headers={"Authorization": f"Bearer {token}"})


def test_sandbox_lane_is_the_eleven_primitives():
    assert sorted(sandbox.sandbox_capabilities()) == sorted(sandbox.PRIMITIVES) == [
        "aggregate_holdings", "describe_ontology", "query_facts", "query_operations", "query_stewardship",
        "query_theme_graph", "query_themes", "resolve_entities", "search_metrics", "search_sections",
        "traverse_relations"]


def test_plan_lane_capability_has_no_route(client):  # AC-46
    assert _post(client, "universe_build", _token()).status_code == 404


def test_expired_token_is_refused(client):  # AC-47, AC-74
    token = _token(seconds=1)
    time.sleep(2)
    res = _post(client, "resolve_entities", token, {"query": "x"})
    assert (res.status_code, res.json()["detail"]) == (401, TOKEN_ERROR)


def test_missing_unknown_and_released_tokens_are_refused(client):
    assert client.post("/api/sandbox/tools/resolve_entities", json={"query": "x"}).status_code == 401
    assert _post(client, "resolve_entities", "nope", {"query": "x"}).status_code == 401
    token = _token()
    sandbox.release(token)
    assert _post(client, "resolve_entities", token, {"query": "x"}).status_code == 401


def test_call_runs_as_the_minting_user_and_is_logged(client):
    token = _token()
    res = _post(client, "resolve_entities", token, {"query": "Alpha"})
    assert res.status_code == 200
    assert res.json() == {"capability": "resolve_entities", "args": {"query": "Alpha", "kind": "company", "limit": 10},
                          "user": "alice", "entitled": ["reported"]}
    assert sandbox.release(token).tool_calls == [
        {"capability_id": "resolve_entities", "args": {"query": "Alpha"}, "result_bytes": len(res.content)}]


def test_token_only_covers_its_capabilities(client):
    token = sandbox.mint_token(["resolve_entities"], ALICE)
    assert _post(client, "query_facts", token, {"field_ids": ["x"]}).status_code == 403


def test_bad_arguments_answer_422(client):
    res = _post(client, "resolve_entities", _token(), {"issuer": "x"})
    assert res.status_code == 422
    assert res.json()["detail"].startswith("resolve_entities: query: ")


def test_fifty_calls_then_the_limit(client):
    token = _token()
    for _ in range(50):
        assert _post(client, "describe_ontology", token).status_code == 200
    res = _post(client, "describe_ontology", token)
    assert (res.status_code, res.json()["detail"]) == (429, "capability call limit 50 exceeded")
    execution = sandbox.release(token)
    assert len(execution.tool_calls) == 50
    assert execution.breach == "capability call limit 50 exceeded"


def test_a_token_minted_in_one_app_is_served_by_another(pg, monkeypatch):  # AC-31
    async def fake_call(capability_id, args, principal):
        return {"ok": True}

    monkeypatch.setattr(sandbox, "call_capability", fake_call)
    first, second = _app(), _app()
    assert first.app is not second.app
    token = _token()
    for _ in range(50):
        assert _post(second, "resolve_entities", token, {"query": "x"}).status_code == 200
    with create_engine(pg).connect() as conn:
        assert conn.execute(text("SELECT call_count FROM sandbox_executions")).scalar() == 50
        assert conn.execute(text("SELECT count(*) FROM sandbox_execution_calls")).scalar() == 50
    assert _post(second, "resolve_entities", token, {"query": "x"}).status_code == 429
    sandbox.release(token)
    assert _post(first, "resolve_entities", token, {"query": "x"}).status_code == 401


def test_mint_prunes_released_executions(pg):
    sandbox.release(_token())
    _token()
    with create_engine(pg).connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM sandbox_executions WHERE released_at IS NOT NULL")).scalar() == 0


def test_the_route_calls_the_query_engine(pg):  # no fake: describe_ontology through the real handler
    res = _post(_app(), "describe_ontology", _token(), {"entity_kind": "Company"})
    assert res.status_code == 200
    body = res.json()
    assert [e["kind"] for e in body["ontology"]["entity_kinds"]] == ["Company"]
    assert body["skeleton"].startswith("Entities: ")


def test_a_refused_primitive_answers_with_its_rule(pg):  # the isolate sees the route's 422 message (AC-5)
    res = _post(_app(), "query_facts", _token(), {"company_ids": ["Alpha Energy"], "field_ids": ["scope1_emissions"]})
    assert res.status_code == 422
    assert res.json()["detail"] == (
        "Pass a canonical company UUID or typed ID (e.g. ISIN:...); call resolve_entities first.")


def test_settings_cap_the_token_lifetime():  # AC-65
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="sandbox_py_token_seconds"):
        Settings(sandbox_py_token_seconds=121)
    assert Settings(sandbox_py_token_seconds=120).sandbox_py_token_seconds == 120
