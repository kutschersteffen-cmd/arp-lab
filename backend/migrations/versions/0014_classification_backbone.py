"""classification-backbone slice 1: backbone_codes and backbone_links.

Spec: docs/superpowers/specs/2026-12-06-classification-backbone.md. Idempotent (also as offline SQL): a table that
exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0014_classification_backbone
Revises: 0011_document_index
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_classification_backbone"
down_revision: str | Sequence[str] | None = "0011_document_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMES = "'NACE2.1', 'CPA2.1', 'HS2022', 'CN2026', 'EXIOBASE3'"
_KINDS = "'corresponds', 'refines'"


def upgrade() -> None:
    op.create_table(
        "backbone_codes",
        sa.Column("scheme", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=False),
        sa.Column("parent_code", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("scheme", "code"),
        sa.CheckConstraint(f"scheme IN ({_SCHEMES})", name="ck_backbone_codes_scheme"),
        if_not_exists=True)
    op.create_table(
        "backbone_links",
        sa.Column("from_scheme", sa.Text(), nullable=False),
        sa.Column("from_code", sa.Text(), nullable=False),
        sa.Column("to_scheme", sa.Text(), nullable=False),
        sa.Column("to_code", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("from_scheme", "from_code", "to_scheme", "to_code"),
        sa.ForeignKeyConstraint(["from_scheme", "from_code"], ["backbone_codes.scheme", "backbone_codes.code"]),
        sa.ForeignKeyConstraint(["to_scheme", "to_code"], ["backbone_codes.scheme", "backbone_codes.code"]),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_backbone_links_kind"),
        if_not_exists=True)


def downgrade() -> None:
    for table in ("backbone_links", "backbone_codes"):
        op.drop_table(table, if_exists=True)
