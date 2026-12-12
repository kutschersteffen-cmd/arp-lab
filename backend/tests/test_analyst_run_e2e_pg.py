"""An analyst run with the real steps and ports and a stand-in model (spec analyst-agent-lab AC-9 with real ports, AC-25)."""

from __future__ import annotations

import asyncio

from arp.agent.presentation import analyst_deck
from arp.agent.presentation.gather import GatherPlan
from arp.analyst.models import AnalystBrief, AnalystPackage, BriefTheme, ThemeStatus
from arp.analyst.run import STEP_NAMES, run_package
from arp.analyst.steps import ProposedCompany, RoleCall, RoleJudgement, UniverseProposals, default_steps
from arp.config import get_settings
from arp.retrieval import evidence as ev
from arp.runtime.container import wire
from arp.schemas.common import Citation, DocType
from arp.schemas.reporting import Storyline
from arp.schemas.thematic import CompanyMatch, ExposureEstimate, MatchVerdict
from arp.storage.reporting_store import ReportingStore
from tests.analyst_fixtures import QUESTION, seed_catalog  # noqa: F401
from tests.test_analyst_run import match
from tests.test_analyst_run_api_pg import theme_run
from tests.test_presentations_api_pg import STORYLINE


def test_all_six_steps_are_done_with_the_real_ports_and_an_off_ledger_member(pg, tmp_path, monkeypatch, fake_llm):
    wire()  # registers rate, check and deck as the run's ports
    cite = Citation(doc_id="acme_2025", doc_type=DocType.ANNUAL_REPORT_10K, quote="Acme sells 40 percent of its storage", grounded=True, page=3)
    store = theme_run(pg, tmp_path, matches=[CompanyMatch(
        company_id="c1", name="Acme", activity_id="a", activity_name="A", verdict=MatchVerdict.INCLUDE,
        exposure_estimate=ExposureEstimate.PURE_PLAY, confidence=0.9, adjudicator_rationale="Acme sells 40 percent of its storage. More.",
        citations=[cite])])
    monkeypatch.setattr(ev, "find_evidence", lambda req, settings: type("E", (), {"passages": []})())  # no report for Fluence
    monkeypatch.setattr(analyst_deck, "get_reporting_store", lambda: ReportingStore(tmp_path / "reports", tmp_path / "tpl"))
    llm = fake_llm({
        "UniverseProposals": [UniverseProposals(companies=[ProposedCompany(name="Fluence Energy", country="USA", ticker="FLNC", exchange="NASDAQ", reason="Pure play.")])],
        "RoleJudgement": [RoleJudgement()], "GatherPlan": [GatherPlan(reads=[])], "Storyline": [Storyline(**STORYLINE)]})
    brief = AnalystBrief(question=QUESTION, language="de", confirmed=True,
                         theme=BriefTheme(name="Grid-scale battery storage", taxonomy_id="tax_1", taxonomy_version=1, status=ThemeStatus.RATIFIED))
    package = AnalystPackage(run_id="arun_e2e", brief=brief, status="running")

    result = asyncio.run(run_package(package, default_steps(store, get_settings()), llm, lambda p: None))

    assert (result.status, result.partial_reason) == ("complete", None)
    assert [(s.name, s.status) for s in result.trace.steps] == [(name, "done") for name in STEP_NAMES]
    assert [(m.name, m.in_ledger, m.company_id, m.index) for m in result.universe] == [("Acme", True, "c1", "world"), ("Fluence Energy", False, None, "other")]
    assert set(result.rating.bands) == {"c1", "offledger:Fluence Energy"} and result.report_id  # the member off the ledger is rated, capped
    assert [v.verdict.value for v in result.verdicts] == ["supported", "no_evidence"]
    assert "Kein Bericht: Fluence Energy" in result.open_points and "Band ohne Kennzahlen (nicht im Ledger): Fluence Energy" in result.open_points


def test_proposals_are_first_class_all_get_evidence_a_judged_exclude_drops_and_an_unlisted_name_is_an_open_point(pg, tmp_path, monkeypatch, fake_llm):
    """The theme run brings 3 core companies, the model proposes 10 more (8 in the ledger, 2 outside it) and 1 unlisted one."""
    from arp.db.companies import resolve_company
    from arp.db.session import transaction
    from arp.schemas.common import CompanyRef

    ledger_names = [f"Proposed{c} Systems" for c in "ABCD"] + ["Chipdesign AG"] + [f"Proposed{c} Systems" for c in "EFG"]
    with transaction() as s:
        ids = {n: str(resolve_company(s, CompanyRef(company_id=f"L{i}", name=n, isin=f"DE000000000{i}")).company_id) for i, n in enumerate(ledger_names)}
    proposals = [ProposedCompany(name=n, role="significant", reason=f"{n} builds it.") for n in ledger_names]
    proposals += [ProposedCompany(name="Outside One", ticker="OUT1", exchange="NASDAQ", reason="Pure play."),
                  ProposedCompany(name="Outside Two", ticker="OUT2", exchange="Oslo", reason="Pure play."),
                  ProposedCompany(name="Pod Point", reason="Charging.")]  # no ledger id, no index, no ticker: not listed
    store = theme_run(pg, tmp_path, matches=[match(f"c{i}", f"Core{i}") for i in range(3)])
    searched: list[str] = []

    def find(req, settings):
        searched.append(req.company_id)
        return type("E", (), {"passages": [type("P", (), {"doc_id": f"doc_{req.company_id[:8]}", "page": 4, "text": "We build grid storage."})()]})()

    monkeypatch.setattr(ev, "find_evidence", find)
    llm = fake_llm({"UniverseProposals": [UniverseProposals(companies=proposals), UniverseProposals()],  # the second call finds nothing more
                    "RoleJudgement": [RoleJudgement(members=[RoleCall(n=8, role="exclude", reason="chip designer"), RoleCall(n=4, role="minor")])]})  # 3 core, then the proposals in order
    brief = AnalystBrief(question="Ausrüster für Netzspeicher, keine Chipdesigner", language="de", confirmed=True,
                         theme=BriefTheme(name="Grid-scale battery storage", taxonomy_id="tax_1", taxonomy_version=1, status=ThemeStatus.RATIFIED))
    steps = {k: v for k, v in default_steps(store, get_settings()).items() if k in ("theme_resolve", "universe", "fill_gaps")}

    result = asyncio.run(run_package(AnalystPackage(run_id="arun_p", brief=brief, status="running"), steps, llm, lambda p: None))

    assert [(s.name, s.status) for s in result.trace.steps[:3]] == [("theme_resolve", "done"), ("universe", "done"), ("fill_gaps", "done")]
    assert [s.model_calls for s in result.trace.steps[:3]] == [0, 2, 1]  # both proposal calls, then the one role judgement: all metered
    names = [m.name for m in result.universe]
    assert len(names) == 12 and "Chipdesign AG" not in names and "Pod Point" not in names and names[:3] == ["Core0", "Core1", "Core2"]
    assert {m.name: m.role.value for m in result.universe}["ProposedA Systems"] == "minor"  # the judgement set it (was significant)
    assert {ids[n] for n in ledger_names} <= set(searched)  # every proposal with a ledger id was searched (the core ones only for segments)
    assert all(m.evidence for m in result.universe if m.company_id) and result.open_points.count("Ohne Ticker/Börse: Pod Point") == 1
    assert "Ausgeschlossen: Chipdesign AG (chip designer)" in result.open_points
    assert "Kein Bericht: Outside One" in result.open_points and "Kein Bericht: Outside Two" in result.open_points
