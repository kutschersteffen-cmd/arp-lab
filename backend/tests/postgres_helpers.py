"""Shared setup for the opt-in Postgres suites.

Every one of them points at the same scratch database, and several assert
on *unfiltered* queries -- "total market value by sector across all
portfolios" is exactly the question the relational backend exists to
answer, so narrowing those assertions to the rows one test happens to have
written would stop testing the thing. That makes an empty starting state
part of each test's setup, not just polite cleanup: one row left behind by
another suite (or by a developer's manual `arp` command against the same
scratch database) silently changes a total.

So `reset_postgres_tables` is called before *and* after each such test.
Truncating rather than dropping keeps the schema (and its Alembic revision)
intact, which is what the tests are running against.
"""

from __future__ import annotations

from contextlib import contextmanager


def reset_postgres_tables(dsn: str) -> None:
    """Empties every table the models define in one TRUNCATE, leaving the
    schema in place. `alembic_version` is not a model table, so it stays."""
    from sqlalchemy import inspect, text

    import arp.db.models  # noqa: F401  (register every table on Base)
    from arp.db.postgres import get_engine
    from arp.db.postgres_models import Base

    engine = get_engine(dsn)
    with engine.begin() as conn:
        existing = set(inspect(conn).get_table_names())
        names = [t.name for t in Base.metadata.sorted_tables if t.name in existing]
        if names:
            conn.execute(text(f"TRUNCATE {', '.join(names)} RESTART IDENTITY CASCADE"))


def pg_dsn() -> str:
    """The test database DSN, for helpers that build a RunStore outside a test's signature.
    Set by the `pg` fixture, which the calling test must use."""
    import os

    return os.environ["ARP_POSTGRES_DSN"]


def replace_results(store, run_id: str, rows: list[dict]) -> None:
    """Overwrites a run's result rows -- what tests that edited results.jsonl by hand now do."""
    from sqlalchemy import delete

    from arp.db.models import RunResult
    from arp.db.session import transaction

    with transaction(store.dsn) as s:
        s.execute(delete(RunResult).where(RunResult.run_id == run_id))
    for row in rows:
        store.append_result(run_id, row)


def edit_results(store, run_id: str, old: str, new: str, count: int = -1) -> None:
    """`str.replace` over a run's result rows as JSON text -- the old results.jsonl hand edit."""
    import json

    replace_results(store, run_id, json.loads(json.dumps(store.read_results(run_id)).replace(old, new, count)))


def forget_companies(store, run_id: str) -> None:
    """A run as if save_companies never ran (runs from before stored inputs)."""
    from sqlalchemy import delete, update

    from arp.db.models import Run, RunCompany
    from arp.db.session import transaction

    with transaction(store.dsn) as s:
        s.execute(delete(RunCompany).where(RunCompany.run_id == run_id))
        s.execute(update(Run).where(Run.run_id == run_id).values(companies_saved_at=None))


def leave_stewardiq_voice(dsn: str) -> None:
    """stewardiq-voice-schema-design D2: `0004_stewardiq_voice` is not idempotent, so a test that stamps an earlier
    revision on the shared database and upgrades again first steps back to `0005_transition_workbench`. Later
    revisions' downgrades drop tables, so such a test ends with `rebuild_database`. A no-op at any revision before
    0004."""
    from alembic import command
    from alembic.script import ScriptDirectory

    from arp.db.migrations import alembic_config, current_revision

    cfg = alembic_config(dsn)
    at_or_after_0004 = {r.revision for r in ScriptDirectory.from_config(cfg).iterate_revisions("heads", "0004_stewardiq_voice")}
    if current_revision(dsn) in at_or_after_0004:
        command.downgrade(cfg, "0005_transition_workbench")


def rebuild_database(dsn: str) -> None:
    """Drops the test database, creates it again and runs `upgrade_head`: what a test that downgraded or re-stamped
    the shared database ends with, so the tests that follow find every table."""
    from sqlalchemy import create_engine, make_url, pool, text

    from arp.db.migrations import upgrade_head

    url = make_url(dsn)
    admin = create_engine(url.set(database="postgres"), poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    finally:
        admin.dispose()
    upgrade_head(dsn)


@contextmanager
def fresh_database(dsn: str, *, template: str | None = None):
    """Yields the DSN of a new database on the same server (empty, or a copy of the database named `template`),
    dropped again afterwards: for tests that must not touch the shared one."""
    import uuid

    from sqlalchemy import create_engine, make_url, pool, text

    from arp.db.engine import get_engine

    name = f"arp_t_{uuid.uuid4().hex[:10]}"
    admin = create_engine(dsn, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    fresh = make_url(dsn).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}" + (f" TEMPLATE {template}" if template else "")))
    try:
        yield fresh
    finally:
        get_engine(fresh).dispose()
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()
