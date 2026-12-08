"""Refine kind `storyline` (spec presentation-agent, slice 3): storyline ops, the turn over HTTP, undo, the turn lock and
a Present report's token totals."""

from __future__ import annotations

import asyncio
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import authorize, current_user
from arp.api.deps import get_reporting_store
from arp.api.main import app
from arp.config import get_settings
from arp.platform.llm.base import LLMUsage
from arp.refine import turns
from arp.refine.agent import RefineOps, run_turn
from arp.refine.storyline_ops import LAST_SLIDE, NO_STORYLINE, NO_SUCH_SLIDE, StorylineOps, apply_storyline_ops
from arp.schemas.reporting import (
    Deck,
    NextAction,
    OutputFormat,
    PresentationOrigin,
    ReportManifest,
    ReportRequest,
    ReportStatus,
    SectionPlan,
    SlideContent,
    Storyline,
    StorylineSlide,
)
from arp.storage.reporting_store import ReportingStore
from tests.test_refine_api import BUSY, USERS, VIEWERS, Env


def demo_storyline() -> Storyline:
    return Storyline(
        title="Q3 climate update",
        slides=[StorylineSlide(headline="A and B compared", purpose="compare", source_refs=["d1"], visual="chart",
                               chart_kind="bar", section=0),
                StorylineSlide(headline="How it works", purpose="explain", source_refs=["d1"], visual="flow", section=1)],
        sections=[SectionPlan(title="Data"), SectionPlan(title="Method")],
        closing=[NextAction(text="Review the data"), NextAction(text="Decide next quarter")],
    )


def apply(ops, storyline=None, request=None):
    return apply_storyline_ops(storyline or demo_storyline(), request or ReportRequest(title="t", qualitative_notes=""), ops)


# --- ops, pure ------------------------------------------------------------------------------------


def test_update_slide():
    st, _, r = apply([{"op": "update_slide", "slide": 2, "headline": "Emissions fell 12%"}])
    assert st.slides[1].headline == "Emissions fell 12%" and st.slides[1].visual == "flow"
    assert r == {"changed": [2], "not_changed": []}


def test_missing_slide_changes_nothing():
    st, req, r = apply([{"op": "delete_slide", "slide": 7}])
    assert st == demo_storyline() and r["not_changed"] == [{"id": 7, "reason": NO_SUCH_SLIDE}] and r["changed"] == []


def test_failing_op_leaves_the_others():
    st, _, r = apply([{"op": "delete_slide", "slide": 9}, {"op": "set_meta", "title": "New title"}])
    assert st.title == "New title" and len(r["not_changed"]) == 1


def test_last_slide_not_deleted():
    st, _, r = apply([{"op": "delete_slide", "slide": 1}, {"op": "delete_slide", "slide": 1}])
    assert [s.headline for s in st.slides] == ["How it works"]
    assert r["not_changed"] == [{"id": 1, "reason": LAST_SLIDE}]


def test_add_then_move_keeps_changed_position():
    st, _, r = apply([{"op": "add_slide", "at": 1, "headline": "Agenda", "purpose": "frame"},
                      {"op": "move_slide", "slide": 1, "to": 3}])
    assert [s.headline for s in st.slides] == ["A and B compared", "How it works", "Agenda"]
    assert r["changed"] == [3]


def test_add_slide_without_purpose_refused():
    st, _, r = apply([{"op": "add_slide", "at": 1, "headline": "Agenda"}])
    assert len(st.slides) == 2 and r["not_changed"][0]["id"] is None


def test_sections_shift_slide_indexes():
    st, _, _ = apply([{"op": "add_section", "at": 0, "title": "Intro"}])
    assert [s.title for s in st.sections] == ["Intro", "Data", "Method"] and [s.section for s in st.slides] == [1, 2]
    st, _, _ = apply([{"op": "delete_section", "index": 0}])
    assert [s.title for s in st.sections] == ["Method"] and [s.section for s in st.slides] == [None, 0]
    st, _, r = apply([{"op": "update_section", "index": 5, "title": "x"}])
    assert st == demo_storyline() and len(r["not_changed"]) == 1


def test_settings_write_the_request():
    _, req, r = apply([{"op": "set_settings", "profile": "executive", "max_slides": 5, "theme": "dark"}])
    assert (req.deck.profile, req.deck.max_slides, req.layout.theme) == ("executive", 5, "dark") and not r["not_changed"]
    _, req, r = apply([{"op": "set_settings", "max_slides": 99}, {"op": "set_settings", "theme": "blue"},
                       {"op": "set_settings", "profile": "nope"}])
    assert req.deck.max_slides == 12 and req.layout.theme == "light" and len(r["not_changed"]) == 3


def test_storyline_limits_refuse_the_op():
    st, _, r = apply([{"op": "set_closing", "actions": [{"text": "Only one"}]},
                      {"op": "set_meta", "title": "one two three four five six seven eight nine ten eleven"}])
    assert st == demo_storyline() and len(r["not_changed"]) == 2
    st, _, r = apply([{"op": "set_closing", "actions": [{"text": "One"}, {"text": "Two"}, {"text": "Three"}]}])
    assert len(st.closing) == 3 and not r["not_changed"]


def test_turn_never_approves():
    approved = demo_storyline().model_copy(update={"approved": True})
    st, _, _ = apply([], storyline=approved)
    assert st.approved is False


# --- the turn over HTTP ---------------------------------------------------------------------------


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
    with TestClient(app) as c:
        yield Env(c, who, folder, reports)
    app.dependency_overrides.pop(current_user, None)
    app.dependency_overrides.pop(get_reporting_store, None)


def _present(store: ReportingStore, status=ReportStatus.STORYLINE_READY, deck=False) -> str:
    man = ReportManifest(title="Q3 climate update", output_format=OutputFormat.HOUSE_DECK, status=status,
                         presentation=PresentationOrigin(created_by="alice", source_kind="brief"),
                         input_tokens=1000, output_tokens=200)
    store.save_manifest(man)
    store.save_request(man.report_id, ReportRequest(title="Q3 climate update", qualitative_notes=""))
    store.save_storyline(man.report_id, demo_storyline().model_copy(update={"approved": status != ReportStatus.STORYLINE_READY}))
    if deck:
        store.save_deck(man.report_id, Deck(title="Q3", slides=[
            SlideContent(headline="One", layout="bullets", variant="three", slots={"items": ["x"]})]))
    return man.report_id


@pytest.fixture
def S(env):
    return _present(env.reports)


def storyline_ops(env, ops, **extra):
    env.stand_in("StorylineOps", {"output": {"reply": "Done", "ops": ops}, **extra})


def test_storyline_turn_and_undo(env, S):  # AC-9, AC-10
    before = env.as_("alice").get(f"/api/reports/{S}/storyline").json()
    storyline_ops(env, [{"op": "update_slide", "slide": 2, "headline": "Emissions fell 12%"},
                        {"op": "set_settings", "theme": "dark"}])
    out = env.wait(env.turn("storyline", S, "sharpen slide 2"))
    assert out["status"] == "done" and 2 in out["changed"]
    assert env.as_("alice").get(f"/api/reports/{S}/storyline").json()["slides"][1]["headline"] == "Emissions fell 12%"
    assert env.reports.load_request(S).layout.theme == "dark"
    assert env.undo("storyline", S).status_code == 200
    assert env.as_("alice").get(f"/api/reports/{S}/storyline").json() == before
    assert env.reports.load_request(S).layout.theme == "light"


def test_storyline_turn_failing_op(env, S):  # AC-9b
    before = env.as_("alice").get(f"/api/reports/{S}/storyline").json()
    storyline_ops(env, [{"op": "delete_slide", "slide": 7}])
    out = env.wait(env.turn("storyline", S))
    assert out["status"] == "done" and len(out["not_changed"]) == 1
    assert env.as_("alice").get(f"/api/reports/{S}/storyline").json() == before
    assert env.undo("storyline", S).json()["detail"] == "Nothing to undo."


def test_storyline_turn_on_built_report_409(env):  # AC-9c
    rid = _present(env.reports, status=ReportStatus.COMPLETED, deck=True)
    r = env.as_("alice").post(f"/api/refine/storyline/{rid}/turns", json={"message": "x"})
    assert (r.status_code, r.json()["detail"]) == (409, NO_STORYLINE)
    assert env.undo("storyline", rid).json()["detail"] == NO_STORYLINE


def test_storyline_unknown_report_404(env):
    r = env.as_("alice").post("/api/refine/storyline/rpt_nope/turns", json={"message": "x"})
    assert (r.status_code, r.json()["detail"]) == (404, "Report not found")


def test_storyline_second_turn_409(env, S):  # AC-11
    storyline_ops(env, [], delay_seconds=2)
    tid = env.turn("storyline", S)
    r = env.as_("alice").post(f"/api/refine/storyline/{S}/turns", json={"message": "again"})
    assert (r.status_code, r.json()["detail"]) == (409, BUSY)
    env.wait(tid)


def test_storyline_viewer_403(env, S):
    r = env.as_("vic").post(f"/api/refine/storyline/{S}/turns", json={"message": "x"})
    assert (r.status_code, r.json()["detail"]) == (403, VIEWERS)


def test_storyline_undo_refused_after_later_edit(env, S):
    storyline_ops(env, [{"op": "set_meta", "title": "New title"}])
    env.wait(env.turn("storyline", S))
    env.as_("alice").put(f"/api/reports/{S}/storyline", json={**demo_storyline().model_dump(mode="json"), "title": "Hand"})
    r = env.undo("storyline", S)
    assert r.status_code == 409 and env.reports.load_storyline(S).title == "Hand"


# --- token totals ---------------------------------------------------------------------------------


class _FakeLLM:
    def __init__(self, out):
        self.out = out

    async def complete_structured(self, **_):
        return self.out, LLMUsage(input_tokens=100, output_tokens=20)


@pytest.mark.parametrize("kind", ["deck", "storyline"])
def test_present_turn_adds_tokens(pg, tmp_path, kind):  # AC-24
    store = ReportingStore(tmp_path / "reports", tmp_path / "tpl")
    rid = _present(store, deck=True)
    tid = turns.start_turn(kind, rid, "alice", "m")
    asyncio.run(run_turn(tid, kind, rid, "m", [], _FakeLLM(RefineOps(reply="ok", ops=[])), store, today=date(2026, 11, 28)))
    man = store.load_manifest(rid)
    assert (man.input_tokens, man.output_tokens) == (1100, 220)


def test_non_present_turn_keeps_tokens(pg, tmp_path):
    store = ReportingStore(tmp_path / "reports", tmp_path / "tpl")
    rid = _present(store, deck=True)
    man = store.load_manifest(rid)
    man.presentation = None
    store.save_manifest(man)
    tid = turns.start_turn("deck", rid, "alice", "m")
    asyncio.run(run_turn(tid, "deck", rid, "m", [], _FakeLLM(RefineOps(reply="ok", ops=[])), store, today=date(2026, 11, 28)))
    assert store.load_manifest(rid).input_tokens == 1000


def test_storyline_prompt_carries_document(pg, tmp_path):
    store = ReportingStore(tmp_path / "reports", tmp_path / "tpl")
    rid = _present(store)
    seen = {}

    class _Spy(_FakeLLM):
        async def complete_structured(self, **kw):
            seen.update(kw)
            return await super().complete_structured(**kw)

    tid = turns.start_turn("storyline", rid, "alice", "m")
    asyncio.run(run_turn(tid, "storyline", rid, "shorter please", [], _Spy(StorylineOps(reply="ok", ops=[])), store,
                         today=date(2026, 11, 28)))
    assert seen["output_model"] is StorylineOps
    assert "shorter please" in seen["prompt"] and json.dumps("How it works") in seen["prompt"]


def test_section_out_of_range_refused():
    st, _, r = apply([{"op": "update_slide", "slide": 1, "section": 5}, {"op": "add_slide", "at": 1, "headline": "X",
                                                                            "purpose": "p", "section": -1}])
    assert st == demo_storyline() and len(r["not_changed"]) == 2


def test_hand_edit_during_turn_is_kept(env, S):  # A2: a turn never overwrites an edit it has no undo for
    storyline_ops(env, [{"op": "set_meta", "title": "Turn title"}], delay_seconds=2)
    tid = env.turn("storyline", S)
    hand = {**demo_storyline().model_dump(mode="json"), "title": "Hand"}
    assert env.as_("alice").put(f"/api/reports/{S}/storyline", json=hand).status_code == 200
    out = env.wait(tid)
    assert out["status"] == "failed" and "changed while this turn ran" in out["error"]
    assert env.reports.load_storyline(S).title == "Hand"
    assert env.undo("storyline", S).json()["detail"] == "Nothing to undo."
