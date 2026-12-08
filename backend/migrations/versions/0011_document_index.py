"""central-evidence-pipeline slice 2: document_sections, document_chunks (full-text column + GIN index), section_hits.

Spec: docs/superpowers/specs/2026-12-05-central-evidence-pipeline.md. Idempotent (also as offline SQL): a table or
index that exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0011_document_index
Revises: 0009_company_class_relations
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR

revision: str = "0011_document_index"
down_revision: str | Sequence[str] | None = "0009_company_class_relations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "document_sections",
        sa.Column("section_id", sa.String(), nullable=False),
        sa.Column("content_key", sa.String(), nullable=False),
        sa.Column("parser_version", sa.String(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("heading", sa.Text(), nullable=False),
        sa.Column("heading_path", JSONB(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=False),
        sa.Column("page_end", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("section_id"),
        sa.UniqueConstraint("content_key", "parser_version", "ordinal", name="uq_document_sections_ordinal"),
        sa.CheckConstraint("kind IN ('text', 'table')", name="ck_document_sections_kind"),
        if_not_exists=True)
    op.create_table(
        "document_chunks",
        sa.Column("chunk_id", sa.String(), nullable=False),
        sa.Column("doc_id", sa.String(), nullable=False),
        sa.Column("company_id", sa.String(), nullable=False),
        sa.Column("doc_type", sa.String(), nullable=False),
        sa.Column("content_key", sa.String(), nullable=False),
        sa.Column("parser_version", sa.String(), nullable=False),
        sa.Column("chunker_version", sa.String(), nullable=False),
        sa.Column("section_id", sa.String(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("tsv", TSVECTOR(), sa.Computed("to_tsvector('simple', text)", persisted=True)),
        sa.PrimaryKeyConstraint("chunk_id"),
        sa.ForeignKeyConstraint(["section_id"], ["document_sections.section_id"]),
        if_not_exists=True)
    op.create_index("ix_document_chunks_tsv", "document_chunks", ["tsv"], postgresql_using="gin", if_not_exists=True)
    op.create_index("ix_document_chunks_doc", "document_chunks", ["doc_id", "parser_version", "chunker_version"],
                    if_not_exists=True)
    op.create_index("ix_document_chunks_company", "document_chunks", ["company_id"], if_not_exists=True)
    op.create_index("ix_document_chunks_section", "document_chunks", ["section_id"], if_not_exists=True)
    op.create_table(
        "section_hits",
        sa.Column("hit_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("field_id", sa.String(), nullable=False),
        sa.Column("doc_type", sa.String(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("doc_id", sa.String(), nullable=False),
        sa.Column("section_id", sa.String(), nullable=False),
        sa.Column("observation_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("hit_id"),
        if_not_exists=True)
    op.create_index("ix_section_hits_field", "section_hits", ["field_id", "doc_type", "role"], if_not_exists=True)


def downgrade() -> None:
    for table in ("section_hits", "document_chunks", "document_sections"):
        op.drop_table(table, if_exists=True)
