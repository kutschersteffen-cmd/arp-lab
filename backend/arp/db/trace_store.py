"""The run trace in Postgres (spec argus-run-backend, slice 1): the `TraceRecorder` that wire() registers, and the
reads behind `/api/runs/{id}/attempts`, `/calls` and `/api/model-calls/{id}`. Prompts and answers are masked before
they are written (`arp.core.secrets_mask`)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session, defer

from arp.config import get_settings
from arp.core.secrets_mask import mask_secrets, mask_value
from arp.db.models import RunCompany
from arp.db.session import transaction
from arp.db.trace_models import ModelCall, ModelCallChunk, RunAttempt, StageEvent
from arp.platform.trace import CallRecord, StageRecord


def _company_uuid(run_id: str, company_key: str):
    """The registry id of the run's company, as `run_results` stores it; null for a key the run does not list."""
    return (select(RunCompany.company_id)
            .where(RunCompany.run_id == run_id, RunCompany.ref["company_id"].astext == company_key)
            .limit(1).scalar_subquery())


class PostgresTraceRecorder:
    """Writes to the database of the current settings; each call is its own short transaction."""

    def start_attempt(self, run_id: str, principal: str | None = None) -> int:
        with transaction() as s:
            s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"run_attempts:{run_id}"})
            previous = s.scalar(select(func.max(RunAttempt.attempt_no)).where(RunAttempt.run_id == run_id))
            s.execute(update(RunAttempt).where(RunAttempt.run_id == run_id, RunAttempt.status == "running")
                      .values(status="interrupted", ended_at=func.now()))  # a resume ends a try that never reported back
            attempt_no = (previous or 0) + 1
            s.add(RunAttempt(run_id=run_id, attempt_no=attempt_no, status="running", resumed_from=previous,
                             principal=principal))
        return attempt_no

    def end_attempt(self, run_id: str, attempt_no: int, status: str) -> None:
        with transaction() as s:
            s.execute(update(RunAttempt).where(RunAttempt.run_id == run_id, RunAttempt.attempt_no == attempt_no)
                      .values(status=status, ended_at=func.now()))

    def record_stage(self, *events: StageRecord) -> None:
        with transaction() as s:
            for e in events:
                s.add(StageEvent(
                    run_id=e.run_id, attempt_no=e.attempt_no, company_key=e.company_key,
                    company_id=_company_uuid(e.run_id, e.company_key), field_id=e.field_id, stage=e.stage,
                    status=e.status, started_at=e.started_at, ended_at=e.ended_at, error=e.error,
                    checkpoint=e.checkpoint, result=e.result))

    def record_call(self, call: CallRecord) -> None:
        settings = get_settings()
        secrets = (settings.anthropic_api_key, settings.gemini_api_key)
        with transaction() as s:
            row = ModelCall(
                run_id=call.run_id, attempt_no=call.attempt_no, company_key=call.company_key,
                company_id=_company_uuid(call.run_id, call.company_key), field_id=call.field_id,
                field_ids=call.field_ids, stage=call.stage, role=call.role, provider=call.provider, model=call.model,
                configured_model=call.configured_model, prompt_version=call.prompt_version,
                system=mask_secrets(call.system, secrets), prompt=mask_secrets(call.prompt, secrets),
                answer=mask_value(call.answer, secrets), input_tokens=call.input_tokens,
                output_tokens=call.output_tokens, cache_read_tokens=call.cache_read_tokens,
                cache_creation_tokens=call.cache_creation_tokens,
                cost_usd=None if call.cost_usd is None else Decimal(str(call.cost_usd)), seconds=call.seconds,
                error=call.error and mask_secrets(call.error, secrets), fallback_from=call.fallback_from or None,
                retry_no=call.retry_no)
            s.add(row)
            s.flush()
            # only chunks of the stored index can be referenced
            if call.chunks:
                s.execute(text(
                    "INSERT INTO model_call_chunks (call_id, chunk_id, rank, sent) "
                    "SELECT :call_id, chunk_id, :rank, :sent FROM document_chunks WHERE chunk_id = :chunk_id "
                    "ON CONFLICT DO NOTHING"),
                    [{"call_id": row.call_id, "chunk_id": c.chunk_id, "rank": c.rank, "sent": c.sent} for c in call.chunks])

    def load_checkpoints(self, run_id: str, company_key: str) -> dict[str, list[dict]]:
        with transaction() as s:
            rows = s.execute(
                select(StageEvent.field_id, StageEvent.result)
                .where(StageEvent.run_id == run_id, StageEvent.company_key == company_key, StageEvent.checkpoint)
                .order_by(StageEvent.event_id))
            return {field_id: result["fields"] for field_id, result in rows}  # a later row of a field wins


def delete_expired_calls(retention_days: int, now: datetime | None = None) -> int:
    """Deletes the model calls (and their chunk rows) older than `retention_days`; 0 keeps everything. Returns the
    number of calls deleted."""
    if retention_days <= 0:
        return 0
    cutoff = (now or datetime.now(UTC)) - timedelta(days=retention_days)
    with transaction() as s:
        return s.execute(delete(ModelCall).where(ModelCall.created_at < cutoff)).rowcount


def running_attempts() -> list[tuple[str, int]]:
    """(run id, attempt number) of every attempt that says it is still running."""
    with transaction() as s:
        return [(r.run_id, r.attempt_no) for r in s.scalars(select(RunAttempt).where(RunAttempt.status == "running"))]


def interrupt_attempt(run_id: str, attempt_no: int) -> None:
    """Marks the attempt `interrupted`, unless it ended in the meantime."""
    with transaction() as s:
        s.execute(update(RunAttempt).where(RunAttempt.run_id == run_id, RunAttempt.attempt_no == attempt_no,
                                           RunAttempt.status == "running").values(status="interrupted", ended_at=func.now()))


def attempt_and_checkpoint(s: Session, run_id: str) -> tuple[int | None, datetime | None]:
    """The run's newest attempt number, and when its newest checkpoint (any attempt) was stored; None for none yet."""
    newest = s.scalar(select(func.max(RunAttempt.attempt_no)).where(RunAttempt.run_id == run_id))
    last = s.scalar(select(func.max(StageEvent.ended_at)).where(StageEvent.run_id == run_id, StageEvent.checkpoint))
    return newest, last


def attempts(s: Session, run_id: str) -> list[RunAttempt]:
    return list(s.scalars(select(RunAttempt).where(RunAttempt.run_id == run_id).order_by(RunAttempt.attempt_no)))


def stage_rows(s: Session, run_id: str, attempt_no: int | None = None) -> list[StageEvent]:
    """The run's stage events, oldest first; one attempt's when it is named, else every attempt's."""
    query = select(StageEvent).where(StageEvent.run_id == run_id).order_by(StageEvent.event_id)
    if attempt_no is not None:
        query = query.where(StageEvent.attempt_no == attempt_no)
    return list(s.scalars(query))


def calls(s: Session, run_id: str, *, company_key: str | None, field_id: str | None, stage: str | None,
          attempt_no: int | None) -> list[tuple[ModelCall, list[ModelCallChunk]]]:
    """The run's model calls in the order they were made, each with its chunks (sent first, then by rank)."""
    query = (select(ModelCall).options(defer(ModelCall.system), defer(ModelCall.prompt), defer(ModelCall.answer))
             .where(ModelCall.run_id == run_id).order_by(ModelCall.call_id))  # the list never shows the raw text
    for column, wanted in ((ModelCall.company_key, company_key), (ModelCall.field_id, field_id),
                           (ModelCall.stage, stage), (ModelCall.attempt_no, attempt_no)):
        if wanted is not None:
            query = query.where(column == wanted)
    rows = list(s.scalars(query))
    chunks = s.scalars(select(ModelCallChunk).where(ModelCallChunk.call_id.in_([r.call_id for r in rows]))
                       .order_by(ModelCallChunk.sent.desc(), ModelCallChunk.rank)) if rows else []
    by_call: dict[int, list[ModelCallChunk]] = {r.call_id: [] for r in rows}
    for c in chunks:
        by_call[c.call_id].append(c)
    return [(r, by_call[r.call_id]) for r in rows]


def call(s: Session, call_id: int) -> ModelCall | None:
    return s.get(ModelCall, call_id)


def call_chunks(s: Session, call_id: int) -> list[ModelCallChunk]:
    return list(s.scalars(select(ModelCallChunk).where(ModelCallChunk.call_id == call_id)
                          .order_by(ModelCallChunk.sent.desc(), ModelCallChunk.rank)))
