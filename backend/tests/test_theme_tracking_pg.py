"""theme-tracking slice 1: `track`/`untrack`, tracking one week, the trend, `list` and the live step after a radar run
(rows AC-1 to AC-18, AC-21 to AC-22, AC-42d, AC-49b, AC-51) and slice 2: the query terms taken from the definitions
(AC-23 to AC-25, AC-50). Real Postgres; the commands run through typer's CliRunner."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from arp.api import deps
from arp.api.main import app
from arp.cli.theme_catalog import theme_catalog_app
from arp.cli.theme_tracking import theme_tracking_app
from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.theme_catalog import NAMESPACE as CATALOG
from arp.domains.rd_lab.theme_catalog import Catalog, Row
from arp.domains.rd_lab.theme_tracking import NAMESPACE as TRACKING
from arp.domains.rd_lab.theme_tracking import trend_of
from arp.emerging_themes import pipeline as pipeline_module
from arp.emerging_themes.ingestion.edgar_fts import _DEFAULT_QUERY_TERMS as EDGAR_DEFAULTS
from arp.emerging_themes.ingestion.gdelt import _DEFAULT_QUERY_TERMS as GDELT_DEFAULTS
from arp.emerging_themes.pipeline import create_emerging_themes_run, execute_emerging_themes_run
from arp.emerging_themes.scheduler import default_sources
from arp.emerging_themes.signal_store import SignalStore
from arp.research.keywords import activity_match
from arp.schemas.common import CompanyRef
from arp.schemas.emerging_themes import MentionSourceType, RawMention
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.run_store import RunStore
from arp.storage.taxonomy_store import TaxonomyStore

WEEK = "2026-W49"
PUBLISHED = "2026-12-02T09:00:00Z"


@pytest.fixture
def taxonomies(pg, tmp_path, monkeypatch):
    store = TaxonomyStore(tmp_path / "tax", dsn=pg)
    monkeypatch.setattr("arp.cli.theme_catalog._taxonomy_store", lambda: store)
    monkeypatch.setattr("arp.cli.theme_tracking._taxonomy_store", lambda: store)
    monkeypatch.setattr(SignalStore, "_embed", lambda self, rows: None)
    return store


def activity(activity_id: str, name: str, seeds: list[str], exclusions: list[str] = ()) -> ActivityDefinition:
    return ActivityDefinition(
        activity_id=activity_id, name=name, in_scope_description=".", out_of_scope_description=".",
        seed_keywords=seeds, exclusion_keywords=list(exclusions),
    )


def ratified_taxonomy(store: TaxonomyStore, name: str, *activities: ActivityDefinition) -> str:
    theme = ThemeDefinition(name=name, description=f"About {name}.", activities=list(activities))
    taxonomy_id = store.create(name, theme, DerivationMethod.MANUAL).taxonomy_id
    store.ratify(taxonomy_id, 1, "tester")
    return taxonomy_id


def add_candidate(dsn: str, row: Row) -> str:
    catalog = Catalog({})
    catalog.add(row)
    (cid, record), = catalog.records.items()
    JsonDocumentRepo(dsn, CATALOG).put(cid, record)
    return cid


def mention(n: int, title: str, text: str = "", source: MentionSourceType = MentionSourceType.GDELT) -> RawMention:
    return RawMention(source_type=source, title=title, text=text, url=f"https://example.test/i{n}", published_at=PUBLISHED)


ITEMS = [
    mention(1, "Acme opens electrolyser plant"),
    mention(2, "Beta signs green hydrogen offtake"),
    mention(3, "Acme 8-K: solar module supply", source=MentionSourceType.EDGAR_FTS),
    mention(4, "Electrolyzer used in chlor-alkali plant"),
    mention(5, "Quarterly results"),
]


@pytest.fixture
def world(pg, taxonomies):
    """Catalog C of the spec (Electrolysers and Solar PV tracked, Water a plain candidate) and items I in week W."""
    electrolysers = ratified_taxonomy(
        taxonomies, "Electrolysers",
        activity("a1", "Electrolyser manufacturing", ["electrolyser", "electrolyzer"], ["chlor-alkali"]),
        activity("a2", "Green hydrogen production", ["green hydrogen"]),
    )
    solar = ratified_taxonomy(taxonomies, "Solar PV", activity("s1", "Solar module supply", ["solar module"]))
    ids = {
        "Electrolysers": add_candidate(pg, Row("Electrolysers", "arp-taxonomy", taxonomy_id=electrolysers)),
        "Solar PV": add_candidate(pg, Row("Solar PV", "arp-taxonomy", taxonomy_id=solar)),
        "Water": add_candidate(pg, Row("Water", "S1")),
    }
    SignalStore(pg).add_items(ITEMS)
    runner = CliRunner()

    def call(app_, *args: str):
        result = runner.invoke(app_, list(args))
        return result.exit_code, [line for line in result.output.splitlines() if line]

    for name in ("Electrolysers", "Solar PV"):
        assert call(theme_catalog_app, "track", ids[name])[0] == 0
    return call, ids, pg


def week_document(dsn: str, period: str = WEEK) -> dict:
    return JsonDocumentRepo(dsn, TRACKING).get(period)


def entry(document: dict, name: str) -> dict:
    return next(t for t in document["themes"] if t["name"] == name)


def test_track_prints_the_ratified_version_and_list_marks_it_ac1_ac1b_ac5_ac5b(world):
    call, ids, _ = world
    taxonomy_id = next(line for line in call(theme_catalog_app, "list")[1] if "Electrolysers" in line).split("-> ")[1].split()[0]
    assert call(theme_catalog_app, "untrack", ids["Electrolysers"]) == (0, [f"stopped tracking {ids['Electrolysers']}"])
    assert not next(line for line in call(theme_catalog_app, "list")[1] if "Electrolysers" in line).endswith(" [tracked]")
    assert call(theme_catalog_app, "track", ids["Electrolysers"]) == (
        0, [f"tracking {ids['Electrolysers']} with {taxonomy_id} v1 (2 activities)"]
    )
    assert next(line for line in call(theme_catalog_app, "list")[1] if "Electrolysers" in line).endswith(" [tracked]")


def test_track_refuses_in_the_specified_order_ac2_ac3_ac4(world, taxonomies):
    call, ids, dsn = world
    assert call(theme_catalog_app, "track", ids["Water"]) == (1, ["not drafted"])
    draft = taxonomies.create("Draft", ThemeDefinition(name="Draft", description="."), DerivationMethod.MANUAL).taxonomy_id
    drafted = add_candidate(dsn, Row("Draft", "arp-taxonomy", taxonomy_id=draft))
    assert call(theme_catalog_app, "track", drafted) == (1, [f"no ratified version of {draft}"])
    assert call(theme_catalog_app, "track", "tc_000000000000") == (1, ["unknown candidate tc_000000000000"])
    assert call(theme_catalog_app, "untrack", "tc_000000000000") == (1, ["unknown candidate tc_000000000000"])


def test_track_uses_the_ratified_version_not_a_later_draft_ac6(world, taxonomies):
    call, _, dsn = world
    taxonomy_id = ratified_taxonomy(taxonomies, "Two versions", activity("x1", "X", ["x"]))
    taxonomies.new_version(taxonomy_id, ThemeDefinition(name="Two versions", description=".", activities=[
        activity("x1", "X", ["x"]), activity("x2", "Y", ["y"])]), None)
    cid = add_candidate(dsn, Row("Two versions", "arp-taxonomy", taxonomy_id=taxonomy_id))
    assert call(theme_catalog_app, "track", cid) == (0, [f"tracking {cid} with {taxonomy_id} v1 (1 activities)"])


def test_run_counts_matching_texts_per_theme_and_activity_ac7_to_ac11(world):
    call, ids, dsn = world
    assert call(theme_tracking_app, "run", "--period", WEEK) == (0, [f"tracked {WEEK}: 2 of 2 themes matched in 5 texts"])
    document = week_document(dsn)
    electrolysers, solar = entry(document, "Electrolysers"), entry(document, "Solar PV")
    assert document["total_mentions"] == 5
    assert [t["name"] for t in document["themes"]] == sorted(
        [t["name"] for t in document["themes"]], key=lambda n: ids[n])  # candidate id order, no entry for Water
    assert (electrolysers["mention_count"], electrolysers["share"]) == (2, 0.4)
    assert (solar["mention_count"], solar["share"]) == (1, 0.2)
    assert {a["activity_id"]: a["mention_count"] for a in electrolysers["activities"]} == {"a1": 1, "a2": 1}  # i4 has chlor-alkali
    assert (electrolysers["source_counts"], solar["source_counts"]) == ({"news": 2}, {"filings": 1})
    first = next(e for e in electrolysers["evidence"] if e["url"].endswith("/i1"))
    assert (len(electrolysers["evidence"]), first["activity_id"], first["keyword"], first["snippet"]) == (
        2, "a1", "electrolyser", "Acme opens electrolyser plant")


def test_a_second_run_of_a_week_replaces_it_ac12(world):
    call, _, dsn = world
    call(theme_tracking_app, "run", "--period", WEEK)
    SignalStore(dsn).add_items([mention(6, "Gamma builds electrolyser line")])
    assert call(theme_tracking_app, "run", "--period", WEEK) == (0, [f"tracked {WEEK}: 2 of 2 themes matched in 6 texts"])
    assert JsonDocumentRepo(dsn, TRACKING).list_keys() == [WEEK]
    assert entry(week_document(dsn), "Electrolysers")["mention_count"] == 3


def test_run_errors_write_nothing_ac13_ac14_ac15(world):
    call, ids, dsn = world
    assert call(theme_tracking_app, "run", "--period", "2026-W54") == (1, ["bad period"])
    assert call(theme_tracking_app, "run", "--period", "2026-W48") == (1, ["no texts in 2026-W48"])
    for name in ("Electrolysers", "Solar PV"):
        call(theme_catalog_app, "untrack", ids[name])
    assert call(theme_tracking_app, "run", "--period", WEEK) == (1, ["no tracked themes"])
    assert JsonDocumentRepo(dsn, TRACKING).list_keys() == []


def test_snippet_is_the_sentence_of_the_keyword_ac51(world):
    call, _, dsn = world
    SignalStore(dsn).add_items([mention(7, "Acme news", "Plant opens. Acme builds an electrolyser line! More.")])
    call(theme_tracking_app, "run", "--period", WEEK)
    snippets = {e["url"].rsplit("/", 1)[1]: e["snippet"] for e in entry(week_document(dsn), "Electrolysers")["evidence"]}
    assert snippets["i7"] == "Acme builds an electrolyser line!"


def test_list_shows_flag_share_and_counts_ac16_ac17_ac18(world):
    call, ids, dsn = world
    assert call(theme_tracking_app, "list") == (1, ["no tracking"])
    call(theme_tracking_app, "run", "--period", WEEK)
    code, lines = call(theme_tracking_app, "list")
    expected = {"Electrolysers": "new  40.0%  Electrolysers  (2 texts, 0 companies)", "Solar PV": "new  20.0%  Solar PV  (1 texts, 0 companies)"}
    assert (code, lines) == (0, [expected[n] for n in sorted(expected, key=lambda n: ids[n])] + ["2 themes over 1 weeks"])
    SignalStore(dsn).add_items([
        RawMention(source_type=MentionSourceType.GDELT, title=f"Other {i}", text="", url=f"https://example.test/o{i}",
                   published_at="2026-12-09T09:00:00Z") for i in range(4)
    ])
    call(theme_tracking_app, "run", "--period", "2026-W50")
    lines = call(theme_tracking_app, "list")[1]
    assert "cooling  0.0%  Electrolysers  (0 texts, 0 companies)" in lines
    assert lines[-1] == "2 themes over 2 weeks"


def test_trend_flags_follow_the_radar_formula_ac19_ac20():
    accelerating = trend_of([(2, 0.1)] * 4 + [(8, 0.5)], entropy=0.0)
    assert (accelerating.flag, accelerating.baseline_share, accelerating.burst) == ("accelerating", 0.1, 87.889)
    assert trend_of([(1, 0.2)] + [(0, 0.0)] * 6, entropy=0.0).flag == "quiet"  # matched only before the six shown weeks
    assert trend_of([(1, 0.2)], entropy=0.0).flag == "new"
    assert trend_of([(3, 0.3), (3, 0.3), (3, 0.3)], entropy=0.0).flag == "steady"


def test_the_catalog_api_adds_only_the_tracked_key_ac42d(world):
    _, ids, dsn = world
    app.dependency_overrides[deps.get_taxonomy_store] = lambda: None
    try:
        records = {c["name"]: c for c in TestClient(app).get("/api/theme-catalog").json()["candidates"]}
    finally:
        app.dependency_overrides.pop(deps.get_taxonomy_store)
    assert (records["Electrolysers"]["tracked"], records["Water"]["tracked"]) == (True, False)
    assert set(records["Water"]) == {
        "candidate_id", "name", "description", "wikidata_id", "sources", "status", "taxonomy_id", "merged_into", "error", "created_at",
        "tracked",
    }


def test_only_whole_words_and_no_exclusion_match_ac49b():
    plant = activity("a", "A", ["electrolyser"], ["chlor-alkali"])
    texts = ["Electrolyser plant", "electrolyser for chlor-alkali", "electrolysers"]
    assert [activity_match(plant, t) for t in texts] == [True, False, False]


async def _radar_run(tmp_path, pg, monkeypatch, **settings_kw):
    async def no_tags(_mention, _llm):
        return [], None

    monkeypatch.setattr(pipeline_module, "tag_mention", no_tags)
    monkeypatch.setattr(pipeline_module, "current_period", lambda: WEEK)  # the clock of the spec: 2026-12-03
    monkeypatch.setattr(pipeline_module, "get_theme_tracker", lambda: rd_lab.track_after_scan)
    settings = Settings(runs_dir=tmp_path / "runs", emerging_themes_state_dir=tmp_path / "et", **settings_kw)
    run_store = RunStore(pg, settings.runs_dir)
    companies = [CompanyRef(company_id="acme", name="Acme")]
    run_id = create_emerging_themes_run(run_store, companies, "manual")
    store = SignalStore(pg)
    await execute_emerging_themes_run(
        run_id, companies, llm=None, sources=[], settings=settings, run_store=run_store,
        topic_store=pipeline_module.TopicStateStore(tmp_path / "topics"), signal_store=store, fetch=False,
    )
    return run_store.load_manifest(run_id).status.value, store


async def test_a_radar_run_tracks_its_week_and_not_the_empty_one_before_ac21_ac21b(world, tmp_path, monkeypatch):
    _, _, dsn = world
    status, _ = await _radar_run(tmp_path, dsn, monkeypatch)
    assert status == "completed"
    assert JsonDocumentRepo(dsn, TRACKING).list_keys() == [WEEK]
    assert entry(week_document(dsn), "Electrolysers")["mention_count"] == 2


async def test_tracking_can_be_switched_off_ac21c(world, tmp_path, monkeypatch):
    _, _, dsn = world
    await _radar_run(tmp_path, dsn, monkeypatch, theme_tracking_enabled=False)
    assert JsonDocumentRepo(dsn, TRACKING).list_keys() == []


async def test_a_failing_tracker_leaves_the_run_completed_ac22(world, tmp_path, monkeypatch):
    _, _, dsn = world

    def boom(*_args):
        raise RuntimeError("boom")

    monkeypatch.setattr(rd_lab, "track_after_scan", boom)
    status, store = await _radar_run(tmp_path, dsn, monkeypatch)
    assert status == "completed"
    assert store.latest_scans(1)[0].kind == "full"


def test_wire_registers_the_live_tracker():
    from arp.platform.hooks import get_theme_tracker
    from arp.runtime.container import wire

    wire()
    assert get_theme_tracker() is rd_lab.track_after_scan


def _terms(monkeypatch, per_activity: int | None = None) -> list[str]:
    from arp.cli import theme_tracking as cli_module

    settings = Settings(**({} if per_activity is None else {"theme_tracking_query_terms_per_activity": per_activity}))
    monkeypatch.setattr(cli_module, "get_settings", lambda: settings)
    return settings


def test_terms_are_the_first_seed_keywords_per_activity_ac23_ac24(world, monkeypatch):
    call, *_ = world
    _terms(monkeypatch, 2)
    assert call(theme_tracking_app, "terms") == (0, ["electrolyser", "electrolyzer", "green hydrogen", "solar module", "4 terms"])
    _terms(monkeypatch, 1)
    assert call(theme_tracking_app, "terms") == (0, ["electrolyser", "green hydrogen", "solar module", "3 terms"])
    _terms(monkeypatch, 0)
    assert call(theme_tracking_app, "terms") == (0, ["0 terms"])


def test_the_sources_search_their_defaults_then_the_terms_ac25(world, monkeypatch):
    monkeypatch.setattr("arp.platform.hooks._query_terms_provider", rd_lab.tracked_query_terms)
    edgar, gdelt, _rss = default_sources(Settings())
    extra = ["electrolyser", "electrolyzer", "green hydrogen", "solar module"]
    assert edgar._query_terms == [*EDGAR_DEFAULTS, *extra]
    assert gdelt._query_terms == [*GDELT_DEFAULTS, *extra]


def test_the_terms_are_capped_ac50(pg, taxonomies, monkeypatch):
    call = CliRunner()
    for n in range(25):
        taxonomy = ratified_taxonomy(
            taxonomies, f"Theme {n:02d}", activity(f"a{n}", "Act", [f"term {n} one", f"term {n} two"])
        )
        cid = add_candidate(pg, Row(f"Theme {n:02d}", "arp-taxonomy", taxonomy_id=taxonomy))
        assert call.invoke(theme_catalog_app, ["track", cid]).exit_code == 0
    _terms(monkeypatch)
    result = call.invoke(theme_tracking_app, ["terms"])
    lines = result.output.splitlines()
    assert lines[:3] == ["term 0 one", "term 0 two", "term 1 one"]
    assert len(lines) == 41 and lines[-1] == "40 terms"


def test_a_term_repeated_in_another_spelling_is_listed_once(world, taxonomies, monkeypatch):
    call, ids, pg = world
    taxonomy = ratified_taxonomy(taxonomies, "Zeta", activity("z1", "Z", ["Electrolyser", "Zeta unit"]))
    cid = add_candidate(pg, Row("Zeta", "arp-taxonomy", taxonomy_id=taxonomy))
    assert call(theme_catalog_app, "track", cid)[0] == 0
    _terms(monkeypatch)
    assert call(theme_tracking_app, "terms") == (
        0, ["electrolyser", "electrolyzer", "green hydrogen", "solar module", "Zeta unit", "5 terms"]
    )


def test_without_tracked_themes_the_defaults_stay_ac26(pg, monkeypatch):
    monkeypatch.setattr("arp.platform.hooks._query_terms_provider", rd_lab.tracked_query_terms)
    edgar, gdelt, _rss = default_sources(Settings(postgres_dsn=pg))
    assert edgar._query_terms == EDGAR_DEFAULTS and gdelt._query_terms == GDELT_DEFAULTS


def test_a_failing_provider_leaves_the_defaults_ac27(monkeypatch):
    def broken(_settings):
        raise RuntimeError("boom")

    monkeypatch.setattr("arp.platform.hooks._query_terms_provider", broken)
    assert default_sources(Settings())[0]._query_terms == EDGAR_DEFAULTS


def test_wire_registers_the_query_terms_provider():
    from arp.platform.hooks import get_query_terms_provider
    from arp.runtime.container import wire

    wire()
    assert get_query_terms_provider() is rd_lab.tracked_query_terms
