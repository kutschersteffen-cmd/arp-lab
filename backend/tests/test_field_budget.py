"""R&D Lab runs: the field-request budget (spec central-evidence-pipeline slice 7)."""

import json

import pytest

from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.extraction.extractor_agent import ExtractionDraft
from arp.extraction.verifier_agent import VerifierOutput
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.research.matcher_agents import AdjudicatorOutput
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.research.revenue_exposure.resolver import RevenueResolverContext
from arp.schemas.common import Citation, CompanyRef, DocType, SourceDocument
from arp.schemas.thematic import ActivityDefinition, AgentOpinion, CompanyMatch, ExposureEstimate, MatchVerdict, ThemeDefinition
from arp.storage.run_store import RunStore
from tests.taxonomy_schema_helpers import released_schema

pytestmark = pytest.mark.usefixtures("pg")  # the evidence index and the schema registry

_ACTIVITY = ActivityDefinition(
    name="Electrolysers", in_scope_description="Manufactures electrolyser stacks.", out_of_scope_description="Buys them.",
    seed_keywords=["electrolyser"],
)
_THEME = ThemeDefinition(theme_id="t_fields", name="Hydrogen", description="", activities=[_ACTIVITY])
_QUOTE = "Approximately 22% of our revenue came from electrolyser sales"


class _Docs(DocumentSource):
    name = "docs"

    async def fetch(self, company, doc_types=None):
        return [_doc(company.company_id)]


def _revenue_only_schema():
    full = released_schema(_ACTIVITY)
    only = full.model_copy(update={"fields": [f for f in full.fields if f.field_id.endswith("_revenue_pct")]})
    registry = SchemaRegistry(Settings().postgres_dsn)
    saved = registry.save(only)
    return registry.release(saved.schema_id, saved.version, released_by="own")


def _doc(name: str) -> SourceDocument:
    text = f"{name} builds electrolyser stacks. {_QUOTE} in fiscal 2025."
    return SourceDocument(company_id=name, doc_type=DocType.ANNUAL_REPORT_10K, title="AR", full_text=text)


def _extractions(fake_llm, found: list[str], n_debates: int):
    """Drafts for the companies whose request finds the figure, in the order the budget asks them."""
    drafts = [ExtractionDraft(value=22.0, raw_value_text=_QUOTE, confidence=0.9,
                              citations=[Citation(doc_id=_doc(n).doc_id, doc_type=DocType.ANNUAL_REPORT_10K, quote=_QUOTE)])
              for n in found]
    op = AgentOpinion(stance="include", rationale="r", citations=[], exposure_estimate=ExposureEstimate.PURE_PLAY)
    adj = AdjudicatorOutput(verdict=MatchVerdict.INCLUDE, exposure_estimate=ExposureEstimate.PURE_PLAY, confidence=0.9,
                            adjudicator_rationale="ok", citations=[])
    return fake_llm({
        "ExtractionDraft": drafts, "VerifierOutput": [VerifierOutput(agrees=True, confidence=0.85, notes="ok")] * len(found),
        "AgentOpinion": [op, op] * n_debates, "AdjudicatorOutput": [adj] * n_debates,
    })


async def _run(tmp_path, pg, llm, names, field_budget) -> tuple[dict[str, CompanyMatch], dict]:
    settings = Settings(
        anthropic_api_key="unused", runs_dir=tmp_path / "runs", documents_dir=tmp_path / "docs", cache_dir=tmp_path / "cache",
        discovery_state_dir=tmp_path / "disc", evidence_profile="fulltext", max_concurrent_llm_calls=1)
    store = RunStore(pg, settings.runs_dir)
    schema = _revenue_only_schema()
    registry = DocumentSourceRegistry([_Docs()])
    companies = [CompanyRef(company_id=n, name=n) for n in names]
    run_id = create_theme_run(_THEME, companies, settings, store, extraction_schema=schema, field_request_budget=field_budget)
    resolver = RevenueResolverContext(catalogue_by_company={}, mappings=[], registry=registry, settings=settings, schema=schema,
                                      extract_enabled=False)
    await execute_theme_run(run_id, _THEME, companies, llm=llm, verifier_llm=llm, registry=registry, settings=settings,
                            run_store=store, revenue_resolver=resolver)
    matches = {r["_key"]: CompanyMatch.model_validate(r["company_matches"][0]) for r in store.read_results(run_id)}
    counts = json.loads((store.run_dir(run_id) / "step_counts.json").read_text())["counts"]
    return matches, counts


async def test_budget_pays_for_the_first_companies_and_marks_the_rest(tmp_path, pg, fake_llm):  # AC-37
    llm = _extractions(fake_llm, found=["a", "b"], n_debates=1)
    matches, counts = await _run(tmp_path, pg, llm, ["c", "a", "b"], field_budget=2)
    assert counts["field_request"] == 2
    assert [matches[k].revenue_exposure.revenue.source for k in "ab"] == ["extracted", "extracted"]
    assert matches["c"].revenue_exposure.revenue.source == "budget_exhausted"


async def test_a_requested_revenue_figure_spares_the_debate(tmp_path, pg, fake_llm):  # AC-53
    llm = _extractions(fake_llm, found=["a"], n_debates=0)
    matches, _ = await _run(tmp_path, pg, llm, ["a"], field_budget=1)
    assert "AgentOpinion" not in llm.calls
    assert matches["a"].revenue_exposure.revenue.source == "extracted"
    assert matches["a"].advocate is None


async def test_without_a_budget_nothing_is_requested(tmp_path, pg, fake_llm):  # AC-38
    llm = _extractions(fake_llm, found=[], n_debates=2)
    matches, counts = await _run(tmp_path, pg, llm, ["a", "b"], field_budget=0)
    assert counts.get("field_request", 0) == 0
    assert {m.revenue_exposure.revenue.source for m in matches.values()} == {"unresolved"}


def test_request_fields_is_on_the_argus_facade_and_the_resolvers_stay_apart():  # AC-39, AC-42
    from pathlib import Path

    import arp
    from arp.domains.argus import public
    from arp.schemas.revenue_exposure import MetricExposure

    assert public.request_fields is not None
    for module in ("research/revenue_exposure/resolver.py", "research/rd_exposure/resolver.py"):
        assert "arp.extraction" not in (Path(arp.__file__).parent / module).read_text()
    assert "budget_exhausted" in MetricExposure.model_json_schema()["properties"]["source"]["enum"]


async def test_a_failed_request_leaves_that_company_unresolved_and_the_run_goes_on(tmp_path, pg, fake_llm, monkeypatch):
    from arp.research import field_budget

    real = field_budget.request_fields

    async def flaky(company, *args, **kwargs):
        if company.company_id == "a":
            raise RuntimeError("gateway timeout")
        return await real(company, *args, **kwargs)

    monkeypatch.setattr(field_budget, "request_fields", flaky)
    llm = _extractions(fake_llm, found=["b"], n_debates=1)
    matches, counts = await _run(tmp_path, pg, llm, ["a", "b"], field_budget=2)
    assert matches["a"].revenue_exposure.revenue.source == "unresolved"
    assert "gateway timeout" in matches["a"].revenue_exposure.revenue.notes
    assert matches["b"].revenue_exposure.revenue.source == "extracted"
    assert counts["field_request"] == 2  # a failed request still used its budget
