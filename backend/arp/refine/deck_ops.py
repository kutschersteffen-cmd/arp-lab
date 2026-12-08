"""Refine chat, deck operations: the model's ops applied to a Deck in one pure step.
Slide numbers in `ops` are positions at the start of the turn; results use positions after it."""

from __future__ import annotations

import re

from arp.refine.visual_ops import ONE_SLIDE, REPORT_OPS, SLIDE_OPS, apply_report_op, apply_slide_op, new_slide, visual_text
from arp.reporting.chart_data import build_native_chart_data, is_native
from arp.reporting.house_style import get_variant, load_layouts, load_tokens
from arp.reporting.html_render import theme_from_tokens
from arp.reporting.vega import layout_spec, to_svg
from arp.schemas.reporting import ChartType, Deck, QuantitativeDataset, ReportRequest, SlideContent

NO_DECK = "This report has no deck yet. Approve its storyline in Report Builder first."
NO_SUCH_SLIDE, NO_SUCH_SLOT, NO_SUCH_VARIANT = "no such slide", "no such slot", "no such variant"
NO_SUCH_POSITION, NO_TEXT, NO_CHART = "no such position", "no text", "no chart"
DOES_NOT_FIT = "chart type does not fit the data"
UNKNOWN_OP = "unknown op"
_TEXT_KINDS = {"text", "list", "number"}
_CONTENT = ("set_text", "set_headline", "set_variant", "set_chart_type", *SLIDE_OPS)
_STRUCTURAL = ("move_slide", "delete_slide", "add_slide")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> set[float]:
    return {float(t.replace(",", "")) for t in _NUMBER.findall(text)}


def _slide_text(s: SlideContent) -> str:
    return " ".join([s.headline, *(v if isinstance(v, str) else " ".join(v) for v in s.slots.values()), visual_text(s.visual)])


def _fits(slide: SlideContent, chart_type: str, datasets: list[QuantitativeDataset]) -> bool:
    """Builds the chart the way the preview (`html_render._slot_view`) and the pptx export do."""
    spec = slide.chart.model_copy(update={"chart_type": ChartType(chart_type)})
    tokens = load_tokens()
    theme = theme_from_tokens(tokens)
    try:
        if is_native(spec):
            build_native_chart_data(spec, datasets)
        to_svg(layout_spec(spec, datasets, 800, 450, theme, tokens, "light"), tokens)
    except Exception:  # noqa: BLE001 -- any failure to build or draw means the type does not fit
        return False
    return True


def _variant_slots(s: SlideContent) -> list:
    try:
        return get_variant(s.layout, s.variant).slots
    except KeyError:
        return []


def _slide_of(op: dict, start: list[SlideContent]) -> SlideContent | None:
    n = op.get("slide")
    if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(start):
        return start[n - 1]
    return None


def _apply_text_op(op: dict, s: SlideContent, allowed: set[float], unbacked: list[SlideContent]) -> str | None:
    text = op.get("text")
    if op.get("op") == "set_text":
        spec = next((x for x in _variant_slots(s) if x.name == op.get("slot")), None)
        if spec is None or spec.kind not in _TEXT_KINDS:
            return NO_SUCH_SLOT
        is_list = isinstance(text, list) and all(isinstance(t, str) for t in text)
        if not (is_list if spec.kind == "list" else isinstance(text, str)):
            return NO_TEXT
        s.slots[spec.name] = text
    else:
        if not isinstance(text, str):
            return NO_TEXT
        s.headline = text
    new = text if isinstance(text, str) else " ".join(text)
    if not _numbers(new) <= allowed:
        unbacked.append(s)
    return None


def _apply_content_op(
    op: dict, s: SlideContent, datasets: list[QuantitativeDataset], allowed: set[float], unbacked: list[SlideContent],
    request: ReportRequest,
) -> str | None:
    """None when applied, else the skip reason."""
    kind = op.get("op")
    if kind in SLIDE_OPS:
        reason, text = apply_slide_op(op, s, request)
        if reason is None and not _numbers(text) <= allowed:
            unbacked.append(s)
        return reason
    if kind in ("set_text", "set_headline"):
        return _apply_text_op(op, s, allowed, unbacked)
    if kind == "set_variant":
        layout = load_layouts().get(s.layout)
        if layout is None or not isinstance(op.get("variant"), str) or op["variant"] not in {v.id for v in layout.variants}:
            return NO_SUCH_VARIANT
        s.variant = op["variant"]
        return None
    # set_chart_type
    if s.chart is None:
        return NO_CHART
    if not isinstance(op.get("chart_type"), str) or op["chart_type"] not in {t.value for t in ChartType} or not _fits(s, op["chart_type"], datasets):
        return DOES_NOT_FIT
    s.chart.chart_type = ChartType(op["chart_type"])
    return None


def _add_slide(op: dict, start: list[SlideContent], slides: list[SlideContent], request: ReportRequest,
               unbacked: list[SlideContent]) -> tuple[list[SlideContent], SlideContent | None, str | None]:
    """`after` is a start-of-turn position (0 inserts first); the new slide goes right after that slide."""
    after = op.get("after")
    anchor = start[after - 1] if _int(after) and 1 <= after <= len(start) else None
    if not (after == 0 and _int(after)) and not (anchor is not None and any(x is anchor for x in slides)):
        return slides, None, NO_SUCH_POSITION
    s, reason = new_slide(op, request)
    if reason:
        return slides, None, reason
    at = 0 if anchor is None else next(n for n, x in enumerate(slides) if x is anchor) + 1
    if not _numbers(_slide_text(s)) <= _numbers(request.qualitative_notes) | _dataset_numbers(request.datasets):
        unbacked.append(s)
    return [*slides[:at], s, *slides[at:]], s, None


def _int(n: object) -> bool:
    return isinstance(n, int) and not isinstance(n, bool)


def _dataset_numbers(datasets: list[QuantitativeDataset]) -> set[float]:
    return {n for ds in datasets for row in ds.rows for v in row.values() for n in _numbers(str(v))}


def _apply_structural_ops(
    ops: list[dict], start: list[SlideContent], slides: list[SlideContent],
    changed: list[SlideContent], skipped: list[tuple[int, SlideContent | None, object, str]],
    request: ReportRequest, unbacked: list[SlideContent],
) -> list[SlideContent]:
    for i, op in enumerate(ops):
        if op.get("op") not in _STRUCTURAL:
            continue
        if op["op"] == "add_slide":
            slides, s, reason = _add_slide(op, start, slides, request, unbacked)
            if reason:
                skipped.append((i, None, None, reason))
            else:
                changed.append(s)
            continue
        s = _slide_of(op, start)
        to = op.get("to")
        if s is None or not any(x is s for x in slides):
            skipped.append((i, None, op.get("slide"), NO_SUCH_SLIDE))
        elif op["op"] == "delete_slide" and len(slides) == 1:
            skipped.append((i, s, op.get("slide"), ONE_SLIDE))
        elif op["op"] == "delete_slide":
            slides = [x for x in slides if x is not s]
        elif not isinstance(to, int) or isinstance(to, bool) or not 1 <= to <= len(slides):
            skipped.append((i, s, op.get("slide"), NO_SUCH_POSITION))
        else:
            slides = [x for x in slides if x is not s]
            slides.insert(to - 1, s)
            changed.append(s)
    return slides


def _build_summary(
    slides: list[SlideContent], changed: list[SlideContent],
    skipped: list[tuple[int, SlideContent | None, object, str]], unbacked: list[SlideContent],
) -> dict:
    pos = {id(s): i + 1 for i, s in enumerate(slides)}
    not_changed = []
    for _, s, raw, reason in sorted(skipped, key=lambda x: x[0]):
        if s is None:
            not_changed.append({"id": raw, "reason": reason})
        elif id(s) in pos:  # a slide deleted later in the turn is reported nowhere
            not_changed.append({"id": pos[id(s)], "reason": reason})
    return {
        "changed": sorted({pos[id(s)] for s in changed if id(s) in pos}),
        "not_changed": not_changed,
        "check_figures": sorted({pos[id(s)] for s in unbacked if id(s) in pos}),
    }


def apply_deck_ops(deck: Deck, ops: list[dict], datasets: list[QuantitativeDataset], findings_text: str, *,
                   request: ReportRequest | None = None) -> tuple[Deck, dict]:
    """With `request` given, `set_theme` / `set_cover_image` change it in place; without, they are not changed."""
    checks = request or ReportRequest(title=deck.title, qualitative_notes="", datasets=datasets)  # what visual ops validate against
    deck = deck.model_copy(deep=True)
    slides = list(deck.slides)
    start = list(slides)
    before = {id(s): _numbers(_slide_text(s)) for s in start}
    known = _numbers(findings_text) | _dataset_numbers(datasets)
    changed: list[SlideContent] = []
    skipped: list[tuple[int, SlideContent | None, object, str]] = []
    unbacked: list[SlideContent] = []

    for i, op in enumerate(ops):
        if op.get("op") not in _CONTENT:
            continue
        s = _slide_of(op, start)
        reason = NO_SUCH_SLIDE if s is None else _apply_content_op(op, s, datasets, known | before[id(s)], unbacked, checks)
        if reason:
            skipped.append((i, s, op.get("slide"), reason))
        else:
            changed.append(s)
    slides = _apply_structural_ops(ops, start, slides, changed, skipped, checks, unbacked)
    for i, op in enumerate(ops):
        if op.get("op") in REPORT_OPS:
            if reason := apply_report_op(op, request):
                skipped.append((i, None, None, reason))
        elif op.get("op") not in (*_CONTENT, *_STRUCTURAL):
            skipped.append((i, None, op.get("slide"), UNKNOWN_OP))

    deck.slides = slides
    return deck, _build_summary(slides, changed, skipped, unbacked)
