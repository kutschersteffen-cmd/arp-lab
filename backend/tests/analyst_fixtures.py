"""Shared helpers of the analyst agent tests (spec analyst-agent-lab)."""

from __future__ import annotations

from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.public import CatalogRow, seed_rows
from arp.domains.rd_lab.theme_catalog import NAMESPACE, Catalog

QUESTION = "Baue mir ein Universum für Netzspeicher und bewerte es"


def seed_catalog(*names: str, rows: list[CatalogRow] | None = None) -> dict[str, str]:
    """Stores a catalog of the given names (or rows, e.g. the real `seed_rows()`) and returns name -> candidate id."""
    catalog = Catalog({})
    for row in rows or [CatalogRow(name, "S") for name in names]:
        catalog.add(row)
    repo = JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE)
    for cid, record in catalog.records.items():
        repo.put(cid, record)
    return {r["name"]: cid for cid, r in catalog.records.items()}


def real_seed_catalog() -> dict[str, str]:
    return seed_catalog(rows=seed_rows())
