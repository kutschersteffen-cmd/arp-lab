"""stewardiq-slicing-design rule 9: the cross-slice guard rows AC-1 to AC-10 (AC-5 retired by postgres-only-state), one test each.

They hold for every StewardIQ slice PR. AC-6, AC-8 and AC-9 need ARP_TEST_POSTGRES_DSN and skip without it; each
creates its own database, so the shared test database is never left at the newest revision.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, make_url, pool, text
from typer.testing import CliRunner

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
needs_pg = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)


def _merge_base() -> str:
    """The PR's merge base with `main`, the point the guard rows compare against."""
    base = _git("merge-base", "HEAD", "origin/main")
    if base.returncode != 0:
        pytest.skip("origin/main is not fetched")
    return base.stdout.strip()


@pytest.fixture(scope="module")
def head_db():
    """An empty database on the test server after `alembic upgrade head`; dropped afterwards."""
    if not DSN:
        pytest.skip("ARP_TEST_POSTGRES_DSN not set")
    from arp.db.migrations import alembic_config

    name = f"arp_guard_{uuid.uuid4().hex[:10]}"
    admin = create_engine(DSN, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(DSN).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        command.upgrade(alembic_config(dsn), "head")
        yield dsn
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def _query(dsn: str, sql: str) -> list[tuple]:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        with engine.connect() as conn:
            return [tuple(r) for r in conn.execute(text(sql))]
    finally:
        engine.dispose()


def test_ac_1_arch_guard_strict():
    result = subprocess.run([sys.executable, ".github/scripts/arch_guard.py", "--strict"], cwd=REPO,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_ac_2_no_zen_engine():
    assert "zen-engine" not in (BACKEND / "pyproject.toml").read_text()


def test_ac_3_no_gorules():
    result = _git("grep", "-n", "-i", "gorules", "--", "backend/arp/*.py", "frontend/src/*.ts", "frontend/src/*.tsx",
                  "frontend/package.json", "frontend/package-lock.json")
    assert result.returncode == 1, result.stdout


def test_ac_4_no_npmrc():
    assert not (REPO / "frontend" / ".npmrc").exists()


@needs_pg
def test_ac_6_downgrade_and_upgrade_roundtrip(head_db, monkeypatch):
    from arp.cli.db import db_app
    from arp.config import get_settings
    from arp.db.migrations import alembic_config

    command.downgrade(alembic_config(head_db), "-1")
    command.upgrade(alembic_config(head_db), "head")
    monkeypatch.setenv("ARP_POSTGRES_DSN", head_db)
    get_settings.cache_clear()
    try:
        result = CliRunner().invoke(db_app, ["current"])
    finally:
        get_settings.cache_clear()
    newest = ScriptDirectory.from_config(alembic_config(head_db)).get_current_head()
    assert result.exit_code == 0, result.output
    assert result.output.strip() == newest


def _only_reexports(source: str) -> bool:
    body = ast.parse(source).body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]  # the module docstring
    def reexport(node: ast.stmt) -> bool:
        if isinstance(node, ast.Import | ast.ImportFrom):
            return True
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        return bool(targets) and all(isinstance(t, ast.Name) and t.id == "__all__" for t in targets)
    return all(reexport(node) for node in body)


def test_ac_7_no_new_shim_modules():
    base = _merge_base()
    added = _git("diff", "--name-only", "--diff-filter=A", base, "HEAD", "--", "backend/arp").stdout.split()
    shims = []
    for path in (p for p in added if p.endswith(".py")):
        source = (REPO / path).read_text()
        if path.endswith("__init__.py") and _only_reexports(source) and "import" not in source:
            continue  # an empty or docstring-only package marker
        if _only_reexports(source):
            shims.append(path)
    assert shims == []


@needs_pg
def test_ac_8_dropped_tables_absent(head_db):
    assert _query(head_db, "SELECT tablename FROM pg_tables WHERE tablename IN ('stw_case_programmes', 'stw_notes', "
                           "'stw_triggers', 'stw_tier_assignments', 'stw_escalation_changes', 'stw_policy_versions')") == []


@needs_pg
def test_ac_9_dropped_columns_absent(head_db):
    assert _query(head_db, "SELECT table_name, column_name FROM information_schema.columns "
                           "WHERE table_name LIKE 'stw\\_%' AND (column_name IN ('current_escalation_step', "
                           "'gorules_recommendation') OR column_name LIKE 'tier\\_%')") == []


def test_ac_10_stewardship_tables_count():
    out = subprocess.run([sys.executable, "-c", "from arp.db.postgres_models import STEWARDSHIP_TABLES; "
                                                "print(len(STEWARDSHIP_TABLES))"],
                         cwd=BACKEND, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "11"
