"""An analyst run with the real steps and ports and a stand-in model (spec analyst-agent-lab AC-9 with real ports, AC-25)."""

from __future__ import annotations

import asyncio

from arp.agent.presentation import analyst_deck
from arp.agent.presentation.gather import GatherPlan
from arp.analyst.models import AnalystBrief, AnalystPackage, BriefTheme, ThemeStatus
from arp.analyst.run import STEP_NAMES, run_package
from arp.analyst.steps import OffLedgerCompany, OffLedgerProposals, default_steps
from arp.config import get_settings
from arp.retrieval import evidence as ev
from arp.runtime.container import wire
from arp.schemas.common import Citation, DocType
from arp.schemas.reporting import Storyline
from arp.schemas.thematic import CompanyMatch, ExposureEstimate, MatchVerdict
from arp.storage.reporting_store import ReportingStore
from tests.analyst_fixtures import QUESTION, seed_catalog  # noqa: F401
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
        "OffLedgerProposals": [OffLedgerProposals(companies=[OffLedgerCompany(name="Fluence Energy", country="USA", reason="Pure play.")])],
        "GatherPlan": [GatherPlan(reads=[])], "Storyline": [Storyline(**STORYLINE)]})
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
