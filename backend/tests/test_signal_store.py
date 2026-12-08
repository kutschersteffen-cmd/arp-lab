"""Theme Radar signal store, slices a, c, d (spec theme-radar-signal-store): store, dedupe, embeddings,
full scan reads/cap/recording, light scan, LightScanScheduler, HTTP routes, health metrics, and AC-41."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, pool, text

from arp.api.deps import get_llm_client, get_xbrl_source
from arp.api.main import app
from arp.api.routers import emerging_themes as router
from arp.config import Settings, get_settings
from arp.db.engine import get_engine
from arp.db.migrations import alembic_config, upgrade_head
from arp.emerging_themes import pipeline as pipeline_module
from arp.emerging_themes import scheduler as scheduler_module
from arp.emerging_themes.ingestion import base as ingestion_base
from arp.emerging_themes.ingestion.base import MentionSource
from arp.emerging_themes.pipeline import (
    create_emerging_themes_run,
    execute_emerging_themes_run,
    run_emerging_themes,
    run_light_scan,
)
from arp.emerging_themes.scheduler import EmergingThemesScheduler, LightScanScheduler, default_sources
from arp.emerging_themes.signal_store import SignalStore
from arp.runtime.schedulers import get_emerging_themes_scheduler, get_light_scan_scheduler, get_signal_store
from arp.schemas.common import CompanyRef
from arp.schemas.emerging_themes import (
    ExtractedTag,
    MentionSourceType,
    RawMention,
    SignalScan,
    SignalSourceType,
    TopicCluster,
)
from arp.storage.run_store import RunStore
from arp.storage.topic_store import TopicStateStore
from tests.schedule_store import FakeScheduleStore

T0 = datetime(2000, 1, 1, tzinfo=UTC)
UA = "Acme research@acme.example"


def item(u: str, t: str, x: str, s: MentionSourceType = MentionSourceType.GDELT, **kw) -> RawMention:
    return RawMention(source_type=s, title=t, text=x, url=u, **kw)


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


@pytest.fixture
def embedded(monkeypatch):
    calls: list[list[str]] = []

    def fake(texts: list[str]) -> np.ndarray:
        calls.append(list(texts))
        return np.ones((len(texts), 384), dtype=np.float32)

    monkeypatch.setattr("arp.retrieval.embeddings.embed_texts", fake)
    monkeypatch.setattr(ingestion_base, "RETRY_DELAYS_SECONDS", (0.0, 0.0))
    return calls


@pytest.fixture
def store(pg, embedded):
    return SignalStore(pg)


def _signal_embeddings(dsn: str):
    with get_engine(dsn).connect() as conn:
        return conn.execute(text("SELECT chunk_id, embed_model FROM chunk_embeddings WHERE chunk_id LIKE 'signal:%'")).all()


def test_ac1_ac2_add_items_dedupes_by_hash_and_moves_last_seen(store):
    assert store.add_items([]) == 0
    seen_first = datetime(2026, 11, 1, tzinfo=UTC)
    assert (
        store.add_items(
            [item("https://a.example/1", "T1", "X1"), item("https://a.example/2", "T2", "X2")],
            seen_at=seen_first,
        )
        == 2
    )
    stored = store.read_items(since=T0)
    assert {i.content_hash for i in stored} == {
        sha("https://a.example/1\nT1\nX1"),
        sha("https://a.example/2\nT2\nX2"),
    }
    assert store.add_items([item("https://a.example/1", "T1", "X1")], seen_at=datetime(2026, 11, 2, tzinfo=UTC)) == 0
    first = next(i for i in store.read_items(since=T0) if i.url == "https://a.example/1")
    assert first.first_seen_at == "2026-11-01T00:00:00+00:00"
    assert first.last_seen_at == "2026-11-02T00:00:00+00:00"


def test_ac3_ac4_whitespace_is_normalised_but_text_counts(store):
    assert store.add_items([item("https://u.example", "Solar  cell", "A\n b "), item("https://u.example", " Solar cell", "A b")]) == 1
    assert len(store.read_items(since=T0)) == 1
    assert store.add_items([item("https://v.example", "T", "X1"), item("https://v.example", "T", "X2")]) == 2


def test_ac5_ac5b_ac6_ac6b_source_types_window_and_filter(store):
    assert {v.value for v in SignalSourceType} == {"news", "filings", "regulators", "research", "jobs"}

    store.add_items([
        item("https://a.example", "A", "x", MentionSourceType.GDELT, published_at="2026-11-10T00:00:00+00:00"),
        item("https://c.example", "C", "x", MentionSourceType.REGULATORY_RSS, published_at="2026-11-14T00:00:00+00:00"),
        item("https://d.example", "D", "x", MentionSourceType.EDGAR_FTS, published_at="2026-11-10"),
    ])
    store.add_items([item("https://b.example", "B", "x")], seen_at=datetime(2026, 11, 12, tzinfo=UTC))

    got = store.read_items(since=datetime(2026, 11, 10, tzinfo=UTC), until=datetime(2026, 11, 14, tzinfo=UTC))
    assert [i.content_hash for i in got[:2]] == sorted([sha("https://a.example\nA\nx"), sha("https://d.example\nD\nx")])
    assert got[2].title == "B"
    assert got[2].item_at == "2026-11-12T00:00:00+00:00"
    assert {i.title: i.source_type for i in got} == {
        "A": SignalSourceType.NEWS,
        "D": SignalSourceType.FILINGS,
        "B": SignalSourceType.NEWS,
    }
    assert next(i for i in got if i.title == "D").published_at == "2026-11-10T00:00:00+00:00"

    regs = store.read_items(since=datetime(2026, 11, 1, tzinfo=UTC), source_types=[SignalSourceType.REGULATORS])
    assert [(i.title, i.source_type) for i in regs] == [("C", SignalSourceType.REGULATORS)]


def test_unparseable_published_at_is_null_and_estimated(store):
    store.add_items([item("https://a.example", "A", "x", published_at="yesterday")])
    (got,) = store.read_items(since=T0)
    assert got.published_at is None
    assert got.published_at_is_estimated is True


def test_ac7_only_new_items_are_embedded(store, embedded, pg):
    store.add_items([item("https://u.example", "T", "X")])
    store.add_items([item("https://u.example", "T", "X")])
    assert embedded == [["T\nX"]]
    assert _signal_embeddings(pg) == [
        ("signal:" + sha("https://u.example\nT\nX"), "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
    ]


def test_ac8_embedding_failure_keeps_items(pg, monkeypatch):
    def boom(_texts):
        raise RuntimeError("no model")

    monkeypatch.setattr("arp.retrieval.embeddings.embed_texts", boom)
    store = SignalStore(pg)
    assert store.add_items([item("https://a.example", "A", "x"), item("https://b.example", "B", "x")]) == 2
    assert len(store.read_items(since=T0)) == 2
    assert _signal_embeddings(pg) == []


class _Source(MentionSource):
    name = "fixed"

    def __init__(self, mentions: list[RawMention], *, name: str = "fixed") -> None:
        self.name = name
        self.mentions = mentions
        self.calls = 0

    async def fetch(self, since: datetime) -> list[RawMention]:
        self.calls += 1
        return self.mentions


class _BoomSource(MentionSource):
    name = "boom"

    async def fetch(self, since: datetime) -> list[RawMention]:
        raise RuntimeError("boom")


async def _scan(tmp_path, pg, store, sources, *, fetch: bool = True, llm=None, **settings_kw):
    settings = Settings(runs_dir=tmp_path / "runs", emerging_themes_state_dir=tmp_path / "et", **settings_kw)
    run_store = RunStore(pg, settings.runs_dir)
    companies = [CompanyRef(company_id="acme", name="Acme")]
    run_id = create_emerging_themes_run(run_store, companies, "manual")
    await execute_emerging_themes_run(
        run_id,
        companies,
        llm=llm,
        sources=sources,
        settings=settings,
        run_store=run_store,
        topic_store=TopicStateStore(tmp_path / "topics"),
        signal_store=store,
        fetch=fetch,
    )
    ids = [r["mention_id"] for r in run_store.read_jsonl(run_store.run_dir(run_id) / "mentions.jsonl")]
    return run_id, ids


async def test_ac9_ac29_full_scan_stores_fetched_items_and_records_scan(tmp_path, pg, store, monkeypatch):
    async def no_tags(_mention, _llm):
        return [], None

    monkeypatch.setattr(pipeline_module, "tag_mention", no_tags)
    source = _Source([item(f"https://n.example/{i}", "T", "X") for i in range(5)])
    run_id, ids = await _scan(tmp_path, pg, store, [source])

    assert len(ids) == 5
    assert sorted(ids) == sorted(i.content_hash for i in store.read_items(since=T0))

    scans = store.latest_scans(1)
    assert len(scans) == 1
    assert scans[0].kind == "full"
    assert scans[0].run_id == run_id
    assert scans[0].items_fetched == {"fixed": 5}
    assert scans[0].items_new == {"fixed": 5}
    assert scans[0].unclustered_share == 1.0  # stopped before clustering (too few tags)


async def test_ac10_ac10b_ac10c_full_scan_without_fetch_window_and_cap(tmp_path, pg, store, monkeypatch):
    async def no_tags(_mention, _llm):
        return [], None

    monkeypatch.setattr(pipeline_module, "tag_mention", no_tags)
    now = datetime.now(UTC)
    store.add_items([item(f"https://r.example/{i}", "R", "x") for i in range(3)], seen_at=now - timedelta(days=1))
    store.add_items([item("https://old.example", "O", "x")], seen_at=now - timedelta(days=20))
    source = _Source([item("https://extra.example", "E", "x")])

    run_id, ids = await _scan(tmp_path, pg, store, [source], fetch=False, emerging_themes_lookback_days=14)
    assert source.calls == 0
    assert sorted(ids) == sorted(sha(f"https://r.example/{i}\nR\nx") for i in range(3))

    latest = store.latest_scans(1)[0]
    assert latest.kind == "full"
    assert latest.run_id == run_id
    assert latest.items_fetched == {"fixed": 0}
    assert latest.items_new == {"fixed": 0}
    assert latest.fetch_failures == {"fixed": 0}

    # AC-10b: 5 items with published_at 1, 2, 3, 4, 5 days ago; max_items=3 keeps 1, 2, 3 days old.
    store_items = [
        item(f"https://p.example/{d}", f"P{d}", "x", published_at=(now - timedelta(days=d)).isoformat())
        for d in (1, 2, 3, 4, 5)
    ]
    # Fresh cap test using a dedicated store window (items older than 6 days excluded)
    store.add_items(store_items)
    # Remove r0..r2 interference by using published_at 1..5 hours ago for exact top-3 verification
    recent_five = [
        item(f"https://h.example/{h}", f"H{h}", "x", published_at=(now - timedelta(hours=h)).isoformat())
        for h in (1, 2, 3, 4, 5)
    ]
    store.add_items(recent_five)
    _, capped_ids = await _scan(
        tmp_path, pg, store, [source], fetch=False, emerging_themes_lookback_days=14, emerging_themes_full_scan_max_items=3
    )
    assert set(capped_ids) == {sha(f"https://h.example/{h}\nH{h}\nx") for h in (1, 2, 3)}


async def test_full_scan_early_returns_and_unhandled_exception(tmp_path, pg, store, monkeypatch):
    # Return 1: no mentions -> unclustered_share is None
    empty_source = _Source([], name="gdelt")
    run_id_empty, ids_empty = await _scan(tmp_path, pg, store, [empty_source])
    assert ids_empty == []
    scan_empty = store.latest_scans(1)[0]
    assert scan_empty.run_id == run_id_empty
    assert scan_empty.unclustered_share is None

    # Return 3: ImportError from cluster_tags -> unclustered_share == 1.0
    async def one_tag(mention, _llm):
        return [
            ExtractedTag(
                mention_id=mention.mention_id,
                label="solid-state",
                claim="claim",
                quote=mention.title,
            )
        ], None

    def missing_extras(*_args, **_kwargs):
        raise ImportError("no hdbscan")

    monkeypatch.setattr(pipeline_module, "tag_mention", one_tag)
    monkeypatch.setattr(pipeline_module, "cluster_tags", missing_extras)
    src = _Source([item(f"https://imp.example/{i}", f"T{i}", "X") for i in range(3)], name="gdelt")
    run_id_imp, _ = await _scan(tmp_path, pg, store, [src], emerging_themes_min_cluster_size=2)
    scan_imp = store.latest_scans(1)[0]
    assert scan_imp.run_id == run_id_imp
    assert scan_imp.unclustered_share == 1.0

    # Unhandled exception after step 2 -> records nothing
    def explode(*_args, **_kwargs):
        raise RuntimeError("unexpected crash")

    monkeypatch.setattr(pipeline_module, "cluster_tags", explode)
    count_before = len(store.latest_scans(50))
    with pytest.raises(RuntimeError, match="unexpected crash"):
        await _scan(tmp_path, pg, store, [src], fetch=False, emerging_themes_min_cluster_size=2)
    assert len(store.latest_scans(50)) == count_before


async def test_ac34_full_scan_unclustered_share_exact(tmp_path, pg, store, monkeypatch, fake_llm):
    async def one_tag(mention, _llm):
        return [
            ExtractedTag(
                mention_id=mention.mention_id,
                label="grid storage",
                claim="Grid storage expansion",
                entity_names=["Acme"],
                quote=mention.title,
            )
        ], None

    def cluster_six(tags, _mentions_by_id, _company_ids_by_mention, period, *, min_cluster_size, stability_reruns):
        chosen = tags[:6]
        return [
            TopicCluster(
                cluster_id="cl_1",
                period=period,
                representative_label="grid storage",
                member_tag_ids=[t.tag_id for t in chosen],
                member_labels=[t.label for t in chosen],
                company_ids=["acme"],
                mention_count=6,
                source_types=[MentionSourceType.GDELT],
                centroid=[],
                stability_score=0.9,
            )
        ]

    monkeypatch.setattr(pipeline_module, "tag_mention", one_tag)
    monkeypatch.setattr(pipeline_module, "cluster_tags", cluster_six)

    src = _Source([item(f"https://u.example/{i}", f"T{i}", f"X{i}") for i in range(10)], name="gdelt")
    settings = Settings(
        runs_dir=tmp_path / "runs",
        emerging_themes_state_dir=tmp_path / "et",
        emerging_themes_min_cluster_size=2,
        emerging_themes_min_action_score=1.0,  # forces build_candidate to yield no candidate without LLM call
    )
    run_store = RunStore(pg, settings.runs_dir)
    topic_store = TopicStateStore(tmp_path / "topics")
    run_id = await run_emerging_themes(
        [CompanyRef(company_id="acme", name="Acme")],
        llm=fake_llm({}),
        sources=[src],
        settings=settings,
        run_store=run_store,
        topic_store=topic_store,
        signal_store=store,
    )
    scan = store.latest_scans(1)[0]
    assert scan.kind == "full"
    assert scan.run_id == run_id
    assert scan.unclustered_share == 0.4


def test_ac11_post_run_without_fetch_calls_no_source(pg, store, monkeypatch, tmp_path):
    monkeypatch.setenv("ARP_EMERGING_THEMES_STATE_DIR", str(tmp_path / "et"))
    get_settings.cache_clear()
    source = _Source([item("https://x.example", "X", "x")])
    tasks = []
    monkeypatch.setattr(router, "default_sources", lambda _settings: [source])
    monkeypatch.setattr(router, "get_job_launcher", lambda: SimpleNamespace(launch=lambda _id, job, **_: tasks.append(job())))
    app.dependency_overrides.update(
        {get_signal_store: lambda: store, get_llm_client: lambda: None, get_xbrl_source: lambda: None}
    )
    try:
        r = TestClient(app).post(
            "/api/emerging-themes/runs",
            json={"companies": [{"company_id": "a", "name": "A"}], "fetch": False},
        )
    finally:
        for dep in (get_signal_store, get_llm_client, get_xbrl_source):
            app.dependency_overrides.pop(dep, None)
    assert r.status_code == 200
    assert r.json()["run_id"]
    asyncio.run(tasks[0])
    assert source.calls == 0


def _light_scan_transport(gdelt_starts: list[str] | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "api.gdeltproject.org":
            if gdelt_starts is not None:
                gdelt_starts.append(request.url.params["startdatetime"])
            return httpx.Response(
                200,
                json={
                    "articles": [
                        {"title": "Article One", "url": "https://g.example/1"},
                        {"title": "Article Two", "url": "https://g.example/2"},
                    ]
                },
            )
        if host == "efts.sec.gov":
            return httpx.Response(200, json={"hits": {"hits": []}})
        slug = request.url.host.replace(".", "-")
        xml = (
            '<rss version="2.0"><channel><item>'
            f"<title>Release {slug}</title><link>https://{request.url.host}/item</link><description>Text {slug}</description>"
            "</item></channel></rss>"
        )
        return httpx.Response(200, text=xml)

    return httpx.MockTransport(handler)


async def test_ac21_ac22_ac23_ac24_ac35_run_light_scan(pg, store, tmp_path):
    gdelt_starts: list[str] = []
    settings = Settings(
        runs_dir=tmp_path / "runs",
        emerging_themes_state_dir=tmp_path / "et",
        edgar_user_agent=UA,
        emerging_themes_light_scan_lookback_days=2,
    )
    run_store = RunStore(pg, settings.runs_dir)
    topic_store = TopicStateStore(settings.emerging_themes_state_dir / "topics", dsn=pg)
    runs_before = run_store.list_runs("emerging_themes")
    periods_before = topic_store.list_periods()

    sources = default_sources(settings, transport=_light_scan_transport(gdelt_starts))
    scan1 = await run_light_scan(sources, store, settings)

    assert scan1.kind == "light"
    assert scan1.run_id is None
    assert scan1.items_fetched == {"edgar_fts": 0, "gdelt": 8, "regulatory_rss": 5}
    assert scan1.items_new == {"edgar_fts": 0, "gdelt": 2, "regulatory_rss": 5}
    assert scan1.unclustered_share is None
    assert store.latest_scans(1) == [scan1]

    # AC-23: run_store & topic_store untouched
    assert run_store.list_runs("emerging_themes") == runs_before
    assert topic_store.list_periods() == periods_before

    # AC-24: GDELT startdatetime within 5 minutes of now - 48h
    expected = datetime.now(UTC) - timedelta(days=2)
    assert len(gdelt_starts) == 4
    for raw_dt in gdelt_starts:
        parsed = datetime.strptime(raw_dt, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
        assert abs((parsed - expected).total_seconds()) < 300

    # AC-22: second identical scan -> items_new == 0 for all sources, items_fetched unchanged
    scan2 = await run_light_scan(sources, store, settings)
    assert scan2.items_fetched == {"edgar_fts": 0, "gdelt": 8, "regulatory_rss": 5}
    assert scan2.items_new == {"edgar_fts": 0, "gdelt": 0, "regulatory_rss": 0}


async def test_ac31_ac32_ac33_light_scan_health_metrics(store):
    settings = Settings(edgar_user_agent=UA)

    # AC-31: GDELT 404 x4 -> fetch_failures == {"edgar_fts": 0, "gdelt": 4, "regulatory_rss": 0}
    def ac31_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.gdeltproject.org":
            return httpx.Response(404)
        if request.url.host == "efts.sec.gov":
            return httpx.Response(200, json={"hits": {"hits": []}})
        return httpx.Response(200, text='<rss version="2.0"><channel></channel></rss>')

    scan31 = await run_light_scan(default_sources(settings, transport=httpx.MockTransport(ac31_handler)), store, settings)
    assert scan31.fetch_failures == {"edgar_fts": 0, "gdelt": 4, "regulatory_rss": 0}

    # AC-32: source raising RuntimeError does not abort scan
    gdelt_one = _Source([item("https://g.example/one", "One", "One")], name="gdelt")
    scan32 = await run_light_scan([_BoomSource(), gdelt_one], store, settings)
    assert scan32.fetch_failures == {"boom": 1, "gdelt": 0}
    assert scan32.items_new == {"boom": 0, "gdelt": 1}


async def test_ac33_lag_hours_exact(pg, embedded):
    store = SignalStore(pg)
    assert store.lag_hours_by_source([], datetime.now(UTC)) == {}

    now = datetime.now(UTC)
    store.add_items(
        [item("https://r.example/1", "Fed statement", "Rates held", MentionSourceType.REGULATORY_RSS)],
        seen_at=now - timedelta(hours=30),
    )

    rss_xml = (
        '<rss version="2.0"><channel><item>'
        "<title>Fed statement</title><link>https://r.example/1</link><description>Rates held</description>"
        "</item></channel></rss>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.gdeltproject.org":
            return httpx.Response(200, json={"articles": [{"title": "Fresh", "url": "https://g.example/fresh"}]})
        if request.url.host == "efts.sec.gov":
            return httpx.Response(200, json={"hits": {"hits": []}})
        return httpx.Response(200, text=rss_xml)

    settings = Settings(edgar_user_agent=UA)
    scan = await run_light_scan(default_sources(settings, transport=httpx.MockTransport(handler)), store, settings)
    assert scan.lag_hours == {"edgar_fts": None, "gdelt": 0.0, "regulatory_rss": 30.0}


def test_ac25_ac26_ac27_schedule_endpoints(pg, tmp_path, monkeypatch):
    monkeypatch.setenv("ARP_EMERGING_THEMES_STATE_DIR", str(tmp_path / "fresh_state"))
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    get_settings.cache_clear()
    get_signal_store.cache_clear()

    client = TestClient(app)

    # AC-25
    r_get = client.get("/api/emerging-themes/light-scan-schedule")
    assert r_get.status_code == 200
    assert r_get.json() == {
        "enabled": False,
        "interval_hours": 24.0,
        "last_scan_id": None,
        "next_run_at": None,
    }

    # AC-26
    r_put = client.put("/api/emerging-themes/light-scan-schedule", json={"enabled": True, "interval_hours": 24})
    assert r_put.status_code == 200
    assert r_put.json()["enabled"] is True

    r_get2 = client.get("/api/emerging-themes/light-scan-schedule")
    assert r_get2.status_code == 200
    assert r_get2.json()["enabled"] is True

    # Invalid interval_hours <= 0 -> 422
    r_bad = client.put("/api/emerging-themes/light-scan-schedule", json={"enabled": True, "interval_hours": 0})
    assert r_bad.status_code == 422
    assert r_bad.json()["detail"] == "Interval must be greater than 0 hours."

    # AC-27 (Anti-goal A1: weekly schedule unchanged)
    r_weekly = client.get("/api/emerging-themes/schedule")
    assert r_weekly.status_code == 200
    assert r_weekly.json()["enabled"] is False
    assert r_weekly.json()["interval_hours"] == 168.0

    # Verify cache_clear helpers exist and work cleanly
    get_light_scan_scheduler.cache_clear()
    get_emerging_themes_scheduler.cache_clear()


async def test_ac28_light_scan_scheduler_records_last_scan_id(pg, store, tmp_path, monkeypatch):
    settings = Settings(emerging_themes_state_dir=tmp_path / "et", emerging_themes_light_scan_enabled=True)
    stub = _Source([item("https://s.example/1", "Sched item", "Body")], name="gdelt")
    monkeypatch.setattr(scheduler_module, "default_sources", lambda _s: [stub])

    sched = LightScanScheduler(settings, store, config_store=FakeScheduleStore())
    cfg = sched.load_config()
    assert cfg.enabled is True
    assert cfg.interval_hours == 24.0

    await sched._run_scheduled()
    reloaded = sched.load_config()
    scans = store.latest_scans(1)
    assert len(scans) == 1
    assert reloaded.last_scan_id == scans[0].scan_id


async def test_emerging_themes_scheduler_forwards_signal_store(pg, store, tmp_path, monkeypatch):
    universe = tmp_path / "u.csv"
    universe.write_text("company_id,name\nacme,Acme\n")
    settings = Settings(
        runs_dir=tmp_path / "runs",
        emerging_themes_state_dir=tmp_path / "et",
        emerging_themes_schedule_enabled=True,
        emerging_themes_schedule_universe_path=universe,
    )
    captured: dict = {}

    async def fake_run(*args, **kwargs):
        captured.update(kwargs)
        return "run_sched_1"

    monkeypatch.setattr(scheduler_module, "run_emerging_themes", fake_run)
    sched = EmergingThemesScheduler(
        settings,
        RunStore(pg, settings.runs_dir),
        TopicStateStore(tmp_path / "topics"),
        llm_factory=lambda: None,
        signal_store=store,
        config_store=FakeScheduleStore(),
    )
    await sched._run_scheduled()
    assert captured["signal_store"] is store
    assert sched.load_config().last_run_id == "run_sched_1"


def test_ac36_ac37_health_endpoint(pg, store, tmp_path, monkeypatch):
    monkeypatch.setenv("ARP_EMERGING_THEMES_STATE_DIR", str(tmp_path / "health_state"))
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    get_settings.cache_clear()
    get_signal_store.cache_clear()

    client = TestClient(app)

    # AC-37: no scans -> 200 {"scans": []}
    r_empty = client.get("/api/emerging-themes/health")
    assert r_empty.status_code == 200
    assert r_empty.json() == {"scans": []}

    # AC-36: 12 scans with distinct finished_at
    base = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
    for i in range(12):
        started = base + timedelta(hours=i)
        finished = started + timedelta(minutes=5)
        store.record_scan(
            SignalScan(
                scan_id=f"scan_{i:02d}",
                kind="light",
                run_id=None,
                started_at=started.isoformat(),
                finished_at=finished.isoformat(),
                items_fetched={"gdelt": i},
                items_new={"gdelt": i},
                fetch_failures={"gdelt": 0},
                lag_hours={"gdelt": 0.0},
                unclustered_share=None,
            )
        )

    r10 = client.get("/api/emerging-themes/health")
    assert r10.status_code == 200
    scans10 = r10.json()["scans"]
    assert len(scans10) == 10
    assert [s["scan_id"] for s in scans10] == [f"scan_{i:02d}" for i in range(11, 1, -1)]

    r3 = client.get("/api/emerging-themes/health?limit=3")
    assert r3.status_code == 200
    assert [s["scan_id"] for s in r3.json()["scans"]] == ["scan_11", "scan_10", "scan_09"]

    assert client.get("/api/emerging-themes/health?limit=0").status_code == 422
    assert client.get("/api/emerging-themes/health?limit=51").status_code == 422


def test_record_scan_invalid_timestamp_raises(store):
    with pytest.raises(ValueError, match="Invalid ISO 8601 timestamp"):
        store.record_scan(
            SignalScan(
                scan_id="scan_bad",
                kind="light",
                run_id=None,
                started_at="not-a-timestamp",
                finished_at="2026-11-01T00:00:00+00:00",
                items_fetched={},
                items_new={},
            )
        )


def test_ac13_ac41_legacy_signal_scans_upgrade_and_read_coercion(pg):
    # Create a fresh, isolated database at the baseline, swap its signal_scans for a legacy one without
    # fetch_failures / lag_hours / unclustered_share, insert one row, then upgrade to head twice (0002 adds the columns).
    fresh_db = f"t_ac41_{uuid.uuid4().hex[:10]}"
    schema_dsn = make_url(pg).set(database=fresh_db).render_as_string(hide_password=False)
    schema = "public"

    admin_engine = create_engine(pg, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {fresh_db}"))
    command.upgrade(alembic_config(schema_dsn), "0001_baseline")
    with create_engine(schema_dsn, poolclass=pool.NullPool).begin() as conn:
        conn.execute(text(f'DROP TABLE "{schema}".signal_scans'))
        conn.execute(
            text(
                f"""
                CREATE TABLE "{schema}".signal_scans (
                    scan_id VARCHAR PRIMARY KEY,
                    kind VARCHAR NOT NULL,
                    run_id VARCHAR,
                    started_at TIMESTAMPTZ NOT NULL,
                    finished_at TIMESTAMPTZ NOT NULL,
                    items_fetched JSONB NOT NULL,
                    items_new JSONB NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                f"""
                INSERT INTO "{schema}".signal_scans
                    (scan_id, kind, run_id, started_at, finished_at, items_fetched, items_new)
                VALUES
                    ('scan_legacy', 'light', NULL, '2026-11-20T00:00:00+00:00', '2026-11-20T00:05:00+00:00',
                     '{{"gdelt": 3}}'::jsonb, '{{"gdelt": 1}}'::jsonb)
                """
            )
        )

    try:
        # AC-13 & AC-41: the upgrade run twice is idempotent and adds the three columns to signal_scans
        upgrade_head(schema_dsn)
        upgrade_head(schema_dsn)

        with get_engine(schema_dsn).connect() as conn:
            cols = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = :schema AND table_name = 'signal_scans'"
                    ),
                    {"schema": schema},
                ).all()
            }
            tables = {
                row[0]
                for row in conn.execute(
                    text("SELECT table_name FROM information_schema.tables WHERE table_schema = :schema"),
                    {"schema": schema},
                ).all()
            }
        assert {"signal_items", "signal_scans"} <= tables
        assert {"fetch_failures", "lag_hours", "unclustered_share"} <= cols

        legacy_store = SignalStore(schema_dsn)
        (scan,) = legacy_store.latest_scans(1)
        assert scan.scan_id == "scan_legacy"
        assert scan.fetch_failures == {}
        assert scan.lag_hours == {}
        assert scan.unclustered_share is None
    finally:
        get_engine(schema_dsn).dispose()
        with admin_engine.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {fresh_db} WITH (FORCE)"))
