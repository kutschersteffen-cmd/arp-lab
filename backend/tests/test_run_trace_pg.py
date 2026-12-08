"""Run trace, slice 1 (spec argus-run-backend): attempts, stage events, model calls and their chunks are stored while an
extraction run executes, read back through the API, masked and redacted; a store that fails never fails the run."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store
from arp.api.main import app
from arp.config import Settings
from arp.db import trace_store
from arp.db.postgres_models import DocumentChunkModel, DocumentSectionModel
from arp.db.session import transaction
from arp.db.trace_models import ModelCall, ModelCallChunk, RunAttempt
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.pipeline import create_extraction_run, execute_extraction_run
from arp.extraction.verifier_agent import VerifierOutput
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime import run_trace
from arp.job_runtime.step_tally import on_company, step_counts
from arp.platform.llm.base import LLMUsage
from arp.platform.trace import CallRecord, ChunkRef, get_trace_recorder, register_trace_recorder
from arp.schemas.common import Citation, CompanyRef, DocType, JobStatus, RunManifest, SourceDocument
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition

pytestmark = pytest.mark.usefixtures("pg")

KEY = "sk-ant-api03-" + "x" * 40
TEXT = f"Acme Corp report. In fiscal 2025, we invested $120 million in green capex. Internal note {KEY} ends here."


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
    quote = "invested $120 million in green capex"
    draft = ExtractionDraft(values=[PeriodValue(
        value=120.0, raw_value_text="$120 million", unit_text="USD million", period_text="fiscal 2025",
        citations=[Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote=quote)])], confidence=0.9)
    return draft, VerifierOutput(agrees=True, confidence=0.9, notes="Matches.")


@pytest.fixture
def recorder():
    before = get_trace_recorder()
    register_trace_recorder(trace_store.PostgresTraceRecorder())
    yield get_trace_recorder()
    register_trace_recorder(before)


@pytest.fixture
def settings(tmp_path, pg) -> Settings:
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                    documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "disc",
                    schema_registry_dir=tmp_path / "schemas")


async def _run_extraction(run_store, settings, llm, companies=("c1", "c2")) -> str:
    refs = [CompanyRef(company_id=c, name=f"Company {c}") for c in companies]
    run_id = create_extraction_run(_schema(), refs, settings, run_store, trial=True)
    await execute_extraction_run(run_id, _schema(), refs, llm=llm, registry=DocumentSourceRegistry([_Docs()]),
                                 settings=settings, run_store=run_store)
    return run_id


@pytest.fixture
def api(run_store):
    app.dependency_overrides[get_run_store] = lambda: run_store
    app.dependency_overrides[current_user] = lambda: Principal(user_id="a", name="A", role="analyst")
    yield TestClient(app)
    app.dependency_overrides.pop(get_run_store, None)
    app.dependency_overrides.pop(current_user, None)


@pytest.fixture
async def finished_run(recorder, run_store, settings, fake_llm) -> str:
    drafts = [_answers(c)[0] for c in ("c1", "c2")]
    verdicts = [_answers(c)[1] for c in ("c1", "c2")]
    llm = fake_llm({"ExtractionDraft": drafts, "VerifierOutput": verdicts})
    return await _run_extraction(run_store, settings, llm)


async def test_a_run_has_one_completed_attempt(api, finished_run):  # AC-2
    attempts = api.get(f"/api/runs/{finished_run}/attempts").json()
    assert [(a["attempt_no"], a["status"], a["resumed_from"]) for a in attempts] == [(1, "completed", None)]


async def test_every_field_has_an_extractor_and_a_verifier_call(api, finished_run):  # AC-3
    calls = api.get(f"/api/runs/{finished_run}/calls").json()
    assert sorted((c["company_id"], c["role"], c["stage"]) for c in calls) == [
        ("c1", "extractor", "extract"), ("c1", "verifier", "check"),
        ("c2", "extractor", "extract"), ("c2", "verifier", "check")]
    for c in calls:
        assert c["input_tokens"] == 10 and c["cache_read_tokens"] == 0 and c["seconds"] >= 0 and c["field_id"]
        assert c["configured_model"] in {Settings().llm_model, Settings().llm_verifier_model}
    assert len(api.get(f"/api/runs/{finished_run}/calls", params={"company_id": "c1", "stage": "extract"}).json()) == 1


async def test_a_call_shows_its_prompt_to_an_analyst_and_not_to_a_viewer(api, finished_run):  # AC-4, AC-5
    call = next(c for c in api.get(f"/api/runs/{finished_run}/calls").json() if c["role"] == "extractor")
    full = api.get(f"/api/model-calls/{call['call_id']}").json()
    assert "Field: green_capex_usd_m" in full["prompt"] and full["redacted"] is False
    assert ExtractionDraft.model_validate(full["answer"]).model_dump(mode="json") == full["answer"]  # the parsed answer, whole
    assert full["answer"]["values"][0]["value"] == 120.0 and full["answer"]["confidence"] == 0.9
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    seen = api.get(f"/api/model-calls/{call['call_id']}")
    assert seen.status_code == 200
    assert (seen.json()["system"], seen.json()["prompt"], seen.json()["answer"], seen.json()["redacted"]) == (None, None, None, True)


async def test_a_key_in_a_document_is_masked_in_the_stored_prompt(api, finished_run):  # AC-7
    call = next(c for c in api.get(f"/api/runs/{finished_run}/calls").json() if c["role"] == "extractor")
    prompt = api.get(f"/api/model-calls/{call['call_id']}").json()["prompt"]
    assert "***" in prompt and KEY not in prompt


async def test_progress_lists_every_company_with_its_five_stages(api, finished_run):  # AC-14 shape
    body = api.get(f"/api/runs/{finished_run}/progress").json()
    assert [c["company_id"] for c in body["companies"]] == ["c1", "c2"]
    for company in body["companies"]:
        assert list(company["stages"]) == ["read", "find", "extract", "check", "combine"]
        assert {s["status"] for s in company["stages"].values()} == {"done"}
        assert company["percent"] == 100.0


async def test_a_failing_trace_store_never_fails_the_run(run_store, settings, fake_llm, monkeypatch, recorder):  # AC-8
    def boom(*_a, **_k):
        raise RuntimeError("database away")

    monkeypatch.setattr(recorder, "record_call", boom)
    monkeypatch.setattr(recorder, "record_stage", boom)
    llm = fake_llm({"ExtractionDraft": [_answers("c1")[0]], "VerifierOutput": [_answers("c1")[1]]})
    run_id = await _run_extraction(run_store, settings, llm, companies=("c1",))
    assert run_store.load_manifest(run_id).status == JobStatus.COMPLETED
    assert step_counts(run_store, run_id)[0]["counts"]["trace_write_failed"] >= 1


def _call(run_id: str, **over) -> CallRecord:
    base = {"run_id": run_id, "attempt_no": 1, "company_key": "c1", "role": "extractor", "field_id": "f1",
            "field_ids": ["f1"], "system": "s", "prompt": "p", "answer": {"v": 1}, "seconds": 0.5, "model": "m"}
    return CallRecord(**{**base, **over})


def _manifest(run_store, run_id="r1") -> str:
    run_store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", created_at=datetime.now(UTC).isoformat()))
    return run_id


def test_old_calls_and_their_chunks_are_deleted_by_retention(run_store):  # AC-9
    run_id = _manifest(run_store)
    _seed_chunks(["ch1"])
    recorder = trace_store.PostgresTraceRecorder()
    recorder.start_attempt(run_id)
    recorder.record_call(_call(run_id, chunks=[ChunkRef("ch1", 1, True)]))
    recorder.record_call(_call(run_id, chunks=[ChunkRef("ch1", 1, True)]))
    with transaction() as s:
        old = s.scalars(select(ModelCall).order_by(ModelCall.call_id)).first()
        old.created_at = datetime.now(UTC) - timedelta(days=40)
    assert trace_store.delete_expired_calls(30) == 1
    with transaction() as s:
        assert len(s.scalars(select(ModelCall)).all()) == 1 and len(s.scalars(select(ModelCallChunk)).all()) == 1
    assert trace_store.delete_expired_calls(0) == 0


def _seed_chunks(chunk_ids: list[str]) -> None:
    with transaction() as s:
        s.add(DocumentSectionModel(section_id="sec", content_key="ck", parser_version="p", ordinal=0, heading="h",
                                   heading_path=[], role="body", level=1, kind="text", char_start=0, char_end=9,
                                   page_start=1, page_end=1))
        s.flush()
        for cid in chunk_ids:
            s.add(DocumentChunkModel(chunk_id=cid, doc_id="d", company_id="c1", doc_type="report", content_key="ck",
                                     parser_version="p", chunker_version="1", section_id="sec", char_start=0, char_end=9,
                                     page=1, token_count=2, text="some text"))


class _Stub:
    def __init__(self, usage: LLMUsage | None = None, fail: bool = False):
        self.usage, self.fail = usage or LLMUsage(model="m"), fail

    async def complete_structured(self, *, system, prompt, output_model, **_):
        if self.fail:
            raise RuntimeError("provider error")
        return ExtractionDraft(confidence=0.5), self.usage


async def test_a_call_stores_its_retries_fallback_and_chunks(run_store, recorder):  # AC-38, AC-6, AC-37 mechanics
    run_id = _manifest(run_store)
    _seed_chunks(["ch1", "ch2", "ch3"])
    usage = LLMUsage(attempts=3, fallback_from="claude-sonnet-5-5", model="gemini-3.8-flash", provider="gemini")
    client = run_trace.recording(_Stub(usage), "extractor", "claude-sonnet-5-5")
    chunks = [type("C", (), {"chunk_id": c})() for c in ("ch1", "ch2", "ch3")]
    with run_trace.attempt(run_store, run_id), on_company("c1"):
        async with run_trace.field_scope(["f1"]):
            run_trace.note_evidence(chunks[:1], chunks[1:])
            await client.complete_structured(system="s", prompt="p", output_model=ExtractionDraft)
    with transaction() as s:
        row = s.scalars(select(ModelCall)).one()
        assert (row.retry_no, row.fallback_from, row.model, row.configured_model) == (
            2, "claude-sonnet-5-5", "gemini-3.8-flash", "claude-sonnet-5-5")
        refs = {(c.chunk_id, c.rank, c.sent) for c in s.scalars(select(ModelCallChunk))}
    assert refs == {("ch1", 1, True), ("ch2", 2, False), ("ch3", 3, False)}


async def test_a_failed_call_is_stored_with_its_error(run_store, recorder):  # AC-13 mechanics
    run_id = _manifest(run_store)
    client = run_trace.recording(_Stub(fail=True), "extractor", "m")
    with run_trace.attempt(run_store, run_id), on_company("c1"):
        async with run_trace.field_scope(["f1"]):
            with pytest.raises(RuntimeError):
                await client.complete_structured(system="s", prompt="p", output_model=ExtractionDraft)
    with transaction() as s:
        row = s.scalars(select(ModelCall)).one()
        assert row.error == "provider error" and row.answer is None


async def test_a_group_call_covers_several_fields(run_store, recorder):  # AC-39 mechanics
    run_id = _manifest(run_store)
    client = run_trace.recording(_Stub(), "extractor", "m")
    with run_trace.attempt(run_store, run_id), on_company("c1"):
        async with run_trace.field_scope(["f1", "f2"]):
            await client.complete_structured(system="s", prompt="p", output_model=ExtractionDraft)
    with transaction() as s:
        row = s.scalars(select(ModelCall)).one()
        assert row.field_id is None and row.field_ids == ["f1", "f2"]


async def test_a_call_outside_a_field_is_not_recorded_unless_its_answer_names_a_role(run_store, recorder):
    run_id = _manifest(run_store)
    client = run_trace.recording(_Stub(), "extractor", "m")
    with run_trace.attempt(run_store, run_id), on_company("c1"):
        await client.complete_structured(system="s", prompt="p", output_model=ExtractionDraft)  # e.g. identity pre-steps
    with transaction() as s:
        assert s.scalars(select(ModelCall)).all() == []


def test_a_resume_opens_the_next_attempt_and_ends_a_stale_one(run_store):
    run_id = _manifest(run_store)
    recorder = trace_store.PostgresTraceRecorder()
    assert recorder.start_attempt(run_id) == 1
    assert recorder.start_attempt(run_id) == 2  # attempt 1 never reported back
    recorder.end_attempt(run_id, 2, "completed")
    with transaction() as s:
        rows = {a.attempt_no: (a.status, a.resumed_from) for a in s.scalars(select(RunAttempt))}
    assert rows == {1: ("interrupted", None), 2: ("completed", 1)}


async def test_a_store_that_cannot_open_the_attempt_never_fails_the_run(run_store, settings, fake_llm, monkeypatch, recorder):  # AC-8
    def boom(*_a, **_k):
        raise RuntimeError("database away")

    monkeypatch.setattr(recorder, "start_attempt", boom)
    llm = fake_llm({"ExtractionDraft": [_answers("c1")[0]], "VerifierOutput": [_answers("c1")[1]]})
    run_id = await _run_extraction(run_store, settings, llm, companies=("c1",))
    assert run_store.load_manifest(run_id).status == JobStatus.COMPLETED
    assert step_counts(run_store, run_id)[0]["counts"]["trace_write_failed"] >= 1
