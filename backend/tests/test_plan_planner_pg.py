"""Research Orchestrator planner (spec AC-11, AC-12)."""
from __future__ import annotations

import pytest
from typer.testing import CliRunner

from arp.cli import plan as plan_cli
from arp.orchestration.plan_planner import SYSTEM, draft_plan, planner_context, step_schemas
from arp.orchestration.plan_store import PlanStore
from tests.plan_fixtures import planned, ref, step, universe

GOOD = planned(universe(taxonomy_id="t_grid storage"))
BAD = planned(step("x", "no_such_kind"))
BAD2 = planned(step("x", "report_render", source_ids=[ref("nope")]))


async def test_retry_once_then_store_draft(pg, fake_llm):  # AC-11
    llm = fake_llm({"PlanSteps": [BAD, GOOD]})
    store = PlanStore(pg)
    plan_id = await draft_plan("grid storage", llm, store)
    assert store.get(plan_id)["status"] == "draft"
    assert llm.calls == ["PlanSteps", "PlanSteps"]
    assert "step x: unknown kind no_such_kind" in llm.prompts[1]


def test_cli_rejected_twice(pg, fake_llm, monkeypatch):  # AC-12
    monkeypatch.setattr(plan_cli, "_llm", lambda: fake_llm({"PlanSteps": [BAD, BAD2]}))
    monkeypatch.setattr(plan_cli, "_context", lambda: "")
    result = CliRunner().invoke(plan_cli.plan_app, ["draft", "x"])
    assert result.exit_code == 1
    assert "step x: unknown ref nope.run_id" in result.stdout


def test_cli_draft_prints_plan(pg, fake_llm, monkeypatch, tmp_path):
    from arp.config import get_settings

    (tmp_path / "runs" / "_universes").mkdir(parents=True)  # a plan's source must be a saved universe
    (tmp_path / "runs" / "_universes" / "u.csv").write_text("company_id,name\n")
    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    get_settings.cache_clear()
    monkeypatch.setattr(plan_cli, "_llm", lambda: fake_llm({"PlanSteps": [GOOD]}))
    monkeypatch.setattr(plan_cli, "_context", lambda: "")
    result = CliRunner().invoke(plan_cli.plan_app, ["draft", "grid storage"])
    assert result.exit_code == 0, result.stdout
    assert result.stdout.startswith("plan_")
    assert "1 universe_build" in result.stdout


def test_context_lists_only_ratified():
    from types import SimpleNamespace as NS

    tax = [NS(taxonomy_id="tax_a", theme=NS(name="Grid storage"), status="ratified"),
           NS(taxonomy_id="tax_b", theme=NS(name="Draft theme"), status="draft")]
    ctx = planner_context(tax)
    assert "- tax_a: Grid storage" in ctx and "tax_b" not in ctx


def test_prompt_lists_every_step_with_its_input_schema():  # AC-10, AC-16 (agent-panel-code-mode)
    schemas = step_schemas()
    assert schemas.count("\n- ") == 5 and len(schemas.splitlines()) == 6
    assert '"required":["universe_run_id","schema_id"]' in next(
        line for line in schemas.splitlines() if line.startswith("- extraction:"))
    assert '"steps"' in SYSTEM and '"ref"' in SYSTEM and "Python" not in SYSTEM


@pytest.fixture(autouse=True)
def _no_real_llm(monkeypatch):
    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "")


async def test_dry_run_error_is_retried(pg, fake_llm):  # review: dry-run failures get the one retry
    undefined = planned(step("e", "extraction", universe_run_id=ref("nope"), schema_id="s"))
    llm = fake_llm({"PlanSteps": [undefined, GOOD]})
    plan_id = await draft_plan("b", llm, PlanStore(pg))
    assert "step e: unknown ref nope.run_id" in llm.prompts[1]
    assert PlanStore(pg).get(plan_id)["status"] == "draft"
