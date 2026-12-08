"""company-data-model slice 1: company_classifications and company_relations.

Spec: docs/superpowers/specs/2026-12-05-company-data-model.md. Idempotent (also as offline SQL): a table that
exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0009_company_class_relations
Revises: 0008_theme_graph
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_company_class_relations"
down_revision: str | Sequence[str] | None = "0008_theme_graph"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMES = "'NACE2', 'NACE2.1', 'ISIC4', 'ISIC5', 'NAICS2022', 'SIC', 'GICS', 'HS2022', 'CPA2.1'"
_BASES = "'reported', 'mapped', 'inferred'"
_KINDS = "'parent_of', 'supplier_of', 'ppa_supplier_of'"
_SHARE = "share_pct > 0 AND share_pct <= 100"


def upgrade() -> None:
    op.create_table(
        "company_classifications",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("scheme", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("share_pct", sa.Numeric(), nullable=True),
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.Date(), server_default=sa.func.current_date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.CheckConstraint(f"scheme IN ({_SCHEMES})", name="ck_company_classifications_scheme"),
        sa.CheckConstraint(f"basis IN ({_BASES})", name="ck_company_classifications_basis"),
        sa.CheckConstraint(_SHARE, name="ck_company_classifications_share"),
        if_not_exists=True)
    op.create_index("uq_company_classifications_current", "company_classifications", ["company_id", "scheme", "code"],
                    unique=True, postgresql_where=sa.text("valid_to IS NULL"), if_not_exists=True)
    op.create_table(
        "company_relations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("object_id", sa.Uuid(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("share_pct", sa.Numeric(), nullable=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("source_doc", sa.Text(), nullable=True),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("grounded", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("published_at", sa.Date(), nullable=False),
        sa.CheckConstraint("subject_id <> object_id", name="ck_company_relations_distinct"),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_company_relations_kind"),
        sa.CheckConstraint(_SHARE, name="ck_company_relations_share"),
        sa.UniqueConstraint("subject_id", "object_id", "kind", "effective_date", "published_at",
                            name="uq_company_relations_version"),
        if_not_exists=True)


def downgrade() -> None:
    for table in ("company_relations", "company_classifications"):
        op.drop_table(table, if_exists=True)
