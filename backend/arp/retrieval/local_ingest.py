"""Files a person or a fetch tool downloaded, put into the document registry as annual reports (analyst-agent-lab, slice G).

A manifest CSV names each file by the company's ISIN or, where the ledger has none, its universe `company_id`: columns `isin`
and/or `company_id`, `file` (relative to the folder), `published` (YYYY-MM-DD, required), and optional `title`, `url`. Each file is copied to `documents_dir/<company key>/10-K/`, where the
local file source finds it, parsed and registered there (PDF, HTML, text, ESEF .xhtml or .zip); the manifest's date, title and
URL then replace what the file source guessed. Indexing stays `arp documents annual-index`.
"""

from __future__ import annotations

import asyncio
import csv
import shutil
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.companies import lookup
from arp.db.session import transaction
from arp.retrieval.annual_index import identifiers, universe_key
from arp.schemas.common import CompanyRef, DocType

REQUIRED = ("file", "published")  # and per row an `isin` or a `company_id` (the universe file's id, for companies without ISIN)


class ManifestError(ValueError):
    """`str(e)` is the user-facing message."""


@dataclass
class IngestReport:
    registered: int = 0
    problems: list[str] = field(default_factory=list)  # "<isin> <file>: <why>"

    def summary(self) -> str:
        return f"{self.registered} files registered, {len(self.problems)} problems"


def read_manifest(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        if missing:
            raise ManifestError(f"{path.name}: missing column {', '.join(missing)}")
        return list(reader)


def ingest_local_reports(dsn: str, registry, documents_dir: Path, manifest: Path, files: Path) -> IngestReport:
    """Registers every manifest row whose company is in the ledger and whose file and date are valid."""
    report = IngestReport()
    for row in read_manifest(manifest):
        problem = _ingest_row(dsn, registry, documents_dir, files, row)
        if problem:
            report.problems.append(f"{row.get('isin') or row.get('company_id')} {row['file']}: {problem}")
        else:
            report.registered += 1
    return report


def _ingest_row(dsn: str, registry, documents_dir: Path, files: Path, row: dict) -> str | None:
    """None when registered, else why not."""
    source = (files / row["file"]).resolve()
    if not source.is_file() or files.resolve() not in source.parents:
        return "file not found in the folder"
    try:
        published = date.fromisoformat(row["published"])
    except ValueError:
        return f"published must be YYYY-MM-DD, got {row['published']!r}"
    with transaction(dsn) as session:
        ref = _company_ref(session, (row.get("isin") or "").strip(), (row.get("company_id") or "").strip())
    if ref is None:
        return "company not in the ledger"
    target = documents_dir / ref.company_id / DocType.ANNUAL_REPORT_10K.value
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target / source.name)
    docs, _ = asyncio.run(registry.fetch_each(ref, [DocType.ANNUAL_REPORT_10K]))
    doc = next((d for d in docs if d.local_path and Path(d.local_path).name == source.name), None)
    if doc is None:
        return "the file could not be parsed"
    with transaction(dsn) as session:
        session.execute(update(m.Document).where(m.Document.doc_id == doc.doc_id).values(
            published_at=published, title=row.get("title") or source.name, source_url=row.get("url") or None))
    return None


def _company_ref(session: Session, isin: str, universe_id: str) -> CompanyRef | None:
    found = lookup(session, m.IdScheme.ISIN, isin) if isin else lookup(session, m.IdScheme.UNIVERSE, universe_id) if universe_id else None
    company = session.get(m.Company, found) if found else None
    if company is None:
        return None
    ids = identifiers(session, [company.id])
    return CompanyRef(company_id=universe_key(session, company), entity_id=company.id, name=company.name,
                      country=company.country, isin=isin or None, cik=ids.get((company.id, "CIK")) or None)
