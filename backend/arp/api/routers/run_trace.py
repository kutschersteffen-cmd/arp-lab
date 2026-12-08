"""The run trace over HTTP (spec argus-run-backend, slice 1): a run's attempts, its progress per company and stage, its
model calls, and one call with its prompt and answer. Raw prompts and answers need the role `analyst`; a `viewer`
sees summaries, tokens and timing."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store
from arp.core.auth import ROLE_RANK
from arp.db import trace_store
from arp.db.session import transaction
from arp.db.trace_models import ModelCall, ModelCallChunk
from arp.extraction.pipeline import load_run_schema
from arp.job_runtime.run_progress import RunCompanyProgress, run_company_progress
from arp.storage.run_store import RunStore

router = APIRouter(tags=["run trace"])


class Attempt(BaseModel):
    attempt_no: int
    status: str
    started_at: datetime
    ended_at: datetime | None
    resumed_from: int | None
    principal: str | None


class RunProgress(BaseModel):
    companies: list[RunCompanyProgress]


class CallChunk(BaseModel):
    chunk_id: str
    rank: int
    sent: bool


class CallSummary(BaseModel):
    call_id: int
    attempt_no: int
    company_id: str  # the run's CompanyRef.company_id
    field_id: str | None
    field_ids: list[str]
    stage: str
    role: str
    provider: str
    model: str
    model_revision: str | None
    configured_model: str | None
    prompt_version: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int
    cost_usd: float | None
    seconds: float
    error: str | None
    fallback_from: str | None
    retry_no: int
    created_at: datetime
    chunks: list[CallChunk]


class CallDetail(CallSummary):
    system: str | None
    prompt: str | None
    answer: dict | list | None
    redacted: bool


def _summary(row: ModelCall, chunks: list[ModelCallChunk]) -> dict:
    columns = {name: getattr(row, name) for name in CallSummary.model_fields if hasattr(row, name)}
    return columns | {"company_id": row.company_key, "chunks": [CallChunk.model_validate(c, from_attributes=True) for c in chunks]}


def _known_run(run_store: RunStore, run_id: str) -> None:
    if run_store.load_manifest(run_id) is None:
        raise HTTPException(404, "Run not found")


@router.get("/api/runs/{run_id}/attempts", response_model=list[Attempt])
def read_attempts(run_id: str, run_store: RunStore = Depends(get_run_store)) -> list[Attempt]:
    _known_run(run_store, run_id)
    with transaction() as s:
        return [Attempt.model_validate(a, from_attributes=True) for a in trace_store.attempts(s, run_id)]


@router.get("/api/runs/{run_id}/progress", response_model=RunProgress)
def read_progress(run_id: str, run_store: RunStore = Depends(get_run_store)) -> RunProgress:
    _known_run(run_store, run_id)
    schema = load_run_schema(run_store, run_id)
    total = len(schema.fields) if schema else None
    companies = run_store.load_companies(run_id) or []
    with transaction() as s:
        by_company = defaultdict(list)
        for e in trace_store.stage_rows(s, run_id):
            by_company[e.company_key].append(e)
        for key, rows in by_company.items():  # a company shows its newest attempt; one finished earlier keeps that one
            newest = max(e.attempt_no for e in rows)
            by_company[key] = [e for e in rows if e.attempt_no == newest]
        return RunProgress(companies=[
            run_company_progress(c.company_id, c.name, by_company[c.company_id], total) for c in companies])


@router.get("/api/runs/{run_id}/calls", response_model=list[CallSummary])
def read_calls(
    run_id: str, company_id: str | None = None, field_id: str | None = None, stage: str | None = None,
    attempt: int | None = None, run_store: RunStore = Depends(get_run_store),
) -> list[dict]:
    _known_run(run_store, run_id)
    with transaction() as s:
        rows = trace_store.calls(s, run_id, company_key=company_id, field_id=field_id, stage=stage, attempt_no=attempt)
        return [_summary(row, chunks) for row, chunks in rows]


@router.get("/api/model-calls/{call_id}", response_model=CallDetail)
def read_call(call_id: int, user: Principal = Depends(current_user)) -> dict:
    with transaction() as s:
        row = trace_store.call(s, call_id)
        if row is None:
            raise HTTPException(404, "Model call not found")
        chunks = trace_store.call_chunks(s, call_id)
        redacted = ROLE_RANK[user.role] < ROLE_RANK["analyst"]
        raw = {"system": None, "prompt": None, "answer": None} if redacted else {
            "system": row.system, "prompt": row.prompt, "answer": row.answer}
        return {**_summary(row, chunks), **raw, "redacted": redacted}
