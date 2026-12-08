"""Declarative plans (spec declarative-plans): refs at run time, re-plan and edit keep done calls, retired scripts."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from arp.api.auth import Principal, current_user
from arp.api.routers import plans
from arp.cli import plan as plan_cli
from arp.db.plan_models import ResearchPlanTemplate
from arp.orchestration import plan_worker
from arp.orchestration.plan_executor import run_plan
from arp.orchestration.plan_spec import RETIRED
from arp.orchestration.plan_store import PlanStore
from tests.plan_fixtures import plan, ref, step, universe

PYTHON_SCRIPT = 'u = universe_build(taxonomy_id="t", source="u.csv")\n'
COMPANIES = [{"id": "a", "name": "A", "exposure": "significant", "included": True},
             {"id": "b", "name": "B", "exposure": "minor", "included": True},
             {"id": "c", "name": "C", "exposure": "significant", "included": False}]
FILTERED = plan(universe(), step("e", "extraction", universe_run_id=ref("u"), schema_id="s",
                                 companies={"companies_of": "u", "exposure": ["significant"], "included": True}))


class Stubs:
    """Plain-function steps: the universe has `COMPANIES` and run id r_1, every other step run id r_<n>."""

    def __init__(self):
        self.started: list[tuple[str, dict]] = []

    def all(self):
        def make(kind):
            def fn(**params):
                self.started.append((kind, params))
                n = len(self.started)
                return {"id": f"{kind}_{n}", "run_id": f"r_{n}", "companies": COMPANIES if kind == "universe_build" else []}
            return fn
        return {k: make(k) for k in ("universe_build", "extraction", "report_render")}


@pytest.fixture
def store(pg):
    return PlanStore(pg)


@pytest.fixture
def client(store):
    app = FastAPI()
    app.include_router(plans.router)
    app.include_router(plans.templates_router)
    app.dependency_overrides[plans.plan_store] = lambda: store
    app.dependency_overrides[current_user] = lambda: Principal(user_id="alice", name="alice", role="approver")
    with TestClient(app) as c:
        yield c


def _retired(store, status="draft") -> str:
    """A plan row whose script is a Python script, as stored before declarative plans."""
    plan_id = store.create("b", plan(universe()))
    store._set(plan_id, script=PYTHON_SCRIPT, status=status)
    return plan_id


def _run(store, plan_id, stubs):
    store.approve(plan_id, "alice")
    return run_plan(plan_id, store, stubs.all(), lambda c: True)


def test_companies_of_resolves_to_the_matching_ids_in_result_order(store):  # AC-16
    stubs = Stubs()
    plan_id = store.create("b", FILTERED)
    assert _run(store, plan_id, stubs) == "done"
    assert store.calls(plan_id)[1]["params"] == {"universe_run_id": "r_1", "schema_id": "s", "companies": ["a"]}


def test_a_ref_in_a_list_resolves_in_place(store):  # AC-16a
    plan_id = store.create("b", plan(step("e", "extraction", universe_run_id="r_1", schema_id="s"),
                                     step("r", "report_render", source_ids=[ref("e")])))
    stubs = Stubs()
    assert _run(store, plan_id, stubs) == "done"
    assert store.calls(plan_id)[1]["params"]["source_ids"] == ["r_1"]


def _failed_chain(store) -> str:
    """seq 1 `u` done (r_1), seq 2 `e` failed."""
    plan_id = store.create("b", plan(universe(), step("e", "extraction", universe_run_id=ref("u"), schema_id="s")))
    store.approve(plan_id, "alice")
    steps = Stubs().all()
    steps["extraction"] = lambda **_: (_ for _ in ()).throw(RuntimeError("boom"))
    assert run_plan(plan_id, store, steps, lambda c: True) == "failed"
    return plan_id


def test_an_edit_of_a_plan_never_re_planned_drops_every_call(store):  # AC-17b
    plan_id = _failed_chain(store)
    store.update_script(plan_id, plan(universe(), step("e", "extraction", universe_run_id=ref("u"), schema_id="s2")))
    assert store.calls(plan_id) == []


def test_an_edit_of_a_re_planned_plan_checks_a_kept_step_that_it_changed(store):
    plan_id = _failed_chain(store)
    store.replan(plan_id, plan(step("r", "report_render", source_ids=[ref("u")])))
    edited = plan(universe(source="elsewhere.csv"), step("r", "report_render", source_ids=[ref("u")]))
    with pytest.raises(ValueError, match="not saved"):
        store.update_script(plan_id, edited, check=lambda entries: [f"{e['params']['source']} not saved"
                                                                    for e in entries if e["kind"] == "universe_build"])


def test_an_edit_of_a_re_planned_plan_keeps_the_done_calls_of_its_kept_steps(store):  # AC-17a
    plan_id = _failed_chain(store)
    store.replan(plan_id, plan(step("r", "report_render", source_ids=[ref("u")])))
    store.update_script(plan_id, plan(universe(), step("r", "report_render", source_ids=[ref("u")]),
                                      step("x", "report_render", source_ids=[ref("u")])))
    [call] = store.calls(plan_id)
    assert (call["seq"], call["status"], call["run_id"]) == (1, "done", "r_1")


def test_retired_plan_is_readable_and_refuses_what_runs_it(client, store):  # AC-14, AC-14a, AC-14b, AC-15
    plan_id = _retired(store)
    assert client.get(f"/api/plans/{plan_id}").json()["script"] == PYTHON_SCRIPT
    for path in ("approve", "run", "replan", "template"):
        res = client.post(f"/api/plans/{plan_id}/{path}", json={"name": "t"})
        assert (res.status_code, res.json()) == (409, {"detail": RETIRED}), path
    res = client.put(f"/api/plans/{plan_id}", json={"budget_usd": 3})
    assert (res.status_code, res.json()["budget_usd"]) == (200, 3)


def test_the_retired_check_comes_before_the_status_check(client, store):
    plan_id = _retired(store, status="done")
    assert client.post(f"/api/plans/{plan_id}/replan").json() == {"detail": RETIRED}


def test_new_steps_replace_a_retired_script(client, store, monkeypatch):
    monkeypatch.setattr(plans, "_check_sources", lambda steps: [])
    plan_id = _retired(store)
    res = client.put(f"/api/plans/{plan_id}", json={"script": plan(universe())})
    assert res.status_code == 200
    assert client.post(f"/api/plans/{plan_id}/approve").status_code == 200


def test_the_worker_fails_a_retired_plan_without_waiting_for_review(store, monkeypatch):  # AC-14c, AC-14d
    monkeypatch.setattr(plan_cli, "_runtime", lambda: ({}, lambda c: False))
    running, waiting = _retired(store, "running"), _retired(store, "awaiting_review")
    store.record_call(waiting, seq=1, kind="universe_build", params={}, status="awaiting_review")
    result = CliRunner().invoke(plan_cli.plan_app, ["worker", "--once"])
    assert result.exit_code == 0, result.stdout
    for plan_id in (running, waiting):
        assert (store.get(plan_id)["status"], store.get(plan_id)["error"]) == ("failed", RETIRED)
    assert store.calls(running) == []


def test_a_retired_template_cannot_be_instantiated(client, store, pg):  # AC-14e
    plan_id = store.create("b", plan(universe()))
    store.approve(plan_id, "alice")
    store.save_template(plan_id, "old", "alice")
    with Session(store.engine) as s, s.begin():
        s.execute(update(ResearchPlanTemplate).values(script=PYTHON_SCRIPT))
    res = client.post("/api/plan-templates/old/instantiate", json={"source": "u.csv"})
    assert (res.status_code, res.json()) == (409, {"detail": RETIRED})


@pytest.mark.parametrize("command", ["approve", "run", "resume", "replan"])
def test_cli_refuses_a_retired_plan_and_leaves_its_status(store, monkeypatch, command):  # AC-14f
    monkeypatch.setattr(plan_cli, "_runtime", lambda: (Stubs().all(), lambda c: True))
    plan_id = _retired(store, "approved")
    args = [command, plan_id] + (["--user", "alice"] if command == "approve" else [])
    result = CliRunner().invoke(plan_cli.plan_app, args)
    assert result.exit_code == 1 and RETIRED in result.stdout
    assert store.get(plan_id)["status"] == "approved"


def test_check_command(tmp_path):  # AC-23, AC-24
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    steps = [universe(), step("d", "document_discovery", universe_run_id=ref("u"))]
    good.write_text(plan(*steps))
    steps[1] = step("d", "document_discovery", universe_run_id=ref("x"))
    bad.write_text(plan(*steps))
    ok = CliRunner().invoke(plan_cli.plan_app, ["check", str(good)])
    assert (ok.exit_code, ok.stdout.strip()) == (0, "ok")
    refused = CliRunner().invoke(plan_cli.plan_app, ["check", str(bad)])
    assert refused.exit_code == 1 and "step d: unknown ref" in refused.stdout


def test_seed_demo_stores_steps(pg):  # AC-13b
    import json

    result = CliRunner().invoke(plan_cli.plan_app, ["seed-demo"])
    assert result.exit_code == 0, result.stdout
    assert json.loads(PlanStore(pg).get(result.stdout.splitlines()[0])["script"])["steps"]


def test_the_interpreter_and_checker_are_gone():  # AC-22
    from pathlib import Path

    folder = Path(plan_worker.__file__).parent
    assert not (folder / "plan_interp.py").exists() and not (folder / "plan_check.py").exists()
