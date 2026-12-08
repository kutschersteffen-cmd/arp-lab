"""postgres-only-state slice 5: one schema path. Alembic builds the schema (revision 0001 is the frozen SQL file next
to it), `arp db check-postgres` and the startup check compare a database with the ORM and the Alembic head, and the
StewardIQ voice tables of 0004 are on the ORM.

Every test builds its own databases on the test server, so the shared test database stays as it is. Skipped without
ARP_TEST_POSTGRES_DSN."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, make_url, pool, text
from typer.testing import CliRunner

from arp.cli import app
from arp.config import get_settings
from arp.db.migrations import head_revision
from tests.postgres_helpers import fresh_database

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
VERSIONS = "backend/migrations/versions/"
CURRENT = "Current -- the database is at the Alembic head and has every table and column the models define."
REFUSAL = (
    "0001_baseline: this database already has ARP tables but no Alembic revision. "
    "Build a fresh database with `arp db init-postgres`, or run `arp db stamp-head` if it already has the "
    "current schema."
)


@pytest.fixture(scope="module")
def template_db():
    """The DSN of a database after `arp db upgrade`, used as the template of every database a test mangles."""
    from arp.db.migrations import upgrade_head

    with fresh_database(DSN) as dsn:
        upgrade_head(dsn)
        yield dsn


@pytest.fixture
def db(template_db):
    with fresh_database(DSN, template=make_url(template_db).database) as dsn:
        yield dsn


def _run(monkeypatch, dsn: str, *args: str):
    monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
    monkeypatch.delenv("ARP_SKIP_CUTOVER_CHECK", raising=False)
    get_settings.cache_clear()
    try:
        return CliRunner().invoke(app, list(args))
    finally:
        get_settings.cache_clear()


def _exec(dsn: str, sql: str) -> None:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text(sql))
    engine.dispose()


def _tables(dsn: str) -> list[str]:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        return sorted(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def _query(dsn: str, sql: str) -> list[tuple]:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        with engine.connect() as conn:
            return [tuple(r) for r in conn.execute(text(sql))]
    finally:
        engine.dispose()


# ---- AC-25, AC-25b: the schema after `arp db upgrade` is the one main built -------------------------------------


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)


def _dump(dsn: str, out: Path) -> None:
    url = make_url(dsn)
    env = {**os.environ, "PGPASSWORD": url.password or ""}
    cmd = ["pg_dump", "-h", url.host or "localhost", "-p", str(url.port or 5432), "-U", url.username, "-d", url.database,
           "--schema-only", "--no-owner", "--no-privileges", "--exclude-table=public.schema_migrations"]
    text_out = subprocess.run(cmd, env=env, capture_output=True, text=True, check=True).stdout
    out.write_text("".join(ln for ln in text_out.splitlines(keepends=True) if not ln.startswith(("\\restrict", "\\unrestrict"))))


def test_ac_25_the_schema_equals_the_one_of_the_merge_base(tmp_path, template_db):
    if not shutil.which("pg_dump"):
        pytest.skip("pg_dump not installed")
    base = _git("merge-base", "HEAD", "origin/main")
    if base.returncode != 0:
        pytest.skip("origin/main is not fetched")
    old_src = tmp_path / "old"
    old_src.mkdir()
    archive = subprocess.run(["git", "archive", base.stdout.strip(), "backend"], cwd=REPO, capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(old_src)], input=archive.stdout, check=True)
    with fresh_database(DSN) as old_dsn:
        env = {**os.environ, "PYTHONPATH": str(old_src / "backend"), "ARP_POSTGRES_DSN": old_dsn}
        subprocess.run([sys.executable, "-m", "arp", "db", "upgrade"], cwd=old_src / "backend", env=env, check=True,
                       capture_output=True)
        # then this branch's revisions on top, so a PR that adds one compares upgraded with fresh, not with the old head
        env = {**os.environ, "PYTHONPATH": str(BACKEND), "ARP_POSTGRES_DSN": old_dsn}
        subprocess.run([sys.executable, "-m", "arp", "db", "upgrade"], cwd=BACKEND, env=env, check=True, capture_output=True)
        _dump(old_dsn, tmp_path / "old.sql")
        _dump(template_db, tmp_path / "new.sql")
        diff = subprocess.run(["diff", str(tmp_path / "old.sql"), str(tmp_path / "new.sql")], capture_output=True, text=True)
        assert diff.returncode == 0, diff.stdout[:2000]
        for sql in ("SELECT programme_id, label FROM stw_programmes ORDER BY 1",  # AC-25b
                    "SELECT count(*) FROM fields", "SELECT count(*) FROM field_definitions",
                    "SELECT count(*) FROM data_schemas", "SELECT count(*) FROM data_schema_fields"):
            assert _query(old_dsn, sql) == _query(template_db, sql), sql


# ---- AC-27 .. AC-29b: check-postgres and the startup check ------------------------------------------------------


def test_check_postgres_is_current_on_an_upgraded_database(db, monkeypatch):
    result = _run(monkeypatch, db, "db", "check-postgres")
    assert result.exit_code == 0, result.output
    lines = result.stdout.splitlines()
    assert lines[1:5] == ["  pgvector extension: present", f"  alembic revision: {head_revision()} (head {head_revision()})",
                          "  missing tables: none", "  missing columns: none"]
    assert lines[-1] == CURRENT


def test_ac_27_a_dropped_column_is_reported(db, monkeypatch):
    _exec(db, "ALTER TABLE runs DROP COLUMN status")
    result = _run(monkeypatch, db, "db", "check-postgres")
    assert result.exit_code == 1
    assert "  missing columns: runs.status" in result.stdout.splitlines()
    assert "NOT current -- run `arp db init-postgres` to apply what's missing." in result.stderr


def test_ac_27b_a_missing_table_is_reported(db, monkeypatch):
    _exec(db, "DROP TABLE app_documents CASCADE")
    result = _run(monkeypatch, db, "db", "check-postgres")
    assert result.exit_code == 1
    assert "  missing tables: app_documents" in result.stdout.splitlines()


def test_ac_27c_drift_is_reported_but_not_acted_on(db, monkeypatch):
    _exec(db, "ALTER TABLE runs ADD COLUMN stray_note text")
    _exec(db, "ALTER TABLE runs ALTER COLUMN status DROP NOT NULL")
    result = _run(monkeypatch, db, "db", "check-postgres")
    drift = [ln for ln in result.stdout.splitlines() if ln.startswith("  drift: ")]
    assert "  drift: runs.stray_note exists in the database but not in the models" in drift
    assert "  drift: runs.status is nullable in the database, NOT NULL in the model" in drift
    assert _query(db, "SELECT 1 FROM information_schema.columns WHERE table_name = 'runs' AND column_name = 'stray_note'")


def test_ac_28_a_revision_behind_the_head_is_reported(db, monkeypatch):
    _exec(db, "UPDATE alembic_version SET version_num = '0014_classification_backbone'")
    result = _run(monkeypatch, db, "db", "check-postgres")
    assert result.exit_code == 1
    assert f"  alembic revision: 0014_classification_backbone (head {head_revision()})" in result.stdout.splitlines()


def test_ac_28b_a_missing_alembic_version_table_reads_as_none(db, monkeypatch):
    _exec(db, "DROP TABLE alembic_version")
    result = _run(monkeypatch, db, "db", "check-postgres")
    assert result.exit_code == 1
    assert f"  alembic revision: none (head {head_revision()})" in result.stdout.splitlines()


def test_ac_29_startup_refuses_a_missing_column(db, monkeypatch):
    _exec(db, "ALTER TABLE runs DROP COLUMN status")
    result = _run(monkeypatch, db, "runs", "list")
    head = head_revision()
    assert result.exit_code != 0
    assert result.stderr.strip() == (
        f"Not cut over to Postgres: the database schema is not current (alembic revision: {head} (head {head}), "
        "missing tables: none, missing columns: runs.status). Run `arp db init-postgres` (docs/INSTALLATION.md); "
        "set ARP_SKIP_CUTOVER_CHECK=1 to start anyway."
    )


def test_ac_29b_startup_accepts_a_revision_behind_the_head(db, monkeypatch):
    _exec(db, "UPDATE alembic_version SET version_num = '0014_classification_backbone'")
    result = _run(monkeypatch, db, "runs", "list")
    assert "Not cut over" not in result.output + result.stderr


# ---- AC-30, AC-30b: revision 0001 refuses a database that has tables but no revision ----------------------------


def test_ac_30_a_database_with_tables_and_no_revision_is_refused(monkeypatch):
    with fresh_database(DSN) as dsn:
        _exec(dsn, "CREATE TABLE runs (run_id text PRIMARY KEY)")
        before = _tables(dsn)
        result = _run(monkeypatch, dsn, "db", "upgrade")
        assert result.exit_code != 0
        assert REFUSAL in result.stderr
        assert _tables(dsn) == before  # AC-30b


# ---- AC-31: init-postgres on a new database ---------------------------------------------------------------------


def test_ac_31_init_postgres_builds_a_new_database(monkeypatch):
    with fresh_database(DSN) as dsn:
        result = _run(monkeypatch, dsn, "db", "init-postgres")
        assert result.exit_code == 0, result.output
        assert result.stdout.splitlines()[-1] == f"  Alembic revision: {head_revision()}"
        assert result.stdout.splitlines()[0].startswith("Postgres schema ready at ")


# ---- AC-32 .. AC-34c: the ORM declares what 0004 creates ---------------------------------------------------------

STW_TABLES = {
    "stw_programmes", "stw_objective_library", "stw_programme_expectations", "stw_programme_assessments",
    "stw_sector_material_risks", "stw_evidence_assessments", "stw_validation_events", "stw_objective_vote_links",
    "stw_selection_reviews", "stw_programme_lifecycle_events", "stw_client_exceptions", "stw_report_runs",
}


def test_ac_32_postgres_schema_module_is_gone():
    out = subprocess.run([sys.executable, "-c", "import arp.db.postgres_schema"], cwd=BACKEND, capture_output=True, text=True)
    assert out.returncode != 0 and "ModuleNotFoundError" in out.stderr


def test_ac_33_the_voice_tables_are_on_the_orm():
    import arp.db.models  # noqa: F401
    from arp.db.postgres_models import Base

    assert set(Base.metadata.tables) >= STW_TABLES


def test_ac_34_no_stw_or_vote_drift(db, monkeypatch):
    result = _run(monkeypatch, db, "db", "check-postgres")
    assert [ln for ln in result.stdout.splitlines() if ln.startswith(("  drift: stw_", "  drift: vote_"))] == []  # AC-34c


def test_ac_34d_the_orm_leaves_database_defaults_to_the_database(db):
    from sqlalchemy.orm import Session

    import arp.db.models  # noqa: F401
    from arp.db.postgres_models import StwProgrammeModel  # noqa: F401  (the ORM class of stw_programmes)

    engine = create_engine(db, poolclass=pool.NullPool)
    try:
        with Session(engine) as session:
            session.add(StwProgrammeModel(programme_id="p1", label="Programme"))
            session.commit()
    finally:
        engine.dispose()
    assert _query(db, "SELECT active, built_in FROM stw_programmes WHERE programme_id = 'p1'") == [(True, False)]


def test_ac_34b_the_orm_matches_the_voice_tables(db):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    import arp.db.models  # noqa: F401
    from arp.db.postgres_models import Base

    def flat(items):
        for item in items:
            if isinstance(item, list):
                yield from flat(item)
            else:
                yield item

    def table_of(entry):
        if entry[0] in {"add_column", "remove_column", "modify_type", "modify_nullable", "modify_default", "modify_comment"}:
            return entry[2]
        obj = entry[1]
        return getattr(getattr(obj, "table", None), "name", None) or getattr(obj, "name", None)

    engine = create_engine(db, poolclass=pool.NullPool)
    with engine.connect() as conn:
        diffs = list(flat(compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)))
    engine.dispose()
    assert [d for d in diffs if str(table_of(d)).startswith("stw_")] == []


# ---- AC-35: init-postgres still links legacy rows to their company -----------------------------------------------


def test_ac_35_init_postgres_rekeys_holdings(db, monkeypatch):
    from sqlalchemy import select

    from arp.db import models as m
    from arp.db.postgres_models import HoldingModel, SecurityModel
    from arp.db.session import transaction

    with transaction(db) as s:
        company = m.Company(name="C")
        s.add(company)
        s.flush()
        s.add(m.CompanyIdentifier(company_id=company.id, scheme="ISIN", value="XS0000000001"))
        s.add(SecurityModel(security_id="s1", isin="XS0000000001", name="S", asset_class="equity", currency="EUR"))
        s.flush()
        s.add(HoldingModel(portfolio_id="p", security_id="s1", as_of_date="2026-01-31", isin="XS0000000001"))
        company_id = company.id
    with transaction(db) as s:
        assert s.scalar(select(HoldingModel.company_id)) is None
    result = _run(monkeypatch, db, "db", "init-postgres")
    assert result.exit_code == 0, result.output
    with transaction(db) as s:
        assert s.scalar(select(HoldingModel.company_id)) == company_id


# ---- AC-36, AC-37 -----------------------------------------------------------------------------------------------


def test_ac_36_only_the_baseline_changed_among_the_revisions():
    base = _git("merge-base", "HEAD", "origin/main")
    if base.returncode != 0:
        pytest.skip("origin/main is not fetched")
    changed = _git("diff", "--name-only", f"{base.stdout.strip()}..HEAD", "--", VERSIONS).stdout.split()
    allowed = {
        VERSIONS + "0001_baseline.py",
        VERSIONS + "0001_baseline.sql",
        # One approved line: 0016 now creates model_calls itself (the old 0001 built it from the ORM), so the order of
        # its role CHECK list shows up in the AC-25 dump and was aligned with the ORM's.
        VERSIONS + "0016_run_trace.py",
    }
    assert set(changed) <= allowed | _new_revisions(base.stdout.strip())


def _new_revisions(base: str) -> set[str]:
    """Revision files a later PR adds (A in the diff), which this row does not count."""
    return set(_git("diff", "--name-only", "--diff-filter=A", f"{base}..HEAD", "--", VERSIONS).stdout.split())


def test_ac_37_current_prints_the_head(db, monkeypatch):
    result = _run(monkeypatch, db, "db", "current")
    assert result.exit_code == 0 and result.stdout.strip() == head_revision()
