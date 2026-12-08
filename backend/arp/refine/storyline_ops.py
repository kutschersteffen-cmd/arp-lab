"""Refine chat, storyline operations (spec presentation-agent, slice 3): the model's ops applied to a report's draft
storyline and deck settings in one pure step. Slide numbers are 1-based positions at the time each op runs; section
indexes are 0-based, as in `StorylineSlide.section`. An op that fails is listed in `not_changed` and changes nothing."""

from __future__ import annotations

import copy
from typing import Literal

from pydantic import BaseModel, ValidationError

from arp.reporting.storyline import _errors as storyline_errors
from arp.schemas.reporting import DeckSettings, ReportRequest, Storyline

NO_STORYLINE = "This report has no storyline waiting for review."
NO_SUCH_SLIDE, NO_SUCH_SECTION, NO_SUCH_POSITION = "no such slide", "no such section", "no such position"
LAST_SLIDE = "A storyline needs at least one slide"
NOTHING_SET = "nothing to change"
_SLIDE_FIELDS = ("headline", "purpose", "visual", "chart_kind", "section")
_SETTINGS = ("profile", "purpose", "detail", "max_slides")
_MARK = "_changed"  # extra key, ignored by Storyline validation


class StorylineOp(BaseModel):
    op: Literal["set_meta", "set_settings", "add_slide", "update_slide", "move_slide", "delete_slide", "add_section",
                "update_section", "delete_section", "set_closing"]
    title: str | None = None
    subtitle: str | None = None
    answer: str | None = None
    profile: str | None = None
    purpose: str | None = None  # set_settings: the DeckSettings purpose; slide ops: the slide's purpose
    detail: str | None = None
    max_slides: int | None = None
    theme: str | None = None
    at: int | None = None
    slide: int | None = None
    to: int | None = None
    index: int | None = None
    headline: str | None = None
    visual: str | None = None
    chart_kind: str | None = None
    section: int | None = None
    actions: list[dict] | None = None


class StorylineOps(BaseModel):
    reply: str
    ops: list[StorylineOp]


class _Refused(Exception):
    pass


def snapshot(storyline: Storyline, request: ReportRequest) -> dict:
    """A turn's `before`/`after`: the whole storyline plus the deck settings and theme it is built with."""
    return {"storyline": storyline.model_dump(mode="json"), "deck": request.deck.model_dump(mode="json"),
            "theme": request.layout.theme}


def _pos(n, size: int) -> int:
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= size:
        raise _Refused(NO_SUCH_SLIDE if size else NO_SUCH_POSITION)
    return n - 1


def _section(i, sections: list) -> int:
    if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(sections):
        raise _Refused(NO_SUCH_SECTION)
    return i


def _slide_fields(op: dict) -> dict:
    return {k: op[k] for k in _SLIDE_FIELDS if op.get(k) is not None}


def _shift_sections(slides: list[dict], start: int, by: int, dropped: int | None = None) -> None:
    for s in slides:
        sec = s.get("section")
        if sec is None:
            continue
        if sec == dropped:
            s["section"] = None
        elif sec >= start:
            s["section"] = sec + by


def _apply_slide_op(name: str, op: dict, st: dict) -> None:
    slides = st["slides"]
    if op.get("section") is not None:
        _section(op["section"], st["sections"])
    if name == "add_slide":
        at = _pos(op.get("at"), len(slides) + 1)
        slides.insert(at, _slide_fields(op))
    elif name == "update_slide":
        i = _pos(op.get("slide"), len(slides))
        if not (fields := _slide_fields(op)):
            raise _Refused(NOTHING_SET)
        slides[i].update(fields)
    elif name == "move_slide":
        i, to = _pos(op.get("slide"), len(slides)), _pos(op.get("to"), len(slides))
        slides.insert(to, slides.pop(i))
    else:  # delete_slide
        i = _pos(op.get("slide"), len(slides))
        if len(slides) == 1:
            raise _Refused(LAST_SLIDE)
        slides.pop(i)


def _apply_section_op(name: str, op: dict, st: dict) -> None:
    sections = st["sections"]
    if name == "add_section":
        at = op.get("at")
        if not isinstance(at, int) or isinstance(at, bool) or not 0 <= at <= len(sections):
            raise _Refused(NO_SUCH_SECTION)
        sections.insert(at, {"title": op.get("title") or ""})
        _shift_sections(st["slides"], at, 1)
    elif name == "update_section":
        sections[_section(op.get("index"), sections)]["title"] = op.get("title") or ""
    else:  # delete_section
        i = _section(op.get("index"), sections)
        sections.pop(i)
        _shift_sections(st["slides"], i + 1, -1, dropped=i)


def _apply_one(op: dict, st: dict, settings: dict) -> None:
    """Changes `st` (a storyline dump) or `settings` (`{"deck": ..., "theme": ...}`) in place; raises _Refused."""
    name = op.get("op")
    if name == "set_meta":
        fields = {k: op[k] for k in ("title", "subtitle", "answer") if op.get(k) is not None}
        if not fields:
            raise _Refused(NOTHING_SET)
        st.update(fields)
    elif name == "set_settings":
        fields = {k: op[k] for k in _SETTINGS if op.get(k) is not None}
        if not fields and op.get("theme") is None:
            raise _Refused(NOTHING_SET)
        if op.get("theme") is not None:
            if op["theme"] not in ("light", "dark"):
                raise _Refused("theme must be light or dark")
            settings["theme"] = op["theme"]
        settings["deck"].update(fields)
    elif name == "set_closing":
        st["closing"] = op.get("actions") or []
    elif name in ("add_slide", "update_slide", "move_slide", "delete_slide"):
        _apply_slide_op(name, op, st)
    else:
        _apply_section_op(name, op, st)


def _check(st: dict, settings: dict, errors_before: set[str]) -> Storyline:
    """Validates the storyline and settings after an op; a field limit the op broke refuses it."""
    try:
        storyline = Storyline.model_validate(st)
        DeckSettings.model_validate(settings["deck"])
    except ValidationError as exc:
        raise _Refused(exc.errors()[0]["msg"]) from None
    if new := [e for e in storyline_errors(storyline) if e not in errors_before]:
        raise _Refused("; ".join(new))
    return storyline


def apply_storyline_ops(storyline: Storyline, request: ReportRequest, ops: list[dict]) -> tuple[Storyline, ReportRequest, dict]:
    """Returns new copies and `{"changed": [slide numbers], "not_changed": [{"id", "reason"}]}`. `changed` lists the
    1-based positions, after the turn, of slides an op added or updated."""
    st = storyline.model_dump(mode="json")
    settings = {"deck": request.deck.model_dump(mode="json"), "theme": request.layout.theme}
    not_changed = []
    for op in ops:
        trial_st, trial_settings = copy.deepcopy(st), copy.deepcopy(settings)
        errors_before = set(storyline_errors(Storyline.model_validate(st)))
        try:
            _apply_one(op, trial_st, trial_settings)
            _check(trial_st, trial_settings, errors_before)
        except _Refused as exc:
            not_changed.append({"id": op.get("slide") if isinstance(op.get("slide"), int) else None, "reason": str(exc)})
            continue
        st, settings = trial_st, trial_settings
        if op.get("op") in ("add_slide", "update_slide"):  # a mark, so later moves keep the position right
            st["slides"][(op["at"] if op["op"] == "add_slide" else op["slide"]) - 1][_MARK] = True
    positions = [i for i, s in enumerate(st["slides"], 1) if s.pop(_MARK, False)]
    new_storyline = Storyline.model_validate(st)
    new_storyline.approved = False  # approval is the person's action, never a turn's
    new_request = request.model_copy(deep=True)
    new_request.deck = DeckSettings.model_validate(settings["deck"])
    new_request.layout.theme = settings["theme"]
    return new_storyline, new_request, {"changed": positions, "not_changed": not_changed}

