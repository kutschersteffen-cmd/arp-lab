"""central-evidence-pipeline follow-up: index section_hits by observation.

learn_sections (arp/db/section_hits.py) reads the sections already recorded for one observation on every accepted
fact; without this index that is a full scan of section_hits. Idempotent (also as offline SQL). Imports nothing from
`arp`, so later model changes cannot change this revision.

Revision ID: 0018_section_hits_observation
Revises: 0017_portfolio_records
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0018_section_hits_observation"
down_revision: str | Sequence[str] | None = "0017_portfolio_records"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_section_hits_observation", "section_hits", ["observation_id", "section_id"], if_not_exists=True)


def downgrade() -> None:
    op.drop_index("ix_section_hits_observation", table_name="section_hits", if_exists=True)
