"""Add the Transition Intel workbench tables (spec transition-intel-workbench §4).

Revision ID: 0005_transition_workbench
Revises: 0007_quant_loop_artifacts
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_transition_workbench"
down_revision: str | Sequence[str] | None = "0007_quant_loop_artifacts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OVERLAY_TABLES = {  # table -> its key columns after project_id
    "project_barrier_criteria": ("code",),
    "barrier_cell_assessments": ("code", "region"),
    "project_benchmarks": ("sector",),
    "project_indicators": ("indicator_id",),
}
TABLES = (
    "assessment_projects",
    "research_sessions",
    *OVERLAY_TABLES,
    "scorecards",
    "assessment_snapshots",
    "assessment_issuer_scores",
    "assessment_handoffs",
    "custom_argus_presets",
    "company_inputs",
)


def _created_at() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    """Idempotently create the twelve tables; each carries `project_id`."""
    jsonb = postgresql.JSONB()
    op.create_table(
        "assessment_projects",
        sa.Column("project_id", sa.String(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("theme", sa.String(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=True),
        _created_at(),
        if_not_exists=True,
    )
    op.create_table(
        "research_sessions",
        sa.Column("session_id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("payload", jsonb, nullable=False),
        _created_at(),
        if_not_exists=True,
    )
    for table, keys in OVERLAY_TABLES.items():
        op.create_table(
            table,
            sa.Column("project_id", sa.String(), primary_key=True),
            *(sa.Column(k, sa.String(), primary_key=True) for k in keys),
            sa.Column("live", jsonb, nullable=True),
            sa.Column("proposed", jsonb, nullable=True),
            sa.Column("history", jsonb, nullable=False),
            if_not_exists=True,
        )
    op.create_table(
        "scorecards",
        sa.Column("scorecard_id", sa.String(), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("indicator_rules_jsonb", jsonb, nullable=False),
        sa.Column("groups_jsonb", jsonb, nullable=False),
        sa.Column("conditional_functions_jsonb", jsonb, nullable=False),
        sa.Column("rating_scale_jsonb", jsonb, nullable=False),
        sa.Column("created_by", sa.String(), nullable=True),
        sa.Column("ratified_by", sa.String(), nullable=True),
        _created_at(),
        if_not_exists=True,
    )
    op.create_table(
        "assessment_snapshots",
        sa.Column("assessment_id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("scorecard_id", sa.String(), nullable=False),
        sa.Column("scorecard_version", sa.Integer(), nullable=False),
        sa.Column("payload", jsonb, nullable=False),
        _created_at(),
        if_not_exists=True,
    )
    op.create_table(
        "assessment_issuer_scores",
        sa.Column("assessment_id", sa.String(), primary_key=True),
        sa.Column("issuer_ref", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("payload", jsonb, nullable=False),
        sa.Column("override", jsonb, nullable=True),
        if_not_exists=True,
    )
    op.create_table(
        "assessment_handoffs",
        sa.Column("handoff_id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("assessment_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("payload", jsonb, nullable=False),
        _created_at(),
        if_not_exists=True,
    )
    op.create_table(
        "custom_argus_presets",
        sa.Column("schema_id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("schema_jsonb", jsonb, nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        if_not_exists=True,
    )
    op.create_table(
        "company_inputs",
        sa.Column("project_id", sa.String(), primary_key=True),
        sa.Column("issuer_ref", sa.String(), primary_key=True),
        sa.Column("payload", jsonb, nullable=False),
        sa.Column("updated_by", sa.String(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        if_not_exists=True,
    )
    for table in ("research_sessions", "scorecards", "assessment_snapshots", "assessment_issuer_scores",
                  "assessment_handoffs", "custom_argus_presets"):
        op.create_index(f"ix_{table}_project_id", table, ["project_id"], unique=False, if_not_exists=True)


def downgrade() -> None:
    """Drop the tables introduced by revision 0005."""
    for table in reversed(TABLES):
        op.drop_table(table, if_exists=True)
