"""Analyst runs API, slice C (spec analyst-agent-lab AC-9..12): start, poll, and the universe step on a stored theme run."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from arp.analyst import steps as analyst_steps
from arp.analyst.models import AnalystBrief, AnalystPackage, BriefTheme, RunBudget, ThemeStatus
from arp.analyst.run import STEP_NAMES
from arp.api.auth import authorize
from arp.api.deps import get_llm_client
from arp.api.main import app
from arp.api.routers import analyst_runs
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.job_runtime.job_manager import JobManager
from tests.test_analyst_run import StandInLLM, calling, match


@pytest.fixture
def api(pg):
    llm = StandInLLM()
    app.dependency_overrides[get_llm_client] = lambda: llm
    app.dependency_overrides.pop(authorize, None)
    client = TestClient(app)
    client.llm = llm
    yield client
    app.dependency_overrides.pop(get_llm_client, None)


def seed_brief(pg, *, confirmed=True, status=ThemeStatus.RATIFIED) -> str:
    theme = BriefTheme(catalog_id="cat_1", name="Grid-scale battery storage", taxonomy_id="tax_1", taxonomy_version=1, status=status) \
        if status != ThemeStatus.MISSING else BriefTheme()
    b = AnalystBrief(question="Netzspeicher", language="de", theme=theme, confirmed=confirmed)
    JsonDocumentRepo(pg, "analyst_briefs").put(b.brief_id, b.model_dump(mode="json"))
    return b.brief_id


def fake_steps(monkeypatch, started: list[str]) -> None:
    monkeypatch.setattr(analyst_runs, "default_steps", lambda *_: {n: calling(n, started) for n in STEP_NAMES})


def test_ac9_start_then_poll_a_complete_run(api, pg, monkeypatch):
    started: list[str] = []
    fake_steps(monkeypatch, started)
    started_run = api.post("/api/analyst/runs", json={"brief_id": seed_brief(pg)})
    assert started_run.status_code == 202 and started_run.json()["status"] == "running"
    run = api.get(f"/api/analyst/runs/{started_run.json()['run_id']}").json()
    assert run["status"] == "complete" and run["budget"] == {"time_budget_s": 600.0, "cost_budget_usd": 5.0}
    assert [s["name"] for s in run["trace"]["steps"]] == list(STEP_NAMES) == started
    assert all("seconds" in s and "cost_usd" in s for s in run["trace"]["steps"])
    assert AnalystPackage.model_validate(run).brief.confirmed


def test_ac10_time_budget_from_the_request(api, pg, monkeypatch):
    fake_steps(monkeypatch, [])
    api.llm.delay = 2
    run_id = api.post("/api/analyst/runs", json={"brief_id": seed_brief(pg), "time_budget_s": 1}).json()["run_id"]
    run = api.get(f"/api/analyst/runs/{run_id}").json()
    assert (run["status"], run["partial_reason"]) == ("partial", "time_budget")


def test_ac11_cost_budget_from_the_request(api, pg, monkeypatch):
    fake_steps(monkeypatch, [])
    api.llm.input_tokens = 5000
    run_id = api.post("/api/analyst/runs", json={"brief_id": seed_brief(pg), "cost_budget_usd": 0.01}).json()["run_id"]
    run = api.get(f"/api/analyst/runs/{run_id}").json()
    assert (run["status"], run["partial_reason"]) == ("partial", "cost_budget")


def test_ac12_missing_theme_with_the_real_steps(api, pg):
    run_id = api.post("/api/analyst/runs", json={"brief_id": seed_brief(pg, status=ThemeStatus.MISSING)}).json()["run_id"]
    run = api.get(f"/api/analyst/runs/{run_id}").json()
    assert (run["status"], run["partial_reason"]) == ("partial", "cold_theme")
    assert "Thema nicht im Katalog" in run["open_points"]


def test_unknown_brief_unconfirmed_brief_and_unknown_run(api, pg):
    assert api.post("/api/analyst/runs", json={"brief_id": "brief_nope"}).status_code == 404
    unconfirmed = seed_brief(pg, confirmed=False)
    assert api.post("/api/analyst/runs", json={"brief_id": unconfirmed}).status_code == 409
    assert api.get("/api/analyst/runs/arun_nope").status_code == 404
    assert api.post("/api/analyst/runs", json={"brief_id": unconfirmed, "time_budget_s": 0}).status_code == 422


def theme_run(pg, tmp_path, taxonomy_version=1, matches=()):
    store = RunStore(pg, tmp_path)
    run_id = JobManager(store).create_run(
        "theme", {"taxonomy_id": "tax_1", "taxonomy_version": taxonomy_version}, company_count=len(matches)).run_id
    store.append_result(run_id, {"company_matches": [m.model_dump(mode="json") for m in matches]})
    JobManager(store).finish_run(run_id)
    return store


def test_universe_step_reads_the_theme_run_of_the_briefs_taxonomy_version(pg, tmp_path):
    store = theme_run(pg, tmp_path, taxonomy_version=2, matches=[match("old", "Old")])
    theme_run(pg, tmp_path, matches=[match("c1", "Acme")])
    pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="q", language="de", theme=BriefTheme(taxonomy_id="tax_1", taxonomy_version=1, status=ThemeStatus.RATIFIED)))
    asyncio.run(analyst_steps.universe_step(store)(pkg, None))
    assert [m.name for m in pkg.universe] == ["Acme"]


def test_universe_step_without_a_finished_theme_run_is_a_cold_theme(pg, tmp_path):
    pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="q", language="de", theme=BriefTheme(taxonomy_id="tax_1", taxonomy_version=3, status=ThemeStatus.RATIFIED)))
    with pytest.raises(analyst_steps.StopRun) as stop:
        asyncio.run(analyst_steps.universe_step(RunStore(pg, tmp_path))(pkg, None))
    assert stop.value.reason == "cold_theme"


def test_fill_gaps_adds_one_page_for_members_without_evidence(monkeypatch):
    from arp.analyst.models import UniverseMember
    from arp.retrieval import evidence as ev

    def fake_find(req, settings):
        if req.company_id == "c3":
            raise ValueError("no index")
        passages = [] if req.company_id == "c2" else [type("P", (), {"doc_id": "d9", "page": 7, "text": "x" * 400})()]
        return type("E", (), {"passages": passages})()

    monkeypatch.setattr(ev, "find_evidence", fake_find)
    pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="q", language="de", theme=BriefTheme(name="Storage", status=ThemeStatus.RATIFIED), include=["battery"]))
    pkg.universe = [UniverseMember(company_id=c, name=n, role="minor", reason="r") for c, n in (("c1", "One"), ("c2", "Two"), ("c3", "Three"))]
    asyncio.run(analyst_steps.fill_gaps_step(None)(pkg, None))
    assert [(e.doc_id, e.page, len(e.quote)) for e in pkg.universe[0].evidence] == [("d9", 7, 300)]
    assert pkg.open_points == ["Kein Seitenbeleg für Two", "Kein Seitenbeleg für Three"]


def test_a_run_left_running_past_twice_its_budget_reads_as_failed_and_stale(api, pg):
    brief = AnalystBrief(question="q", language="de", theme=BriefTheme(), confirmed=True)
    runs = JsonDocumentRepo(pg, "analyst_runs")
    for run_id, minutes_ago in (("arun_old", 21), ("arun_young", 19)):
        started = (datetime.now(UTC) - timedelta(minutes=minutes_ago)).isoformat()
        pkg = AnalystPackage(run_id=run_id, brief=brief, status="running", budget=RunBudget(time_budget_s=600), started_at=started)
        runs.put(run_id, pkg.model_dump(mode="json"))
    old, young = api.get("/api/analyst/runs/arun_old").json(), api.get("/api/analyst/runs/arun_young").json()
    assert (old["status"], old["partial_reason"]) == ("failed", "stale")
    assert (young["status"], young["partial_reason"]) == ("running", None)


def test_runs_list_filters_by_brief_and_every_run_carries_its_brief_id(api, pg, monkeypatch):
    fake_steps(monkeypatch, [])
    first, second = seed_brief(pg), seed_brief(pg)
    mine = [api.post("/api/analyst/runs", json={"brief_id": first}).json()["run_id"] for _ in range(2)]
    other = api.post("/api/analyst/runs", json={"brief_id": second}).json()["run_id"]
    listed = api.get("/api/analyst/runs", params={"brief_id": first}).json()
    assert [r["run_id"] for r in listed] == mine[::-1] and {r["brief_id"] for r in listed} == {first}  # newest first
    assert {r["run_id"] for r in api.get("/api/analyst/runs").json()} == {*mine, other}
    assert api.get(f"/api/analyst/runs/{other}").json()["brief_id"] == second
    assert api.get("/api/analyst/runs", params={"brief_id": "brief_nope"}).json() == []
