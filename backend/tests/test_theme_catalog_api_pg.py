"""theme-catalog slice 6, the API (rows AC-33 to AC-35, AC-49). Real Postgres through the app's router."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api import deps
from arp.api.auth import authorize, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import get_settings
from arp.core.nace import exiobase_sector_codes
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.theme_catalog import NAMESPACE, Catalog, Row
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

SECTORS = sorted(exiobase_sector_codes())


@pytest.fixture
def api(pg, tmp_path):
    store = TaxonomyStore(tmp_path / "tax")
    app.dependency_overrides[deps.get_taxonomy_store] = lambda: store  # signed in as PRINCIPAL by the autouse fixture
    yield TestClient(app), store
    app.dependency_overrides.pop(deps.get_taxonomy_store)


def _add_candidates(*rows: Row) -> None:
    catalog = Catalog({})
    for row in rows:
        catalog.add(row)
    repo = JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE)
    for cid, record in catalog.records.items():
        repo.put(cid, record)


def test_candidates_come_in_list_order_and_filter_by_status(api):
    client, _ = api
    _add_candidates(Row("c", "S", "https://s/c"), Row("a", "S"), Row("b", "S", taxonomy_id="tax_b"))
    everything = client.get("/api/theme-catalog").json()["candidates"]
    assert [c["name"] for c in everything] == ["a", "b", "c"]
    assert everything[2]["sources"] == [{"source": "S", "url": "https://s/c"}]
    assert [c["name"] for c in client.get("/api/theme-catalog?status=candidate").json()["candidates"]] == ["a", "c"]


def test_unknown_status_is_422(api):
    client, _ = api
    assert client.get("/api/theme-catalog?status=bogus").status_code == 422


def test_catalog_needs_a_logged_in_user(pg):
    local = get_settings().model_copy(update={"auth_mode": "local"})  # dev mode signs loopback requests in
    app.dependency_overrides.pop(authorize)
    app.dependency_overrides.pop(current_user)
    app.dependency_overrides[settings_dep] = lambda: local
    try:
        client = TestClient(app)
        assert client.get("/api/theme-catalog").status_code == 401
        assert client.get("/api/theme-catalog/gaps").status_code == 401
    finally:
        app.dependency_overrides.pop(settings_dep)


def test_gaps_report_uncovered_sectors_with_nace_codes(api):
    client, store = api
    activity = ActivityDefinition(
        name="A", in_scope_description="x", out_of_scope_description="y", core_sectors=[SECTORS[5], SECTORS[9]]
    )
    store.create("T", ThemeDefinition(name="T", description="", activities=[activity]), DerivationMethod.MANUAL)
    body = client.get("/api/theme-catalog/gaps").json()
    assert (body["covered"], body["total"]) == (2, len(SECTORS))
    assert len(body["uncovered"]) == len(SECTORS) - 2
    assert not {SECTORS[5], SECTORS[9]} & {u["sector"] for u in body["uncovered"]}
    assert body["uncovered"][0] == {"sector": SECTORS[0], "nace2_codes": exiobase_sector_codes()[SECTORS[0]]}
