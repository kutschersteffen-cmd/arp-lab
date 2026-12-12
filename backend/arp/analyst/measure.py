"""Measures how much of each member's revenue the theme makes, from the segment passages the universe step found (spec
analyst-agent-lab, slice D, round 4).

One batched model call over every member that has a passage of kind "segment" returns a share and the quote it rests on.
The quote must occur in one of that member's segment passages; a share without such a quote is dropped, so it stays an
estimate (the rating keeps its BBB cap). The quote must also name a theme term, and the share must follow from it: it is a
percent written in the quote, or the ratio of two numbers in it. The result is `UniverseMember.theme_share`; `rating.rate` reads it.
"""

from __future__ import annotations

import logging
import re

from pydantic import BaseModel, Field

from arp.analyst.check import numbers_in
from arp.analyst.exposure import theme_terms
from arp.analyst.models import AnalystBrief, Evidence, ThemeShare, UniverseMember
from arp.analyst.run import StopRun
from arp.platform.llm.base import LLMClient

log = logging.getLogger(__name__)

SEGMENT = "segment"
MAX_PASSAGES = 3  # per member in the prompt
MAX_CHARS = 700  # per passage in the prompt
_MIN_QUOTE = 12  # characters; a shorter "quote" proves nothing
_PERCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s?(?:%|percent|per cent|prozent)", re.I)
_PERCENT_TOLERANCE = 0.5  # percentage points between the share and a percent written in the quote
_RATIO_TOLERANCE = 1.0  # percentage points between the share and the ratio of two numbers in the quote
_TOTAL = re.compile(r"total|gesamt|group|konzern|insgesamt", re.I)  # a ratio needs the quote to name the whole
_YEAR = re.compile(r"(?<![\d.,])(?:19|20)\d\d(?![\d.,]?\d)")  # a plain four-digit year; "2,000" is a figure
_NUMBER = re.compile(r"\d[\d.,]*\d|\d")
_MAX_NUMBERS = 3  # figures (years aside) a quote may hold for a ratio: a table row offers too many pairs


class ShareCall(BaseModel):
    n: int  # the member's number in the prompt
    share_pct: float | None = None  # percent of the company's revenue the theme makes; None if the passages do not say
    quote: str = ""  # copied word for word from one passage


class ShareCalls(BaseModel):
    members: list[ShareCall] = Field(default_factory=list)


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def _source(quote: str, passages: list[Evidence]) -> Evidence | None:
    """The passage that holds the quote (ignoring case and spacing), if any."""
    needle = _squash(quote)
    return next((p for p in passages if len(needle) >= _MIN_QUOTE and needle in _squash(p.quote)), None)


def follows_from(share: float, quote: str) -> bool:
    """The share is a percent the quote writes (+-0.5), or, if the quote names a total and holds at most three figures
    (years do not count), the ratio of two of them, part over whole (+-1 pp)."""
    if any(abs(float(m.group(1).replace(",", ".")) - share) <= _PERCENT_TOLERANCE for m in _PERCENT.finditer(quote)):
        return True
    figures = _YEAR.sub(" ", quote)
    if not _TOTAL.search(figures) or len(_NUMBER.findall(figures)) > _MAX_NUMBERS:
        return False
    numbers = numbers_in(figures)
    return any(0 < a < b and abs(a / b * 100 - share) <= _RATIO_TOLERANCE for a in numbers for b in numbers)


def segment_passages(member: UniverseMember) -> list[Evidence]:
    return [e for e in member.evidence if e.kind == SEGMENT][:MAX_PASSAGES]


async def measure_shares(brief: AnalystBrief, universe: list[UniverseMember], llm: LLMClient) -> list[str]:
    """Sets `theme_share` on every member whose segment passages give a share with a quote; returns open points. No member
    with a segment passage means no model call. A failing call leaves every share an estimate."""
    todo = [(m, segment_passages(m)) for m in universe if segment_passages(m)]
    terms = theme_terms(brief.theme.name, brief.include)
    if not todo or not terms:
        return []
    lines = [f"{i}. {m.name}\n" + "\n".join(f"   [{p.doc_id} p.{p.page}] {p.quote[:MAX_CHARS]}" for p in passages)
             for i, (m, passages) in enumerate(todo, 1)]
    try:
        calls, _ = await llm.complete_structured(
            system="You are an equity analyst reading revenue breakdowns. Answer with the schema only; never guess a number.",
            prompt=(f"Theme: {brief.theme.name or brief.question}. Include: {', '.join(brief.include) or 'none'}.\n"
                    "For each numbered company, give the percent of its total revenue that the theme makes, as far as the passages "
                    "show it (a segment's revenue divided by total revenue, or a stated share), and copy word for word the sentence "
                    "or table row the share rests on into `quote`: it must name the theme or its segment and hold the figures (a percent, or the "
                    "segment's revenue and the total). If the passages do not show it, leave share_pct empty.\n"
                    + "\n".join(lines)),
            output_model=ShareCalls)
    except StopRun:
        raise
    except Exception:  # the shares stay estimates; the run goes on
        log.warning("theme share measurement failed", exc_info=True)
        return ["Themenanteil nicht gemessen: Anteile bleiben geschätzt"]
    for call in calls.members:
        if not 1 <= call.n <= len(todo) or call.share_pct is None or not 0 <= call.share_pct <= 100:
            continue
        member, passages = todo[call.n - 1]
        named = any(t in call.quote.casefold() for t in terms)
        if named and follows_from(call.share_pct, call.quote) and (source := _source(call.quote, passages)):
            member.theme_share = ThemeShare(percent=call.share_pct, doc_id=source.doc_id, page=source.page, quote=call.quote.strip())
    return []
