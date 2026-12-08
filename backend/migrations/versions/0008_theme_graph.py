"""theme-knowledge-graph slice 2: theme_graphs, theme_graph_nodes, theme_graph_edges, theme_knowledge_entries.

Spec: docs/superpowers/specs/2026-12-02-theme-knowledge-graph.md. Idempotent (also as offline SQL): a table that
exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0008_theme_graph
Revises: 0004_stewardiq_voice
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0008_theme_graph"
down_revision: str | Sequence[str] | None = "0004_stewardiq_voice"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KEY = ("taxonomy_id", "taxonomy_version")
_STATUS = "status IN ('proposed', 'approved', 'rejected')"
_NODE_KINDS = "'Theme', 'SubTheme', 'BusinessActivity', 'ProductTechnology', 'InputMaterial', 'Application'"
_ENTRY_KINDS = "'boundary_case', 'metric_pattern', 'reference_company'"


def _key_columns() -> list[sa.Column]:
    return [sa.Column("taxonomy_id", sa.String(), nullable=False), sa.Column("taxonomy_version", sa.Integer(), nullable=False)]


def _item_columns() -> list[sa.Column]:
    """The columns every node, edge and entry carries."""
    return [
        sa.Column("sources", JSONB(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("proposer", JSONB(), nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_by", sa.String(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.Column("methodology_version", sa.String(40), nullable=False),
    ]


def _window_columns() -> list[sa.Column]:
    return [sa.Column("effective_from", sa.Date(), nullable=True), sa.Column("effective_to", sa.Date(), nullable=True)]


def _node_fk(*columns: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [*_KEY, *columns], ["theme_graph_nodes.taxonomy_id", "theme_graph_nodes.taxonomy_version", "theme_graph_nodes.node_id"])


def _graph_fk() -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(list(_KEY), ["theme_graphs.taxonomy_id", "theme_graphs.taxonomy_version"])


def upgrade() -> None:
    op.create_table(
        "theme_graphs", *_key_columns(),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("copied_from_version", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint(*_KEY), if_not_exists=True)
    op.create_table(
        "theme_graph_nodes", *_key_columns(),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("definition", sa.Text(), nullable=False),
        sa.Column("synonyms", JSONB(), nullable=False),
        sa.Column("abbreviations", JSONB(), nullable=False),
        sa.Column("translations", JSONB(), nullable=False),
        sa.Column("industry_codes", JSONB(), nullable=False),
        sa.Column("external_ids", JSONB(), nullable=False),
        sa.Column("activity_id", sa.String(), nullable=True),
        *_window_columns(), *_item_columns(),
        sa.PrimaryKeyConstraint(*_KEY, "node_id"), _graph_fk(),
        sa.CheckConstraint(_STATUS, name="ck_theme_graph_nodes_status"),
        sa.CheckConstraint(f"kind IN ({_NODE_KINDS})", name="ck_theme_graph_nodes_kind"),
        if_not_exists=True)
    op.create_index("uq_theme_graph_nodes_activity", "theme_graph_nodes", [*_KEY, "activity_id"], unique=True,
                    postgresql_where=sa.text("activity_id IS NOT NULL AND status <> 'rejected'"), if_not_exists=True)
    op.create_table(
        "theme_graph_edges", *_key_columns(),
        sa.Column("edge_id", sa.String(), nullable=False),
        sa.Column("relation", sa.String(), nullable=False),
        sa.Column("from_node_id", sa.String(), nullable=False),
        sa.Column("to_node_id", sa.String(), nullable=False),
        sa.Column("specificity", sa.String(), nullable=True),
        sa.Column("dependency", sa.String(), nullable=True),
        sa.Column("substitutability", sa.String(), nullable=True),
        sa.Column("geography", JSONB(), nullable=False),
        *_window_columns(), *_item_columns(),
        sa.PrimaryKeyConstraint(*_KEY, "edge_id"), _node_fk("from_node_id"), _node_fk("to_node_id"),
        sa.UniqueConstraint(*_KEY, "relation", "from_node_id", "to_node_id", name="uq_theme_graph_edges_triple"),
        sa.CheckConstraint(_STATUS, name="ck_theme_graph_edges_status"),
        if_not_exists=True)
    op.create_table(
        "theme_knowledge_entries", *_key_columns(),
        sa.Column("entry_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=True),
        sa.Column("body", JSONB(), nullable=False),
        *_window_columns(), *_item_columns(),
        sa.PrimaryKeyConstraint(*_KEY, "entry_id"), _graph_fk(), _node_fk("node_id"),
        sa.CheckConstraint(_STATUS, name="ck_theme_knowledge_entries_status"),
        sa.CheckConstraint(f"kind IN ({_ENTRY_KINDS})", name="ck_theme_knowledge_entries_kind"),
        if_not_exists=True)


def downgrade() -> None:
    for table in ("theme_knowledge_entries", "theme_graph_edges", "theme_graph_nodes", "theme_graphs"):
        op.drop_table(table, if_exists=True)
