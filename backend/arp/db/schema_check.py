"""Read-only comparison of a database with the ORM and the Alembic head: `arp db check-postgres` and the
startup check (`arp.db.session.require_cutover`). Changes nothing, so it is safe to point at production."""

from __future__ import annotations

from typing import TYPE_CHECKING

from arp.db.company_rekey import unmatched_company_rows
from arp.db.engine import get_engine
from arp.db.migrations import head_revision

if TYPE_CHECKING:
    from sqlalchemy import Connection


def _models():
    import arp.db.models  # noqa: F401  (registers the company-foundation tables on Base)
    from arp.db.postgres_models import Base

    return sorted(Base.metadata.sorted_tables, key=lambda t: t.name)


def _compare(conn: Connection) -> tuple[list[str], list[str], list[str]]:
    """(missing tables, missing "table.column" strings, drift notes): what the models define and the database
    lacks, plus differences nothing here acts on (a column the models no longer define, a nullability mismatch)."""
    from sqlalchemy import inspect

    inspector = inspect(conn)
    existing = set(inspector.get_table_names())
    tables: list[str] = []
    columns: list[str] = []
    drift: list[str] = []
    for table in _models():
        if table.name not in existing:
            tables.append(table.name)
            continue
        db_columns = {col["name"]: col for col in inspector.get_columns(table.name)}
        for column in table.columns:
            db_column = db_columns.get(column.name)
            if db_column is None:
                columns.append(f"{table.name}.{column.name}")
            elif db_column["nullable"] and not column.nullable:
                drift.append(f"{table.name}.{column.name} is nullable in the database, NOT NULL in the model")
        for name in sorted(set(db_columns) - {c.name for c in table.columns}):
            drift.append(f"{table.name}.{name} exists in the database but not in the models")
    return tables, columns, drift


def _revision(conn: Connection) -> str | None:
    from alembic.runtime.migration import MigrationContext

    return MigrationContext.configure(conn).get_current_revision()


def schema_gaps(dsn: str) -> tuple[list[str], list[str], str | None, str]:
    """(missing tables, missing "table.column" strings, recorded Alembic revision, script head), as
    `schema_report` lists them, without its row scan."""
    with get_engine(dsn).connect() as conn:
        tables, columns, _ = _compare(conn)
        revision = _revision(conn)
    return tables, columns, revision, head_revision()


def schema_report(dsn: str) -> dict:
    """What this database has versus what the models and the Alembic head define. `current` is True when the
    pgvector extension is present, the revision is the head and no table or column is missing."""
    from sqlalchemy import text

    with get_engine(dsn).connect() as conn:
        tables, columns, drift = _compare(conn)
        has_vector = bool(conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).first())
        unmatched = unmatched_company_rows(conn) if "companies" not in tables else {}
        revision = _revision(conn)
    head = head_revision()
    return {
        "vector_extension": has_vector,
        "revision": revision,
        "head": head,
        "missing_tables": tables,
        "missing_columns": columns,
        "drift": drift,
        "unmatched_company_rows": unmatched,
        "current": has_vector and revision == head and not (tables or columns),
    }
