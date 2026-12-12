"""Analyst agent slice D, round 4: the theme share read from segment passages (spec analyst-agent-lab, AC-13, AC-26)."""

import asyncio

import pytest

from arp.analyst import steps as analyst_steps
from arp.analyst.measure import ShareCall, ShareCalls, measure_shares
from arp.analyst.models import AnalystBrief, AnalystPackage, BriefTheme, Evidence, Rating, UniverseMember
from arp.analyst.ports import PORTS
from arp.analyst.run import StopRun

BRIEF = AnalystBrief(question="Netzspeicher", language="de", theme=BriefTheme(name="Grid-scale battery storage"))
TABLE = "Segment  Energy Storage:  410 of 1,000 total revenue (2025)."
QUOTE = "Segment Energy Storage: 410 of 1,000 total revenue"


def member(name: str, *evidence: Evidence) -> UniverseMember:
    return UniverseMember(company_id=None, name=name, role="pure_play", reason="-", in_ledger=False, evidence=list(evidence))


def segment(text: str = TABLE, page: int = 7) -> Evidence:
    return Evidence(doc_id="d1", page=page, quote=text, kind="segment")


def run(universe, calls, fake_llm):
    llm = fake_llm({"ShareCalls": [calls]})
    return llm, asyncio.run(measure_shares(BRIEF, universe, llm))


def test_without_a_segment_passage_there_is_no_model_call(fake_llm):
    universe = [member("Plain", Evidence(doc_id="d", page=1, quote="We build storage."))]
    llm, points = run(universe, ShareCalls(), fake_llm)
    assert llm.calls == [] and points == [] and universe[0].theme_share is None


def test_a_share_with_a_quote_from_the_passage_is_measured(fake_llm):
    universe = [member("Fluence", segment()), member("Plain", Evidence(doc_id="d", page=1, quote="We build storage."))]
    llm, points = run(universe, ShareCalls(members=[ShareCall(n=1, share_pct=41.0, quote=QUOTE)]), fake_llm)
    share = universe[0].theme_share
    assert (share.percent, share.doc_id, share.page, share.quote) == (41.0, "d1", 7, QUOTE)  # case and spacing do not matter
    assert universe[1].theme_share is None and llm.calls == ["ShareCalls"]  # one batched call, only for members with a segment passage
    assert "Plain" not in llm.prompts[0] and "Fluence" in llm.prompts[0] and points == []


@pytest.mark.parametrize("call", [
    ShareCall(n=1, share_pct=41.0, quote="Storage was 41% of everything we sold"),  # not in the passage
    ShareCall(n=1, share_pct=41.0, quote=""),  # no quote
    ShareCall(n=1, share_pct=41.0, quote="Segment"),  # too short to prove anything
    ShareCall(n=1, share_pct=None, quote=QUOTE),  # no share
    ShareCall(n=1, share_pct=140.0, quote=QUOTE),  # not a percentage
    ShareCall(n=1, share_pct=-3.0, quote=QUOTE),
    ShareCall(n=2, share_pct=41.0, quote=QUOTE),  # a number the prompt did not have
    ShareCall(n=0, share_pct=41.0, quote=QUOTE)])
def test_a_share_without_a_valid_quote_stays_an_estimate(fake_llm, call):
    universe = [member("Fluence", segment())]
    run(universe, ShareCalls(members=[call]), fake_llm)
    assert universe[0].theme_share is None


@pytest.mark.parametrize(("quote", "share"), [
    ("Total revenue for the year", 95.0),  # no theme term, no figure
    ("USD 2,400 million", 95.0),  # no theme term, the share is nowhere in it
    ("segment contributed USD 300 million", 95.0),  # a segment of no named theme, one number
    ("Gaming 1,200.", 50.0),  # another business
    ("Storage segment contributed USD 300 million", 95.0),  # names the theme, but 95 does not follow from one number
    ("Gaming 410 of 1,000 total revenue", 41.0),  # the ratio holds, the quote names no theme term
    ("Storage segment: 410 of 1,000 total revenue", 70.0),  # names the theme, but the ratio is 41 %
    ("Storage was 12% of sales", 41.0),  # a percent that is not the share
    ("In 2024 our storage segment revenue was 300 million", 14.8),  # 300 / 2024: a year is no whole
    ("In 2024 total storage segment revenue was 300 million", 14.8),  # even if the quote names a total
    ("Storage 410 of 1,000", 41.0),  # a ratio needs the quote to name a total
    ("Storage 120 340 560 780 total revenue 2,000", 6.0)])  # a table row: more than three figures offer too many pairs
def test_a_guess_or_a_share_from_another_segment_stays_an_estimate(fake_llm, quote, share):
    universe = [member("Fluence", segment(quote))]
    run(universe, ShareCalls(members=[ShareCall(n=1, share_pct=share, quote=quote)]), fake_llm)
    assert universe[0].theme_share is None


@pytest.mark.parametrize(("quote", "share"), [
    ("Storage was 12% of sales", 12.0), ("Storage was 12,4 Prozent of sales", 12.0),  # the percent itself, within 0.5
    ("Segment Energy Storage: 410 of 1,000 total revenue", 41.4),  # the ratio, within 1 pp
    ("Battery systems revenue 2,000 against 5,000 in total", 40.0),
    ("In 2024 storage revenue was 410 of 1,000 total revenue", 41.0)])  # a year beside the figures does not count against the three
def test_a_share_that_follows_from_a_quote_naming_the_theme_is_measured(fake_llm, quote, share):
    universe = [member("Fluence", segment(quote))]
    run(universe, ShareCalls(members=[ShareCall(n=1, share_pct=share, quote=quote)]), fake_llm)
    assert universe[0].theme_share.percent == share


def test_without_theme_terms_there_is_nothing_to_name_and_no_model_call(fake_llm):
    brief = AnalystBrief(question="?", language="de", theme=BriefTheme())
    llm = fake_llm({})
    assert asyncio.run(measure_shares(brief, [member("Fluence", segment())], llm)) == [] and llm.calls == []


def test_a_quote_must_come_from_that_members_own_passages(fake_llm):
    universe = [member("Fluence", segment()), member("Stem", segment("Segment Grid: 90 of 100 total revenue.", page=3))]
    run(universe, ShareCalls(members=[ShareCall(n=2, share_pct=41.0, quote=QUOTE)]), fake_llm)  # Stem quoting Fluence's table
    assert universe[1].theme_share is None


def test_a_failing_call_leaves_every_share_an_estimate_and_is_an_open_point():
    class Failing:
        async def complete_structured(self, **kwargs):
            raise RuntimeError("gateway down")

    universe = [member("Fluence", segment())]
    points = asyncio.run(measure_shares(BRIEF, universe, Failing()))
    assert universe[0].theme_share is None and points == ["Themenanteil nicht gemessen: Anteile bleiben geschätzt"]


def test_a_stopped_run_is_not_swallowed():
    class Stopping:
        async def complete_structured(self, **kwargs):
            raise StopRun("cost_budget")

    with pytest.raises(StopRun):
        asyncio.run(measure_shares(BRIEF, [member("Fluence", segment())], Stopping()))


def test_only_three_segment_passages_per_member_reach_the_prompt(fake_llm):
    universe = [member("Fluence", *[segment(f"Segment {i}: {i} of 100 total revenue.", page=i) for i in range(1, 6)])]
    llm, _ = run(universe, ShareCalls(), fake_llm)
    assert "p.3]" in llm.prompts[0] and "p.4]" not in llm.prompts[0]


def test_the_rating_step_measures_before_it_rates(monkeypatch, fake_llm):
    seen = {}

    def rate(brief, universe):
        seen["shares"] = [m.theme_share for m in universe]
        return Rating(scorecard_id="sc_1")

    monkeypatch.setattr(PORTS, "rate", rate)
    package = AnalystPackage(run_id="arun_1", brief=BRIEF, status="running", universe=[member("Fluence", segment())])
    llm = fake_llm({"ShareCalls": [ShareCalls(members=[ShareCall(n=1, share_pct=41.0, quote=QUOTE)])]})
    asyncio.run(analyst_steps.rating(package, llm))
    assert seen["shares"][0].percent == 41.0 and llm.calls == ["ShareCalls"]


def test_the_rating_step_makes_no_model_call_without_segment_passages(monkeypatch, fake_llm):
    monkeypatch.setattr(PORTS, "rate", lambda brief, universe: Rating(scorecard_id="sc_1"))
    package = AnalystPackage(run_id="arun_1", brief=BRIEF, status="running", universe=[member("Fluence")])
    llm = fake_llm({})
    asyncio.run(analyst_steps.rating(package, llm))
    assert llm.calls == []


