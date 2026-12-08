"""A plan's `report_render` step hands off to Present (spec presentation-agent, slice 4): a house deck marked as a
plan's Present report, with the demo Storyline stand-in."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from arp.api.deps import get_reporting_store
from arp.api.main import app
from arp.config import get_settings
from arp.db.runs import RunStore
from arp.orchestration.plan_steps import build_steps
from arp.orchestration.plan_store import PlanStore
from arp.schemas.common import RunManifest
from arp.storage.reporting_store import ReportingStore
from tests.plan_fixtures import plan, step
from tests.postgres_helpers import replace_results

STORYLINE = {"title": "Board pack", "slides": [
    {"headline": "Acme revenue", "purpose": "compare", "visual": "chart", "chart_kind": "bar", "source_refs": ["run_run_1"]}],
    "closing": [{"text": "Review the numbers"}, {"text": "Agree next steps"}]}


@pytest.fixture
def reports(pg, tmp_path, monkeypatch):
    import arp.storage.factories as factories

    folder = tmp_path / "standins"
    (folder / "model").mkdir(parents=True)
    (folder / "model" / "Storyline.json").write_text(json.dumps({"output": STORYLINE}))
    monkeypatch.setenv("ARP_STANDINS_DIR", str(folder))
    monkeypatch.delenv("ARP_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    get_settings.cache_clear()
    runs = RunStore(pg, tmp_path / "runs")
    runs.save_manifest(RunManifest(run_id="run_1", run_type="theme"))
    replace_results(runs, "run_1", [{"company": "Acme", "revenue": 42.5}])
    store = ReportingStore(tmp_path / "reports", tmp_path / "tpl")
    monkeypatch.setattr(factories, "get_reporting_store", lambda: store)
    return store


def _step():
    return build_steps(get_settings(), None)["report_render"]  # type: ignore[arg-type]


def test_plan_report_is_a_present_house_deck(reports):  # AC-20
    step = _step()
    rid = step.start("plan:pl_1:v1:1:a0", source_ids=["run_1"], title="Board pack", theme="dark")
    out = step.finish(rid)
    m = reports.load_manifest(rid)
    assert m.title == "Board pack" and m.status == "storyline_ready" and m.output_format == "house_deck"
    assert m.presentation.model_dump() == {"created_by": "plan:pl_1", "source_kind": "plan", "source_id": "pl_1"}
    assert reports.load_request(rid).layout.theme == "dark"
    assert out["result_ref"] == f"report:{rid}" and out["gate"] is True


def test_plan_report_defaults(reports):  # AC-20b
    rid = _step().start(None, source_ids=["run_1"])
    req = reports.load_request(rid)
    assert req.title == "Research plan report" and req.layout.theme == "light" and req.deck.profile == "committee"
    assert reports.load_manifest(rid).presentation.model_dump() == {
        "created_by": "system", "source_kind": "plan", "source_id": None}


def test_plan_report_has_one_inbox_row(reports, pg):  # AC-20c
    plans = PlanStore(pg)
    pid = plans.create("board pack", plan(step("r", "report_render", source_ids=["run_1"])))
    rid = _step().start(f"plan:{pid}:v1:1:a0", source_ids=["run_1"])
    plans.record_call(pid, seq=1, kind="report_render", params={}, status="awaiting_review")
    plans.update_call(pid, 1, result_ref=f"report:{rid}")
    plans.set_status(pid, "awaiting_review")
    app.dependency_overrides[get_reporting_store] = lambda: reports
    try:
        with TestClient(app) as c:
            rows = c.get("/api/agent/inbox").json()
    finally:
        app.dependency_overrides.pop(get_reporting_store, None)
    assert [(r["kind"], r["plan_id"], r["seq"]) for r in rows if r["kind"] == "step_review"] == [("step_review", pid, 1)]
    assert not [r for r in rows if r["kind"] == "storyline_review" and r["report_id"] == rid]
