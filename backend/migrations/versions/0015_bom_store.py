"""strata-electrolyser-pilot slice 2: boms and bom_lines.

Spec: docs/superpowers/specs/2026-12-06-strata-electrolyser-pilot.md. Idempotent (also as offline SQL): a table that
exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0015_bom_store
Revises: 0014_classification_backbone
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0015_bom_store"
down_revision: str | Sequence[str] | None = "0014_classification_backbone"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORDER = ("(low IS NULL OR central IS NULL OR low <= central) AND (central IS NULL OR high IS NULL OR central <= high) "
          "AND (low IS NULL OR high IS NULL OR low <= high)")


def upgrade() -> None:
    op.create_table(
        "boms",
        sa.Column("bom_id", sa.String(), nullable=False),
        sa.Column("taxonomy_id", sa.String(), nullable=False),
        sa.Column("taxonomy_version", sa.Integer(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("bom_id"),
        sa.ForeignKeyConstraint(
            ["taxonomy_id", "taxonomy_version", "node_id"],
            ["theme_graph_nodes.taxonomy_id", "theme_graph_nodes.taxonomy_version", "theme_graph_nodes.node_id"]),
        sa.UniqueConstraint("taxonomy_id", "taxonomy_version", "node_id", name="uq_boms_node"),
        if_not_exists=True)
    op.create_table(
        "bom_lines",
        sa.Column("line_id", sa.String(), nullable=False),
        sa.Column("bom_id", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("component", sa.Text(), nullable=True),
        sa.Column("component_node_id", sa.String(), nullable=True),
        sa.Column("low", sa.Numeric(), nullable=True),
        sa.Column("central", sa.Numeric(), nullable=True),
        sa.Column("high", sa.Numeric(), nullable=True),
        sa.Column("unit", sa.Text(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("source", JSONB(), nullable=False),
        sa.Column("status", sa.String(), server_default="proposed", nullable=False),
        sa.Column("proposed_by", sa.String(), nullable=True),
        sa.Column("proposed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("reviewed_by", sa.String(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("line_id"),
        sa.ForeignKeyConstraint(["bom_id"], ["boms.bom_id"]),
        sa.UniqueConstraint("bom_id", "position", name="uq_bom_lines_position"),
        sa.CheckConstraint("kind IN ('capex', 'material', 'cost_share')", name="ck_bom_lines_kind"),
        sa.CheckConstraint("status IN ('proposed', 'approved', 'rejected')", name="ck_bom_lines_status"),
        sa.CheckConstraint("low IS NOT NULL OR central IS NOT NULL OR high IS NOT NULL", name="ck_bom_lines_number"),
        sa.CheckConstraint(_ORDER, name="ck_bom_lines_order"),
        if_not_exists=True)


def downgrade() -> None:
    for table in ("bom_lines", "boms"):
        op.drop_table(table, if_exists=True)
