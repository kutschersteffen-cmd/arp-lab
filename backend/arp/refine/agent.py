"""Refine chat, one turn: build the prompt, make the one model call, apply its ops and log the result on the turn."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date
from typing import Literal

from pydantic import BaseModel

from arp.db.session import transaction
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.refine.deck_ops import NO_DECK, apply_deck_ops
from arp.refine.rfp_ops import apply_rfp_ops
from arp.refine.storyline_ops import NO_STORYLINE, StorylineOps, apply_storyline_ops, snapshot
from arp.refine.turns import (
    REFINE_ANSWER_PREVIEW_CHARS,
    REFINE_HISTORY_TURNS,
    REFINE_MAX_QUESTIONS,
    finish_turn,
    save_progress,
)
from arp.refine.visual_ops import REPORT_OPS, checked_deck, request_settings
from arp.reporting.house_style import load_layouts
from arp.rfp.store import questions_of
from arp.schemas.reporting import ChartType, ReportStatus
from arp.storage.reporting_store import ReportingStore

log = logging.getLogger(__name__)

STORYLINE_CHANGED = "The storyline changed while this turn ran; nothing was saved."
TOO_MANY_QUESTIONS = f"This RFP has more than {REFINE_MAX_QUESTIONS} questions. Name a section or question numbers."

_SYSTEM = {
    "rfp": """You help a person edit the answers of an investor's RFP. Reply in one or two short sentences saying what you
will do, and list the operations that do it:
- rewrite(question_ids, instruction): re-draft those answers from the library, following the instruction.
- leave_blank(question_ids): mark those questions to be left blank.
Use only question ids listed in the document. If the request is unclear, ask in the reply and return no ops.""",
    "deck": """You help a person edit a slide deck. Reply in one or two short sentences saying what you will do, and list
the operations that do it. Slide numbers are the positions listed in the document.
- set_text(slide, slot, text): replace one text slot (a string) or list slot (a list of strings).
- set_headline(slide, text): replace the headline.
- set_variant(slide, variant): switch to another variant the slide's layout allows.
- set_chart_type(slide, chart_type): change the chart's type; its data stays.
- move_slide(slide, to) / delete_slide(slide): reorder or remove a slide.
Slides with a `visual` (house deck):
- set_subheading / set_kicker / set_source_line / set_speaker_notes(slide, text); set_type_step(slide, type_step), -1 to 2.
- replace_visual(slide, visual): a whole new visual object, same shape as the visuals listed.
- add_slide(after, text, visual): a new slide after that position (0: first), `text` its headline.
- set_chart_kind(slide, kind): bar, column, stacked_column, line, waterfall or heatmap; its data stays.
- set_emphasis(slide, index): 0-based item to emphasise (KPI tiles, points, next-step actions, flow steps).
- set_flow_mermaid(slide, mermaid): redraw a flowchart from Mermaid flowchart text.
- set_theme(theme): light or dark. set_cover_image(name): a registered image name, or null to remove it.
Use only slot and variant names the slide's layout allows. Never invent figures. If the request is unclear, ask in
the reply and return no ops.""",
    "storyline": """You help a person revise the storyline of a slide deck before its slides are built. Reply in one or two
short sentences saying what you will do, and list the operations that do it. Slide numbers are 1-based positions;
section indexes are 0-based, as in each slide's `section`.
- set_meta(title?, subtitle?, answer?): the deck's title, subtitle or cover answer.
- set_settings(profile?, purpose?, detail?, max_slides?, theme?): the deck settings; theme is light or dark.
- add_slide(at, headline, purpose, visual?, chart_kind?, section?): insert a slide so it becomes slide `at`.
- update_slide(slide, headline?, purpose?, visual?, chart_kind?, section?): change those fields of one slide.
- move_slide(slide, to) / delete_slide(slide): reorder or remove a slide.
- add_section(at, title) / update_section(index, title) / delete_section(index): the deck's sections.
- set_closing(actions): the closing next actions, each {text, owner?, when?}.
Never invent figures. If the request is unclear, ask in the reply and return no ops.""",
}


class RefineOp(BaseModel):
    op: Literal["rewrite", "leave_blank", "set_text", "set_headline", "set_variant", "set_chart_type", "move_slide",
                "delete_slide", "set_subheading", "set_kicker", "set_source_line", "set_speaker_notes", "set_type_step",
                "set_theme", "set_cover_image", "replace_visual", "add_slide", "set_chart_kind", "set_emphasis",
                "set_flow_mermaid"]
    question_ids: list[int] | None = None
    instruction: str | None = None
    slide: int | None = None
    slot: str | None = None
    text: str | list[str] | None = None
    variant: str | None = None
    chart_type: ChartType | None = None
    to: int | None = None
    visual: dict | None = None
    kind: str | None = None
    mermaid: str | None = None
    index: int | None = None
    after: int | None = None
    theme: Literal["light", "dark"] | None = None
    name: str | None = None
    type_step: int | None = None


class RefineOps(BaseModel):
    reply: str
    ops: list[RefineOp]


def _deck_lines(slides: list[dict]) -> list[str]:
    layouts = load_layouts()
    lines = []
    for i, s in enumerate(slides, 1):
        layout = layouts.get(s["layout"])
        allowed = {v.id: [x.name for x in v.slots] for v in layout.variants} if layout else {}
        chart = (s.get("chart") or {}).get("chart_type")
        line = {"slide": i, "layout": s["layout"], "variant": s["variant"], "headline": s["headline"],
                "slots": s["slots"], "chart_type": chart, "allowed_variants_and_slots": allowed}
        if s.get("visual"):  # a house-deck slide: its visual without the computed flow layout
            line = {"slide": i, "headline": s["headline"], "subheading": s.get("subheading", ""), "kicker": s.get("kicker", ""),
                    "visual": {k: v for k, v in s["visual"].items() if k != "layout"}}
        lines.append(json.dumps(line))
    return lines


def build_prompt(kind: str, document: dict, message: str, history: list[dict]) -> str:
    """`document` is `{"questions": [{id, status, question, answer}]}` for an RFP, the deck's JSON for a deck."""
    parts = ["Earlier in this chat:"]
    for h in history[-REFINE_HISTORY_TURNS:]:
        parts += [f"Person: {h.get('message', '')}", f"You: {h.get('reply', '')}"]
    if kind == "rfp":
        parts.append("\nThe RFP's questions (id, status, question, start of the answer):")
        parts += [json.dumps({"id": q["id"], "status": q["status"], "question": q["question"],
                              "answer": (q["answer"] or "")[:REFINE_ANSWER_PREVIEW_CHARS]}) for q in document["questions"]]
    elif kind == "storyline":
        parts.append("\nThe storyline and deck settings:")
        parts.append(json.dumps(document))
    else:
        parts.append("\nThe deck's slides:")
        parts += _deck_lines(document["slides"])
    parts.append(f"\nThe person now asks: {message}")
    return "\n".join(parts)


def _result(reply: str, changed=(), not_changed=(), check_figures=()) -> dict:
    return {"reply": reply, "changed": list(changed), "not_changed": list(not_changed), "check_figures": list(check_figures)}


async def run_turn(turn_id: int, kind: str, doc_id: str, message: str, history: list[dict], llm: LLMClient,
                   store: ReportingStore | None, *, today: date, verifier: LLMClient | None = None) -> None:
    try:
        if kind == "rfp":
            with transaction() as s:
                document = {"questions": [{"id": q.id, "status": q.status, "question": q.question, "answer": q.answer}
                                          for q in questions_of(s, int(doc_id))]}
            if len(document["questions"]) > REFINE_MAX_QUESTIONS:
                save_progress(turn_id, result=_result(TOO_MANY_QUESTIONS))
                finish_turn(turn_id, "done")
                return
        elif kind == "storyline":
            storyline, request = _load_storyline(store, doc_id)
            document = snapshot(storyline, request)
        else:
            deck = store.load_deck(doc_id)
            if deck is None:
                raise ValueError(NO_DECK)
            document = deck.model_dump(mode="json")
        out, usage = await llm.complete_structured(system=_SYSTEM[kind], prompt=build_prompt(kind, document, message, history),
                                                   output_model=StorylineOps if kind == "storyline" else RefineOps)
        if kind != "rfp":
            add_report_usage(store, doc_id, usage)
        ops = [op.model_dump(exclude_none=True) for op in out.ops]
        if kind == "rfp":
            save_progress(turn_id, ops=ops, result=_result(out.reply))  # the reply shows while answers arrive
            r = await apply_rfp_ops(turn_id, int(doc_id), ops, llm, today=today, verifier=verifier)
            save_progress(turn_id, result=_result(out.reply, r["changed"], r["not_changed"]))
        elif kind == "storyline":
            _apply_storyline(turn_id, doc_id, storyline, request, document, ops, out.reply, store)
        else:
            # off the event loop: the chart-fit check draws charts
            await asyncio.to_thread(_apply_deck, turn_id, doc_id, deck, document, ops, out.reply, store)
        finish_turn(turn_id, "done")
    except Exception as exc:  # noqa: BLE001 -- a background turn must always end; the thread shows the error
        log.exception("refine: turn %s failed", turn_id)
        finish_turn(turn_id, "failed", error=str(exc))


def _apply_deck(turn_id: int, doc_id: str, deck, document: dict, ops: list[dict], reply: str, store: ReportingStore) -> None:
    """All ops in one step; the turn row is written first, so a saved deck always has its undo, and a reaped turn
    writes no deck."""
    request = store.load_request(doc_id)
    old_findings = store.load_findings(doc_id)
    settings = request_settings(request) if request else None
    new, r = apply_deck_ops(deck, ops, request.datasets if request else [], "\n".join(f.message for f in old_findings),
                            request=request)
    edited = new != deck or (request is not None and request_settings(request) != settings)
    findings = None
    if edited and request is not None:
        structural = [o for o in ops if o.get("op") in ("move_slide", "delete_slide", "add_slide")]
        # restructured only when one of those ops applied: alone they change the order, nothing else
        moved = bool(structural) and apply_deck_ops(deck, structural, request.datasets, "")[0] != deck
        new, findings = checked_deck(doc_id, new, request, store, old_findings, restructured=moved)
    before, after = document, new.model_dump(mode="json")
    if any(o.get("op") in REPORT_OPS for o in ops) and request is not None:  # undo restores the report settings too
        before, after = {**before, "_request": settings}, {**after, "_request": request_settings(request)}
    saved = save_progress(turn_id, ops=ops, result=_result(reply, r["changed"], r["not_changed"], r["check_figures"]),
                          before=before if edited else None, after=after if edited else None)
    if edited and saved:
        try:
            store.save_deck(doc_id, new)
            if request is not None and request_settings(request) != settings:
                store.save_request(doc_id, request)
            if findings is not None:
                store.save_findings(doc_id, findings)
        except Exception:
            save_progress(turn_id, before={}, after={})  # nothing was written, so undo must skip this turn
            raise
        mark_deck_edited(store, doc_id)


def mark_deck_edited(store: ReportingStore, doc_id: str) -> None:
    manifest = store.load_manifest(doc_id)
    if manifest is not None:
        manifest.deck_edited_since_render = True
        store.save_manifest(manifest)


def add_report_usage(store: ReportingStore, doc_id: str, usage: LLMUsage) -> None:
    """A turn's tokens count toward a Present report's totals (spec presentation-agent, slice 3)."""
    manifest = store.load_manifest(doc_id)
    if manifest is not None and manifest.presentation is not None:
        manifest.input_tokens += usage.input_tokens
        manifest.output_tokens += usage.output_tokens
        store.save_manifest(manifest)


def _load_storyline(store: ReportingStore, doc_id: str):
    manifest = store.load_manifest(doc_id)
    storyline = store.load_storyline(doc_id)
    request = store.load_request(doc_id)
    if (manifest is None or manifest.status != ReportStatus.STORYLINE_READY or storyline is None or storyline.approved
            or request is None):
        raise ValueError(NO_STORYLINE)
    return storyline, request


def _apply_storyline(turn_id: int, doc_id: str, storyline, request, document: dict, ops: list[dict], reply: str,
                     store: ReportingStore) -> None:
    """As `_apply_deck`: the turn row (with its undo) is written before the storyline and request."""
    new_storyline, new_request, r = apply_storyline_ops(storyline, request, ops)
    after = snapshot(new_storyline, new_request)
    edited = after != document
    saved = save_progress(turn_id, ops=ops, result=_result(reply, r["changed"], r["not_changed"]),
                          before=document if edited else None, after=after if edited else None)
    if edited and saved:
        try:
            current = snapshot(*_load_storyline(store, doc_id))  # approved while the model was answering: change nothing
            if current != document:  # edited by hand meanwhile: saving would drop that edit, and undo could not restore it
                raise ValueError(STORYLINE_CHANGED)
            store.save_request(doc_id, new_request)
            store.save_storyline(doc_id, new_storyline)
        except Exception:
            save_progress(turn_id, before={}, after={})
            raise
