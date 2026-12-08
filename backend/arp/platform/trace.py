"""The run trace's write side: what an extraction run reports (attempts, stage events, model calls and the chunks
they were sent) and the one protocol it reports through. The Postgres implementation is `arp.db.trace_store`,
registered by `arp.runtime.container.wire()`; without one every call is a no-op. Spec: argus-run-backend, slice 1."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

STAGES = ("read", "find", "extract", "check", "combine")
# The stage a model call belongs to, by the role it plays.
ROLE_STAGE = {"summary": "read", "gate": "find", "extractor": "extract",
              "verifier": "check", "adjudicator": "check", "vision": "check"}


@dataclass(frozen=True)
class StageRecord:
    """One company x stage (x field) event. `field_id` is None for a company-wide stage."""

    run_id: str
    attempt_no: int
    company_key: str
    stage: str
    status: str
    started_at: datetime
    ended_at: datetime | None = None
    field_id: str | None = None
    error: str | None = None
    checkpoint: bool = False
    result: dict | None = None


@dataclass(frozen=True)
class ChunkRef:
    chunk_id: str
    rank: int
    sent: bool  # False: ranked for the field, but not in the prompt


@dataclass(frozen=True)
class CallRecord:
    """One `LLMClient.complete_structured` call."""

    run_id: str
    attempt_no: int
    company_key: str
    role: str
    field_id: str | None
    field_ids: list[str]
    system: str
    prompt: str
    answer: Any  # the parsed output as JSON, None when the call failed
    seconds: float
    model: str = ""
    provider: str = ""
    prompt_version: str = ""
    configured_model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    cost_usd: float | None = None
    error: str | None = None
    fallback_from: str | None = None
    retry_no: int = 0
    chunks: Sequence[ChunkRef] = field(default_factory=tuple)

    @property
    def stage(self) -> str:
        return ROLE_STAGE[self.role]


class TraceRecorder(Protocol):
    def start_attempt(self, run_id: str, principal: str | None = None) -> int:
        """Opens the run's next attempt (the first start is 1, each resume adds one) and returns its number."""
        ...

    def end_attempt(self, run_id: str, attempt_no: int, status: str) -> None: ...

    def record_stage(self, *events: StageRecord) -> None: ...

    def record_call(self, call: CallRecord) -> None: ...

    def load_checkpoints(self, run_id: str, company_key: str) -> dict[str, list[dict]]:
        """The company's checkpointed fields from every attempt so far: field id -> the field's stored rows."""
        ...


class _NoRecorder:
    def start_attempt(self, run_id: str, principal: str | None = None) -> int:
        return 0

    def end_attempt(self, run_id: str, attempt_no: int, status: str) -> None:
        pass

    def record_stage(self, *events: StageRecord) -> None:
        pass

    def record_call(self, call: CallRecord) -> None:
        pass

    def load_checkpoints(self, run_id: str, company_key: str) -> dict[str, list[dict]]:
        return {}


_recorder: TraceRecorder = _NoRecorder()


def register_trace_recorder(recorder: TraceRecorder) -> None:
    """Called by `wire()`; a process that skips `wire()` (a tool, a test) records nothing."""
    global _recorder
    _recorder = recorder


def get_trace_recorder() -> TraceRecorder:
    return _recorder
