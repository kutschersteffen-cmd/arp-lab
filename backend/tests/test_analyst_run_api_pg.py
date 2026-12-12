"""Analyst runs API, slice C (spec analyst-agent-lab AC-9..12): start, poll, and the universe step on a stored theme run."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from arp.analyst import steps as analyst_steps
from arp.analyst.models import AnalystBrief, AnalystPackage, BriefTheme, RunBudget, ThemeStatus
from arp.analyst.run import STEP_NAMES, StopRun
from arp.analyst.steps import ProposedCompany, UniverseProposals
from arp.api.auth import authorize
from arp.api.deps import get_llm_client
from arp.api.main import app
from arp.api.routers import analyst_runs
from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.job_runtime.job_manager import JobManager
from arp.schemas.thematic import MatchVerdict
from tests.test_analyst_run import StandInLLM, calling, match


@pytest.fixture
def api(pg):
    llm = StandInLLM()
    app.dependency_overrides[get_llm_client] = lambda: llm
    app.dependency_overrides.pop(authorize, None)
    client = TestClient(app)
    client.llm = llm
    yield client
    app.dependency_overrides.pop(get_llm_client, None)


def seed_brief(pg, *, confirmed=True, status=ThemeStatus.RATIFIED) -> str:
    theme = BriefTheme(catalog_id="cat_1", name="Grid-scale battery storage", taxonomy_id="tax_1", taxonomy_version=1, status=status) \
        if status != ThemeStatus.MISSING else BriefTheme()
    b = AnalystBrief(question="Netzspeicher", language="de", theme=theme, confirmed=confirmed)
    JsonDocumentRepo(pg, "analyst_briefs").put(b.brief_id, b.model_dump(mode="json"))
    return b.brief_id


def fake_steps(monkeypatch, started: list[str]) -> None:
    monkeypatch.setattr(analyst_runs, "default_steps", lambda *_: {n: calling(n, started) for n in STEP_NAMES})


def test_ac9_start_then_poll_a_complete_run(api, pg, monkeypatch):
    started: list[str] = []
    fake_steps(monkeypatch, started)
    started_run = api.post("/api/analyst/runs", json={"brief_id": seed_brief(pg)})
    assert started_run.status_code == 202 and started_run.json()["status"] == "running"
    run = api.get(f"/api/analyst/runs/{started_run.json()['run_id']}").json()
    assert run["status"] == "complete" and run["budget"] == {"time_budget_s": 600.0, "cost_budget_usd": 5.0}
    assert [s["name"] for s in run["trace"]["steps"]] == list(STEP_NAMES) == started
    assert all("seconds" in s and "cost_usd" in s for s in run["trace"]["steps"])
    assert AnalystPackage.model_validate(run).brief.confirmed


def test_ac10_time_budget_from_the_request(api, pg, monkeypatch):
    fake_steps(monkeypatch, [])
    api.llm.delay = 2
    run_id = api.post("/api/analyst/runs", json={"brief_id": seed_brief(pg), "time_budget_s": 1}).json()["run_id"]
    run = api.get(f"/api/analyst/runs/{run_id}").json()
    assert (run["status"], run["partial_reason"]) == ("partial", "time_budget")


def test_ac11_cost_budget_from_the_request(api, pg, monkeypatch):
    fake_steps(monkeypatch, [])
    api.llm.input_tokens = 5000
    run_id = api.post("/api/analyst/runs", json={"brief_id": seed_brief(pg), "cost_budget_usd": 0.01}).json()["run_id"]
    run = api.get(f"/api/analyst/runs/{run_id}").json()
    assert (run["status"], run["partial_reason"]) == ("partial", "cost_budget")


def test_ac12_missing_theme_with_the_real_steps(api, pg):
    run_id = api.post("/api/analyst/runs", json={"brief_id": seed_brief(pg, status=ThemeStatus.MISSING)}).json()["run_id"]
    run = api.get(f"/api/analyst/runs/{run_id}").json()
    assert (run["status"], run["partial_reason"]) == ("partial", "cold_theme")
    assert "Thema nicht im Katalog" in run["open_points"]


def test_unknown_brief_unconfirmed_brief_and_unknown_run(api, pg):
    assert api.post("/api/analyst/runs", json={"brief_id": "brief_nope"}).status_code == 404
    unconfirmed = seed_brief(pg, confirmed=False)
    assert api.post("/api/analyst/runs", json={"brief_id": unconfirmed}).status_code == 409
    assert api.get("/api/analyst/runs/arun_nope").status_code == 404
    assert api.post("/api/analyst/runs", json={"brief_id": unconfirmed, "time_budget_s": 0}).status_code == 422


def theme_run(pg, tmp_path, taxonomy_version=1, matches=(), failed=0, store=None):
    store = store or RunStore(pg, tmp_path)
    run_id = JobManager(store).create_run(
        "theme", {"taxonomy_id": "tax_1", "taxonomy_version": taxonomy_version}, company_count=len(matches)).run_id
    store.append_result(run_id, {"company_matches": [m.model_dump(mode="json") for m in matches]})
    if failed:
        JobManager(store).record_progress(run_id, failed_delta=failed)
    JobManager(store).finish_run(run_id)
    return store


def test_universe_step_reads_the_theme_run_of_the_briefs_taxonomy_version(pg, tmp_path):
    store = theme_run(pg, tmp_path, taxonomy_version=2, matches=[match("old", "Old")])
    theme_run(pg, tmp_path, matches=[match("c1", "Acme")])
    pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="q", language="de", theme=BriefTheme(taxonomy_id="tax_1", taxonomy_version=1, status=ThemeStatus.RATIFIED)))
    asyncio.run(analyst_steps.universe_step(store)(pkg, StandInLLM(answer=UniverseProposals())))
    assert [m.name for m in pkg.universe] == ["Acme"]


def test_without_a_completed_run_the_newest_partly_finished_one_with_matches_counts(pg, tmp_path):
    store = theme_run(pg, tmp_path, matches=[match("old", "Old")], failed=1)
    theme_run(pg, tmp_path, matches=[match("c1", "Acme")], failed=2, store=store)
    theme_run(pg, tmp_path, matches=[], failed=1, store=store)  # newest, but without matches: skipped
    pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="q", language="de", theme=BriefTheme(taxonomy_id="tax_1", taxonomy_version=1, status=ThemeStatus.RATIFIED)))
    asyncio.run(analyst_steps.universe_step(store)(pkg, StandInLLM(answer=UniverseProposals())))
    assert [m.name for m in pkg.universe] == ["Acme"] and pkg.open_points == ["Themenlauf unvollständig"]


def test_a_completed_theme_run_beats_a_newer_partly_finished_one_of_the_same_version(pg, tmp_path):
    store = theme_run(pg, tmp_path, matches=[match("c1", "Acme")])
    theme_run(pg, tmp_path, matches=[match("c2", "Beta")], failed=1, store=store)
    pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="q", language="de", theme=BriefTheme(taxonomy_id="tax_1", taxonomy_version=1, status=ThemeStatus.RATIFIED)))
    asyncio.run(analyst_steps.universe_step(store)(pkg, StandInLLM(answer=UniverseProposals())))
    assert [m.name for m in pkg.universe] == ["Acme"] and pkg.open_points == []


def test_the_trace_names_the_theme_run_time_and_cost_only_on_the_cold_path(pg, tmp_path):
    """A theme run started after the brief was built for it; one that was there before is the warm path."""
    store = theme_run(pg, tmp_path, matches=[match("c1", "Acme")])
    theme = BriefTheme(taxonomy_id="tax_1", taxonomy_version=1, status=ThemeStatus.RATIFIED)

    def trace(created_at: str):
        pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(question="q", language="de", theme=theme, created_at=created_at))
        asyncio.run(analyst_steps.universe_step(store)(pkg, StandInLLM(answer=UniverseProposals())))
        return pkg.trace

    cold = trace("2020-01-01T00:00:00+00:00")
    assert cold.theme_run_seconds is not None and cold.theme_run_seconds >= 0 and cold.theme_run_cost_usd == 0.0
    warm = trace("2099-01-01T00:00:00+00:00")
    assert (warm.theme_run_seconds, warm.theme_run_cost_usd) == (None, None)


def test_universe_step_without_a_finished_theme_run_is_a_cold_theme(pg, tmp_path):
    pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="q", language="de", theme=BriefTheme(taxonomy_id="tax_1", taxonomy_version=3, status=ThemeStatus.RATIFIED)))
    with pytest.raises(analyst_steps.StopRun) as stop:
        asyncio.run(analyst_steps.universe_step(RunStore(pg, tmp_path))(pkg, StandInLLM()))
    assert stop.value.reason == "cold_theme"


def test_fill_gaps_adds_one_page_for_members_without_evidence(monkeypatch):
    from arp.analyst.models import UniverseMember
    from arp.retrieval import evidence as ev

    def fake_find(req, settings):
        if req.company_id == "c3":
            raise ValueError("no index")
        passages = [] if req.company_id == "c2" else [type("P", (), {"doc_id": "d9", "page": 7, "text": "x" * 400})()]
        return type("E", (), {"passages": passages})()

    monkeypatch.setattr(ev, "find_evidence", fake_find)
    pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="q", language="de", theme=BriefTheme(name="Storage", status=ThemeStatus.RATIFIED), include=["battery"]))
    pkg.universe = [UniverseMember(company_id=c, name=n, role="minor", reason="r") for c, n in (("c1", "One"), ("c2", "Two"), ("c3", "Three"))]
    asyncio.run(analyst_steps.fill_gaps_step(None)(pkg, StandInLLM(answer=analyst_steps.RoleJudgement())))
    assert [(e.doc_id, e.page, len(e.quote), e.kind) for e in pkg.universe[0].evidence] == [("d9", 7, 300, "passage"), ("d9", 7, 400, "segment")]
    assert pkg.open_points == ["Kein Seitenbeleg für Two", "Kein Seitenbeleg für Three"]


def test_a_run_left_running_past_twice_its_budget_reads_as_failed_and_stale(api, pg):
    brief = AnalystBrief(question="q", language="de", theme=BriefTheme(), confirmed=True)
    runs = JsonDocumentRepo(pg, "analyst_runs")
    for run_id, minutes_ago in (("arun_old", 21), ("arun_young", 19)):
        started = (datetime.now(UTC) - timedelta(minutes=minutes_ago)).isoformat()
        pkg = AnalystPackage(run_id=run_id, brief=brief, status="running", budget=RunBudget(time_budget_s=600), started_at=started)
        runs.put(run_id, pkg.model_dump(mode="json"))
    old, young = api.get("/api/analyst/runs/arun_old").json(), api.get("/api/analyst/runs/arun_young").json()
    assert (old["status"], old["partial_reason"]) == ("failed", "stale")
    assert (young["status"], young["partial_reason"]) == ("running", None)


def test_runs_list_filters_by_brief_and_every_run_carries_its_brief_id(api, pg, monkeypatch):
    fake_steps(monkeypatch, [])
    first, second = seed_brief(pg), seed_brief(pg)
    mine = [api.post("/api/analyst/runs", json={"brief_id": first}).json()["run_id"] for _ in range(2)]
    other = api.post("/api/analyst/runs", json={"brief_id": second}).json()["run_id"]
    listed = api.get("/api/analyst/runs", params={"brief_id": first}).json()
    assert [r["run_id"] for r in listed] == mine[::-1] and {r["brief_id"] for r in listed} == {first}  # newest first
    assert {r["run_id"] for r in api.get("/api/analyst/runs").json()} == {*mine, other}
    assert api.get(f"/api/analyst/runs/{other}").json()["brief_id"] == second
    assert api.get("/api/analyst/runs", params={"brief_id": "brief_nope"}).json() == []


def test_ac25_the_universe_adds_off_ledger_pure_plays_and_flags_a_missing_report(pg, tmp_path, monkeypatch):
    from arp.retrieval import evidence as ev

    store = theme_run(pg, tmp_path, matches=[match("c1", "Acme")])
    proposals = UniverseProposals(companies=[
        ProposedCompany(name="Fluence Energy", country="USA", ticker="FLNC", exchange="NASDAQ", reason="Pure play in grid storage."),
        ProposedCompany(name="ACME", reason="Already in the ledger."),  # same name as a ledger member: dropped
        ProposedCompany(name="Taiwan Semiconductor Manufacturing", isin="TW0002330008", role="minor", reason="Makes the chips."),
    ])
    pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="Netzspeicher", language="de", theme=BriefTheme(taxonomy_id="tax_1", taxonomy_version=1, status=ThemeStatus.RATIFIED)))
    llm = StandInLLM(answer=proposals)
    asyncio.run(analyst_steps.universe_step(store)(pkg, llm))
    assert llm.calls == 2  # the first proposal call and the "what is still missing" call; the stand-in answers both alike, the second adds nothing
    fluence = next(m for m in pkg.universe if m.name == "Fluence Energy")
    assert (fluence.in_ledger, fluence.company_id, fluence.index, fluence.role.value) == (False, None, "other", "pure_play")
    assert [(m.name, m.in_ledger) for m in pkg.universe].count(("Acme", True)) == 1 and not any(m.name == "ACME" for m in pkg.universe)
    assert next(m for m in pkg.universe if m.isin == "TW0002330008").index == "em"  # in data/holdings/MSCI_EM.xlsx

    monkeypatch.setattr(ev, "find_evidence", lambda req, settings: type("E", (), {"passages": []})())
    asyncio.run(analyst_steps.fill_gaps_step(None)(pkg, StandInLLM(answer=analyst_steps.RoleJudgement())))
    assert "Kein Bericht: Fluence Energy" in pkg.open_points and "Kein Seitenbeleg für Acme" not in pkg.open_points


def test_a_proposal_the_ledger_knows_becomes_a_ledger_member_and_its_indexed_report_is_found(pg, tmp_path, monkeypatch):
    """Slice G registers file companies in the ledger and indexes their chunks under the UUID; a proposal found there by
    ISIN or by a differently written name gets the UUID, a band slot and its evidence. One the ledger lacks gets no search."""
    from arp.db.companies import resolve_company
    from arp.db.postgres_models import DocumentChunkModel, DocumentSectionModel
    from arp.db.session import transaction
    from arp.schemas.common import CompanyRef

    with transaction() as s:
        by_isin = resolve_company(s, CompanyRef(company_id="CN1", name="Contemporary Amperex Technology Co Ltd", isin="CNE100003662")).company_id
        by_name = resolve_company(s, CompanyRef(company_id="US1", name="Fluence Energy Inc", isin="US34379V1035")).company_id
        s.add(DocumentSectionModel(section_id="sec", content_key="ck", parser_version="p", ordinal=0, heading="h", heading_path=[],
                                   role="body", level=1, kind="text", char_start=0, char_end=9, page_start=1, page_end=1))
        s.flush()
        for n, cid in enumerate((by_isin, by_name)):
            s.add(DocumentChunkModel(chunk_id=f"ch{n}", doc_id=f"doc{n}", company_id=str(cid), doc_type="report", content_key="ck",
                                     parser_version="p", chunker_version="1", section_id="sec", char_start=0, char_end=9, page=2,
                                     token_count=4, text="grid battery storage orders grew"))
    monkeypatch.setenv("ARP_EVIDENCE_PROFILE", "fulltext")
    get_settings.cache_clear()
    store = theme_run(pg, tmp_path, matches=[match("c1", "Acme")])
    proposals = UniverseProposals(companies=[
        ProposedCompany(name="CATL", isin="CNE100003662", reason="Cells."),
        ProposedCompany(name="Fluence Energy", reason="Pure play."),  # the ledger writes "Fluence Energy Inc": same normalised name
        ProposedCompany(name="Nel", ticker="NEL", exchange="Oslo", isin="NO0010081235", reason="Electrolysers."),  # not in the ledger, ISIN in no file: dropped
    ])
    pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="Netzspeicher", language="de", theme=BriefTheme(name="grid battery storage", taxonomy_id="tax_1", taxonomy_version=1, status=ThemeStatus.RATIFIED)))
    asyncio.run(analyst_steps.universe_step(store)(pkg, StandInLLM(answer=proposals)))
    members = {m.name: m for m in pkg.universe}
    assert (members["CATL"].company_id, members["CATL"].in_ledger) == (str(by_isin), True)
    assert (members["Fluence Energy"].company_id, members["Fluence Energy"].in_ledger) == (str(by_name), True)
    assert (members["Nel"].company_id, members["Nel"].in_ledger, members["Nel"].isin) == (None, False, None)

    asyncio.run(analyst_steps.fill_gaps_step(get_settings())(pkg, StandInLLM(answer=analyst_steps.RoleJudgement())))
    assert [e.doc_id for e in members["CATL"].passages] == ["doc0"] and [e.doc_id for e in members["Fluence Energy"].passages] == ["doc1"]
    assert pkg.open_points == ["Kein Bericht: Nel"]  # Acme came with evidence from the theme run


def test_the_proposals_are_capped_and_the_brief_exclude_list_applies():
    many = [ProposedCompany(name=f"Zeta{i}", ticker=f"Z{i}", exchange="XETRA", reason="r") for i in range(50)]
    members, _ = analyst_steps.members_from_proposals(many, [], exclude=["zeta0"])
    assert len(members) == 39 and members[0].name == "Zeta1"  # 40 proposals are read, the excluded one of them is dropped


def test_the_universe_step_ends_the_run_when_the_theme_run_and_the_proposals_give_nobody(pg, tmp_path):
    store = theme_run(pg, tmp_path, matches=[match("c1", "Acme", verdict=MatchVerdict.EXCLUDE)])
    pkg = AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="q", language="de", theme=BriefTheme(taxonomy_id="tax_1", taxonomy_version=1, status=ThemeStatus.RATIFIED)))
    with pytest.raises(analyst_steps.StopRun) as stop:
        asyncio.run(analyst_steps.universe_step(store)(pkg, StandInLLM(answer=UniverseProposals())))
    assert stop.value.reason == "empty_universe"


class Scripted(StandInLLM):
    """Answers the n-th call with the n-th answer and keeps the prompts."""

    def __init__(self, *answers):
        super().__init__()
        self.answers, self.prompts = list(answers), []

    async def complete_structured(self, **kwargs):
        self.prompts.append(kwargs["prompt"])
        self.answer = self.answers[len(self.prompts) - 1]
        if isinstance(self.answer, Exception):
            raise self.answer
        return await super().complete_structured(**kwargs)


def _listed(prefix, n):
    return UniverseProposals(companies=[ProposedCompany(name=f"{prefix}{i}", ticker=f"{prefix[:2].upper()}{i}", exchange="XETRA", reason="r")
                                        for i in range(n)])


def _brief_pkg():
    return AnalystPackage(run_id="arun_1", brief=AnalystBrief(
        question="q", language="de", theme=BriefTheme(taxonomy_id="tax_1", taxonomy_version=1, status=ThemeStatus.RATIFIED)))


def test_a_second_proposal_call_names_what_is_missing_dedupes_and_stays_within_40(pg, tmp_path):
    store = theme_run(pg, tmp_path, matches=[match("c1", "Acme")])
    second = UniverseProposals(  # the second call repeats one name of the first, in other case
        companies=[ProposedCompany(name="ALPHA0", ticker="AL0", exchange="XETRA", reason="again"), *_listed("Beta", 30).companies])
    llm = Scripted(_listed("Alpha", 30), second)
    pkg = _brief_pkg()
    asyncio.run(analyst_steps.universe_step(store)(pkg, llm))
    names = [m.name for m in pkg.universe]
    assert llm.calls == 2 and "What is still missing?" in llm.prompts[1] and "Alpha0 (" in llm.prompts[1] and "What is still missing?" not in llm.prompts[0]
    assert "Asia" in llm.prompts[1] and "Europe" in llm.prompts[1]
    assert sum(m.source == "proposal" for m in pkg.universe) == 40 and len(set(n.casefold() for n in names)) == len(names)  # 25 + 15, no repeat
    assert names.count("Alpha0") == 1 and not any(n == "ALPHA0" for n in names) and "Beta14" in names and "Beta15" not in names


def test_a_failing_second_proposal_call_keeps_the_first_and_says_so(pg, tmp_path):
    store = theme_run(pg, tmp_path, matches=[match("c1", "Acme")])
    pkg = _brief_pkg()
    asyncio.run(analyst_steps.universe_step(store)(pkg, Scripted(_listed("Alpha", 3), RuntimeError("gateway"))))
    assert [m.name for m in pkg.universe] == ["Acme", "Alpha0", "Alpha1", "Alpha2"]
    assert pkg.open_points == ["Zweiter Vorschlagsaufruf nicht gelaufen: Universum aus dem ersten"]


def test_a_spent_budget_in_the_second_proposal_call_still_ends_the_run(pg, tmp_path):
    store = theme_run(pg, tmp_path, matches=[match("c1", "Acme")])
    with pytest.raises(StopRun):
        asyncio.run(analyst_steps.universe_step(store)(_brief_pkg(), Scripted(_listed("Alpha", 1), StopRun("cost_budget"))))
