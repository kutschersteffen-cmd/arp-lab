"""analyst-agent-lab slice B, the brief (rows AC-6 to AC-8). Real Postgres through the app's router."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from arp.analyst.brief import (
    GERMAN_SYNONYMS,
    BriefStore,
    Narrowing,
    ThemePick,
    language_of,
    match_theme,
    new_brief,
    pick_theme,
    words_beyond_theme,
)
from arp.analyst.models import AnalystBrief, BriefTheme, ThemeStatus
from arp.api import deps
from arp.api.main import app
from arp.api.routers.analyst import optional_llm
from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.theme_catalog import NAMESPACE
from arp.platform.llm.base import LLMUsage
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


CASES = Path(__file__).parents[2] / "lab" / "analyst-agent" / "eval" / "cases.jsonl"  # the eval's dev cases (slice A)


@pytest.mark.skipif(not CASES.exists(), reason="the eval cases arrive with slice A (arp-lab PR #29)")
def test_every_dev_question_resolves_to_its_cases_catalog_theme_against_the_real_seed(api):
    _, store = api
    real_seed_catalog()
    records = dict(JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items())
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(cases) == 8
    assert {c["id"]: match_theme(c["question"], records, store).name for c in cases} == {c["id"]: c["catalog_theme"] for c in cases}


def test_every_synonym_names_a_catalog_candidate(api):
    real_seed_catalog()
    names = {r["name"] for _, r in JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items()}
    assert set(GERMAN_SYNONYMS.values()) <= names


USAGE = LLMUsage(model="claude-opus-5-5", input_tokens=5000)  # 0.02 USD at list price


class PickingModel:
    """Answers the theme pick with a fixed name and the narrowing with fixed phrases (or raises); `calls` counts picks."""

    def __init__(self, name=None, error=None, narrowing=None):
        self.name, self.error, self.narrowing, self.calls, self.narrowings = name, error, narrowing or Narrowing(), 0, []

    async def complete_structured(self, *, system, prompt, output_model, **_kw):
        if self.error:
            raise self.error
        if output_model is Narrowing:
            self.narrowings.append(prompt)
            return self.narrowing, USAGE
        self.calls += 1
        assert output_model is ThemePick and "Themes, one per line" in system
        return ThemePick(name=self.name), USAGE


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
    assert (await pick_theme("q", records, store, PickingModel("Invented theme")))[0].status == ThemeStatus.MISSING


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


EQUIPMENT = Narrowing(
    include=["semiconductor equipment", "wafer fab equipment", "lithography", "deposition", "etch", "inspection"],
    exclude=["chip designers", "foundries", "memory makers"],
)
EQUIPMENT_QUESTION = "Baue mir ein Universum für Halbleiterausrüstung und bewerte es"


async def test_a_question_narrower_than_its_theme_carries_the_narrowing(api):
    _, store = api
    real_seed_catalog()
    records = dict(JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items())
    model = PickingModel(narrowing=EQUIPMENT)
    brief = await new_brief(EQUIPMENT_QUESTION, records, store, model)
    assert brief.theme.name == "Semiconductors"
    assert (brief.include, brief.exclude) == (EQUIPMENT.include, EQUIPMENT.exclude)
    assert len(model.narrowings) == 1 and "Theme: Semiconductors:" in model.narrowings[0] and EQUIPMENT_QUESTION in model.narrowings[0]


async def test_a_question_that_covers_the_whole_theme_makes_no_narrowing_call(api):
    _, store = api
    real_seed_catalog()
    records = dict(JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items())
    for question in ("Universum für Halbleiter", "Baue mir ein Universum für Ladeinfrastruktur und bewerte es", QUESTION,
                     "Build a universe of companies for semiconductors and rate them"):
        model = PickingModel(narrowing=EQUIPMENT)
        brief = await new_brief(question, records, store, model)
        assert (model.narrowings, brief.include, brief.exclude, brief.prep_calls, brief.prep_cost_usd) == ([], [], [], 0, 0.0), question


async def test_no_model_a_failing_model_or_no_theme_leaves_include_and_exclude_empty(api):
    _, store = api
    real_seed_catalog()
    records = dict(JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items())
    none = await new_brief(EQUIPMENT_QUESTION, records, store, None)
    failing = await new_brief(EQUIPMENT_QUESTION, records, store, PickingModel(error=RuntimeError("down")))
    assert [(b.include, b.exclude, b.prep_calls) for b in (none, failing)] == [([], [], 0)] * 2
    assert failing.theme.name == "Semiconductors"
    missing = await new_brief("Universum für Quantensensorik", records, store, PickingModel(narrowing=EQUIPMENT))
    assert (missing.theme.status, missing.include) == (ThemeStatus.MISSING, [])  # no theme, nothing to narrow


async def test_the_briefs_model_calls_are_counted_with_their_cost(api):
    _, store = api
    seed_catalog("Quantum Computing", "Semiconductors")
    records = dict(JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items())
    narrowed = await new_brief(EQUIPMENT_QUESTION, records, store, PickingModel(narrowing=EQUIPMENT))
    assert (narrowed.prep_calls, narrowed.prep_cost_usd) == (1, 0.02)
    picked_and_narrowed = await new_brief("Universum für Quantensensorik Chips", records, store, PickingModel("Quantum Computing", narrowing=EQUIPMENT))
    assert (picked_and_narrowed.theme.name, picked_and_narrowed.prep_calls, picked_and_narrowed.prep_cost_usd) == ("Quantum Computing", 2, 0.04)


def test_words_beyond_the_theme_are_words_that_are_not_filler_theme_words_or_its_synonyms():
    theme = BriefTheme(catalog_id="c", name="Semiconductors")
    assert not words_beyond_theme("Baue mir ein Universum für Halbleiter und bewerte es", theme)
    assert words_beyond_theme("Baue mir ein Universum für Halbleiterausrüstung und bewerte es", theme)
    assert not words_beyond_theme("Build a universe of semiconductors and rate them", theme)
    assert words_beyond_theme("Build a universe of semiconductor equipment makers", theme)


async def test_the_language_is_read_from_what_the_person_typed_not_the_rewrite(api):
    _, store = api
    seed_catalog("Grid-scale battery storage")
    records = dict(JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items())
    rewrite = "Build a universe of companies for grid-scale battery storage and rate them"
    brief = await new_brief(rewrite, records, store, None, original=QUESTION)
    assert (brief.language, brief.question, brief.theme.name) == ("de", rewrite, "Grid-scale battery storage")
    assert (await new_brief(rewrite, records, store, None)).language == "en"
    only_german = await new_brief("Build a universe", records, store, None, original=QUESTION)  # the theme comes from the typed words
    assert only_german.theme.name == "Grid-scale battery storage"


def test_the_endpoint_stores_the_narrowing(api):
    client, _ = api
    real_seed_catalog()
    app.dependency_overrides[optional_llm] = lambda: PickingModel(narrowing=EQUIPMENT)
    try:
        brief = client.post("/api/analyst/briefs", json={"question": EQUIPMENT_QUESTION}).json()
    finally:
        app.dependency_overrides.pop(optional_llm)
    assert (brief["include"], brief["exclude"]) == (EQUIPMENT.include, EQUIPMENT.exclude)
    assert client.get(f"/api/analyst/briefs/{brief['brief_id']}").json()["include"] == EQUIPMENT.include


def test_a_region_token_of_two_letters_narrows_but_weltweit_global_and_plain_in_do_not():
    theme = BriefTheme(catalog_id="c", name="Grid-scale battery storage")
    assert words_beyond_theme("Netzspeicher in der EU", theme)
    assert words_beyond_theme("Build a universe of grid-scale battery storage in the US", theme)
    for question in ("Netzspeicher weltweit", "Netzspeicher global", "Netzspeicher worldwide"):
        assert not words_beyond_theme(question, theme), question
    assert not words_beyond_theme("Netzspeicher in", theme)


async def test_the_brief_keeps_what_was_typed_only_when_it_differs_from_the_question(api):
    _, store = api
    seed_catalog("Grid-scale battery storage")
    records = dict(JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).list_items())
    rewrite = "Build a universe of companies for grid-scale battery storage and rate them"
    rewritten = await new_brief(rewrite, records, store, None, original=QUESTION)
    assert (rewritten.original, rewritten.question, rewritten.asked) == (QUESTION, rewrite, QUESTION)
    for same in (await new_brief(QUESTION, records, store, None), await new_brief(QUESTION, records, store, None, original=QUESTION)):
        assert (same.original, same.asked) == (None, QUESTION)


def test_only_the_first_run_of_a_brief_claims_its_prep_cost(pg):
    brief = AnalystBrief(question="q", language="de", theme=BriefTheme(), prep_calls=2, prep_cost_usd=0.04)
    briefs = BriefStore(pg)
    briefs.save(brief)
    assert [briefs.claim_prep(brief.brief_id) for _ in range(3)] == [True, False, False]
    assert briefs.get(brief.brief_id).prep_counted


def test_a_brief_stored_before_prep_counting_still_claims_once(pg):
    brief = AnalystBrief(question="q", language="de", theme=BriefTheme(), prep_calls=1, prep_cost_usd=0.02)
    old = {k: v for k, v in brief.model_dump(mode="json").items() if k != "prep_counted"}
    JsonDocumentRepo(pg, "analyst_briefs").put(brief.brief_id, old)
    briefs = BriefStore(pg)
    assert [briefs.claim_prep(brief.brief_id) for _ in range(2)] == [True, False]
