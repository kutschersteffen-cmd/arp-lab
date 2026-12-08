"""postgres-only-state slice 3: portfolio_events, holdings_revisions and portfolio_observations.

Spec: docs/superpowers/specs/2026-12-06-postgres-only-state.md. Idempotent (also as offline SQL): a table or index
that exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0017_portfolio_records
Revises: 0016_run_trace
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0017_portfolio_records"
down_revision: str | Sequence[str] | None = "0016_run_trace"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "portfolio_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("stream", sa.Text(), nullable=False),
        sa.Column("scope_id", sa.Text(), nullable=True),
        sa.Column("company_id", sa.Text(), nullable=True),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True)
    op.create_index("ix_portfolio_events_scope", "portfolio_events", ["stream", "scope_id", "id"], if_not_exists=True)
    op.create_index("ix_portfolio_events_company", "portfolio_events", ["stream", "company_id", "id"], if_not_exists=True)
    op.create_table(
        "holdings_revisions",
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("holder_id", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("holdings", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("kind", "holder_id", "as_of_date", "revision"),
        if_not_exists=True)
    op.create_table(
        "portfolio_observations",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("company_id", sa.Text(), nullable=False),
        sa.Column("field_id", sa.Text(), nullable=False),
        sa.Column("observed_at", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True)
    op.create_index("ix_portfolio_observations_pair", "portfolio_observations", ["company_id", "field_id", "id"], if_not_exists=True)


def downgrade() -> None:
    for table in ("portfolio_observations", "holdings_revisions", "portfolio_events"):
        op.drop_table(table, if_exists=True)
