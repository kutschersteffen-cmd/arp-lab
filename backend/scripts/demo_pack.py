"""The demo data package: one file holding a prepared ARP database and the folders its runs point to.

    python scripts/demo_pack.py export --out demo-pack.tar.gz     # where the demo was prepared
    python scripts/demo_pack.py import demo-pack.tar.gz           # in the target workspace, on an empty database

`export --pyodide FILE` also packs a Pyodide tarball; `import` then puts it in ${ARP_LAUNCH_HOME:-~/.arp}/pyodide/,
where scripts/launch_jupyter.sh looks for one when ARP_PYODIDE_SOURCE is unset.

Run from backend/. `import` needs `psql` on PATH and an empty database at ARP_POSTGRES_DSN (only extensions in it);
it restores the dump, moves every folder to the target's configured location (ARP_RUNS_DIR, ARP_DOCUMENTS_DIR, ...),
rewrites the stored paths to match, runs `arp db upgrade` and prints one `ok|FAIL <check>` line per check.
Exit 1 if any check failed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from arp.config import Settings, get_settings

# Settings fields whose folders a prepared demo writes to (the caches are left out; document_store holds parsed text,
# so the target does not have to parse the reports again)
FOLDERS = (
    "runs_dir", "documents_dir", "xbrl_dir", "publish_state_dir", "blob_store_dir", "review_quality_dir",
    "review_analytics_dir", "value_chain_recipes_dir", "reports_dir", "report_images_dir", "report_templates_dir",
    "stewardship_streams_dir", "document_store_dir", "taxonomies_dir", "scorecards_dir", "schema_registry_dir",
    "portfolios_dir",
)
TEXT_SUFFIXES = {".json", ".jsonl", ".csv", ".md", ".txt", ".yaml", ".yml"}
# `arp showcase load` writes the observations from this dataset; a package made before they moved into the database
# (`simulated_observations`) has them left out, and the import writes them again
SIMULATED_DATASET = Path(__file__).resolve().parents[2] / "data" / "simulated" / "esg_simulated.csv"
# The observation files of the old portfolio store: the database holds them now, so a package leaves them out
OBSERVATION_FILES = ("datapoints", "observations_latest.json")
# Tables the checks count; a demo needs rows in each
COUNTS = ("companies", "runs", "run_results", "review_items", "review_decisions", "documents")


def _libpq(dsn: str) -> str:
    return dsn.replace("postgresql+psycopg://", "postgresql://", 1)


def _psql(dsn: str, sql: str) -> str:
    done = subprocess.run(["psql", _libpq(dsn), "-Atqc", sql], capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(done.stderr.strip())
    return done.stdout.strip()


def _write_simulated(settings: Settings) -> int:
    """The simulated observations of `arp showcase load` (climate and score values); one already stored is skipped."""
    from arp.showcase.load import _esg, _scores
    from arp.storage.portfolio_store_factory import build_portfolio_store

    store = build_portfolio_store(settings)
    with SIMULATED_DATASET.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return _esg(store, rows, SIMULATED_DATASET) + _scores(store, rows, SIMULATED_DATASET)


def _leave_out_blob_copies(pack: Path) -> dict[str, str]:
    """Report files that the blob store holds too (same sha256) are packed once; returns path -> sha256."""
    docs, blobs = pack / "folders" / "documents_dir", pack / "folders" / "blob_store_dir"
    copies = {}
    for f in sorted(docs.rglob("*")) if docs.is_dir() else []:
        if f.is_file():
            sha = hashlib.sha256(f.read_bytes()).hexdigest()
            if (blobs / sha[:2] / sha).is_file():
                copies[str(f.relative_to(docs))] = sha
                f.unlink()
    return copies


def export(settings: Settings, out: Path, pyodide: Path | None = None) -> int:
    dsn = settings.postgres_dsn
    if pyodide is not None and not pyodide.is_file():
        print(f"FAIL pyodide: {pyodide} is not a file")
        return 1
    from arp.storage.portfolio_store_factory import build_portfolio_store

    build_portfolio_store(settings).import_files()  # old portfolio files into the database first: the dump carries them
    with tempfile.TemporaryDirectory() as tmp:
        pack = Path(tmp) / "demo-pack"
        (pack / "folders").mkdir(parents=True)
        if pyodide is not None:
            (pack / "pyodide").mkdir()
            shutil.copy2(pyodide, pack / "pyodide" / pyodide.name)
        dump = subprocess.run(["pg_dump", "--no-owner", "--no-privileges", "--format=plain", _libpq(dsn)],
                              capture_output=True, text=True)
        if dump.returncode:
            print(f"FAIL pg_dump: {dump.stderr.strip()}")
            return 1
        (pack / "db.sql").write_text(dump.stdout, encoding="utf-8")
        folders = {}
        for field in FOLDERS:
            src = Path(getattr(settings, field)).resolve()
            if src.is_dir() and any(src.iterdir()):
                skip = shutil.ignore_patterns(*OBSERVATION_FILES) if field == "portfolios_dir" else None
                shutil.copytree(src, pack / "folders" / field, ignore=skip)
                folders[field] = str(src)
        blob_copies = _leave_out_blob_copies(pack)
        manifest = {
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "alembic_revision": _psql(dsn, "select version_num from alembic_version"),
            "git_commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip(),
            "folders": folders,
            "documents_from_blobs": blob_copies,
            "counts": {t: int(_psql(dsn, f"select count(*) from {t}")) for t in COUNTS},
        }
        (pack / "manifest.json").write_text(json.dumps(manifest, indent=2))
        with tarfile.open(out, "w:gz") as tar:
            tar.add(pack, arcname="demo-pack")
    print(f"ok export: {out} ({out.stat().st_size // 1_000_000} MB), {manifest['counts']}")
    return 0


def _rewrite(text: str, moves: list[tuple[str, str]]) -> str:
    for old, new in moves:
        text = text.replace(old, new)
    return text


def _extract(archive: Path, into: Path) -> Path:
    with tarfile.open(archive) as tar:
        tar.extractall(into, filter="data")  # "data" refuses absolute paths and links leaving the folder
    return into / "demo-pack"


def _launch_home() -> Path:
    """ARP_LAUNCH_HOME as scripts/launch_jupyter.sh reads it: the environment, else backend/.env, else ~/.arp."""
    value = os.environ.get("ARP_LAUNCH_HOME", "")
    env = Path(__file__).resolve().parents[1] / ".env"
    if not value and env.is_file():
        lines = [ln for ln in env.read_text().splitlines() if ln.startswith("ARP_LAUNCH_HOME=")]
        value = lines[-1].split("=", 1)[1].strip("'\"") if lines else ""
    return Path(value).expanduser() if value else Path.home() / ".arp"


def import_pack(settings: Settings, archive: Path) -> int:
    dsn = settings.postgres_dsn
    if shutil.which("psql") is None:
        print("FAIL psql: not on PATH (it comes with the Postgres client)")
        return 1
    tables = _psql(dsn, "select count(*) from information_schema.tables where table_schema = 'public'")
    if tables != "0":
        print(f"FAIL database: {tables} tables already in it; import needs a new, empty database")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        pack = _extract(archive, Path(tmp))
        manifest = json.loads((pack / "manifest.json").read_text())
        # longest source first, so a folder inside another one moves with its own target
        moves = sorted(((src, str(Path(getattr(settings, f)).resolve())) for f, src in manifest["folders"].items()),
                       key=lambda m: -len(m[0]))
        sql = pack / "db.sql"
        sql.write_text(_rewrite(sql.read_text(encoding="utf-8"), moves), encoding="utf-8")
        done = subprocess.run(["psql", _libpq(dsn), "-q", "-v", "ON_ERROR_STOP=1", "-f", str(sql)],
                              capture_output=True, text=True)
        if done.returncode:
            print(f"FAIL restore: {done.stderr.strip()[-2000:]}")
            return 1
        print(f"ok restore: database at revision {manifest['alembic_revision']}")
        up = subprocess.run([sys.executable, "-m", "arp", "db", "upgrade"], capture_output=True, text=True)
        print(f"{'ok' if up.returncode == 0 else 'FAIL'} upgrade: {(up.stdout + up.stderr).strip().splitlines()[-1:]}")
        if up.returncode:
            return 1  # the folders below and the observations need the new tables
        for field in manifest["folders"]:
            src, dest = pack / "folders" / field, Path(getattr(settings, field))
            for f in src.rglob("*"):
                if f.is_file() and f.suffix.lower() in TEXT_SUFFIXES:
                    f.write_text(_rewrite(f.read_text(encoding="utf-8", errors="surrogateescape"), moves),
                                 encoding="utf-8", errors="surrogateescape")
            shutil.copytree(src, dest, dirs_exist_ok=True)
            print(f"ok folder {field}: {dest}")
        for rel, sha in manifest.get("documents_from_blobs", {}).items():
            dest = Path(settings.documents_dir) / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(Path(settings.blob_store_dir) / sha[:2] / sha, dest)
        if manifest.get("documents_from_blobs"):
            print(f"ok documents from blobs: {len(manifest['documents_from_blobs'])} files")
        if manifest.get("simulated_observations"):
            print(f"ok simulated observations: {_write_simulated(settings)} written")
        for tarball in sorted(pack.glob("pyodide/*.tar.bz2")):
            home = _launch_home() / "pyodide"
            home.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tarball, home / tarball.name)
            print(f"ok pyodide: {home / tarball.name}")
    failed = False
    for table, expected in manifest["counts"].items():
        n = int(_psql(dsn, f"select count(*) from {table}"))
        ok = n == expected and n > 0
        failed |= not ok
        print(f"{'ok' if ok else 'FAIL'} {table}: {n} rows (package: {expected})")
    built = subprocess.run([sys.executable, "-m", "arp", "extract", "presets", "install-builtins"], capture_output=True, text=True)
    if built.returncode == 0:
        print(f"ok builtins: {len(built.stdout.splitlines())} schemas")
    else:
        print(f"FAIL builtins: {(built.stderr.strip().splitlines() or ['no output'])[-1]}")
    return 1 if failed or built.returncode != 0 else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export", help="Pack the configured database and folders.")
    e.add_argument("--out", type=Path, default=Path("demo-pack.tar.gz"))
    e.add_argument("--pyodide", type=Path, help="A Pyodide .tar.bz2 to ship with the package.")
    i = sub.add_parser("import", help="Restore a package into an empty database and the configured folders.")
    i.add_argument("archive", type=Path)
    args = p.parse_args(argv)
    os.environ.setdefault("PGCONNECT_TIMEOUT", "10")
    settings = get_settings()
    return export(settings, args.out, args.pyodide) if args.cmd == "export" else import_pack(settings, args.archive)


if __name__ == "__main__":
    sys.exit(main())
