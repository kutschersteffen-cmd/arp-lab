"""What an extraction run reports to the trace store (spec argus-run-backend, slice 1): its attempt, the stage events
of each company and field, and every model call with the chunks it was sent.

A run opens its context in `attempt`; the code under it reports through the scopes below and never knows the store.
Everything is best effort: a failed write is logged and counted as `trace_write_failed`, and the run goes on.
Outside a run (a test, a tool) every function here does nothing."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar

from pydantic import BaseModel

from arp.job_runtime.step_tally import current_company, record_step
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.platform.trace import CallRecord, ChunkRef, StageRecord, TraceRecorder, get_trace_recorder
from arp.schemas.common import DocumentChunk
from arp.storage.run_store import RunStore

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

# A call made with the verifier client is a verifier call, unless its answer type says otherwise.
_ROLE_BY_ANSWER = {"AdjudicatorOutput": "adjudicator", "PageReading": "vision", "GateAnswer": "gate",
                   "TreeSummaries": "summary"}
# The nodes of the field graph, grouped into the stages the monitor shows, in order.
_NODES_BY_STAGE = (("find", ("try_tagged", "gather_evidence")), ("extract", ("extract",)),
                   ("check", ("verify", "adjudicate", "aggregate")))  # a stage is finished when its last node ran
_MAX_ERROR_CHARS = 500


@dataclass(frozen=True)
class _Run:
    recorder: TraceRecorder
    run_id: str
    attempt_no: int


@dataclass
class _Scope:
    """One field's graph, or one group call: the fields it covers and the chunks it ranked."""

    field_ids: list[str]
    sent: list[str] = field(default_factory=list)
    unsent: list[str] = field(default_factory=list)


_run: ContextVar[_Run | None] = ContextVar("trace_run", default=None)
_scope: ContextVar[_Scope | None] = ContextVar("trace_scope", default=None)


def tracing() -> bool:
    return _run.get() is not None


def now() -> datetime:
    return datetime.now(UTC)


async def _write(write: Callable[..., None], *args: Any) -> None:
    """Runs a store write off the event loop. A failure never reaches the run: it is counted in the step counts."""
    try:
        await asyncio.to_thread(write, *args)
    except Exception:  # noqa: BLE001 - the trace is a nice-to-have and must never fail a run
        logger.warning("could not write the run trace", exc_info=True)
        record_step("trace_write_failed", 0.0)


@contextmanager
def attempt(run_store: RunStore, run_id: str) -> Iterator[None]:
    """The run's next attempt, open while the caller's block runs and closed with the run's status. When the store
    cannot open one, the run goes on and each trace write it would have made is counted as `trace_write_failed`."""
    recorder = get_trace_recorder()
    try:
        attempt_no = recorder.start_attempt(run_id)
    except Exception:  # noqa: BLE001 - see _write
        logger.warning("could not open an attempt for run %s", run_id, exc_info=True)
        run_store.append_event(run_id, {"type": "trace_write_failed", "at": now().isoformat()})
        recorder, attempt_no = _StoreAway(), 0
    if not attempt_no and not isinstance(recorder, _StoreAway):  # no recorder registered
        yield
        return
    token = _run.set(_Run(recorder, run_id, attempt_no))
    status = "failed"
    try:
        yield
        manifest = run_store.load_manifest(run_id)
        status = manifest.status.value if manifest else "completed"
    finally:
        _run.reset(token)
        try:
            recorder.end_attempt(run_id, attempt_no, status)
        except Exception:  # noqa: BLE001 - see _write
            logger.warning("could not close attempt %s of run %s", attempt_no, run_id, exc_info=True)


class _StoreAway:
    """Stands in for a store that could not open the attempt: every write fails, so `_write` counts it."""

    def end_attempt(self, *_: Any) -> None:
        pass

    def record_stage(self, *_: Any) -> None:
        raise RuntimeError("the trace store is away")

    record_call = record_stage


def note_evidence(sent: Sequence[DocumentChunk], unsent: Sequence[DocumentChunk]) -> None:
    """The chunks the field's prompts carry, and the ones ranked for it but left out (the gate's, the near misses)."""
    if (scope := _scope.get()) is not None:
        scope.sent = [c.chunk_id for c in sent]
        scope.unsent = [c.chunk_id for c in unsent if c.chunk_id not in scope.sent]


@asynccontextmanager
async def field_scope(
    field_ids: list[str], *, sent: Sequence[DocumentChunk] = (), seen: dict | None = None
) -> AsyncIterator[None]:
    """Model calls made inside belong to these fields. With `seen` (the field graph's node timings, filled while it
    runs) the scope also reports the field's find, extract and check events when it ends."""
    run = _run.get()
    if run is None:
        yield
        return
    token = _scope.set(_Scope(field_ids, [c.chunk_id for c in sent]))
    started, error = now(), None
    try:
        yield
    except Exception as exc:
        error = exc
        raise
    finally:
        _scope.reset(token)
        if seen is not None and (company := current_company()):
            events = field_stage_events(run, company, field_ids[0], seen.get("seconds", {}), started, error)
            await _write(run.recorder.record_stage, *events)


def field_stage_events(
    run: _Run, company_key: str, field_id: str, node_seconds: dict[str, float], started: datetime,
    error: Exception | None,
) -> list[StageRecord]:
    """Stage events of one field from the seconds each graph node took. On a failure the first stage that did not
    finish is `failed` and the ones after it `not_reached`; on success a stage the graph never entered is `skipped`
    (a tagged value or a field without evidence needs no model call)."""
    events, failed, clock = [], False, started
    for stage, nodes in _NODES_BY_STAGE:
        spent = sum(node_seconds.get(n, 0.0) for n in nodes)
        entered = any(n in node_seconds for n in nodes)
        if failed:
            status = "not_reached"
        elif error is not None and nodes[-1] not in node_seconds:
            status, failed = "failed", True
        else:
            status = "done" if entered else "skipped"
        ended = clock + timedelta(seconds=spent)
        events.append(StageRecord(
            run.run_id, run.attempt_no, company_key, stage, status, clock, None if status == "not_reached" else ended,
            field_id=field_id, error=str(error)[:_MAX_ERROR_CHARS] if status == "failed" else None))
        clock = ended
    return events


@asynccontextmanager
async def company_stage(stage: str) -> AsyncIterator[None]:
    """A company-wide stage (read, combine): a `running` event when it starts, `done` or `failed` when it ends."""
    run, company = _run.get(), current_company()
    if run is None or company is None:
        yield
        return
    started = now()
    await _write(run.recorder.record_stage, StageRecord(run.run_id, run.attempt_no, company, stage, "running", started))
    status, error = "done", None
    try:
        yield
    except Exception as exc:
        status, error = "failed", str(exc)[:_MAX_ERROR_CHARS]
        raise
    finally:
        await _write(run.recorder.record_stage, StageRecord(
            run.run_id, run.attempt_no, company, stage, status, started, now(), error=error))


async def company_stage_done(stage: str, started: datetime) -> None:
    """A company-wide stage that is only reported when it has finished."""
    run, company = _run.get(), current_company()
    if run is not None and company is not None:
        await _write(run.recorder.record_stage, StageRecord(run.run_id, run.attempt_no, company, stage, "done", started, now()))


async def checkpoint_field(field_id: str, rows: list[dict]) -> None:
    """A field whose graph has returned: its rows are stored so a resumed attempt does not run it again. The field's
    `check` stage is finished by then, so the checkpoint is a `check` event that carries the rows."""
    run, company = _run.get(), current_company()
    if run is not None and company is not None:
        at = now()
        await _write(run.recorder.record_stage, StageRecord(
            run.run_id, run.attempt_no, company, "check", "done", at, at, field_id=field_id, checkpoint=True,
            result={"fields": rows}))


async def stored_checkpoints(company_key: str) -> dict[str, list[dict]]:
    """The fields of this company that earlier attempts of the run checkpointed (field id -> rows); empty on a first
    start; each is reported to this attempt as `skipped`. A store that cannot be read gives none: the fields then run
    again, which is safe."""
    run = _run.get()
    if run is None or run.attempt_no < 2:  # a first attempt (or a store away, attempt 0) has nothing to restore
        return {}
    try:
        saved = await asyncio.to_thread(run.recorder.load_checkpoints, run.run_id, company_key)
    except Exception:  # noqa: BLE001 - see _write
        logger.warning("could not read the checkpoints of run %s", run.run_id, exc_info=True)
        return {}
    at = now()  # this attempt does not run them: the monitor counts them as finished
    await _write(run.recorder.record_stage, *(
        StageRecord(run.run_id, run.attempt_no, company_key, "check", "skipped", at, at, field_id=f) for f in saved))
    return saved


class RecordingClient:
    """Wraps an `LLMClient`: every call made inside a field scope is stored with its prompt, answer, usage and chunks.
    `role` is what the client's calls are, unless the answer type says otherwise (`_ROLE_BY_ANSWER`)."""

    def __init__(self, client: LLMClient, role: str, configured_model: str | None) -> None:
        self._client, self._role, self._configured = client, role, configured_model

    async def complete_structured(
        self, *, system: str, prompt: str, output_model: type[T], **options: Any
    ) -> tuple[T, LLMUsage]:
        run, scope = _run.get(), _scope.get()
        role = _ROLE_BY_ANSWER.get(output_model.__name__)
        company = current_company()
        if run is None or company is None or (scope is None and role is None):
            return await self._client.complete_structured(system=system, prompt=prompt, output_model=output_model, **options)
        record = _CallBuilder(run, company, role or self._role, self._configured, scope or _Scope([]), system, prompt)
        started = time.perf_counter()
        try:
            answer, usage = await self._client.complete_structured(
                system=system, prompt=prompt, output_model=output_model, **options)
        except Exception as exc:
            await _write(run.recorder.record_call, record.failed(exc, time.perf_counter() - started))
            raise
        await _write(run.recorder.record_call, record.answered(answer, usage, time.perf_counter() - started))
        return answer, usage


@dataclass
class _CallBuilder:
    run: _Run
    company_key: str
    role: str
    configured_model: str | None
    scope: _Scope
    system: str
    prompt: str

    def _call(self, seconds: float, **found: Any) -> CallRecord:
        ids = self.scope.field_ids
        chunks = [ChunkRef(c, rank, True) for rank, c in enumerate(self.scope.sent, 1)]
        chunks += [ChunkRef(c, rank, False) for rank, c in enumerate(self.scope.unsent, len(chunks) + 1)]
        return CallRecord(
            self.run.run_id, self.run.attempt_no, self.company_key, self.role, ids[0] if len(ids) == 1 else None, ids,
            self.system, self.prompt, seconds=seconds, configured_model=self.configured_model, chunks=chunks, **found)

    def answered(self, answer: BaseModel, usage: LLMUsage, seconds: float) -> CallRecord:
        model = usage.model or self.configured_model or ""
        return self._call(
            seconds, answer=answer.model_dump(mode="json"), model=model, provider=usage.provider,
            prompt_version=usage.prompt_version, input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_tokens, cache_creation_tokens=usage.cache_creation_tokens,
            cost_usd=estimate_cost_usd(model, usage), fallback_from=usage.fallback_from or None,
            retry_no=max(usage.attempts - 1, 0))

    def failed(self, exc: Exception, seconds: float) -> CallRecord:
        return self._call(seconds, answer=None, model=self.configured_model or "", error=str(exc)[:_MAX_ERROR_CHARS])


def recording(client: LLMClient, role: str, configured_model: str | None) -> RecordingClient:
    return RecordingClient(client, role, configured_model)
