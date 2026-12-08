"""analyst-agent-lab slice B, the brief (rows AC-6 to AC-8). Real Postgres through the app's router."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.analyst.brief import GERMAN_SYNONYMS, ThemePick, language_of, match_theme, new_brief, pick_theme
from arp.analyst.models import ThemeStatus
from arp.api import deps
from arp.api.main import app
from arp.api.routers.analyst import optional_llm
from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.theme_catalog import NAMESPACE
from arp.schemas.taxonomy import DerivationMethod, Taxonomy
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore
from tests.analyst_fixtures import QUESTION, real_seed_catalog, seed_catalog


@pytest.fixture
def api(pg, tmp_path):
    store = TaxonomyStore(tmp_path / "tax")
    app.dependency_overrides[deps.get_taxonomy_store] = lambda: store  # signed in as PRINCIPAL by the autouse fixture
    yield TestClient(app), store
    app.dependency_overrides.pop(deps.get_taxonomy_store)


def _taxonomy(store: TaxonomyStore, name: str) -> Taxonomy:
    activity = ActivityDefinition(name="A", in_scope_description="x", out_of_scope_description="y")
    return store.create(name, ThemeDefinition(name=name, description="d", activities=[activity]), DerivationMethod.MANUAL)


def test_german_question_resolves_to_the_catalog_theme(api):
    client, _ = api
    ids = seed_catalog("Grid-scale battery storage", "Lithium-ion batteries", "Hydrogen storage")
    response = client.post("/api/analyst/briefs", json={"question": QUESTION})
    assert response.status_code == 201
    brief = response.json()
    assert brief["theme"]["name"] == "Grid-scale battery storage"
    assert brief["theme"]["catalog_id"] == ids["Grid-scale battery storage"]
    assert brief["language"] == "de"
    assert brief["base_universe"] == "global"
    assert brief["confirmed"] is False
    assert client.get(f"/api/analyst/briefs/{brief['brief_id']}").json() == brief


def test_briefs_are_listed_newest_first(api):
    client, _ = api
    seed_catalog("Grid-scale battery storage")
    assert client.get("/api/analyst/briefs").json() == []
    first = client.post("/api/analyst/briefs", json={"question": QUESTION}).json()
    second = client.post("/api/analyst/briefs", json={"question": "Universum für Quantensensorik"}).json()
    listed = client.get("/api/analyst/briefs").json()
    assert [b["brief_id"] for b in listed] == [second["brief_id"], first["brief_id"]]
    assert listed[1] == first


def test_unknown_theme_is_missing(api):
    client, _ = api
    seed_catalog("Grid-scale battery storage", "Quantum Computing", "Electricity storage")
    brief = client.post("/api/analyst/briefs", json={"question": "Universum für Quantensensorik"}).json()
    assert brief["theme"]["status"] == "missing"
    assert brief["theme"]["catalog_id"] is None


def test_confirm_stores_the_edited_exclude(api):
    client, _ = api
    seed_catalog("Grid-scale battery storage")
    brief = client.post("/api/analyst/briefs", json={"question": QUESTION}).json()
    response = client.post(f"/api/analyst/briefs/{brief['brief_id']}/confirm", json={"exclude": ["Tesla", "BYD"]})
    assert response.status_code == 200
    stored = client.get(f"/api/analyst/briefs/{brief['brief_id']}").json()
    assert stored["exclude"] == ["Tesla", "BYD"]
    assert stored["confirmed"] is True
    assert stored["theme"] == brief["theme"]  # fields not sent stay


def test_confirm_without_edits_keeps_the_brief_and_confirms_it(api):
    client, _ = api
    seed_catalog("Grid-scale battery storage")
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
    ids = seed_catalog("Grid-scale battery storage")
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
    seed_catalog("Hydrogen storage", "Hydrogen", "Electrolysers")
    repo = JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE)
    records = dict(repo.list_items())
    assert match_theme("Universum für hydrogen storage", records, store).name == "Hydrogen storage"
    for record in records.values():
        if record["name"] == "Hydrogen storage":
            record["status"] = "merged"
    assert match_theme("Universum für hydrogen storage", records, store).name == "Hydrogen"


def test_language_and_synonym_table():
    assert language_of(QUESTION) == "de"
    assert language_of("Build a universe for grid-scale battery storage and rate it") == "en"
    assert language_of("Wärmepumpen") == "de"  # an umlaut is enough
    assert language_of("Bewerte Netzspeicher") == "de" and language_of("Rate grid storage companies") == "en"
    assert all(key == key.casefold() for key in GERMAN_SYNONYMS)


DEV_QUESTIONS = {  # the 8 dev cases of the eval (lab/analyst-agent/eval/cases.jsonl) -> their catalog theme
    "Baue mir ein Universum für Netzspeicher und bewerte es": "Grid-scale battery storage",
    "Baue mir ein Universum für Elektrolyseure und bewerte es": "Electrolysers",
    "Baue mir ein Universum für Wärmepumpen und bewerte es": "Heat pump installation",
    "Baue mir ein Universum für Netzausrüstung und bewerte es": "Electricity transmission and distribution",
    "Baue mir ein Universum für Rechenzentrumskühlung und bewerte es": "Data Centers and Digital Real Estate",
    "Baue mir ein Universum für Halbleiterausrüstung und bewerte es": "Semiconductors",
    "Baue mir ein Universum für Windturbinen-Zulieferer (Turbinenhersteller und Komponentenlieferanten) und bewerte es": "Wind Energy",
    "Baue mir ein Universum für Ladeinfrastruktur und bewerte es": "EV charging",
}


def test_every_dev_question_resolves_against_the_real_seed_catalog(api):
    _, store = api
    real_seed_catalog()
    records = dict(JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items())
    assert {q: match_theme(q, records, store).name for q in DEV_QUESTIONS} == DEV_QUESTIONS


def test_every_synonym_names_a_catalog_candidate(api):
    real_seed_catalog()
    names = {r["name"] for _, r in JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items()}
    assert set(GERMAN_SYNONYMS.values()) <= names


class PickingModel:
    """Answers the theme pick with a fixed name (or raises)."""

    def __init__(self, name=None, error=None):
        self.name, self.error, self.calls = name, error, 0

    async def complete_structured(self, *, system, prompt, output_model, **_kw):
        self.calls += 1
        if self.error:
            raise self.error
        assert output_model is ThemePick and "Grid-scale battery storage:" in system
        return ThemePick(name=self.name), None


async def test_a_question_the_table_misses_goes_to_one_model_pick(api):
    _, store = api
    seed_catalog("Grid-scale battery storage", "Quantum Computing")
    records = dict(JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items())
    model = PickingModel("quantum computing")  # the name is read like the catalog's own, ignoring case
    brief = await new_brief("Universum für Quantensensorik", records, store, model)
    assert (brief.theme.name, brief.theme.status, model.calls) == ("Quantum Computing", ThemeStatus.DRAFT, 1)
    hit = await new_brief(QUESTION, records, store, model)
    assert hit.theme.name == "Grid-scale battery storage" and model.calls == 1  # a table hit makes no model call


async def test_a_name_outside_the_catalog_or_a_failing_model_gives_missing(api):
    _, store = api
    seed_catalog("Grid-scale battery storage")
    records = dict(JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items())
    for model in (PickingModel("Invented theme"), PickingModel(None), PickingModel(error=RuntimeError("down")), None):
        brief = await new_brief("Universum für Quantensensorik", records, store, model)
        assert (brief.theme.status, brief.theme.catalog_id) == (ThemeStatus.MISSING, None)
    assert (await pick_theme("q", records, store, PickingModel("Invented theme"))).status == ThemeStatus.MISSING


def test_the_endpoint_uses_the_model_pick_when_the_table_misses(api):
    client, _ = api
    seed_catalog("Grid-scale battery storage", "Quantum Computing")
    app.dependency_overrides[optional_llm] = lambda: PickingModel("Quantum Computing")
    try:
        brief = client.post("/api/analyst/briefs", json={"question": "Universum für Quantensensorik"}).json()
    finally:
        app.dependency_overrides.pop(optional_llm)
    assert brief["theme"]["name"] == "Quantum Computing"


def test_a_member_outside_the_ledger_needs_no_company_id():  # spec D3
    from arp.analyst.models import Role, UniverseMember

    member = UniverseMember(name="Fluence Energy", role=Role.PURE_PLAY, reason="Pure-play grid storage integrator.", in_ledger=False, index="other")
    assert (member.company_id, member.in_ledger, member.index, member.isin) == (None, False, "other", None)
    assert UniverseMember(company_id="c1", name="X", role=Role.MINOR, reason="r").index == "world"
