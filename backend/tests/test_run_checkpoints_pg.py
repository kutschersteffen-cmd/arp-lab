"""Attempts and checkpoints (spec argus-run-backend, slice 2): a field whose graph returned is stored even when a
sibling fails, and a resumed attempt continues from those fields instead of asking the model again."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from functools import cache

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store
from arp.api.main import app
from arp.config import Settings
from arp.db import trace_store
from arp.db.session import transaction
from arp.db.trace_models import RunAttempt, StageEvent
from arp.extraction.aggregator import no_evidence_field
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.pipeline import _restore_checkpoints, create_extraction_run, execute_extraction_run
from arp.extraction.verifier_agent import VerifierOutput
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime import run_trace
from arp.orchestration.resume import resume_run
from arp.platform.llm.base import LLMUsage
from arp.platform.trace import get_trace_recorder, register_trace_recorder
from arp.schemas.common import Citation, CompanyRef, DocType, JobStatus, RunManifest, SourceDocument
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.worker.trace_attempts import interrupt_dead_attempts

pytestmark = pytest.mark.usefixtures("pg")

TEXT = "Acme report. In fiscal 2025, we invested $120 million in green capex. We used 40 megalitres of water."
QUOTES = {"green_capex": "invested $120 million in green capex", "water_use": "used 40 megalitres of water"}


class _Docs(DocumentSource):
    name = "fixed"

    async def fetch(self, company, doc_types=None):
        return [SourceDocument(company_id=company.company_id, doc_type=DocType.SUSTAINABILITY_REPORT, title="ESG",
                               full_text=TEXT)]


class _Model:
    """Answers each field by name. While `broken` is set, the extractor fails for `water_use` of company c1."""

    def __init__(self) -> None:
        self.broken = True
        self.extractor_prompts: list[str] = []

    async def complete_structured(self, *, system, prompt, output_model, **_):
        if output_model is VerifierOutput:
            return VerifierOutput(agrees=True, confidence=0.9, notes="ok"), LLMUsage(model="m")
        self.extractor_prompts.append(prompt)
        if self.broken and "Field: water_use\n" in prompt and "Company: Company c1\n" in prompt:
            raise RuntimeError("provider error")
        name = "water_use" if "Field: water_use\n" in prompt else "green_capex"
        doc = SourceDocument(company_id="c1" if "Company c1" in prompt else "c2", doc_type=DocType.SUSTAINABILITY_REPORT,
                             title="ESG", full_text=TEXT)
        value = PeriodValue(value=120.0, raw_value_text="x", unit_text="USD million", period_text="fiscal 2025",
                            citations=[Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote=QUOTES[name])])
        return ExtractionDraft(values=[value], confidence=0.9), LLMUsage(model="m", input_tokens=10)


@cache
def _schema() -> DataPointSchema:  # built once: a field's id is made when it is built
    fields = [FieldDefinition(
        name=name, description=name, data_type=FieldDataType.NUMBER, unit="USD millions",
        extraction_instructions=name, seed_keywords=[name.replace("_", " ")]) for name in ("green_capex", "water_use")]
    return DataPointSchema(name="Two fields", fields=fields)


@pytest.fixture
def recorder():
    before = get_trace_recorder()
    register_trace_recorder(trace_store.PostgresTraceRecorder())
    yield
    register_trace_recorder(before)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                    documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "disc",
                    schema_registry_dir=tmp_path / "schemas", max_concurrent_llm_calls=1)


@pytest.fixture
def api(run_store):
    app.dependency_overrides[get_run_store] = lambda: run_store
    app.dependency_overrides[current_user] = lambda: Principal(user_id="a", name="A", role="analyst")
    yield TestClient(app)
    app.dependency_overrides.pop(get_run_store, None)
    app.dependency_overrides.pop(current_user, None)


@pytest.fixture
async def failed_run(recorder, run_store, settings):
    """Attempt 1 of a run whose second field fails for company c1."""
    model = _Model()
    refs = [CompanyRef(company_id=c, name=f"Company {c}") for c in ("c1", "c2")]
    run_id = create_extraction_run(_schema(), refs, settings, run_store, trial=True)
    registry = DocumentSourceRegistry([_Docs()])
    await execute_extraction_run(run_id, _schema(), refs, llm=model, registry=registry, settings=settings, run_store=run_store)
    return run_id, model, registry


async def test_a_failing_field_does_not_stop_its_sibling_from_checkpointing(failed_run, run_store):  # AC-10
    run_id, _, _ = failed_run
    assert run_store.load_manifest(run_id).status == JobStatus.PARTIALLY_COMPLETED
    with transaction() as s:
        checkpoints = {(e.company_key, e.field_id) for e in s.scalars(select(StageEvent).where(StageEvent.checkpoint))}
        fields = {f.name: f.field_id for f in _schema().fields}
    assert checkpoints == {("c1", fields["green_capex"]), ("c2", fields["green_capex"]), ("c2", fields["water_use"])}


async def test_a_resume_runs_only_the_field_that_failed(failed_run, api, run_store, settings):  # AC-10, AC-11, AC-13
    run_id, model, registry = failed_run
    model.broken, model.extractor_prompts = False, []
    await resume_run(run_id, settings=settings, run_store=run_store, registry=registry, llm=model, verifier_llm=model, lease=False)

    assert run_store.load_manifest(run_id).status == JobStatus.COMPLETED
    attempts = api.get(f"/api/runs/{run_id}/attempts").json()
    assert [(a["attempt_no"], a["status"], a["resumed_from"]) for a in attempts] == [
        (1, "partially_completed", None), (2, "completed", 1)]
    (asked,) = model.extractor_prompts  # c2 has its result, c1's green_capex was checkpointed: one call is left
    assert "Company: Company c1\n" in asked and "Field: water_use\n" in asked
    failed = [c for c in api.get(f"/api/runs/{run_id}/calls", params={"attempt": 1}).json() if c["error"]]
    assert [(c["company_id"], c["role"]) for c in failed] == [("c1", "extractor")]
    progress = api.get(f"/api/runs/{run_id}/progress").json()["companies"]
    assert [(c["company_id"], c["percent"]) for c in progress] == [("c1", 100.0), ("c2", 100.0)]
    with transaction() as s:  # attempt 2 reports the kept field as skipped, not run
        kept = s.scalars(select(StageEvent.field_id).where(
            StageEvent.attempt_no == 2, StageEvent.status == "skipped", StageEvent.stage == "check",
            StageEvent.company_key == "c1")).all()
    assert kept == [_schema().fields[0].field_id]
    results = run_store.read_results(run_id)
    c1 = next(r for r in results if r["company_id"] == "c1")
    assert {f["field_id"] for f in c1["fields"]} == {f.field_id for f in _schema().fields}  # both fields are in the record


async def test_the_failure_report_names_the_attempt_and_last_checkpoint(failed_run, api):  # AC-15, AC-43
    run_id, _, _ = failed_run
    body = api.get(f"/api/runs/{run_id}/failure").json()
    attempt = api.get(f"/api/runs/{run_id}/attempts").json()[0]
    assert body["attempt_no"] == 1 and body["last_checkpoint_at"] is not None
    assert body["last_checkpoint_at"] <= attempt["ended_at"]
    assert {"run_id", "status", "error", "traceback", "company_errors"} <= set(body)
    assert [e["key"] for e in body["company_errors"]] == ["c1"]


def test_an_attempt_of_a_stopped_run_is_marked_interrupted(run_store):
    recorder = trace_store.PostgresTraceRecorder()
    old = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    for run_id in ("r1", "r2"):
        run_store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", created_at=old))
        recorder.start_attempt(run_id)
    with _held(run_store, "r2"):
        assert interrupt_dead_attempts(run_store) == 1  # r1 has no worker; r2's lease is held
    with transaction() as s:
        assert {a.run_id: a.status for a in s.scalars(select(RunAttempt))} == {"r1": "interrupted", "r2": "running"}


def _held(run_store, run_id):
    from arp.job_runtime.jobs import run_lease

    return run_lease(run_store, run_id)


async def test_a_checkpoint_of_changed_input_is_not_restored(monkeypatch):
    kept, stale, empty = (FieldDefinition(name=n, description=n, data_type=FieldDataType.NUMBER, extraction_instructions=n) for n in "kse")
    def row(field, input_hash):
        return no_evidence_field(field)[0].model_copy(update={"input_hash": input_hash}).model_dump(mode="json")

    async def saved(_company):
        return {kept.field_id: [row(kept, "h1")], stale.field_id: [row(stale, "old")], empty.field_id: []}

    monkeypatch.setattr(run_trace, "stored_checkpoints", saved)
    todo = [(f, "h1", []) for f in (kept, stale, empty)]
    assert [f.name for f, _, _ in await _restore_checkpoints("c1", todo)] == ["s"]  # k and the empty result are kept
    assert len(todo[0][2]) == 1 and todo[2][2] == []
