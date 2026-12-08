"""Spec postgres-only-state slice 3, demo package: the observations travel in the database dump (AC-62c) and a package
made before they moved is upgraded, then given the simulated observations (AC-62d). Needs pg_dump and psql."""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tarfile
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, pool, text
from sqlalchemy.engine import make_url

from arp.config import Settings
from arp.db.migrations import alembic_config, upgrade_head
from arp.schemas.portfolio import DataPointObservation

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import demo_pack  # noqa: E402

pytestmark = [
    pytest.mark.skipif(not os.environ.get("ARP_TEST_POSTGRES_DSN"), reason="ARP_TEST_POSTGRES_DSN not set"),
    pytest.mark.skipif(shutil.which("pg_dump") is None or shutil.which("psql") is None, reason="needs pg_dump and psql"),
]


@contextmanager
def _database(rev: str | None):
    """A new database, upgraded to `rev` (None: left empty); dropped afterwards."""
    dsn = os.environ["ARP_TEST_POSTGRES_DSN"]
    name = f"arp_pack_{uuid.uuid4().hex[:10]}"
    admin = create_engine(dsn, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    fresh = make_url(dsn).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        if rev:
            command.upgrade(alembic_config(fresh), rev)
        yield fresh
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def _settings(dsn: str, tmp: Path) -> Settings:
    return Settings(postgres_dsn=dsn, **{field: tmp / field for field in demo_pack.FOLDERS})


def _count(dsn: str) -> int:
    return int(demo_pack._psql(dsn, "select count(*) from portfolio_observations"))


def test_ac62c_export_keeps_the_observations_in_the_database_and_out_of_the_folders(tmp_path, monkeypatch):
    with _database(None) as dsn:
        upgrade_head(dsn)
        settings = _settings(dsn, tmp_path)
        monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
        from arp.storage.portfolio_store_factory import build_portfolio_store

        build_portfolio_store(settings).append_observation(
            DataPointObservation(company_id="c1", field_id="f1", field_name="f1", value=1.0, source="internal_api", observed_at="2026-01-01")
        )
        legacy = settings.portfolios_dir / "datapoints" / "c2"
        legacy.mkdir(parents=True)
        (legacy / "f1.jsonl").write_text(json.dumps({"company_id": "c2", "field_id": "f1", "field_name": "f1", "value": 2.0,
                                                    "source": "internal_api", "observed_at": "2026-01-01"}) + "\n")
        out = tmp_path / "pack.tar.gz"
        assert demo_pack.export(settings, out) == 0
        assert _count(dsn) == 1  # unchanged by the export (the marker was set, so the old file is not imported)
        with tarfile.open(out) as tar:
            names = tar.getnames()
        assert not any("datapoints" in n for n in names)
        assert (legacy / "f1.jsonl").exists()


def _old_pack(source_dsn: str, path: Path) -> None:
    """A package as made before the observations moved: a dump at the earlier revision, `simulated_observations` set."""
    sql = demo_pack.subprocess.run(["pg_dump", "--no-owner", "--no-privileges", "--format=plain", demo_pack._libpq(source_dsn)],
                                   capture_output=True, text=True, check=True).stdout
    manifest = {"alembic_revision": "0016_run_trace", "folders": {}, "simulated_observations": True, "documents_from_blobs": {}, "counts": {}}
    with tarfile.open(path, "w:gz") as tar:
        for name, data in (("db.sql", sql), ("manifest.json", json.dumps(manifest))):
            raw = data.encode()
            info = tarfile.TarInfo(f"demo-pack/{name}")
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))


def test_ac62d_an_old_package_is_upgraded_then_gets_the_simulated_observations(tmp_path, monkeypatch):
    with _database("0016_run_trace") as source, _database(None) as target:
        _old_pack(source, tmp_path / "old.tar.gz")
        monkeypatch.setenv("ARP_POSTGRES_DSN", target)
        settings = _settings(target, tmp_path)
        assert demo_pack.import_pack(settings, tmp_path / "old.tar.gz") == 0
        assert demo_pack._psql(target, "select version_num from alembic_version") == "0018_section_hits_observation"
        written = _count(target)
        assert written > 0
        assert demo_pack._write_simulated(settings) == 0  # a re-import adds no duplicate rows
        assert _count(target) == written
