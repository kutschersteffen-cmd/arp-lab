"""Listing companies reads the security master's sector codes once, not once per company.

Before, `list_companies` called `apply_master` per row and each call re-read the whole `issuer_sectors`
document: 2,585 SELECTs for an alert list or the StewardIQ universe on the demo data.
"""

from __future__ import annotations

import pytest
from sqlalchemy import event

from arp.db.engine import get_engine
from arp.schemas.common import CompanyRef
from arp.storage.issuer_sectors import IssuerSectorStore, apply_master_all
from arp.storage.portfolio_store import PortfolioStore
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

N = 120
MAX_QUERIES = 3  # the company rows and the one sector document, with room for a connection-level check


def _companies() -> list[CompanyRef]:
    return [CompanyRef(company_id=f"C{i:03d}", name=f"Company {i}", sector="old") for i in range(N)]


def _master() -> dict[str, dict[str, str]]:
    return {f"C{i:03d}": {"sector": "Utilities", "gics_code": "55"} for i in range(0, N, 2)}


def test_postgres_list_companies_reads_the_sector_master_once(pg, tmp_path):
    sectors = IssuerSectorStore(tmp_path / "issuer_sectors.json", dsn=pg)
    sectors.replace(_master())
    store = PostgresPortfolioStore(pg, PortfolioStore(tmp_path / "files"), sectors)
    for c in _companies():
        store.save_company(c)

    statements: list[str] = []
    engine = get_engine(pg)

    def count(conn, cursor, statement, parameters, context, executemany):  # noqa: ARG001
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        listed = store.list_companies()
    finally:
        event.remove(engine, "before_cursor_execute", count)

    assert len(listed) == N
    assert len(statements) <= MAX_QUERIES, f"{len(statements)} SQL statements for {N} companies"
    by_id = {c.company_id: c for c in listed}
    assert by_id["C000"].sector == "Utilities" and by_id["C000"].gics_code == "55"
    assert by_id["C001"].sector == "old" and by_id["C001"].gics_code is None


def test_file_store_list_companies_applies_the_same_master(tmp_path):
    sectors = IssuerSectorStore(tmp_path / "issuer_sectors.json")
    sectors.replace(_master())
    files = PortfolioStore(tmp_path / "files", sectors)
    for c in _companies():
        files.save_company(c)
    listed = {c.company_id: c for c in files.list_companies()}
    assert listed["C000"].sector == "Utilities" and listed["C001"].sector == "old"


def test_apply_master_all_without_a_master_returns_the_companies_unchanged():
    companies = _companies()
    assert apply_master_all(companies, None) == companies


@pytest.mark.parametrize("missing", [True, False])
def test_apply_master_all_leaves_unlisted_companies_alone(tmp_path, missing):
    sectors = IssuerSectorStore(tmp_path / "issuer_sectors.json")
    if not missing:
        sectors.replace({"C000": {"sector": "Utilities"}})
    out = apply_master_all(_companies()[:2], sectors)
    assert [c.sector for c in out] == (["old", "old"] if missing else ["Utilities", "old"])
