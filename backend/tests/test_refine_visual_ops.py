"""Refine deck ops on house-deck slides with a typed `visual` (spec presentation-agent, slice 2)."""

import asyncio
import json
from datetime import date

import pytest
from sqlalchemy import select

from arp.db import models as m
from arp.db.session import transaction
from arp.refine import turns
from arp.refine.agent import run_turn
from arp.refine.deck_ops import apply_deck_ops
from arp.refine.undo import undo_last
from arp.refine.visual_ops import ONE_SLIDE
from arp.schemas.chart_specs import ChartSpec
from arp.schemas.reporting import (
    ColumnKind,
    DatasetColumn,
    Deck,
    Finding,
    QuantitativeDataset,
    ReportManifest,
    ReportRequest,
    SlideContent,
)
from arp.schemas.visuals import Chart, Cover, Flow, NextSteps
from arp.standins import StandInLLMClient
from arp.storage.reporting_store import ReportingStore

D1 = QuantitativeDataset(dataset_id="d1", name="d1", columns=[DatasetColumn(name="name", kind=ColumnKind.CATEGORY),
                                                              DatasetColumn(name="value")],
                         rows=[{"name": "A", "value": 10}, {"name": "B", "value": 20}])


def _deck() -> Deck:
    """The spec's demo deck shape: cover, chart on d1, flow (2 steps, 1 arrow), next steps."""
    chart = Chart(data=ChartSpec(dataset_id="d1", category_column="name", value_columns=["value"]), kind="bar")
    return Deck(title="Q3 climate update", slides=[
        SlideContent(headline="Q3 climate update", visual=Cover(title="Q3 climate update")),
        SlideContent(headline="A and B compared", visual=chart),
        SlideContent(headline="How it works", visual=Flow(mermaid="flowchart LR\n  s1[Collect] --> s2[Report]")),
        SlideContent(headline="Next steps", visual=NextSteps(actions=[{"text": "Do one"}, {"text": "Do two"}])),
    ])


def _request() -> ReportRequest:
    return ReportRequest(title="Q3 climate update", qualitative_notes="", datasets=[D1])


def _ops(ops, deck=None, request=None):
    return apply_deck_ops(deck or _deck(), ops, [D1], "", request=request)


def test_replace_visual():  # AC-13
    deck = _deck()
    out, res = _ops([{"op": "replace_visual", "slide": 2, "visual": {"type": "points", "points": ["A rose", "B rose", "C fell"]}}], deck)
    assert out.slides[1].visual.type == "points" and res["changed"] == [2]
    assert out.slides[0] == deck.slides[0] and out.slides[2] == deck.slides[2]


def test_replace_visual_invalid_is_not_changed():  # AC-13c
    out, res = _ops([{"op": "replace_visual", "slide": 2, "visual": {"type": "points", "points": ["only one"]}}])
    assert out.slides[1].visual.type == "chart"
    assert [n["id"] for n in res["not_changed"]] == [2] and res["changed"] == []


def test_replace_visual_unknown_dataset_is_not_changed():
    v = {"type": "chart", "kind": "bar", "data": {"dataset_id": "nope", "category_column": "name", "value_columns": ["value"]}}
    out, res = _ops([{"op": "replace_visual", "slide": 2, "visual": v}])
    assert out.slides[1].visual.data.dataset_id == "d1" and [n["id"] for n in res["not_changed"]] == [2]


def test_add_slide_first():  # AC-13b
    out, res = _ops([{"op": "add_slide", "after": 0, "text": "Agenda", "visual": {"type": "section", "number": 1, "title": "Agenda"}}])
    assert [s.headline for s in out.slides][:2] == ["Agenda", "Q3 climate update"] and len(out.slides) == 5
    assert res["changed"] == [1]


def test_add_slide_after_and_bad_position():
    out, res = _ops([{"op": "add_slide", "after": 2, "text": "More", "visual": {"type": "points", "points": ["a", "b", "c"]}},
                     {"op": "add_slide", "after": 9, "text": "x", "visual": {"type": "points", "points": ["a", "b", "c"]}}])
    assert out.slides[2].headline == "More" and res["changed"] == [3]
    assert res["not_changed"] == [{"id": None, "reason": "no such position"}]


def test_set_chart_kind():  # AC-14
    out, res = _ops([{"op": "set_chart_kind", "slide": 2, "kind": "line"}])
    assert out.slides[1].visual.kind == "line" and res["changed"] == [2]


def test_set_chart_kind_that_does_not_fit():  # AC-14b
    out, res = _ops([{"op": "set_chart_kind", "slide": 2, "kind": "heatmap"}])
    assert out.slides[1].visual.kind == "bar" and [n["id"] for n in res["not_changed"]] == [2]


def test_set_flow_mermaid():  # AC-15 (labels; the layout is laid out after the ops)
    out, res = _ops([{"op": "set_flow_mermaid", "slide": 3, "mermaid": "flowchart LR\n  a[Start] --> b[End]"}])
    v = out.slides[2].visual
    assert [s.label for s in v.steps] == ["Start", "End"] and len(v.arrows) == 1 and v.layout is None
    assert res["changed"] == [3]


def test_set_flow_mermaid_that_does_not_parse():  # AC-15b
    deck = _deck()
    out, res = _ops([{"op": "set_flow_mermaid", "slide": 3, "mermaid": "flowchart LR\n  a -->"}], deck)
    assert out.slides[2] == deck.slides[2] and [n["id"] for n in res["not_changed"]] == [3]


def test_set_emphasis():  # AC-28b
    out, res = _ops([{"op": "set_emphasis", "slide": 3, "index": 9}])
    assert [n["id"] for n in res["not_changed"]] == [3] and out.slides[2].visual.emphasis is None
    out, res = _ops([{"op": "set_emphasis", "slide": 3, "index": 1}, {"op": "set_emphasis", "slide": 4, "index": 1}])
    assert out.slides[2].visual.emphasis == out.slides[2].visual.steps[1].id and out.slides[3].visual.emphasis == 1
    _, res = _ops([{"op": "set_emphasis", "slide": 2, "index": 0}])
    assert res["not_changed"] == [{"id": 2, "reason": "this visual has no emphasis"}]


def test_flow_emphasis_survives_a_reload():  # AC-28b: a saved deck is parsed again from its Mermaid source
    out, _ = _ops([{"op": "set_emphasis", "slide": 3, "index": 1}])
    assert Deck.model_validate(out.model_dump(mode="json")).slides[2].visual.emphasis == "s2"
    deck = _deck()
    deck.slides[2].visual = Flow(mermaid="flowchart LR\n  s1[Collect]:::emphasis --> s2[Report]\n  s2 --> s3[Send]")
    out, res = _ops([{"op": "set_emphasis", "slide": 3, "index": 2}], deck)
    v = Deck.model_validate(out.model_dump(mode="json")).slides[2].visual
    assert res["changed"] == [3] and v.emphasis == "s3" and [s.label for s in v.steps] == ["Collect", "Report", "Send"]


def test_last_slide_cannot_be_deleted():  # AC-28c
    deck = Deck(title="T", slides=[_deck().slides[0]])
    out, res = _ops([{"op": "delete_slide", "slide": 1}], deck)
    assert len(out.slides) == 1 and res["not_changed"] == [{"id": 1, "reason": ONE_SLIDE}]


def test_move_visual_slide():  # AC-31
    out, _ = _ops([{"op": "move_slide", "slide": 3, "to": 2}])
    assert [s.visual.type for s in out.slides[1:3]] == ["flow", "chart"]


def test_slide_text_ops_and_type_step():
    out, res = _ops([{"op": "set_subheading", "slide": 2, "text": "Sub"}, {"op": "set_kicker", "slide": 2, "text": "K"},
                     {"op": "set_source_line", "slide": 2, "text": "Src"}, {"op": "set_speaker_notes", "slide": 2, "text": "N"},
                     {"op": "set_type_step", "slide": 2, "type_step": 2}, {"op": "set_type_step", "slide": 3, "type_step": 5}])
    s = out.slides[1]
    assert (s.subheading, s.kicker, s.source_line, s.speaker_notes, s.type_step) == ("Sub", "K", "Src", "N", 2)
    assert res["changed"] == [2] and res["not_changed"] == [{"id": 3, "reason": "type_step must be -1 to 2"}]


def test_long_subheading_refused_so_later_visual_ops_still_apply():
    long = " ".join(["word"] * 17)
    out, res = _ops([{"op": "set_subheading", "slide": 2, "text": long}, {"op": "set_chart_kind", "slide": 2, "kind": "line"}])
    assert out.slides[1].subheading == "" and out.slides[1].visual.kind == "line"
    assert res["not_changed"] == [{"id": 2, "reason": "subheading: at most 16 words"}] and res["changed"] == [2]


def test_unbacked_figure_in_headline_flagged():  # AC-17 (the deck-op half)
    out, res = _ops([{"op": "set_headline", "slide": 2, "text": "B is 45"}, {"op": "set_headline", "slide": 3, "text": "B is 20"}])
    assert out.slides[1].headline == "B is 45" and res["changed"] == [2, 3] and res["check_figures"] == [2]


def test_report_ops_need_the_request():
    deck = _deck()
    out, res = _ops([{"op": "set_theme", "theme": "dark"}, {"op": "set_cover_image", "name": "x"}], deck)
    assert out == deck and [n["reason"] for n in res["not_changed"]] == ["no report settings", "no report settings"]


def test_report_ops_change_the_request_in_place():
    request = _request()
    _, res = _ops([{"op": "set_theme", "theme": "dark"}, {"op": "set_cover_image", "name": "missing"}], request=request)
    assert request.layout.theme == "dark" and request.deck.cover_image is None
    assert res["not_changed"] == [{"id": None, "reason": "no such image"}] and res["changed"] == []


# --- deck turns on a visual deck: post-edit checks, report-level ops and their undo (Postgres) -----------------


@pytest.fixture
def visual_report(tmp_path, pg):
    """A built visual deck (cover, chart, points), one `qa` finding on slide 2."""
    store = ReportingStore(tmp_path / "reports", tmp_path / "tpl")
    man = ReportManifest(title="Q3 climate update")
    store.save_manifest(man)
    store.save_request(man.report_id, _request())
    store.save_findings(man.report_id, [Finding(slide=1, stage="qa", rule="r", message="kept")])
    deck = _deck()
    deck.slides[2] = SlideContent(headline="Points", visual={"type": "points", "points": ["a", "b", "c"]})
    store.save_deck(man.report_id, deck)
    (tmp_path / "standins" / "model").mkdir(parents=True)
    return store, man.report_id, StandInLLMClient(tmp_path / "standins")


def _turn(store, rid, llm, ops):
    (llm._folder / "model" / "RefineOps.json").write_text(json.dumps({"output": {"reply": "Done", "ops": ops}}))
    tid = turns.start_turn("deck", rid, "alice", "m")
    asyncio.run(run_turn(tid, "deck", rid, "m", [], llm, store, today=date(2026, 11, 28)))
    with transaction() as s:
        t = s.execute(select(m.RefineTurn).where(m.RefineTurn.id == tid)).scalar_one()
        return {"status": t.status, "error": t.error, "before": t.before, "after": t.after, "result": t.result}


def test_turn_rewrites_lint_findings_and_keeps_others(visual_report):  # AC-16
    store, rid, llm = visual_report
    r = _turn(store, rid, llm, [{"op": "set_headline", "slide": 2, "text": "A beats B!"}])
    assert r["status"] == "done" and r["result"]["changed"] == [2]
    findings = store.load_findings(rid)
    assert any((f.slide, f.stage, f.rule) == (1, "lint", "exclamation") for f in findings)
    assert any(f.message == "kept" for f in findings)
    assert store.load_manifest(rid).deck_edited_since_render is True


def test_restructuring_turn_drops_stale_slide_findings(visual_report):
    store, rid, llm = visual_report
    _turn(store, rid, llm, [{"op": "move_slide", "slide": 3, "to": 2}])
    assert not any(f.message == "kept" for f in store.load_findings(rid))


def test_refused_structural_op_keeps_old_findings(visual_report):
    store, rid, llm = visual_report
    r = _turn(store, rid, llm, [{"op": "add_slide", "after": 99, "text": "x", "visual": {"type": "points", "points": ["a", "b", "c"]}},
                                {"op": "set_kicker", "slide": 2, "text": "Kick"}])
    assert r["result"]["changed"] == [2] and len(r["result"]["not_changed"]) == 1
    assert any(f.message == "kept" for f in store.load_findings(rid))


def test_set_theme_turn_and_undo(visual_report):  # AC-28
    store, rid, llm = visual_report
    deck_before = store.load_deck(rid)
    r = _turn(store, rid, llm, [{"op": "set_theme", "theme": "dark"}])
    assert r["status"] == "done" and store.load_request(rid).layout.theme == "dark"
    assert r["before"]["_request"] == {"theme": "light", "cover_image": None}
    assert r["after"]["_request"] == {"theme": "dark", "cover_image": None}
    undo_last("deck", rid, "alice", store)
    assert store.load_request(rid).layout.theme == "light" and store.load_deck(rid) == deck_before


def test_turn_without_report_op_has_no_request_key(visual_report):
    store, rid, llm = visual_report
    r = _turn(store, rid, llm, [{"op": "set_kicker", "slide": 2, "text": "Kick"}])
    assert "_request" not in r["before"] and "_request" not in r["after"]
    undo_last("deck", rid, "alice", store)
    assert store.load_deck(rid).slides[1].kicker == ""


def test_flow_redrawn_is_laid_out(visual_report):  # AC-15 (needs Chromium)
    store, rid, llm = visual_report
    deck = store.load_deck(rid)
    deck.slides[2] = _deck().slides[2]
    store.save_deck(rid, deck)  # an unlaid flow: the turn lays out every flow without a layout
    r = _turn(store, rid, llm, [{"op": "set_flow_mermaid", "slide": 3, "mermaid": "flowchart LR\n  a[Start] --> b[End]"}])
    assert r["status"] == "done", r["error"]
    v = store.load_deck(rid).slides[2].visual
    assert [s.label for s in v.steps] == ["Start", "End"] and v.layout is not None and len(v.layout.steps) == 2
