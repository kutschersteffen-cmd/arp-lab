"""Baseline Postgres schema: the frozen SQL file next to this one.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-11-27
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from alembic import context, op

revision: str = "0001_baseline"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL = Path(__file__).with_suffix(".sql")
_REFUSAL = (
    "0001_baseline: this database already has ARP tables but no Alembic revision. "
    "Build a fresh database with `arp db init-postgres`, or run `arp db stamp-head` if it already has the "
    "current schema."
)


def upgrade() -> None:
    sql = _SQL.read_text(encoding="utf-8")
    if context.is_offline_mode():
        op.execute(sql)
        return
    bind = op.get_bind()
    if bind.exec_driver_sql("SELECT to_regclass('public.runs') IS NOT NULL").scalar():
        raise RuntimeError(_REFUSAL)
    bind.exec_driver_sql(sql)


def downgrade() -> None:
    raise NotImplementedError("Cannot downgrade past 0001_baseline; drop the database explicitly if resetting.")
