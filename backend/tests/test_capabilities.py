"""Capability catalog and the two new plan steps (spec agent-panel-code-mode AC-11 to AC-16; the sandbox lane is the
10 semantic primitives of agent-semantic-layer-ontology AC-60, AC-60b, AC-66)."""
from __future__ import annotations

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from arp.api.main import app
from arp.cli import plan as plan_cli
from arp.orchestration.plan_api import steps
from arp.orchestration.plan_planner import SYSTEM, step_schemas
from tests.plan_fixtures import plan, ref, step, universe

SANDBOX = ["aggregate_holdings", "describe_ontology", "query_facts", "query_operations", "query_stewardship",
           "query_theme_graph", "query_themes", "resolve_entities", "search_metrics", "search_sections",
           "traverse_relations"]
PLAN = ["document_discovery", "extraction", "identity_resolution",
        "report_render", "universe_build", "xbrl_facts"]


def test_route_orders_sandbox_then_plan():  # AC-66 (was AC-11, AC-12)
    resp = TestClient(app).get("/api/capabilities")
    assert resp.status_code == 200
    body = resp.json()
    assert [c["id"] for c in body] == SANDBOX + PLAN + ["query_transition_plan"]  # agent-turn-router AC-1
    assert all(c["lane"] == "sandbox" and c["effect"] == "read" and c["domain"] == "platform" for c in body[:11])
    assert all(c["lane"] == "plan" and c["effect"] == "run" for c in body[11:17])
    assert body[17]["lane"] == "router"
    ext = next(c for c in body if c["id"] == "extraction")
    assert ext["input_schema"]["required"] == ["universe_run_id", "schema_id"]
    facts = next(c for c in body if c["id"] == "query_facts")
    assert facts["input_schema"]["required"] == ["field_ids"]


def test_steps_are_the_plan_lane():
    assert sorted(steps()) == PLAN


def _check(tmp_path, script: str):
    path = tmp_path / "s.json"
    path.write_text(script)
    return CliRunner().invoke(plan_cli.plan_app, ["check", str(path)])


def test_check_refuses_a_sandbox_capability(tmp_path):  # AC-60 (was AC-13)
    result = _check(tmp_path, plan(step("q", "query_facts", field_ids=["x"])))
    assert result.exit_code == 1
    assert "step q: unknown kind query_facts" in result.stdout


def test_check_accepts_identity_resolution(tmp_path):  # AC-14
    result = _check(tmp_path, plan(universe(source="s.csv"),
                                   step("i", "identity_resolution", universe_run_id=ref("u"))))
    assert result.exit_code == 0
    assert result.stdout.strip() == "ok"


def test_check_refuses_unknown_step_argument(tmp_path):  # AC-15
    result = _check(tmp_path, plan(step("i", "identity_resolution", universe_run_id="r", foo=1)))
    assert result.exit_code == 1
    assert "step i: foo: Extra inputs are not permitted" in result.stdout


def test_planner_prompt_lists_the_plan_lane_only():  # AC-60b (was AC-16; the prompt draft_plan sends)
    system = SYSTEM.replace("{schemas}", step_schemas())
    assert "- identity_resolution: {" in system and "- extraction: {" in system
    assert "universe_run_id" in next(line for line in system.splitlines() if line.startswith("- identity_resolution:"))
    assert not [cap for cap in SANDBOX if f"- {cap}:" in system]


def test_describe_ontology_capability_runs():  # its handler passed a removed neo4j_configured argument
    from arp.core.auth import Principal
    from arp.runtime.platform_capabilities import PLATFORM_CAPABILITIES

    cap = next(c for c in PLATFORM_CAPABILITIES if c.id == "describe_ontology")
    out = cap.handler(cap.input_model(), Principal(user_id="t", name="t", role="analyst"))
    assert out["ontology"]["entity_kinds"]
