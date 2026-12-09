"""Full-text prefilter before a theme run: shortlist by hit density, the deep check follows it."""

import pytest

from arp.config import Settings
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.research import prefilter
from arp.research.matcher_agents import AdjudicatorOutput
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.retrieval.index import index_documents
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.thematic import ActivityDefinition, AgentOpinion, CompanyMatch, ExposureEstimate, MatchVerdict, ThemeDefinition
from arp.storage.run_store import RunStore
from tests.taxonomy_schema_helpers import registered_schema

pytestmark = pytest.mark.usefixtures("pg")  # the report index lives in Postgres

_ACTIVITY = ActivityDefinition(
    name="Batteries", in_scope_description="Builds battery storage.", out_of_scope_description="Buys it.",
    seed_keywords=["battery storage"],
)
_THEME = ThemeDefinition(theme_id="t_prefilter", name="Storage", description="", activities=[_ACTIVITY])

# company -> battery sentences among the 200 of its report (the chunker cuts it at 128 tokens, so it has many chunks)
_REPORTS = {"dense": 100, "thin": 8, "none": 0, "aaa": 1}


def _text(batteries: int) -> str:
    battery_at = {i * 200 // batteries for i in range(batteries)}
    return " ".join("We sell battery storage systems." if i in battery_at else "We sell cars to retail customers." for i in range(200))


class _Reports(DocumentSource):
    name = "reports"

    async def fetch(self, company, doc_types=None):
        return [self.doc(company.company_id)]

    @staticmethod
    def doc(company_id: str) -> SourceDocument:
        return SourceDocument(
            company_id=company_id, doc_type=DocType.ANNUAL_REPORT_10K, title="AR", full_text=_text(_REPORTS[company_id]))


def _settings(tmp_path) -> Settings:
    return Settings(
        anthropic_api_key="unused", runs_dir=tmp_path / "runs", documents_dir=tmp_path / "docs", cache_dir=tmp_path / "cache",
        discovery_state_dir=tmp_path / "disc", models_universe_funnel_enabled=False, evidence_profile="fulltext")


def _indexed(settings: Settings, ids: list[str]) -> list[CompanyRef]:
    index_documents([_Reports.doc(i) for i in ids], settings, embed=False)
    return [CompanyRef(company_id=i, name=i) for i in ids]


def test_shortlist_ranks_by_density_and_drops_companies_without_a_hit(tmp_path):
    settings = _settings(tmp_path)
    companies = _indexed(settings, ["aaa", "thin", "none", "dense"]) + [CompanyRef(company_id="unindexed", name="u")]

    kept, scores = prefilter.shortlist(_THEME, companies, 2, settings)

    assert [c.company_id for c in kept] == ["dense", "thin"]  # "aaa" would win a company_id sort
    assert set(scores) == {("dense", _ACTIVITY.activity_id), ("thin", _ACTIVITY.activity_id)}
    assert scores[("dense", _ACTIVITY.activity_id)] > scores[("thin", _ACTIVITY.activity_id)] > 0


def test_german_terms_count_as_hits(tmp_path):
    settings = _settings(tmp_path)
    texts = {"de": "Wir bauen Anlagen. " * 5, "de2": "Wir investieren in erneuerbare Energien. " * 5}
    index_documents([SourceDocument(company_id=c, doc_type=DocType.ANNUAL_REPORT_10K, title="GB", full_text=t) for c, t in texts.items()],
                    settings, embed=False)
    theme = _THEME.model_copy(update={"activities": [_ACTIVITY.model_copy(update={"seed_keywords": ["renewable"]})]})

    kept, _ = prefilter.shortlist(theme, [CompanyRef(company_id=c, name=c) for c in texts], 5, settings)

    assert [c.company_id for c in kept] == ["de2"]  # "erneuerbare Energien" is a glossary term of "renewable"


async def test_run_covers_the_shortlist_and_the_budget_goes_to_the_densest_pair(tmp_path, pg, fake_llm):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    companies = _indexed(settings, list(_REPORTS))
    op = AgentOpinion(stance="include", rationale="r", citations=[], exposure_estimate=ExposureEstimate.PURE_PLAY)
    adj = AdjudicatorOutput(verdict=MatchVerdict.INCLUDE, exposure_estimate=ExposureEstimate.PURE_PLAY, confidence=0.9,
                            adjudicator_rationale="ok", citations=[])
    llm = fake_llm({"AgentOpinion": [op, op], "AdjudicatorOutput": [adj]})

    run_id = create_theme_run(_THEME, companies, settings, store, extraction_schema=registered_schema(_ACTIVITY),
                              prefilter_top=2, deep_check_budget=1)
    await execute_theme_run(run_id, _THEME, companies, llm=llm, verifier_llm=llm,
                            registry=DocumentSourceRegistry([_Reports()]), settings=settings, run_store=store)

    rows = {r["_key"]: CompanyMatch.model_validate(r["company_matches"][0]) for r in store.read_results(run_id)}
    assert set(rows) == {"dense", "thin"}  # the other two never ran
    assert llm.calls.count("AdjudicatorOutput") == 1
    assert rows["dense"].evidence_status == "selected"  # the one deep check went to the denser pair, not the first company_id
    assert rows["thin"].evidence_status == "not_assessed"
    assert store.load_manifest(run_id).params["prefilter_top"] == 2
    assert prefilter.load(store.run_dir(run_id)) is not None


def test_a_shortlist_without_a_hit_refuses_the_run(tmp_path, pg):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    companies = _indexed(settings, ["none"])  # its report never says "battery storage"

    with pytest.raises(prefilter.EmptyShortlist):
        create_theme_run(_THEME, companies, settings, store, extraction_schema=registered_schema(_ACTIVITY), prefilter_top=5)
    assert store.list_runs("theme") == []  # no run was created
