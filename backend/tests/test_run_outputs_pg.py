"""Run outputs, slice 6 (spec argus-run-backend): `outputs` picks database, Excel and CSV; the run lists its documents."""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import func, select

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store
from arp.api.main import app
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.models import CompanyFact, FieldObservation
from arp.db.session import transaction
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.pipeline import create_extraction_run, execute_extraction_run
from arp.extraction.run_outputs import CSV_HEADER
from arp.extraction.verifier_agent import VerifierOutput
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.schemas.common import Citation, CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.review import results_field_key

pytestmark = pytest.mark.usefixtures("pg")

TEXT = "Acme Corp report. In fiscal 2025, we invested $120 million in green capex across our sites."
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class _Docs(DocumentSource):
    name = "fixed"

    async def fetch(self, company, doc_types=None):
        return [SourceDocument(company_id=company.company_id, doc_type=DocType.SUSTAINABILITY_REPORT, title="ESG",
                               full_text=TEXT)]


def _schema() -> DataPointSchema:
    field = FieldDefinition(
        name="green_capex_usd_m", description="Green capex in USD millions.", data_type=FieldDataType.CURRENCY_AMOUNT,
        unit="USD millions", extraction_instructions="Find the green capex figure.", seed_keywords=["green capex"])
    return DataPointSchema(name="Green Capex", fields=[field])


def _answers(company_id: str) -> tuple[ExtractionDraft, VerifierOutput]:
    doc = SourceDocument(company_id=company_id, doc_type=DocType.SUSTAINABILITY_REPORT, title="ESG", full_text=TEXT)
    draft = ExtractionDraft(values=[PeriodValue(
        value=120.0, raw_value_text="$120 million", unit_text="USD million", period_text="fiscal 2025",
        citations=[Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote="invested $120 million in green capex")])],
        confidence=0.9)
    return draft, VerifierOutput(agrees=True, confidence=0.9, notes="Matches.")


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                    documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "disc",
                    schema_registry_dir=tmp_path / "schemas")


@pytest.fixture
def api(run_store):
    app.dependency_overrides[get_run_store] = lambda: run_store
    app.dependency_overrides[current_user] = lambda: Principal(user_id="a", name="A", role="analyst")
    yield TestClient(app)
    app.dependency_overrides.pop(get_run_store, None)
    app.dependency_overrides.pop(current_user, None)


async def _run(run_store, settings, fake_llm, outputs: list[str]) -> str:
    """A normal (released, audited) run over two companies, started with these outputs."""
    schema = _schema()
    registry = SchemaRegistry()
    saved = registry.save(schema)
    registry.release(saved.schema_id, saved.version)
    for f in saved.fields:
        registry.record_first_audit(f.field_id, f.version, "auditor")
    refs = [CompanyRef(company_id=c, name=f"Company {c}") for c in ("c1", "c2")]
    run_id = create_extraction_run(schema, refs, settings, run_store, extra_params={"outputs": outputs})
    llm = fake_llm({"ExtractionDraft": [_answers(c)[0] for c in ("c1", "c2")],
                    "VerifierOutput": [_answers(c)[1] for c in ("c1", "c2")]})
    await execute_extraction_run(run_id, schema, refs, llm=llm, registry=DocumentSourceRegistry([_Docs()]),
                                 settings=settings, run_store=run_store)
    return run_id


def _facts(run_id: str) -> int:
    with transaction() as s:
        return s.scalar(select(func.count()).select_from(CompanyFact).join(
            FieldObservation, FieldObservation.id == CompanyFact.observation_id).where(FieldObservation.run_id == run_id))


def _observations(run_id: str) -> int:
    with transaction() as s:
        return s.scalar(select(func.count()).select_from(FieldObservation).where(FieldObservation.run_id == run_id))


async def test_all_three_outputs_are_written(run_store, settings, fake_llm):  # AC-29, AC-30
    run_id = await _run(run_store, settings, fake_llm, ["database", "excel", "csv"])
    run_dir = run_store.run_dir(run_id)
    assert _facts(run_id) == 2
    sheets = load_workbook(run_dir / "export.xlsx")
    assert sheets.sheetnames == ["Values", "Citations", "Review"]
    values = list(sheets["Values"].iter_rows(values_only=True))
    assert values[0] == ("company", "field", "period", "value", "unit", "confidence", "status", "review reason")
    assert sorted(row[:2] for row in values[1:]) == [("Company c1", "green_capex_usd_m"), ("Company c2", "green_capex_usd_m")]
    citations = list(sheets["Citations"].iter_rows(values_only=True))
    assert len(citations) == 3 and citations[1][5] == "invested $120 million in green capex"
    assert (run_dir / "export.csv").read_text().splitlines()[0] == ",".join(CSV_HEADER)


async def test_without_database_no_facts_are_applied(run_store, settings, fake_llm):  # AC-31
    run_id = await _run(run_store, settings, fake_llm, ["excel"])
    assert _facts(run_id) == 0 and _observations(run_id) == 2  # the observations stay, as for a trial run
    run_dir = run_store.run_dir(run_id)
    assert (run_dir / "export.xlsx").exists() and not (run_dir / "export.csv").exists()


async def test_default_outputs_write_no_files_but_facts(run_store, settings, fake_llm):
    run_id = await _run(run_store, settings, fake_llm, ["database"])
    assert _facts(run_id) == 2
    assert not (run_store.run_dir(run_id) / "export.xlsx").exists()


async def test_the_xlsx_is_served_for_any_extraction_run(api, run_store, settings, fake_llm):  # AC-32
    run_id = await _run(run_store, settings, fake_llm, ["database"])
    answer = api.get(f"/api/runs/{run_id}/export.xlsx")
    assert answer.status_code == 200 and answer.headers["content-type"] == XLSX
    assert load_workbook(io.BytesIO(answer.content)).sheetnames == ["Values", "Citations", "Review"]
    assert api.get("/api/runs/nope/export.xlsx").status_code == 404
    assert api.get(f"/api/runs/{run_id}/export.csv").text.splitlines()[0] == ",".join(CSV_HEADER)  # AC-42


async def test_the_manifest_lists_the_documents_read(api, run_store, settings, fake_llm):  # AC-33
    run_id = await _run(run_store, settings, fake_llm, ["database"])
    documents = api.get(f"/api/runs/{run_id}").json()["documents"]
    assert len(documents) == 2
    for d in documents:
        assert d["indexed"] is True and d["chunker_version"] == "1" and d["embed_model"] == "minilm"
        assert d["content_key"] and d["parser_version"] == "none"


async def test_a_review_decision_on_a_run_without_database_makes_no_fact(run_store, settings, fake_llm):  # spec: "as for trial runs"
    run_id = await _run(run_store, settings, fake_llm, ["excel"])
    for record in run_store.read_results(run_id):
        for f in record["fields"]:
            run_store.append_decision_row(run_id, {"item_key": results_field_key(record, f), "decision": "approve",
                                                   "decided_at": "2026-12-06T20:00:00Z", "user_id": "a"})
    assert _facts(run_id) == 0
