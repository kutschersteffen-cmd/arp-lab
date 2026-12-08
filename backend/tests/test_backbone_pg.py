"""classification-backbone slice 1 on Postgres: the migration (AC-1), the sign-in (AC-28), and `show` / the API reading
rows the import wrote. The counts of the real files are the holdout rows' job."""

from __future__ import annotations

import os
import uuid
from contextlib import contextmanager

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, make_url, pool, text
from typer.testing import CliRunner

from arp.api.auth import authorize, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.cli import app as cli_app
from arp.config import get_settings
from arp.db import models as m
from arp.db.migrations import alembic_config, current_revision
from arp.db.session import transaction


@contextmanager
def _database_at(rev: str):
    """A new, empty database upgraded to `rev`; dropped afterwards."""
    dsn = os.environ["ARP_TEST_POSTGRES_DSN"]
    name = f"arp_backbone_{uuid.uuid4().hex[:10]}"
    admin = create_engine(dsn, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    fresh = make_url(dsn).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        command.upgrade(alembic_config(fresh), rev)
        yield fresh
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


HEAD_REV = "0018_section_hits_observation"  # upgrade runs to the head, which is later than the backbone revision


def test_ac1_upgrading_twice_reaches_the_backbone_revision_and_creates_both_tables(monkeypatch):
    with _database_at("0011_document_index") as dsn:
        monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
        get_settings.cache_clear()
        try:
            runner = CliRunner()
            for _ in range(2):
                assert runner.invoke(cli_app, ["db", "upgrade"]).exit_code == 0
            current = runner.invoke(cli_app, ["db", "current"])
            assert current.exit_code == 0
            assert current.output.strip() == HEAD_REV
        finally:
            get_settings.cache_clear()
        assert current_revision(dsn) == HEAD_REV
        engine = create_engine(dsn, poolclass=pool.NullPool)
        try:
            assert {"backbone_codes", "backbone_links"} <= set(inspect(engine).get_table_names())
        finally:
            engine.dispose()


def test_ac28_the_backbone_needs_a_logged_in_user(pg):
    local = get_settings().model_copy(update={"auth_mode": "local"})  # dev mode signs loopback requests in
    app.dependency_overrides.pop(authorize)
    app.dependency_overrides.pop(current_user)
    app.dependency_overrides[settings_dep] = lambda: local
    try:
        assert TestClient(app).get("/api/backbone/NACE2.1/26.30").status_code == 401
    finally:
        app.dependency_overrides.pop(settings_dep)


@pytest.fixture
def two_linked_codes(pg):
    with transaction() as session:
        session.add_all([
            m.BackboneCode(scheme="NACE2.1", code="26.3", label="Communication", level=3, parent_code=None, source="s"),
            m.BackboneCode(scheme="NACE2.1", code="26.30", label="Communication equipment", level=4, parent_code="26.3", source="s"),
            m.BackboneCode(scheme="CPA2.1", code="26.30", label="Communication products", level=4, parent_code=None, source="s"),
            m.BackboneCode(scheme="EXIOBASE3", code="Radio / TV (32)", label="Radio / TV (32)", level=1, parent_code=None, source="s"),
        ])
        session.flush()
        session.add_all([
            m.BackboneLink(from_scheme="CPA2.1", from_code="26.30", to_scheme="NACE2.1", to_code="26.30", kind="corresponds", source="s"),
            m.BackboneLink(from_scheme="EXIOBASE3", from_code="Radio / TV (32)", to_scheme="NACE2.1", to_code="26.30", kind="corresponds", source="s"),
        ])
    return pg


def test_show_and_the_api_list_parent_children_and_links_from_both_ends(two_linked_codes):
    shown = CliRunner().invoke(cli_app, ["backbone", "show", "NACE2.1", "26.30"])
    assert shown.exit_code == 0
    assert shown.output.splitlines() == [
        "NACE2.1 26.30 Communication equipment",
        "parent: 26.3 Communication",
        "children: 0",
        "link: corresponds CPA2.1 26.30 Communication products",
        "link: corresponds EXIOBASE3 Radio / TV (32) Radio / TV (32)",
    ]
    client = TestClient(app)
    body = client.get("/api/backbone/NACE2.1/26.3").json()
    assert body["children"] == [{"code": "26.30", "label": "Communication equipment"}]
    assert body["parent"] is None
    assert client.get("/api/backbone/EXIOBASE3/Radio%20%2F%20TV%20%2832%29").json()["code"] == "Radio / TV (32)"
    assert client.get("/api/backbone/NACE2.1/99.99").json() == {"detail": "unknown code"}


def test_show_of_an_unknown_code_says_so_and_exits_1(two_linked_codes):
    result = CliRunner().invoke(cli_app, ["backbone", "show", "ISIC4", "2630"])
    assert (result.exit_code, result.output.strip()) == (1, "unknown code ISIC4 2630")


def test_import_with_a_missing_file_names_it_exits_2_and_keeps_the_stored_rows(two_linked_codes, tmp_path):
    result = CliRunner().invoke(cli_app, ["backbone", "import", "--from", str(tmp_path)])
    assert (result.exit_code, result.output.strip()) == (2, "missing file: 01-nace-2.1/nace2.1.ttl")
    with transaction() as session:
        assert session.query(m.BackboneCode).count() == 4
