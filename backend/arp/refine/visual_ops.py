"""Refine chat, deck operations on house-deck slides with a typed `visual`, report-level ops, and the checks a saved
deck edit runs (spec presentation-agent, slice 2). `deck_ops.apply_deck_ops` dispatches here."""

from __future__ import annotations

import asyncio
import re

from arp.reporting.design_checks import design_checks
from arp.reporting.flow_layout import layout_flows
from arp.reporting.house_pipeline import low_resolution
from arp.reporting.house_style import load_tokens
from arp.reporting.lint import lint_deck
from arp.reporting.primitives import ChartPrim
from arp.reporting.render_model import render_slide
from arp.reporting.slide_fill import _check_visual
from arp.reporting.template_frame import house_tokens
from arp.reporting.vega import chart_spec, to_svg
from arp.schemas.reporting import Deck, Finding, ReportRequest, SlideContent
from arp.schemas.visuals import Flow
from arp.storage.report_images import layout_images
from arp.storage.reporting_store import ReportingStore

ONE_SLIDE = "A deck needs at least one slide"
NO_TEXT, NO_VISUAL, NO_CHART, NO_FLOW = "no text", "no visual", "no chart", "no flowchart"
SUBHEADING_WORDS = 16  # slide fill's limit; a longer one would make every later visual op on the slide fail
LONG_SUBHEADING = f"subheading: at most {SUBHEADING_WORDS} words"
NO_EMPHASIS, NO_SUCH_ITEM, BAD_TYPE_STEP = "this visual has no emphasis", "no such item", "type_step must be -1 to 2"
NO_SETTINGS, BAD_THEME, NO_SUCH_IMAGE = "no report settings", "theme must be light or dark", "no such image"
CHART_FAILS = "chart does not build for this kind"
BAD_MERMAID = "the flowchart source cannot take this emphasis"

TEXT_FIELDS = {"set_subheading": "subheading", "set_kicker": "kicker", "set_source_line": "source_line",
               "set_speaker_notes": "speaker_notes"}
SLIDE_OPS = (*TEXT_FIELDS, "set_type_step", "replace_visual", "set_chart_kind", "set_emphasis", "set_flow_mermaid")
REPORT_OPS = ("set_theme", "set_cover_image")
_ITEMS = {"kpi_row": "tiles", "points": "points", "next_steps": "actions", "flow": "steps", "image": "points"}
_NOT_TEXT = {"data", "table", "layout", "id", "source", "target", "emphasis", "type", "kind"}
_EMPHASIS_MARK = re.compile(r":::emphasis\b")
_EMPHASIS_LINE = re.compile(r"^\s*class\s+.+\s+emphasis\s*;?\s*$")
# Findings a saved edit recomputes; every other finding is kept while the slide order is unchanged.
_RECOMPUTED = {"small_text", "low_contrast", "emphasis_count", "underfill", "low_resolution"}


def _int(n: object) -> bool:
    return isinstance(n, int) and not isinstance(n, bool)


def visual_text(v: object) -> str:
    """The visual's words (no data specs, ids or layout), for the figure check."""
    def leaves(x: object):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for k, y in x.items():
                if k not in _NOT_TEXT:
                    yield from leaves(y)
        elif isinstance(x, list):
            for y in x:
                yield from leaves(y)
    return " ".join(leaves(v.model_dump(mode="json"))) if v is not None else ""


def checked_slide(slide: SlideContent, visual: object, request: ReportRequest) -> tuple[SlideContent | None, str | None]:
    """`slide` with `visual` in place, validated as slide fill validates the model's answer (limits, datasets and
    columns, Mermaid, image names), and a chart's Vega-Lite spec built; else the reason."""
    if not isinstance(visual, dict) or not isinstance(visual.get("type"), str):
        return None, NO_VISUAL
    try:
        content, errors = _check_visual({**slide.model_dump(), "visual": visual}, visual["type"], request)
        if errors:
            return None, "; ".join(errors)
        if content.visual.type == "chart":
            tokens = load_tokens()
            for p in render_slide(content, 1, Deck(title=request.title, slides=[content]), tokens,
                                  {d.dataset_id: d for d in request.datasets}, images=layout_images(request)):
                if isinstance(p, ChartPrim):
                    to_svg(chart_spec(p, tokens, "light"), tokens)
    except Exception:  # noqa: BLE001 -- any failure to build or draw the visual refuses the op
        return None, CHART_FAILS
    return content, None


def _emphasis(op: dict, s: SlideContent) -> str | None:
    v = s.visual
    field = _ITEMS.get(v.type) if v is not None else None
    if field is None:
        return NO_EMPHASIS
    items, i = getattr(v, field), op.get("index")
    if not _int(i) or not 0 <= i < len(items):
        return NO_SUCH_ITEM
    if v.type != "flow":
        v.emphasis = i
        return None
    if v.mermaid.strip():  # the Mermaid source is parsed again on every load, so the emphasis goes into it
        lines = [_EMPHASIS_MARK.sub("", ln) for ln in v.mermaid.splitlines() if not _EMPHASIS_LINE.match(ln)]
        try:
            flow = Flow.model_validate({**v.model_dump(), "mermaid": "\n".join([*lines, f"  class {items[i].id} emphasis"])})
        except ValueError:
            return BAD_MERMAID
        v.mermaid = flow.mermaid
    v.emphasis = items[i].id
    return None


def _new_visual(op: dict, s: SlideContent) -> tuple[object, str | None]:
    """The raw visual the op asks for, before validation."""
    kind = op["op"]
    if kind == "replace_visual":
        return op.get("visual"), None
    if kind == "set_chart_kind":
        if s.visual is None or s.visual.type != "chart":
            return None, NO_CHART
        return {**s.visual.model_dump(mode="json"), "kind": op.get("kind")}, None
    if s.visual is None or s.visual.type != "flow":  # set_flow_mermaid
        return None, NO_FLOW
    if not isinstance(op.get("mermaid"), str) or not op["mermaid"].strip():
        return None, NO_TEXT
    return {"type": "flow", "mermaid": op["mermaid"]}, None  # laid out after the ops


def apply_slide_op(op: dict, s: SlideContent, request: ReportRequest) -> tuple[str | None, str]:
    """Applies one slide-level op to `s` in place: (None, its new text) when applied, else (reason, "")."""
    kind = op["op"]
    if kind in TEXT_FIELDS:
        text = op.get("text")
        if not isinstance(text, str):
            return NO_TEXT, ""
        if kind == "set_subheading" and len(text.split()) > SUBHEADING_WORDS:
            return LONG_SUBHEADING, ""
        setattr(s, TEXT_FIELDS[kind], text)
        return None, text
    if kind == "set_type_step":
        n = op.get("type_step")
        if not _int(n) or not -1 <= n <= 2:
            return BAD_TYPE_STEP, ""
        s.type_step = n
        return None, ""
    if kind == "set_emphasis":
        return _emphasis(op, s), ""
    raw, reason = _new_visual(op, s)
    content, reason = (None, reason) if reason else checked_slide(s, raw, request)
    if reason:
        return reason, ""
    s.visual = content.visual
    return None, visual_text(s.visual)


def new_slide(op: dict, request: ReportRequest) -> tuple[SlideContent | None, str | None]:
    """The slide `add_slide` inserts: `text` as its headline, `visual` validated."""
    if not isinstance(op.get("text"), str):
        return None, NO_TEXT
    return checked_slide(SlideContent(headline=op["text"]), op.get("visual"), request)


def apply_report_op(op: dict, request: ReportRequest | None) -> str | None:
    """`set_theme` / `set_cover_image` on the request in place; None when applied, else the reason."""
    if request is None:
        return NO_SETTINGS
    if op["op"] == "set_theme":
        if op.get("theme") not in ("light", "dark"):
            return BAD_THEME
        request.layout.theme = op["theme"]
        return None
    name = op.get("name")
    if name is not None and name not in layout_images(request):
        return NO_SUCH_IMAGE
    request.deck.cover_image = name
    return None


def request_settings(request: ReportRequest) -> dict:
    """What a report-level op changes, kept as `_request` in a turn's before/after."""
    return {"theme": request.layout.theme, "cover_image": request.deck.cover_image}


def restore_settings(request: ReportRequest, settings: dict) -> None:
    request.layout.theme = settings["theme"]
    request.deck.cover_image = settings["cover_image"]


def checked_deck(report_id: str, deck: Deck, request: ReportRequest, store: ReportingStore, findings: list[Finding],
                 restructured: bool) -> tuple[Deck, list[Finding]]:
    """After a deck edit: lay out new flows, then lint, design checks and low resolution on the edited deck. Returns
    the deck and its new findings; the old ones are kept, except the recomputed rules, and only while the slide order
    is unchanged (their slide numbers would be wrong). No PDF, PPTX or PNG work. Call off the event loop."""
    tokens, mode, images = house_tokens(request, store), request.layout.theme, layout_images(request)
    todo = {i for i, s in enumerate(deck.slides) if isinstance(s.visual, Flow) and s.visual.layout is None}
    deck, flow_findings = asyncio.run(layout_flows(deck, tokens, mode)) if todo else (deck, [])
    kept = [] if restructured else [
        f for f in findings
        if f.stage != "lint" and f.rule not in _RECOMPUTED and not (f.rule == "flow_too_big" and f.slide in todo)]
    return deck, [*kept, *flow_findings, *lint_deck(deck, request), *design_checks(deck, request.datasets, tokens, mode, images),
                  *low_resolution(deck, request, tokens, mode, images)]
