"""Analyst run, slice C (spec analyst-agent-lab AC-9..12): step order, time and cost budget, cold theme; no database."""

import asyncio
import time

import pytest
from pydantic import BaseModel

from arp.analyst import steps as analyst_steps
from arp.analyst.check import check as check_claims
from arp.analyst.models import AnalystBrief, AnalystPackage, BriefTheme, ClaimVerdict, Rating, RunBudget, ThemeStatus, Verdict
from arp.analyst.ports import PORTS, call_port
from arp.analyst.run import STEP_NAMES, StopRun, run_package
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import Citation, DocType
from arp.schemas.thematic import CompanyMatch, ExposureEstimate, MatchVerdict


class Ping(BaseModel):
    ok: bool = True


class StandInLLM:
    """Answers every call with `Ping`, after `delay` seconds, reporting `input_tokens` (5000 tokens = 0.02 USD on opus)."""

    def __init__(self, delay: float = 0.0, input_tokens: int = 0, answer: BaseModel | None = None) -> None:
        self.delay, self.input_tokens, self.answer, self.calls = delay, input_tokens, answer, 0

    async def complete_structured(self, **kwargs):
        self.calls += 1
        await asyncio.sleep(self.delay)
        return self.answer or Ping(), LLMUsage(model="claude-opus-5-5", input_tokens=self.input_tokens)


def brief(status=ThemeStatus.RATIFIED) -> AnalystBrief:
    theme = BriefTheme(catalog_id="cat_1", name="Grid-scale battery storage", taxonomy_id="tax_1", taxonomy_version=1, status=status) \
        if status != ThemeStatus.MISSING else BriefTheme()
    return AnalystBrief(question="Netzspeicher", language="de", theme=theme, confirmed=True)


def package(budget: RunBudget | None = None, **kw) -> AnalystPackage:
    return AnalystPackage(run_id="arun_1", brief=brief(**kw), status="running", budget=budget or RunBudget())


def calling(name: str, started: list[str]):
    async def step(pkg, llm):
        started.append(name)
        await llm.complete_structured(system="s", prompt="p", output_model=Ping)

    return step


def all_steps(started: list[str]) -> dict:
    return {name: calling(name, started) for name in STEP_NAMES}


def run(pkg, steps, llm) -> AnalystPackage:
    saved: list[str] = []
    result = asyncio.run(run_package(pkg, steps, llm, lambda p: saved.append(p.status)))
    assert saved[-1] == result.status  # the last save is the final package
    return result


def test_ac9_steps_run_in_order_with_seconds_and_cost():
    started: list[str] = []
    result = run(package(), all_steps(started), StandInLLM(input_tokens=5000))
    assert result.status == "complete" and result.partial_reason is None
    assert [s.name for s in result.trace.steps] == ["theme_resolve", "universe", "fill_gaps", "rating", "check", "deck"]
    assert all(s.status == "done" and s.model_calls == 1 and s.cost_usd == 0.02 and s.seconds >= 0 for s in result.trace.steps)
    assert result.trace.cost_usd == pytest.approx(0.12) and result.trace.seconds >= 0


def test_the_briefs_own_model_calls_count_in_the_runs_cost_and_budget():
    pkg = package()
    pkg.brief.prep_calls, pkg.brief.prep_cost_usd = 2, 0.03
    result = run(pkg, all_steps([]), StandInLLM(input_tokens=5000))
    assert result.trace.cost_usd == pytest.approx(0.15)  # six steps at 0.02 plus the brief's 0.03
    assert all(s.cost_usd == 0.02 and s.model_calls == 1 for s in result.trace.steps)  # a step's own numbers stay its own
    over = package(RunBudget(cost_budget_usd=0.03))
    over.brief.prep_cost_usd = 0.03
    stopped = run(over, all_steps([]), StandInLLM(input_tokens=5000))
    assert (stopped.partial_reason, stopped.trace.steps) == ("cost_budget", [])  # the brief spent the whole budget


def test_ac10_time_budget_stops_the_run_and_starts_no_later_step():
    started: list[str] = []
    result = run(package(RunBudget(time_budget_s=1)), all_steps(started), StandInLLM(delay=2))
    assert result.status == "partial" and result.partial_reason == "time_budget"
    assert started == ["theme_resolve"]  # cut at the budget; nothing started after it
    assert [(s.name, s.status) for s in result.trace.steps] == [("theme_resolve", "time_budget")]
    assert result.trace.seconds < 1.5


def test_time_budget_used_up_between_steps_starts_no_step():
    async def slow(pkg, llm):
        time.sleep(0.15)  # blocks the loop: nothing can cut this step, only the check before the next one

    started: list[str] = []
    steps = {"theme_resolve": slow, "universe": calling("universe", started)}
    result = run(package(RunBudget(time_budget_s=0.1)), steps, StandInLLM())
    assert result.partial_reason == "time_budget" and started == []
    assert [(s.name, s.status) for s in result.trace.steps] == [("theme_resolve", "done")]


def test_ac11_cost_budget_stops_the_run_after_the_step_that_spent_it():
    started: list[str] = []
    result = run(package(RunBudget(cost_budget_usd=0.01)), all_steps(started), StandInLLM(input_tokens=5000))
    assert result.status == "partial" and result.partial_reason == "cost_budget"
    assert started == ["theme_resolve"]
    assert result.trace.cost_usd == 0.02


def test_cost_budget_refuses_the_next_call_inside_a_step():
    async def two_calls(pkg, llm):
        await llm.complete_structured(system="s", prompt="p", output_model=Ping)
        await llm.complete_structured(system="s", prompt="p", output_model=Ping)

    llm = StandInLLM(input_tokens=5000)
    result = run(package(RunBudget(cost_budget_usd=0.01)), {"theme_resolve": two_calls}, llm)
    assert llm.calls == 1 and result.partial_reason == "cost_budget"
    assert [(s.status, s.model_calls) for s in result.trace.steps] == [("cost_budget", 1)]


def test_ac12_missing_theme_is_a_cold_theme():
    steps = {"theme_resolve": analyst_steps.theme_resolve, "universe": calling("universe", started := [])}
    result = run(package(status=ThemeStatus.MISSING), steps, StandInLLM())
    assert result.status == "partial" and result.partial_reason == "cold_theme"
    assert "Thema nicht im Katalog" in result.open_points
    assert started == []


def test_draft_theme_without_taxonomy_is_a_cold_theme_too():
    pkg = package(status=ThemeStatus.DRAFT)
    pkg.brief.theme.taxonomy_id = None
    result = run(pkg, {"theme_resolve": analyst_steps.theme_resolve}, StandInLLM())
    assert result.partial_reason == "cold_theme" and result.open_points == ["Thema ist noch nicht ratifiziert"]


def test_step_without_implementation_is_skipped_and_the_run_partial():
    started: list[str] = []
    steps = {name: calling(name, started) for name in STEP_NAMES if name != "rating"}
    result = run(package(), steps, StandInLLM())
    assert result.status == "partial" and result.partial_reason == "not_wired"
    assert "rating" not in started and "deck" in started  # later steps still run
    assert [s.status for s in result.trace.steps if s.name == "rating"] == ["skipped"]


def test_a_failing_step_fails_the_run_with_an_open_point():
    async def broken(pkg, llm):
        raise ValueError("boom")

    started: list[str] = []
    result = run(package(), {"theme_resolve": broken, "universe": calling("universe", started)}, StandInLLM())
    assert result.status == "failed" and result.partial_reason == "error:theme_resolve"
    assert result.open_points == ["Schritt theme_resolve fehlgeschlagen: boom"] and started == []


def test_step_may_end_the_run_with_its_own_reason():
    async def stop(pkg, llm):
        raise StopRun("whatever")

    result = run(package(), {"theme_resolve": stop}, StandInLLM())
    assert (result.partial_reason, result.status, result.open_points) == ("whatever", "partial", [])


def match(company="c1", name="Acme", verdict=MatchVerdict.INCLUDE, est=ExposureEstimate.SIGNIFICANT, rationale="Sells 40 percent. More.",
          page=3, quote="We sell 40 percent of our output as storage.") -> CompanyMatch:
    cite = Citation(doc_id="doc_1", doc_type=DocType.ANNUAL_REPORT_10K, quote=quote, grounded=page is not None, page=page)
    return CompanyMatch(company_id=company, name=name, activity_id="a", activity_name="A", verdict=verdict, exposure_estimate=est,
                        confidence=0.8, adjudicator_rationale=rationale, citations=[cite])


def test_members_keep_the_strongest_role_cited_pages_and_drop_excluded():
    matches = [match("c1", est=ExposureEstimate.MINOR), match("c1", est=ExposureEstimate.PURE_PLAY),
               match("c2", "Beta", verdict=MatchVerdict.EXCLUDE), match("c3", "Gamma", est=ExposureEstimate.NONE),
               match("c4", "Delta"), match("c5", "Epsilon", page=None)]
    members = analyst_steps.members_from_matches(matches, exclude=["delta"])
    assert [(m.company_id, m.role.value) for m in members] == [("c1", "pure_play"), ("c5", "significant")]
    assert members[0].reason == "Sells 40 percent"
    assert [(e.doc_id, e.page) for e in members[0].evidence] == [("doc_1", 3)]  # the same citation twice counts once
    assert members[1].evidence == []  # an ungrounded citation is no evidence


def test_check_step_turns_unsupported_and_unevidenced_claims_into_open_points(monkeypatch):
    members = analyst_steps.members_from_matches([match("c1", "Acme"), match("c2", "Beta"), match("c3", "Gamma")], [])
    pkg = package()
    pkg.universe = members
    claims = analyst_steps.claims_from_universe(members)
    assert claims[0].text == "Acme: Sells 40 percent" and claims[0].numbers == [40.0]
    got: list = []

    def checker(cs):
        got.extend(cs)
        return [ClaimVerdict(claim_id=c.claim_id, verdict=v, reason="r") for c, v in zip(cs, (Verdict.SUPPORTED, Verdict.UNSUPPORTED, Verdict.NO_EVIDENCE), strict=True)]

    monkeypatch.setattr(PORTS, "check", checker)
    asyncio.run(analyst_steps.check(pkg, StandInLLM()))
    assert len(got) == 3
    assert pkg.open_points == ["Nicht belegt: Beta: Sells 40 percent", "Ohne Beleg: Gamma: Sells 40 percent"]


def test_rating_and_deck_steps_store_what_their_ports_return(monkeypatch):
    seen = {}

    async def rate(brief, universe, llm):
        seen["llm"] = llm
        return Rating(scorecard_id="sc_1", bands={"c1": "A"})

    monkeypatch.setattr(PORTS, "rate", rate)
    monkeypatch.setattr(PORTS, "deck", lambda pkg: "rep_1")  # sync, no `llm` parameter
    pkg, llm = package(), StandInLLM()
    asyncio.run(analyst_steps.rating(pkg, llm))
    asyncio.run(analyst_steps.deck(pkg, llm))
    assert pkg.rating.bands == {"c1": "A"} and pkg.report_id == "rep_1" and seen["llm"] is llm


def test_call_port_passes_llm_only_when_declared():
    assert asyncio.run(call_port(lambda a: a, 1, llm=None)) == 1
    assert asyncio.run(call_port(lambda a, llm: (a, llm), 1, llm="L")) == (1, "L")


def test_wire_registers_the_rating_check_and_deck_ports(monkeypatch):
    from arp.agent.presentation.analyst_deck import build_analyst_deck
    from arp.analyst.check import check
    from arp.analyst.rating import rate
    from arp.runtime.container import wire

    for name in ("check", "rate", "deck"):
        monkeypatch.setattr(PORTS, name, None)
    wire()
    assert (PORTS.check, PORTS.rate, PORTS.deck) == (check, rate, build_analyst_deck)


def test_claim_numbers_use_the_checkers_parser_so_german_and_signed_numbers_survive():
    member = analyst_steps.members_from_matches([match("c1", rationale="Umsatz 1.234,5 Mio und -3,2 Prozent. Mehr.",
                                                       quote="Der Umsatz betrug 1.234,5 Mio und sank um -3,2 Prozent.")], [])
    numbers = analyst_steps.claims_from_universe(member)[0].numbers
    assert 1234.5 in numbers and -3.2 in numbers


def test_a_slow_sync_port_is_cut_by_the_time_budget_and_does_not_block_the_loop(monkeypatch):
    monkeypatch.setattr(PORTS, "rate", lambda brief, universe: time.sleep(2))
    result = run(package(RunBudget(time_budget_s=1)), {"rating": analyst_steps.rating}, StandInLLM())
    assert (result.status, result.partial_reason) == ("partial", "time_budget")
    assert [(s.name, s.status) for s in result.trace.steps if s.name == "rating"] == [("rating", "time_budget")]
    assert result.trace.seconds < 1.5


def test_a_timeout_the_step_raises_itself_is_an_error_not_the_time_budget():
    async def slow_service(pkg, llm):
        raise TimeoutError

    result = run(package(), {"theme_resolve": slow_service}, StandInLLM())
    assert (result.status, result.partial_reason) == ("failed", "error:theme_resolve")
    assert result.open_points == ["Schritt theme_resolve fehlgeschlagen: TimeoutError"]


def test_a_port_that_swallows_the_budget_stop_still_ends_the_run_before_the_next_step():
    async def swallowing(pkg, llm):
        try:
            await llm.complete_structured(system="s", prompt="p", output_model=Ping)
            await llm.complete_structured(system="s", prompt="p", output_model=Ping)  # refused: budget spent
        except Exception:
            pass

    started: list[str] = []
    steps = {"theme_resolve": swallowing, "universe": calling("universe", started)}
    result = run(package(RunBudget(cost_budget_usd=0.01)), steps, StandInLLM(input_tokens=5000))
    assert result.partial_reason == "cost_budget" and started == []


def test_rating_notes_of_the_port_reach_the_open_points(monkeypatch):
    class Result(Rating):
        notes: list[str] = []

    monkeypatch.setattr(PORTS, "rate", lambda brief, universe: Result(scorecard_id="sc_1", notes=["Bänder gelten nur im Paket"]))
    pkg = package()
    asyncio.run(analyst_steps.rating(pkg, StandInLLM()))
    assert pkg.rating.scorecard_id == "sc_1" and pkg.open_points == ["Bänder gelten nur im Paket"]


def test_off_ledger_members_get_no_band_and_an_open_point(monkeypatch):
    monkeypatch.setattr(PORTS, "rate", lambda brief, universe: Rating(scorecard_id="sc_1"))
    pkg = package()
    pkg.universe = [analyst_steps.members_from_matches([match("c1", "Acme")], [])[0],
                    analyst_steps.members_from_proposals([analyst_steps.ProposedCompany(name="Nel", ticker="NEL", exchange="Oslo", reason="r")], [], [])[0][0]]
    asyncio.run(analyst_steps.rating(pkg, StandInLLM()))
    assert pkg.open_points == ["Ohne Band (nicht im Ledger): Nel"]


def test_off_ledger_members_with_a_band_are_marked_ohne_kennzahlen(monkeypatch):
    nel = analyst_steps.members_from_proposals([analyst_steps.ProposedCompany(name="Nel", ticker="NEL", exchange="Oslo", reason="r")], [], [])[0][0]
    monkeypatch.setattr(PORTS, "rate", lambda brief, universe: Rating(scorecard_id="sc_1", bands={nel.band_key: "BBB"}))
    pkg = package()
    pkg.universe = [nel]
    asyncio.run(analyst_steps.rating(pkg, StandInLLM()))
    assert pkg.open_points == ["Band ohne Kennzahlen (nicht im Ledger): Nel"]


def test_a_rationale_is_cut_at_a_sentence_end_not_at_an_abbreviation():
    cut = analyst_steps.first_sentence
    assert cut("AES builds storage and has a U.S. fleet of 3.0 GWh. More text.") == "AES builds storage and has a U.S. fleet of 3.0 GWh"
    assert cut("Tesla Inc. sells packs. More.") == "Tesla Inc. sells packs"
    assert cut("Sold in the U.S. And abroad.") == "Sold in the U.S. And abroad"  # a capital after an initial is no sentence start
    assert cut("Sells 40 percent") == "Sells 40 percent" and cut("") == ""


def test_a_rationale_number_no_quote_holds_stays_an_unsupported_claim_and_an_open_point_and_the_deck_row_hides_it(monkeypatch):
    """The claim is never swapped for another number of the evidence: the deck must not state "3.0 GWh" without a quote."""
    from arp.analyst.deck import universe_rows

    members = analyst_steps.members_from_matches([match(rationale="Runs 3.0 GWh of storage. More.",
                                                        quote="Intro without figures. Revenue grew 12 percent in 2025. Outlook.")], [])
    claim = analyst_steps.claims_from_universe(members)[0]
    assert claim.text == "Acme: Runs 3.0 GWh of storage" and claim.numbers == [3.0]
    monkeypatch.setattr(PORTS, "check", check_claims)
    pkg = package()
    pkg.universe = members
    asyncio.run(analyst_steps.check(pkg, StandInLLM()))
    assert [v.verdict.value for v in pkg.verdicts] == ["unsupported"] and pkg.open_points == ["Nicht belegt: Acme: Runs 3.0 GWh of storage"]
    assert universe_rows(pkg)[0]["Begründung"] == "Begründung ohne Beleg"


def test_the_deck_shows_the_reason_of_a_supported_claim_and_of_a_member_without_a_numbered_claim(monkeypatch):
    from arp.analyst.deck import universe_rows

    members = analyst_steps.members_from_matches([match(), match("c2", "Beta", rationale="Pure play. More.", quote="No figures here.")], [])
    monkeypatch.setattr(PORTS, "check", check_claims)
    pkg = package()
    pkg.universe = members
    asyncio.run(analyst_steps.check(pkg, StandInLLM()))
    assert [r["Begründung"] for r in universe_rows(pkg)] == ["Sells 40 percent", "Pure play"] and pkg.open_points == []


def test_fill_gaps_searches_with_the_rationale_and_adds_the_passage_that_holds_its_number(monkeypatch):
    """Netzspeicher-like: the theme run cites a quote without a figure, the rationale names one; evidence_cov was 0.00."""
    from arp.analyst.scoring import _evidence_cov
    from arp.retrieval import evidence as ev

    long_text = "Backlog. " + "Filler sentence about nothing. " * 30 + "Deployed capacity reached 3.0 GWh in 2025. Next year more."
    passages = [type("P", (), {"doc_id": "d1", "page": 1, "text": "Our mission is clean power."})(),
                type("P", (), {"doc_id": "d2", "page": 7, "text": long_text})()]
    seen = []
    monkeypatch.setattr(ev, "find_evidence", lambda req, settings: seen.append((req.query, req.k)) or type("E", (), {"passages": passages})())
    monkeypatch.setattr(PORTS, "check", check_claims)
    pkg = package()
    pkg.universe = analyst_steps.members_from_matches(
        [match(rationale="Deployed 3.0 GWh of storage. More.", quote="A pure play in storage.")], [])
    asyncio.run(analyst_steps.fill_gaps_step(None)(pkg, StandInLLM(answer=analyst_steps.RoleJudgement())))
    assert seen == [("Deployed 3.0 GWh of storage", 3)]
    assert [(e.doc_id, e.page, e.quote) for e in pkg.universe[0].evidence][-1] == ("d2", 7, "Deployed capacity reached 3.0 GWh in 2025.")  # not cut
    asyncio.run(analyst_steps.check(pkg, None))
    assert _evidence_cov(pkg.model_dump(mode="json")) == 1.0 and pkg.open_points == []


def test_fill_gaps_leaves_a_member_alone_whose_quote_holds_the_number_and_flags_one_without_a_report(monkeypatch):
    from arp.retrieval import evidence as ev

    monkeypatch.setattr(ev, "find_evidence", lambda req, settings: type("E", (), {"passages": []})())
    pkg = package()
    pkg.universe = analyst_steps.members_from_matches([match(), match("c2", "Beta", rationale="Pure play. More.", quote="q"),
                                                       match("c3", "Gamma", rationale="Pure play. More.", page=None)], [])
    pkg.universe[1].evidence = []
    asyncio.run(analyst_steps.fill_gaps_step(None)(pkg, StandInLLM(answer=analyst_steps.RoleJudgement())))
    assert pkg.open_points == ["Kein Seitenbeleg für Beta", "Kein Seitenbeleg für Gamma"]


def test_the_sentence_split_knows_german_abbreviations():
    cut = analyst_steps.first_sentence
    assert cut("Betreibt z. B. Speicher, ca. 3 GWh, u. a. in Bayern. Mehr.") == "Betreibt z. B. Speicher, ca. 3 GWh, u. a. in Bayern"
    assert cut("Siehe Nr. 5 und bzw. Abb. 2. Mehr.") == "Siehe Nr. 5 und bzw. Abb. 2"
    assert cut("Umsatz 5 Mio. Euro im Jahr. Mehr.") == "Umsatz 5 Mio. Euro im Jahr"


def _universe(*, brief_exclude=()):
    pkg = package()
    pkg.brief.exclude = list(brief_exclude)
    core = analyst_steps.members_from_matches([match("c1", "Acme"), match("c2", "Beta")], [])
    proposed, _ = analyst_steps.members_from_proposals(
        [analyst_steps.ProposedCompany(name="Nel", ticker="NEL", exchange="Oslo", reason="r")], core, [])
    pkg.universe = [*core, *proposed]
    return pkg


def _judge(pkg, *calls):
    asyncio.run(analyst_steps.adjudicate_roles(pkg, StandInLLM(answer=analyst_steps.RoleJudgement(
        members=[analyst_steps.RoleCall(n=n, role=role, reason=why) for n, role, why in calls]))))


def test_the_judgement_drops_a_proposal_but_only_downgrades_a_theme_run_member():
    pkg = _universe()
    _judge(pkg, (2, "exclude", "other business"), (3, "exclude", "no pure play"))
    assert [(m.name, m.role.value) for m in pkg.universe] == [("Acme", "significant"), ("Beta", "minor")]
    assert pkg.open_points == ["Nicht ausgeschlossen, auf minor gesetzt (Themenlauf): Beta (other business)", "Ausgeschlossen: Nel (no pure play)"]


def test_the_judgement_may_drop_a_theme_run_member_when_the_brief_names_what_to_leave_out():
    pkg = _universe(brief_exclude=["chip designers"])
    _judge(pkg, (2, "exclude", "designs chips"))
    assert [m.name for m in pkg.universe] == ["Acme", "Nel"] and pkg.open_points == ["Ausgeschlossen: Beta (designs chips)"]


def test_a_failing_judgement_keeps_the_roles_and_the_run_going():
    class Failing(StandInLLM):
        async def complete_structured(self, **_):
            raise RuntimeError("gateway down")

    pkg = _universe()
    before = [(m.name, m.role) for m in pkg.universe]
    asyncio.run(analyst_steps.adjudicate_roles(pkg, Failing()))
    assert [(m.name, m.role) for m in pkg.universe] == before and pkg.open_points == ["Rollenprüfung nicht gelaufen: Rollen unverändert"]


def test_the_judgement_still_ends_the_run_when_the_budget_is_spent():
    class Spent(StandInLLM):
        async def complete_structured(self, **_):
            raise StopRun("cost_budget")

    with pytest.raises(StopRun):
        asyncio.run(analyst_steps.adjudicate_roles(_universe(), Spent()))


def test_the_listing_check_is_a_format_check_with_a_place_and_says_so():
    company = analyst_steps.ProposedCompany
    proposals = [company(name="Fluence", ticker="FLNC US", exchange="NASDAQ", reason="r"),   # suffix stripped
                 company(name="Toyo", ticker="6752 JP", country="Japan", reason="r"),         # a country places it
                 company(name="Pod Point", reason="r"),                                       # no ticker
                 company(name="Sunfire", ticker="SUN", reason="r"),                           # no place
                 company(name="Odd", ticker="not a ticker!", exchange="X", reason="r")]
    members, dropped = analyst_steps.members_from_proposals(proposals, [], [])
    assert [m.name for m in members] == ["Fluence", "Toyo"] and dropped == ["Pod Point", "Sunfire", "Odd"]
    assert {m.source for m in members} == {"proposal"}


def _big_theme_run(n=25, brief_exclude=("chip designers",)):
    pkg = package()
    pkg.brief.exclude = list(brief_exclude)
    pkg.universe = analyst_steps.members_from_matches(
        [match(f"c{i}", f"Core{i:02d}", est=ExposureEstimate.PURE_PLAY if i % 5 == 0 else ExposureEstimate.MINOR) for i in range(n)], [])
    return pkg


def test_a_judgement_that_excludes_all_25_theme_run_members_drops_at_most_half_the_weakest_first():
    pkg = _big_theme_run()
    _judge(pkg, *[(n, "exclude", "designs chips") for n in range(1, 26)])
    assert len(pkg.universe) == 13  # 25 // 2 = 12 dropped
    assert {"Core00", "Core05", "Core10", "Core15", "Core20"} <= {m.name for m in pkg.universe}  # the pure plays stay
    assert {m.name: m.role.value for m in pkg.universe}["Core05"] == "pure_play"  # over the cap a member keeps the role the debate gave it
    assert pkg.open_points.count("Rollenprüfung wollte 25 von 25 ausschließen: nicht übernommen") == 1
    assert sum(p.startswith("Ausgeschlossen: ") for p in pkg.open_points) == 12


def test_a_judgement_within_half_is_taken_as_it_is_and_says_nothing_more():
    pkg = _big_theme_run()
    _judge(pkg, *[(n, "exclude", "designs chips") for n in (2, 3, 4)])
    assert len(pkg.universe) == 22 and len(pkg.open_points) == 3 and all(p.startswith("Ausgeschlossen: ") for p in pkg.open_points)


def test_without_exclude_notes_a_theme_run_member_is_never_dropped_however_many_the_judgement_wants():
    pkg = _big_theme_run(brief_exclude=())
    _judge(pkg, *[(n, "exclude", "x") for n in range(1, 26)])
    assert len(pkg.universe) == 25 and all(m.role.value == "minor" for m in pkg.universe)


def test_fill_gaps_ends_the_run_when_nobody_is_left(monkeypatch):
    from arp.retrieval import evidence as ev

    monkeypatch.setattr(ev, "find_evidence", lambda req, settings: type("E", (), {"passages": []})())
    pkg = package()
    pkg.universe = analyst_steps.members_from_proposals(
        [analyst_steps.ProposedCompany(name="Nel", ticker="NEL", exchange="Oslo", reason="r")], [], [])[0]
    result = run(pkg, {"fill_gaps": analyst_steps.fill_gaps_step(None)}, StandInLLM(answer=analyst_steps.RoleJudgement(
        members=[analyst_steps.RoleCall(n=1, role="exclude", reason="not a pure play")])))
    assert (result.status, result.partial_reason, result.universe) == ("partial", "empty_universe", [])
    assert next(t.status for t in result.trace.steps if t.name == "fill_gaps") == "empty_universe"
    assert result.open_points[:2] == ["Ausgeschlossen: Nel (not a pure play)", "Leeres Universum: kein Unternehmen nach Themenlauf, Vorschlägen und Rollenprüfung"]


def test_over_the_cap_the_members_kept_keep_their_theme_run_role():
    pkg = _big_theme_run(n=4)
    roles = {m.name: m.role for m in pkg.universe}
    _judge(pkg, *[(n, "exclude", "x") for n in range(1, 5)])
    assert len(pkg.universe) == 2 and {m.name: m.role for m in pkg.universe}.items() <= roles.items()


def test_ties_between_equal_roles_go_to_the_member_with_the_least_evidence():
    pkg = package()
    pkg.brief.exclude = ["chip designers"]
    pkg.universe = analyst_steps.members_from_matches([match(f"c{i}", f"Core{i}", est=ExposureEstimate.MINOR) for i in range(4)], [])
    extra = pkg.universe[0].evidence[0]
    pkg.universe[0].evidence = [extra, extra.model_copy(update={"page": 9})]  # two quotes
    pkg.universe[1].evidence = []                                              # none
    pkg.universe[2].evidence = [extra]                                         # one
    pkg.universe[3].evidence = []                                              # none
    _judge(pkg, *[(n, "exclude", "x") for n in range(1, 5)])
    assert [m.name for m in pkg.universe] == ["Core0", "Core2"]  # the two without a quote went, the one with two and the one with one stayed
