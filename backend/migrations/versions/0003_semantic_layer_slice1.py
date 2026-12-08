"""Semantic layer Slice 1: semantic_metric_overlays, companies.is_restricted, seeded schema sch_transition_capex_v1.

Revision ID: 0003_semantic_layer_slice1
Revises: 0002_signal_store_desk_uploads
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from arp.db.semantic_seed import IS_RESTRICTED_STATEMENTS, capex_schema_statements

revision: str = "0003_semantic_layer_slice1"
down_revision: str | Sequence[str] | None = "0002_signal_store_desk_uploads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY_CHECK = (
    "aggregation_policy IS NULL OR aggregation_policy IN ('sum', 'mv_weighted_avg', 'evic_weighted', "
    "'ratio_of_sums', 'latest', 'count', 'count_distinct', 'non_additive')"
)


def upgrade() -> None:
    """Idempotent: add the MNPI flag, the overlay table and the CapEx schema, skipping what exists."""
    op.execute("ALTER TABLE companies ADD COLUMN IF NOT EXISTS is_restricted BOOLEAN NOT NULL DEFAULT false")
    for stmt in IS_RESTRICTED_STATEMENTS:  # init-postgres may have added the column nullable first
        op.execute(stmt)
    op.create_table(
        "semantic_metric_overlays",
        sa.Column("field_id", sa.Text(), nullable=False),
        sa.Column("aggregation_policy", sa.Text(), nullable=True),
        sa.Column("numerator_field_id", sa.Text(), nullable=True),
        sa.Column("denominator_field_id", sa.Text(), nullable=True),
        sa.Column("synonyms", sa.ARRAY(sa.Text()), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("domain", sa.Text(), nullable=True),
        sa.Column("description_override", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("field_id"),
        sa.CheckConstraint(POLICY_CHECK, name="ck_semantic_metric_overlays_policy"),
        if_not_exists=True,
    )
    for stmt in capex_schema_statements():
        op.execute(stmt)


def downgrade() -> None:
    """Drop the overlay table and the MNPI flag. The seeded CapEx schema stays: facts may already point at it."""
    op.drop_table("semantic_metric_overlays", if_exists=True)
    op.execute("ALTER TABLE companies DROP COLUMN IF EXISTS is_restricted")
