"""R&D Lab theme runs on the evidence service: funnel as order, deep-check budget (spec central-evidence-pipeline slice 4)."""

import json

import pytest

from arp.config import Settings
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.research.match_graph import match_company_activity
from arp.research.matcher_agents import AdjudicatorOutput
from arp.research.pipeline import Screening, create_theme_run, deep_check_pairs, execute_theme_run
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.thematic import (
    ActivityDefinition,
    AgentOpinion,
    CompanyMatch,
    ExposureEstimate,
    FunnelRecord,
    MatchVerdict,
    ThemeDefinition,
)
from arp.storage.run_store import RunStore
from tests.taxonomy_schema_helpers import registered_schema

pytestmark = pytest.mark.usefixtures("pg")  # evidence reads the stored document index

_ACTIVITY = ActivityDefinition(
    name="Electrolysers", in_scope_description="Manufactures electrolyser stacks.", out_of_scope_description="Buys them.",
    seed_keywords=["electrolyser"],
)
_THEME = ThemeDefinition(theme_id="t_budget", name="Hydrogen", description="", activities=[_ACTIVITY])


class _PerCompanyDocs(DocumentSource):
    name = "per_company"

    async def fetch(self, company, doc_types=None):
        text = f"{company.name} builds electrolyser stacks for industrial customers."
        return [SourceDocument(company_id=company.company_id, doc_type=DocType.ANNUAL_REPORT_10K, title="AR", full_text=text)]


def _settings(tmp_path, funnel: bool, standins: dict[str, dict] | None = None) -> Settings:
    for company_id, numbers in (standins or {}).items():
        path = tmp_path / "standins" / "funnel" / f"{company_id}__{_ACTIVITY.activity_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(numbers))
    return Settings(
        anthropic_api_key="" if standins else "unused", runs_dir=tmp_path / "runs", documents_dir=tmp_path / "docs", cache_dir=tmp_path / "cache",
        discovery_state_dir=tmp_path / "disc", models_universe_funnel_enabled=funnel, evidence_profile="fulltext",
        standins_dir=tmp_path / "standins" if standins else None,
    )


def _debates(fake_llm, n: int):
    op = AgentOpinion(stance="include", rationale="r", citations=[], exposure_estimate=ExposureEstimate.PURE_PLAY)
    adj = AdjudicatorOutput(verdict=MatchVerdict.INCLUDE, exposure_estimate=ExposureEstimate.PURE_PLAY, confidence=0.9,
                            adjudicator_rationale="ok", citations=[])
    return fake_llm({"AgentOpinion": [op, op] * n, "AdjudicatorOutput": [adj] * n})


async def _run(tmp_path, pg, llm, names: list[str], settings: Settings, **create) -> dict[str, CompanyMatch]:
    store = RunStore(pg, settings.runs_dir)
    companies = [CompanyRef(company_id=n, name=n) for n in names]
    run_id = create_theme_run(_THEME, companies, settings, store, extraction_schema=registered_schema(_ACTIVITY), **create)
    await execute_theme_run(run_id, _THEME, companies, llm=llm, verifier_llm=llm,
                            registry=DocumentSourceRegistry([_PerCompanyDocs()]), settings=settings, run_store=store)
    rows = {r["_key"]: r for r in store.read_results(run_id)}
    return {k: CompanyMatch.model_validate(r["company_matches"][0]) for k, r in rows.items()}


async def test_budget_sends_the_best_scored_pairs_to_the_debate(tmp_path, pg, fake_llm):  # AC-26, AC-47
    numbers = {"a": 0.9, "b": 0.7, "c": 0.5, "d": 0.3}
    settings = _settings(tmp_path, True, {k: {"rerank_max": None, "entail_positive": v} for k, v in numbers.items()})
    llm = _debates(fake_llm, 2)
    matches = await _run(tmp_path, pg, llm, list(numbers), settings, deep_check_budget=2)

    assert llm.calls.count("AdjudicatorOutput") == 2
    assert matches["a"].verdict == matches["b"].verdict == MatchVerdict.INCLUDE
    for key in ("c", "d"):
        m = matches[key]
        assert (m.verdict, m.confidence, m.evidence_status) == (MatchVerdict.UNCERTAIN, 0.0, "not_assessed")
        assert m.adjudicator_rationale == "Not checked in depth: deep-check budget of 2 pairs used up."
        assert m.funnel is not None and m.evidence  # the screening's work stays on the match


async def test_budget_without_funnel_goes_by_company_id(tmp_path, pg, fake_llm):  # AC-48
    llm = _debates(fake_llm, 1)
    matches = await _run(tmp_path, pg, llm, ["zeta", "alpha"], _settings(tmp_path, False), deep_check_budget=1)
    assert llm.calls.count("AdjudicatorOutput") == 1
    assert matches["alpha"].verdict == MatchVerdict.INCLUDE
    assert matches["zeta"].evidence_status == "not_assessed"


async def test_run_without_budget_never_reports_not_assessed(tmp_path, pg, fake_llm):  # AC-27
    matches = await _run(tmp_path, pg, _debates(fake_llm, 2), ["a", "b"], _settings(tmp_path, False))
    assert {m.evidence_status for m in matches.values()} == {"selected"}


async def test_pair_below_the_thresholds_still_gets_the_debate(tmp_path, pg, fake_llm):  # AC-2
    settings = _settings(tmp_path, True, {"a": {"rerank_max": -10, "entail_positive": 0.0}})
    llm = _debates(fake_llm, 1)
    match = (await _run(tmp_path, pg, llm, ["a"], settings))["a"]
    assert llm.calls.count("AdjudicatorOutput") == 1
    assert match.evidence_status == "selected"
    assert match.funnel.passed is False
    assert match.adjudicator_rationale != "screened out by funnel"


async def test_funnel_best_passage_is_an_evidence_passage(tmp_path, pg, fake_llm):  # AC-25
    settings = _settings(tmp_path, True, {"a": {"rerank_max": 3.0, "entail_positive": 0.95}})
    match = (await _run(tmp_path, pg, _debates(fake_llm, 1), ["a"], settings))["a"]
    doc = (await _PerCompanyDocs().fetch(CompanyRef(company_id="a", name="a")))[0]
    ref = next(e for e in match.evidence if e.doc_id == match.funnel.best_doc_id)
    assert match.funnel.best_passage == doc.full_text[ref.char_start:ref.char_end]


def test_a_resumed_run_keeps_the_budget_in_its_manifest(tmp_path, pg):
    settings = _settings(tmp_path, False)
    store = RunStore(pg, settings.runs_dir)
    run_id = create_theme_run(_THEME, [CompanyRef(company_id="a", name="a")], settings, store,
                              extraction_schema=registered_schema(_ACTIVITY), deep_check_budget=3, field_request_budget=5)
    params = store.load_manifest(run_id).params
    assert (params["deep_check_budget"], params["field_request_budget"]) == (3, 5)


def _screened(company_id: str, entail: float | None, rerank: float | None = None, status: str = "not_assessed") -> Screening:
    funnel = None if entail is None else FunnelRecord(
        passed=True, rerank_max=rerank, entail_positive=entail, best_passage="", best_doc_id="", passages_scored=1, thresholds={})
    match = CompanyMatch(
        company_id=company_id, name=company_id, activity_id=_ACTIVITY.activity_id, activity_name=_ACTIVITY.name,
        exposure_estimate=ExposureEstimate.NONE, verdict=MatchVerdict.UNCERTAIN, confidence=0.0,
        adjudicator_rationale="x", evidence_status=status, funnel=funnel)
    return Screening(company_id=company_id, matches=[match])


def test_deep_check_pairs_order_and_skips():
    screens = {s.company_id: s for s in [
        _screened("d", None), _screened("c", 0.5, 1.0), _screened("b", 0.5, 2.0), _screened("a", 0.9),
        _screened("r", 0.99, status="selected"),  # resolved or no-evidence pairs do not use the budget
    ]}
    assert deep_check_pairs(_THEME, screens, 3) == {("a", _ACTIVITY.activity_id), ("b", _ACTIVITY.activity_id),
                                                   ("c", _ACTIVITY.activity_id)}
    assert deep_check_pairs(_THEME, screens, 4) >= {("d", _ACTIVITY.activity_id)}  # a missing score sorts last
    assert deep_check_pairs(_THEME, screens, 0) == set()


async def test_risk_theme_evidence_needs_a_whole_seed_keyword(fake_llm):
    activity = _ACTIVITY.model_copy(update={"seed_keywords": ["supply chain"]})
    doc = SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="AR",
                         full_text="Our supply was steady. Every chain of custody was audited.")
    match, _ = await match_company_activity(
        CompanyRef(company_id="c1", name="Acme"), activity, documents=[doc], documents_by_id={doc.doc_id: doc},
        llm=fake_llm({}), settings=Settings(anthropic_api_key="unused", evidence_profile="fulltext"), phrase_hits=True)
    assert match.evidence_status == "no_matching_chunks"
    assert match.verdict == MatchVerdict.UNCERTAIN


@pytest.mark.parametrize("module", ["research/match_graph.py", "research/funnel.py"])
def test_the_r_and_d_paths_do_not_chunk_documents_themselves(module):  # AC-32 (this slice's two of the five files)
    from pathlib import Path

    import arp

    assert "chunk_document(" not in (Path(arp.__file__).parent / module).read_text()


async def test_a_cancelled_run_screens_nothing_and_reports_no_failures(tmp_path, pg, fake_llm):
    from arp.job_runtime.job_manager import JobManager

    settings = _settings(tmp_path, False)
    store = RunStore(pg, settings.runs_dir)
    companies = [CompanyRef(company_id=n, name=n) for n in ("a", "b")]
    run_id = create_theme_run(_THEME, companies, settings, store, extraction_schema=registered_schema(_ACTIVITY), deep_check_budget=1)
    JobManager(store).request_cancel(run_id)
    llm = fake_llm({})
    await execute_theme_run(run_id, _THEME, companies, llm=llm, verifier_llm=llm,
                            registry=DocumentSourceRegistry([_PerCompanyDocs()]), settings=settings, run_store=store)
    assert llm.calls == []
    assert store.read_results(run_id) == [] and store.read_errors(run_id) == []


async def test_a_company_that_fails_screening_is_an_error_row_with_the_reason(tmp_path, pg, fake_llm):
    class Broken(DocumentSourceRegistry):
        async def fetch_all(self, company, *args, **kwargs):
            if company.company_id == "bad":
                raise RuntimeError("no filings server")
            return await super().fetch_all(company, *args, **kwargs)

    settings = _settings(tmp_path, False)
    store = RunStore(pg, settings.runs_dir)
    companies = [CompanyRef(company_id=n, name=n) for n in ("bad", "good")]
    run_id = create_theme_run(_THEME, companies, settings, store, extraction_schema=registered_schema(_ACTIVITY), deep_check_budget=5)
    llm = _debates(fake_llm, 1)
    await execute_theme_run(run_id, _THEME, companies, llm=llm, verifier_llm=llm,
                            registry=Broken([_PerCompanyDocs()]), settings=settings, run_store=store)
    assert [r["_key"] for r in store.read_results(run_id)] == ["good"]
    assert "no filings server" in store.read_errors(run_id)[0]["error"]


async def test_the_deep_phase_reuses_the_screenings_revenue_result(tmp_path, pg, fake_llm, monkeypatch):
    from arp.research import match_graph
    from arp.research.revenue_exposure.resolver import RevenueResolverContext
    from arp.schemas.revenue_exposure import MetricExposure, RevenueExposureResult
    from tests.taxonomy_schema_helpers import released_schema

    calls = []

    async def unresolved(company, activity, *args, **kwargs):
        calls.append(company.company_id)
        gone = MetricExposure(source="unresolved")
        return RevenueExposureResult(activity_id=activity.activity_id, revenue=gone, capex=gone, sector_relevant=True), _usage()

    def _usage():
        from arp.platform.llm.base import LLMUsage

        return LLMUsage()

    monkeypatch.setattr(match_graph, "resolve_company_activity_exposure", unresolved)
    settings = _settings(tmp_path, False)
    store = RunStore(pg, settings.runs_dir)
    registry = DocumentSourceRegistry([_PerCompanyDocs()])
    companies = [CompanyRef(company_id="a", name="a")]
    run_id = create_theme_run(_THEME, companies, settings, store, extraction_schema=registered_schema(_ACTIVITY), deep_check_budget=1)
    resolver = RevenueResolverContext(catalogue_by_company={}, mappings=[], registry=registry, settings=settings,
                                      schema=released_schema(_ACTIVITY))
    llm = _debates(fake_llm, 1)
    await execute_theme_run(run_id, _THEME, companies, llm=llm, verifier_llm=llm, registry=registry, settings=settings,
                            run_store=store, revenue_resolver=resolver)
    assert llm.calls.count("AdjudicatorOutput") == 1
    assert calls == ["a"]  # once, in the screening phase
    match = CompanyMatch.model_validate(store.read_results(run_id)[0]["company_matches"][0])
    assert match.revenue_exposure is not None and match.revenue_exposure.revenue.source == "unresolved"  # kept on the debated match
