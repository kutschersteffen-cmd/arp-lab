"""argus-run-backend slice 1: run_attempts, stage_events, model_calls, model_call_chunks and scheduled_runs.

Spec: docs/superpowers/specs/2026-12-06-argus-run-backend.md. Idempotent (also as offline SQL): a table or index that
exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0016_run_trace
Revises: 0015_bom_store
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0016_run_trace"
down_revision: str | Sequence[str] | None = "0015_bom_store"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STAGES = "'read', 'find', 'extract', 'check', 'combine'"
_STATUSES = "'running', 'done', 'failed', 'skipped', 'not_reached'"
_ROLES = "'summary', 'gate', 'extractor', 'verifier', 'adjudicator', 'vision'"  # same order as ROLE_STAGE: the old 0001 built this table from the ORM


def _ts(name: str, *, nullable: bool = False, default: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable, server_default=sa.func.now() if default else None)


def upgrade() -> None:
    op.create_table(
        "run_attempts",
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        _ts("started_at", default=True),
        _ts("ended_at", nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("resumed_from", sa.Integer(), nullable=True),
        sa.Column("principal", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("run_id", "attempt_no"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.run_id"]),
        if_not_exists=True)
    op.create_table(
        "stage_events",
        sa.Column("event_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("company_key", sa.Text(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("field_id", sa.Text(), nullable=True),
        sa.Column("stage", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        _ts("started_at"),
        _ts("ended_at", nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("checkpoint", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("result", JSONB(), nullable=True),
        sa.PrimaryKeyConstraint("event_id"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.run_id"]),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"]),
        sa.CheckConstraint(f"stage IN ({_STAGES})", name="ck_stage_events_stage"),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_stage_events_status"),
        if_not_exists=True)
    op.create_index("ix_stage_events_company", "stage_events", ["run_id", "attempt_no", "company_key"], if_not_exists=True)
    op.create_table(
        "model_calls",
        sa.Column("call_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("company_key", sa.Text(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("field_id", sa.Text(), nullable=True),
        sa.Column("field_ids", JSONB(), nullable=False),
        sa.Column("stage", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False, server_default=""),
        sa.Column("model", sa.Text(), nullable=False, server_default=""),
        sa.Column("model_revision", sa.Text(), nullable=True),
        sa.Column("configured_model", sa.Text(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=False, server_default=""),
        sa.Column("system", sa.Text(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("answer", JSONB(), nullable=True),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cache_read_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cache_creation_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Numeric(), nullable=True),
        sa.Column("seconds", sa.Float(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("fallback_from", sa.Text(), nullable=True),
        sa.Column("retry_no", sa.Integer(), nullable=False, server_default="0"),
        _ts("created_at", default=True),
        sa.PrimaryKeyConstraint("call_id"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.run_id"]),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"]),
        sa.CheckConstraint(f"role IN ({_ROLES})", name="ck_model_calls_role"),
        sa.CheckConstraint(f"stage IN ({_STAGES})", name="ck_model_calls_stage"),
        if_not_exists=True)
    op.create_index("ix_model_calls_field", "model_calls", ["run_id", "company_key", "field_id"], if_not_exists=True)
    op.create_index("ix_model_calls_created", "model_calls", ["created_at"], if_not_exists=True)
    op.create_table(
        "model_call_chunks",
        sa.Column("call_id", sa.BigInteger(), nullable=False),
        sa.Column("chunk_id", sa.String(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("sent", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("call_id", "chunk_id"),
        sa.ForeignKeyConstraint(["call_id"], ["model_calls.call_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chunk_id"], ["document_chunks.chunk_id"]),
        if_not_exists=True)
    op.create_index("ix_model_call_chunks_chunk_id", "model_call_chunks", ["chunk_id"], if_not_exists=True)
    op.create_table(
        "scheduled_runs",
        sa.Column("schedule_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("start_request", JSONB(), nullable=False),
        sa.Column("schedule", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        _ts("next_run_at", nullable=True),
        sa.Column("last_run_id", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("schedule_id"),
        if_not_exists=True)


def downgrade() -> None:
    for table in ("scheduled_runs", "model_call_chunks", "model_calls", "stage_events", "run_attempts"):
        op.drop_table(table, if_exists=True)
