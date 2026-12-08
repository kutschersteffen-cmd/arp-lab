"""hardened-execution-sandbox Slice 3: agent_artifacts, multi-turn columns on agent_explorations, and
sandbox_executions.exploration_id / call_limit for the per-turn and per-exploration call budgets.

Revision ID: 0007_quant_loop_artifacts
Revises: 0006_semantic_sandbox_executions
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_quant_loop_artifacts"
down_revision: str | Sequence[str] | None = "0006_semantic_sandbox_executions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EXPLORATION_COLUMNS = (("final_artifact_id", "TEXT"), ("turns_json", "JSONB"), ("narrative", "TEXT"),
                        ("narrative_unverified", "JSONB"), ("breach", "TEXT"))
_EXECUTION_COLUMNS = (("exploration_id", "UUID"), ("call_limit", "INTEGER"))
_FK = "fk_agent_explorations_final_artifact_id"


def upgrade() -> None:
    """Idempotent (also as offline SQL): creates the table, columns, indexes and foreign key only where missing."""
    op.create_table(
        "agent_artifacts",
        sa.Column("artifact_id", sa.Text(), nullable=False),
        sa.Column("exploration_id", sa.Uuid(), nullable=True),
        sa.Column("turn_index", sa.Integer(), nullable=False),
        sa.Column("sandbox_tier", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("payload_json", postgresql.JSONB(), nullable=False),
        sa.Column("summary_json", postgresql.JSONB(), nullable=False),
        sa.Column("provenance_json", postgresql.JSONB(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=True),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["exploration_id"], ["agent_explorations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("artifact_id"),
        if_not_exists=True,
    )
    op.create_index("ix_agent_artifacts_exploration_id", "agent_artifacts", ["exploration_id"], if_not_exists=True)
    for name, type_ in _EXPLORATION_COLUMNS:
        op.execute(f"ALTER TABLE agent_explorations ADD COLUMN IF NOT EXISTS {name} {type_}")
    op.execute(
        f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{_FK}') THEN "
        f"ALTER TABLE agent_explorations ADD CONSTRAINT {_FK} FOREIGN KEY (final_artifact_id) "
        f"REFERENCES agent_artifacts (artifact_id); END IF; END $$")
    for name, type_ in _EXECUTION_COLUMNS:
        op.execute(f"ALTER TABLE sandbox_executions ADD COLUMN IF NOT EXISTS {name} {type_}")
    op.create_index("ix_sandbox_executions_exploration_id", "sandbox_executions", ["exploration_id"],
                    if_not_exists=True)


def downgrade() -> None:
    op.drop_index("ix_sandbox_executions_exploration_id", "sandbox_executions", if_exists=True)
    for name, _ in _EXECUTION_COLUMNS:
        op.execute(f"ALTER TABLE sandbox_executions DROP COLUMN IF EXISTS {name}")
    op.execute(f"ALTER TABLE agent_explorations DROP CONSTRAINT IF EXISTS {_FK}")
    for name, _ in _EXPLORATION_COLUMNS:
        op.execute(f"ALTER TABLE agent_explorations DROP COLUMN IF EXISTS {name}")
    op.drop_table("agent_artifacts", if_exists=True)
