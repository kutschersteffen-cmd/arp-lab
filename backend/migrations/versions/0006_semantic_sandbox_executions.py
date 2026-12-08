"""Semantic layer Slice 4: sandbox_executions and sandbox_execution_calls (Postgres-backed sandbox tokens, D16).

Revision ID: 0006_semantic_sandbox_executions
Revises: 0003_semantic_layer_slice1
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_semantic_sandbox_executions"
down_revision: str | Sequence[str] | None = "0003_semantic_layer_slice1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Idempotent: create both tables and their indexes, skipping what exists."""
    op.create_table(
        "sandbox_executions",
        sa.Column("token_sha256", sa.Text(), nullable=False),
        sa.Column("principal_json", postgresql.JSONB(), nullable=False),
        sa.Column("capabilities", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("call_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("breach", sa.Text(), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("token_sha256"),
        if_not_exists=True,
    )
    op.create_index("ix_sandbox_executions_expires_at", "sandbox_executions", ["expires_at"], if_not_exists=True)
    op.create_table(
        "sandbox_execution_calls",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("token_sha256", sa.Text(), nullable=False),
        sa.Column("capability_id", sa.Text(), nullable=False),
        sa.Column("args", postgresql.JSONB(), nullable=True),
        sa.Column("result_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["token_sha256"], ["sandbox_executions.token_sha256"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    op.create_index("ix_sandbox_execution_calls_token_sha256", "sandbox_execution_calls", ["token_sha256"],
                    if_not_exists=True)


def downgrade() -> None:
    op.drop_table("sandbox_execution_calls", if_exists=True)
    op.drop_table("sandbox_executions", if_exists=True)
