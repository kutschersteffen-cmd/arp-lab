"""Present mode's API (spec presentation-agent, slice 1): create from a brief or a source thread, list, Sources view,
the inbox row and the refine thread filter, over HTTP with the stand-in model."""
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from arp.agent.explorations import ExplorationStore
from arp.agent_board.store import BoardStore
from arp.api.auth import Principal, authorize, current_user
from arp.api.deps import get_reporting_store
from arp.api.main import app
from arp.config import get_settings
from arp.db.runs import RunStore
from arp.orchestration.ask_store import AskStore
from arp.orchestration.plan_store import PlanStore
from arp.schemas.common import RunManifest
from arp.schemas.reporting import (
    Deck,
    OutputFormat,
    PresentationOrigin,
    ReportManifest,
    ReportStatus,
    SlideContent,
)
from arp.storage.reporting_store import ReportingStore
from tests.plan_fixtures import plan, universe
from tests.postgres_helpers import replace_results

USERS = {"alice": Principal(user_id="alice", name="alice", role="analyst"),
         "vic": Principal(user_id="vic", name="vic", role="viewer")}
D1 = {"dataset_id": "d1", "name": "d1", "columns": [{"name": "name", "kind": "category"}, {"name": "value", "kind": "number"}],
      "rows": [{"name": "A", "value": 10}, {"name": "B", "value": 20}]}
STORYLINE = {"title": "Q3 climate update", "slides": [
    {"headline": "A and B compared", "purpose": "compare", "visual": "chart", "chart_kind": "bar", "source_refs": ["d1"]},
    {"headline": "How it works", "purpose": "explain", "visual": "flow", "source_refs": ["d1"]}],
    "closing": [{"text": "Review the numbers"}, {"text": "Agree next steps"}]}
SCRIPT = plan(universe())


class Env:
    def __init__(self, client, who, folder, reports, dsn):
        self.client, self.who, self.folder, self.reports, self.dsn = client, who, folder, reports, dsn

    def as_(self, name):
        self.who["user"] = USERS[name]
        return self.client

    def stand_in(self, name, output):
        (self.folder / "model" / f"{name}.json").write_text(json.dumps({"output": output}))

    def model_calls(self):
        path = self.folder / "calls.jsonl"
        return [c["name"] for c in map(json.loads, path.read_text().splitlines()) if c["kind"] == "model"] if path.exists() else []

    def post(self, user="alice", **body):
        return self.as_(user).post("/api/agent/presentations", json={"prompt": "Q3 climate update", "datasets": [D1], **body})

    def create(self, **body):
        r = self.post(**body)
        assert r.status_code == 202, r.text
        return r.json()["report_id"]

    def wait(self, rid, timeout=20.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            m = self.client.get(f"/api/reports/{rid}").json()
            if m["status"] not in ("pending", "planning"):
                return m
            time.sleep(0.05)
        raise AssertionError(f"report {rid} still gathering")

    def sources(self, rid):
        return self.client.get(f"/api/agent/presentations/{rid}").json()


@pytest.fixture
def env(pg, tmp_path, monkeypatch):
    folder = tmp_path / "standins"
    (folder / "model").mkdir(parents=True)
    monkeypatch.setenv("ARP_STANDINS_DIR", str(folder))
    monkeypatch.delenv("ARP_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    get_settings.cache_clear()
    who = {"user": USERS["alice"]}
    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides[current_user] = lambda: who["user"]
    reports = ReportingStore(tmp_path / "reports", tmp_path / "tpl")
    app.dependency_overrides[get_reporting_store] = lambda: reports
    e = None
    with TestClient(app) as c:
        e = Env(c, who, folder, reports, pg)
        e.stand_in("GatherPlan", {"reads": []})
        e.stand_in("Storyline", STORYLINE)
        yield e
    app.dependency_overrides.pop(current_user, None)
    app.dependency_overrides.pop(get_reporting_store, None)


def test_brief_drafts_a_storyline_and_waits_for_review(env):  # AC-1b, AC-3, AC-7, AC-8
    rid = env.create()
    first = env.client.get(f"/api/reports/{rid}").json()
    assert first["presentation"] == {"created_by": "alice", "source_kind": "brief", "source_id": None}
    assert first["output_format"] == "house_deck"
    m = env.wait(rid)
    assert m["status"] == "storyline_ready" and m["has_deck"] is False and m["presentation"]["source_kind"] == "brief"
    story = env.client.get(f"/api/reports/{rid}/storyline").json()
    assert [s["headline"] for s in story["slides"]] == ["A and B compared", "How it works"] and story["approved"] is False
    assert "SlideContent" not in env.model_calls() and env.model_calls().count("GatherPlan") == 1
    rows = [r for r in env.client.get("/api/agent/inbox").json() if r.get("report_id") == rid]
    assert rows == [{"kind": "storyline_review", "report_id": rid, "title": "Review storyline: Q3 climate update",
                     "href": f"#/agent/presentation/{rid}", "plan_id": None, "seq": None, "exploration_id": None}]
    assert env.sources(rid) == {"run_refs": [], "datasets": [{"dataset_id": "d1", "name": "d1", "rows": 2}],
                                "notes": "", "images": [], "theme": "light"}


def test_viewer_cannot_create(env):  # AC-1c
    before = env.client.get("/api/agent/presentations").json()
    r = env.post(user="vic", prompt="x")
    assert r.status_code == 403 and r.json() == {"detail": "Viewers cannot change documents."}
    assert env.client.get("/api/agent/presentations").json() == before


def test_list_has_only_present_reports_newest_first(env):  # AC-2b
    def seed(status, title):
        m = ReportManifest(title=title, output_format=OutputFormat.HOUSE_DECK, status=status,
                           presentation=PresentationOrigin(created_by="alice", source_kind="brief"))
        env.reports.save_manifest(m)
        time.sleep(0.01)
        return m.report_id

    ids = [seed(s, t) for s, t in [(ReportStatus.STORYLINE_READY, "a"), (ReportStatus.COMPLETED, "b"), (ReportStatus.FAILED, "c")]]
    env.reports.save_manifest(ReportManifest(title="builder", output_format=OutputFormat.HOUSE_DECK))
    rows = env.client.get("/api/agent/presentations").json()
    assert [r["report_id"] for r in rows] == ids[::-1]
    assert rows[0] == {**rows[0], "status": "failed", "source_kind": "brief", "source_id": None, "has_deck": False}
    assert set(rows[0]) == {"report_id", "title", "status", "source_kind", "source_id", "has_deck", "deck_edited_since_render",
                            "input_tokens", "output_tokens", "updated_at"}
    # the inbox only lists the one awaiting review
    assert [r["report_id"] for r in env.client.get("/api/agent/inbox").json() if r["kind"] == "storyline_review"] == [ids[0]]


def test_sources_view_404s(env):
    plain = ReportManifest(title="builder", output_format=OutputFormat.HOUSE_DECK)
    env.reports.save_manifest(plain)
    for rid in (plain.report_id, "rpt_nope", "a b"):
        r = env.client.get(f"/api/agent/presentations/{rid}")
        assert r.status_code == 404 and r.json() == {"detail": "Report not found"}
    assert not (env.reports.reports_dir / "rpt_nope").exists()


def test_run_refs_load_their_datasets(env, tmp_path):  # AC-4
    runs = RunStore(env.dsn, tmp_path / "runs")
    runs.save_manifest(RunManifest(run_id="run_1", run_type="theme"))
    replace_results(runs, "run_1", [{"company": "Acme", "revenue": 42.5}])
    rid = env.create(run_refs=[{"kind": "run", "ref_id": "run_1"}])
    assert env.wait(rid)["status"] == "storyline_ready"
    got = env.sources(rid)
    assert got["run_refs"] == ["run_1"] and sorted(d["dataset_id"] for d in got["datasets"]) == ["d1", "run_run_1"]


def test_heavy_reads_are_dropped_and_one_presentation_run_made(env):  # AC-5
    env.stand_in("GatherPlan", {"reads": [{"capability_id": "universe_build", "args": {}},
                                          {"capability_id": "extraction", "args": {}}]})
    before = {r["run_id"] for r in env.client.get("/api/runs").json()["runs"]}
    rid = env.create(prompt="x")
    assert env.wait(rid)["status"] == "storyline_ready"
    new = [r for r in env.client.get("/api/runs").json()["runs"] if r["run_id"] not in before]
    assert [r["run_type"] for r in new] == ["presentation"]
    assert [d["dataset_id"] for d in env.sources(rid)["datasets"]] == ["d1"]


def _exploration(dsn, accepted):
    store = ExplorationStore(dsn)
    e = store.add(question="q", code="c", run={"status": "done", "result": {"answer": 1}, "error": None, "tool_calls": []},
                  model=None)
    if accepted:
        store.accept(e["id"], "alice")
    return e["id"]


def test_accepted_exploration_seeds_board_blocks(env):  # AC-4c
    eid = _exploration(env.dsn, accepted=True)
    board = BoardStore(env.dsn)
    b1 = board.create("exploration", eid, "table", "T", {"columns": ["n", "v"], "rows": [["A", 1], ["B", 2]]})["id"]
    b2 = board.create("exploration", eid, "note", "N", "a note")["id"]
    rid = env.create(source={"kind": "exploration", "id": eid})
    m = env.wait(rid)
    assert m["status"] == "storyline_ready" and m["presentation"]["source_id"] == eid
    got = env.sources(rid)
    assert {"dataset_id": f"board_{b1}", "name": f"board_{b1}", "rows": 2} in got["datasets"]
    assert f"Source: board {b2}" in got["notes"].splitlines()


@pytest.mark.parametrize("source, status, detail", [
    ({"kind": "plan", "id": "nope"}, 404, "Source thread not found"),  # AC-6b
    ({"kind": "exploration", "id": "e1"}, 404, "Source thread not found"),  # AC-6c
    ({"kind": "ask", "id": "nope"}, 404, "Source thread not found"),
])
def test_unknown_sources(env, source, status, detail):
    before = env.client.get("/api/agent/presentations").json()
    r = env.post(source=source)
    assert (r.status_code, r.json()) == (status, {"detail": detail})
    assert env.client.get("/api/agent/presentations").json() == before


def test_unaccepted_exploration_is_422(env):  # AC-6
    eid = _exploration(env.dsn, accepted=False)
    r = env.post(source={"kind": "exploration", "id": eid})
    assert (r.status_code, r.json()) == (422, {"detail": "Only an accepted exploration can seed a deck"})
    assert env.client.get("/api/agent/presentations").json() == []


def test_ask_thread_answer_becomes_a_note(env):  # AC-4e, AC-6d
    asks = AskStore(env.dsn)
    a1 = asks.add(thread_id=None, question="q", asked_by="alice", tool="portfolio", response={"answer_text": "old"})["id"]
    asks.add(thread_id=a1, question="q2", asked_by="alice", tool="portfolio", response={"answer_text": "Scope 1 fell 12%"})
    asks.add(thread_id=a1, question="q3", asked_by="alice", error="boom")  # failed: not an answer
    a2 = asks.add(thread_id=None, question="q", asked_by="alice", error="boom")["id"]
    rid = env.create(source={"kind": "ask", "id": a1})
    assert env.wait(rid)["status"] == "storyline_ready"
    assert "Source: ask " + a1 + "\nScope 1 fell 12%" in env.sources(rid)["notes"]
    r = env.post(source={"kind": "ask", "id": a2})
    assert (r.status_code, r.json()) == (404, {"detail": "Source thread not found"})


def test_ask_answer_without_a_tool_counts_as_answered(env):
    a1 = AskStore(env.dsn).add(thread_id=None, question="q", asked_by="alice", response={"answer_text": "No tool fits"})["id"]
    rid = env.create(source={"kind": "ask", "id": a1})
    assert env.wait(rid)["status"] == "storyline_ready"
    assert "Source: ask " + a1 + "\nNo tool fits" in env.sources(rid)["notes"]


def test_plan_step_runs_become_run_refs(env, tmp_path):  # AC-4d
    runs = RunStore(env.dsn, tmp_path / "runs")
    runs.save_manifest(RunManifest(run_id="run_1", run_type="theme"))
    replace_results(runs, "run_1", [{"company": "Acme", "revenue": 42.5}])
    plans = PlanStore(env.dsn)
    pid = plans.create("brief", SCRIPT)
    plans.record_call(pid, seq=1, kind="universe_build", params={}, status="done")
    plans.update_call(pid, 1, result_ref="run:run_1")
    rid = env.create(source={"kind": "plan", "id": pid})
    assert env.wait(rid)["status"] == "storyline_ready"
    assert env.sources(rid)["run_refs"] == ["run_1"]
    assert not [r for r in env.client.get("/api/agent/inbox").json() if r.get("report_id") == rid]  # plan: step_review only


def test_failed_gathering_marks_the_report_failed(env):
    rid = env.create(template_id="tpl_missing")
    m = env.wait(rid)
    assert m["status"] == "failed" and m["error"]


def test_present_reports_are_not_refine_threads_or_documents(env):  # AC-27
    present = ReportManifest(title="P", output_format=OutputFormat.HOUSE_DECK, status=ReportStatus.COMPLETED,
                             presentation=PresentationOrigin(created_by="alice", source_kind="brief"))
    plain = ReportManifest(title="B", output_format=OutputFormat.HOUSE_DECK, status=ReportStatus.COMPLETED)
    for m in (present, plain):
        env.reports.save_manifest(m)
        env.reports.save_deck(m.report_id, Deck(title=m.title, slides=[SlideContent(headline="h", layout="", variant="")]))
    from arp.refine.turns import finish_turn, start_turn

    for m in (present, plain):
        finish_turn(start_turn("deck", m.report_id, "alice", "m"), "done")
    assert [t["doc_id"] for t in env.client.get("/api/refine/threads").json()] == [plain.report_id]
    assert [d["doc_id"] for d in env.client.get("/api/refine/documents").json() if d["kind"] == "deck"] == [plain.report_id]
