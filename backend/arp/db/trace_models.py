"""ORM models of the Argus run trace (spec argus-run-backend, slice 1): numbered attempts, per company x stage events,
every model call with the chunks it was sent, and the saved start requests of scheduled runs."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    false,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from arp.db.postgres_models import Base
from arp.platform.trace import ROLE_STAGE, STAGES

STAGE_STATUSES = ("running", "done", "failed", "skipped", "not_reached")
ROLES = tuple(ROLE_STAGE)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class RunAttempt(Base):
    __tablename__ = "run_attempts"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), primary_key=True)
    attempt_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text)  # running | interrupted | the run's JobStatus when the attempt ends
    resumed_from: Mapped[int | None] = mapped_column(Integer)
    principal: Mapped[str | None] = mapped_column(Text)


class StageEvent(Base):
    __tablename__ = "stage_events"
    __table_args__ = (
        Index("ix_stage_events_company", "run_id", "attempt_no", "company_key"),
        CheckConstraint(_in("stage", STAGES), name="ck_stage_events_stage"),
        CheckConstraint(_in("status", STAGE_STATUSES), name="ck_stage_events_status"),
    )

    event_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"))
    attempt_no: Mapped[int] = mapped_column(Integer)
    company_key: Mapped[str] = mapped_column(Text)  # the run's CompanyRef.company_id
    company_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("companies.id"))
    field_id: Mapped[str | None] = mapped_column(Text)  # null for a company-wide stage
    stage: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    checkpoint: Mapped[bool] = mapped_column(Boolean, server_default=false())
    result: Mapped[dict | None] = mapped_column(JSONB)  # the field's stored result on a checkpoint row


class ModelCall(Base):
    __tablename__ = "model_calls"
    __table_args__ = (
        Index("ix_model_calls_field", "run_id", "company_key", "field_id"),
        Index("ix_model_calls_created", "created_at"),
        CheckConstraint(_in("role", ROLES), name="ck_model_calls_role"),
        CheckConstraint(_in("stage", STAGES), name="ck_model_calls_stage"),
    )

    call_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"))
    attempt_no: Mapped[int] = mapped_column(Integer)
    company_key: Mapped[str] = mapped_column(Text)
    company_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("companies.id"))
    field_id: Mapped[str | None] = mapped_column(Text)  # null for a group call
    field_ids: Mapped[list] = mapped_column(JSONB)  # every field the call covers
    stage: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text, server_default="")
    model: Mapped[str] = mapped_column(Text, server_default="")  # the model that answered
    model_revision: Mapped[str | None] = mapped_column(Text)
    configured_model: Mapped[str | None] = mapped_column(Text)  # the model the run named for the role
    prompt_version: Mapped[str] = mapped_column(Text, server_default="")
    system: Mapped[str] = mapped_column(Text)
    prompt: Mapped[str] = mapped_column(Text)
    answer: Mapped[dict | None] = mapped_column(JSONB)
    input_tokens: Mapped[int] = mapped_column(BigInteger, server_default="0")
    output_tokens: Mapped[int] = mapped_column(BigInteger, server_default="0")
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, server_default="0")
    cache_creation_tokens: Mapped[int] = mapped_column(BigInteger, server_default="0")
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric)
    seconds: Mapped[float] = mapped_column(Float, server_default="0")
    error: Mapped[str | None] = mapped_column(Text)
    fallback_from: Mapped[str | None] = mapped_column(Text)
    retry_no: Mapped[int] = mapped_column(Integer, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ModelCallChunk(Base):
    __tablename__ = "model_call_chunks"

    call_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("model_calls.call_id", ondelete="CASCADE"), primary_key=True)
    chunk_id: Mapped[str] = mapped_column(String, ForeignKey("document_chunks.chunk_id"), primary_key=True, index=True)
    rank: Mapped[int] = mapped_column(Integer)
    sent: Mapped[bool] = mapped_column(Boolean)  # false: ranked, but not in the prompt


class ScheduledRun(Base):
    """A saved start request and its schedule (slice 5 reads and writes it; the table comes with slice 1's revision)."""

    __tablename__ = "scheduled_runs"

    schedule_id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    start_request: Mapped[dict] = mapped_column(JSONB)
    schedule: Mapped[str] = mapped_column(Text)  # daily HH:MM | weekly DOW HH:MM | monthly D HH:MM, Berlin time
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=true())
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_id: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(Text)
