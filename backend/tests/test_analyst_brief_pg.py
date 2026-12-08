"""analyst-agent-lab slice B, the brief (rows AC-6 to AC-8). Real Postgres through the app's router."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.analyst.brief import GERMAN_SYNONYMS, language_of, match_theme
from arp.analyst.models import ThemeStatus
from arp.api import deps
from arp.api.main import app
from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.theme_catalog import NAMESPACE, Catalog, Row
from arp.schemas.taxonomy import DerivationMethod, Taxonomy
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

QUESTION = "Baue mir ein Universum für Netzspeicher und bewerte es"


@pytest.fixture
def api(pg, tmp_path):
    store = TaxonomyStore(tmp_path / "tax")
    app.dependency_overrides[deps.get_taxonomy_store] = lambda: store  # signed in as PRINCIPAL by the autouse fixture
    yield TestClient(app), store
    app.dependency_overrides.pop(deps.get_taxonomy_store)


def _seed_catalog(*names: str) -> dict[str, str]:
    catalog = Catalog({})
    for name in names:
        catalog.add(Row(name, "S"))
    repo = JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE)
    for cid, record in catalog.records.items():
        repo.put(cid, record)
    return {r["name"]: cid for cid, r in catalog.records.items()}


def _taxonomy(store: TaxonomyStore, name: str) -> Taxonomy:
    activity = ActivityDefinition(name="A", in_scope_description="x", out_of_scope_description="y")
    return store.create(name, ThemeDefinition(name=name, description="d", activities=[activity]), DerivationMethod.MANUAL)


def test_german_question_resolves_to_the_catalog_theme(api):
    client, _ = api
    ids = _seed_catalog("Grid-scale battery storage", "Lithium-ion batteries", "Hydrogen storage")
    response = client.post("/api/analyst/briefs", json={"question": QUESTION})
    assert response.status_code == 201
    brief = response.json()
    assert brief["theme"]["name"] == "Grid-scale battery storage"
    assert brief["theme"]["catalog_id"] == ids["Grid-scale battery storage"]
    assert brief["language"] == "de"
    assert brief["base_universe"] == "msci_world"
    assert brief["confirmed"] is False
    assert client.get(f"/api/analyst/briefs/{brief['brief_id']}").json() == brief


def test_briefs_are_listed_newest_first(api):
    client, _ = api
    _seed_catalog("Grid-scale battery storage")
    assert client.get("/api/analyst/briefs").json() == []
    first = client.post("/api/analyst/briefs", json={"question": QUESTION}).json()
    second = client.post("/api/analyst/briefs", json={"question": "Universum für Quantensensorik"}).json()
    listed = client.get("/api/analyst/briefs").json()
    assert [b["brief_id"] for b in listed] == [second["brief_id"], first["brief_id"]]
    assert listed[1] == first


def test_unknown_theme_is_missing(api):
    client, _ = api
    _seed_catalog("Grid-scale battery storage", "Quantum Computing", "Electricity storage")
    brief = client.post("/api/analyst/briefs", json={"question": "Universum für Quantensensorik"}).json()
    assert brief["theme"]["status"] == "missing"
    assert brief["theme"]["catalog_id"] is None


def test_confirm_stores_the_edited_exclude(api):
    client, _ = api
    _seed_catalog("Grid-scale battery storage")
    brief = client.post("/api/analyst/briefs", json={"question": QUESTION}).json()
    response = client.post(f"/api/analyst/briefs/{brief['brief_id']}/confirm", json={"exclude": ["Tesla", "BYD"]})
    assert response.status_code == 200
    stored = client.get(f"/api/analyst/briefs/{brief['brief_id']}").json()
    assert stored["exclude"] == ["Tesla", "BYD"]
    assert stored["confirmed"] is True
    assert stored["theme"] == brief["theme"]  # fields not sent stay


def test_confirm_without_edits_keeps_the_brief_and_confirms_it(api):
    client, _ = api
    _seed_catalog("Grid-scale battery storage")
    brief = client.post("/api/analyst/briefs", json={"question": QUESTION}).json()
    confirmed = client.post(f"/api/analyst/briefs/{brief['brief_id']}/confirm", json={}).json()
    assert confirmed == {**brief, "confirmed": True}


def test_unknown_brief_is_404_and_empty_question_422(api):
    client, _ = api
    assert client.get("/api/analyst/briefs/nope").status_code == 404
    assert client.post("/api/analyst/briefs/nope/confirm", json={}).status_code == 404
    assert client.post("/api/analyst/briefs", json={"question": ""}).status_code == 422


def test_theme_status_follows_the_ratified_taxonomy(api):
    _, store = api
    ids = _seed_catalog("Grid-scale battery storage")
    cid = ids["Grid-scale battery storage"]
    repo = JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE)
    records = dict(repo.list_items())

    assert match_theme(QUESTION, records, store).status == ThemeStatus.DRAFT  # no taxonomy yet

    taxonomy = _taxonomy(store, "Grid-scale battery storage")
    repo.update(cid, lambda r: {**r, "taxonomy_id": taxonomy.taxonomy_id})
    assert match_theme(QUESTION, dict(repo.list_items()), store).status == ThemeStatus.DRAFT  # only a draft version

    store.ratify(taxonomy.taxonomy_id, 1, "tester")
    theme = match_theme(QUESTION, dict(repo.list_items()), store)
    assert (theme.status, theme.taxonomy_id, theme.taxonomy_version) == (ThemeStatus.RATIFIED, taxonomy.taxonomy_id, 1)


def test_longest_name_wins_and_merged_candidates_are_skipped(api):
    _, store = api
    _seed_catalog("Hydrogen storage", "Hydrogen", "Electrolysers")
    repo = JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE)
    records = dict(repo.list_items())
    assert match_theme("Universum für Wasserstoff storage", records, store).name == "Hydrogen storage"
    for record in records.values():
        if record["name"] == "Hydrogen storage":
            record["status"] = "merged"
    assert match_theme("Universum für Wasserstoff storage", records, store).name == "Hydrogen"


def test_language_and_synonym_table():
    assert language_of(QUESTION) == "de"
    assert language_of("Build a universe for grid-scale battery storage and rate it") == "en"
    assert language_of("Wärmepumpen") == "de"  # an umlaut is enough
    assert all(key == key.casefold() for key in GERMAN_SYNONYMS)
