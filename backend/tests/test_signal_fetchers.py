"""Theme Radar signal store, slice b (spec theme-radar-signal-store): fetcher retries, failed_requests,
transport injection, SEC 10 req/s rate limit, RSS User-Agent, and parsing parity (AC-14 through AC-20c)."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from arp.config import Settings
from arp.emerging_themes.ingestion import base as ingestion_base
from arp.emerging_themes.ingestion.edgar_fts import EdgarFullTextSearchSource
from arp.emerging_themes.ingestion.gdelt import GdeltSource
from arp.emerging_themes.ingestion.regulatory_rss import RegulatoryRssSource
from arp.emerging_themes.scheduler import default_sources

SINCE = datetime(2026, 11, 1, tzinfo=UTC)
UA = "Acme research@acme.example"


@pytest.fixture
def zero_retry_delays(monkeypatch):
    monkeypatch.setattr(ingestion_base, "RETRY_DELAYS_SECONDS", (0.0, 0.0))


async def test_ac14_gdelt_retries_429_and_503_then_succeeds(zero_retry_delays):
    calls: list[str] = []
    first_term_responses = [
        httpx.Response(429),
        httpx.Response(503),
        httpx.Response(
            200,
            json={
                "articles": [
                    {"title": "Battery deal 1", "url": "https://n.example/1"},
                    {"title": "Battery deal 2", "url": "https://n.example/2"},
                ]
            },
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        term = request.url.params["query"]
        calls.append(term)
        if term == "t1":
            return first_term_responses.pop(0)
        return httpx.Response(200, json={"articles": []})

    source = GdeltSource(query_terms=["t1", "t2", "t3", "t4"], transport=httpx.MockTransport(handler))
    mentions = await source.fetch(SINCE)

    assert len(mentions) == 2
    assert calls.count("t1") == 3
    assert source.failed_requests == 0


async def test_ac15_gdelt_retries_connect_error_three_times_and_continues(zero_retry_delays):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        term = request.url.params["query"]
        calls.append(term)
        if term == "t1":
            raise httpx.ConnectError("connection refused", request=request)
        return httpx.Response(200, json={"articles": [{"title": f"News {term}", "url": f"https://n.example/{term}"}]})

    source = GdeltSource(query_terms=["t1", "t2", "t3", "t4"], transport=httpx.MockTransport(handler))
    mentions = await source.fetch(SINCE)

    assert calls.count("t1") == 3
    assert len(mentions) == 3
    assert source.failed_requests == 1


async def test_ac16_gdelt_404_not_retried_and_counts_failure(zero_retry_delays):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        term = request.url.params["query"]
        calls.append(term)
        if term == "t1":
            return httpx.Response(404)
        return httpx.Response(200, json={"articles": []})

    source = GdeltSource(query_terms=["t1", "t2"], transport=httpx.MockTransport(handler))
    mentions = await source.fetch(SINCE)

    assert mentions == []
    assert calls.count("t1") == 1
    assert source.failed_requests == 1


async def test_gdelt_and_edgar_non_json_fail_without_retry(zero_retry_delays):
    gdelt_calls = 0

    def bad_json_gdelt(_request: httpx.Request) -> httpx.Response:
        nonlocal gdelt_calls
        gdelt_calls += 1
        return httpx.Response(200, text="<html>not json</html>")

    gdelt = GdeltSource(query_terms=["t1"], transport=httpx.MockTransport(bad_json_gdelt))
    assert await gdelt.fetch(SINCE) == []
    assert gdelt_calls == 1
    assert gdelt.failed_requests == 1

    edgar_calls = 0

    def bad_json_edgar(_request: httpx.Request) -> httpx.Response:
        nonlocal edgar_calls
        edgar_calls += 1
        return httpx.Response(200, text="not json")

    edgar = EdgarFullTextSearchSource(UA, query_terms=["t1"], forms="8-K", transport=httpx.MockTransport(bad_json_edgar))
    assert await edgar.fetch(SINCE) == []
    assert edgar_calls == 1
    assert edgar.failed_requests == 1


async def test_ac17_unpatched_retry_delays_wait_1s_then_2s():
    starts: list[float] = []
    statuses = [503, 503, 200]

    def handler(_request: httpx.Request) -> httpx.Response:
        starts.append(time.monotonic())
        status = statuses.pop(0)
        if status == 200:
            return httpx.Response(200, json={"articles": []})
        return httpx.Response(status)

    source = GdeltSource(query_terms=["t1"], transport=httpx.MockTransport(handler))
    await source.fetch(SINCE)

    assert len(starts) == 3
    assert starts[1] - starts[0] >= 1.0
    assert starts[2] - starts[1] >= 2.0
    assert source.failed_requests == 0


async def test_ac18_edgar_rate_limited_to_10_req_per_second(zero_retry_delays):
    starts: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        starts.append(time.monotonic())
        return httpx.Response(200, json={"hits": {"hits": []}})

    terms = [f"term_{i}" for i in range(25)]
    source = EdgarFullTextSearchSource(UA, query_terms=terms, transport=httpx.MockTransport(handler))
    await source.fetch(SINCE)

    assert len(starts) == 25
    for i in range(len(starts) - 10):
        assert starts[i + 10] - starts[i] >= 0.99


async def test_ac19_default_sources_send_edgar_user_agent_for_edgar_and_rss(zero_retry_delays):
    seen_headers: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append((request.url.host, request.headers.get("User-Agent")))
        if request.url.host == "efts.sec.gov":
            return httpx.Response(200, json={"hits": {"hits": []}})
        return httpx.Response(200, text='<rss version="2.0"><channel></channel></rss>')

    sources = default_sources(Settings(edgar_user_agent=UA), transport=httpx.MockTransport(handler))
    edgar = next(s for s in sources if s.name == "edgar_fts")
    rss = next(s for s in sources if s.name == "regulatory_rss")

    await edgar.fetch(SINCE)
    await rss.fetch(SINCE)

    assert len(seen_headers) == 10
    assert all(ua == UA for _host, ua in seen_headers)


async def test_ac19b_concurrent_edgar_and_sec_rss_share_rate_limiter(zero_retry_delays):
    starts: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        starts.append(time.monotonic())
        if request.url.host == "efts.sec.gov":
            return httpx.Response(200, json={"hits": {"hits": []}})
        return httpx.Response(200, text='<rss version="2.0"><channel></channel></rss>')

    transport = httpx.MockTransport(handler)
    edgar = EdgarFullTextSearchSource(UA, query_terms=[f"q{i}" for i in range(5)], transport=transport)
    rss = RegulatoryRssSource(
        UA,
        feed_urls=["https://www.sec.gov/news/pressreleases.rss"] * 5,
        transport=transport,
    )

    await asyncio.gather(edgar.fetch(SINCE), rss.fetch(SINCE))

    assert len(starts) == 10
    ordered = sorted(starts)
    for prev, curr in zip(ordered, ordered[1:], strict=False):
        assert curr - prev >= 0.099


async def test_ac20_gdelt_parsing_unchanged(zero_retry_delays):
    payload = {"articles": [{"title": "Grid deal", "url": "https://n.example/1"}, {"title": "", "url": "https://n.example/2"}]}
    source = GdeltSource(query_terms=["q"], transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=payload)))
    mentions = await source.fetch(SINCE)

    assert len(mentions) == 1
    m = mentions[0]
    assert m.source_type.value == "gdelt"
    assert m.title == "Grid deal"
    assert m.text == "Grid deal"
    assert m.url == "https://n.example/1"
    assert m.published_at is None
    assert m.published_at_is_estimated is True


async def test_ac20b_edgar_parsing_unchanged(zero_retry_delays):
    payload = {
        "hits": {
            "hits": [
                {
                    "_source": {
                        "display_names": ["Acme Corp (CIK 0000012345)"],
                        "adsh": "0000012345-26-000001",
                        "ciks": ["0000012345"],
                        "root_forms": ["8-K"],
                        "file_date": "2026-11-10",
                    },
                    "highlight": {"text": ["new plant"]},
                }
            ]
        }
    }
    source = EdgarFullTextSearchSource(
        UA, query_terms=["q"], transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=payload))
    )
    mentions = await source.fetch(SINCE)

    assert len(mentions) == 1
    m = mentions[0]
    assert m.source_type.value == "edgar_fts"
    assert m.title == "8-K filed by Acme Corp (CIK 0000012345)"
    assert m.text == "new plant"
    assert m.url == "https://www.sec.gov/Archives/edgar/data/12345/000001234526000001/0000012345-26-000001-index.htm"
    assert m.raw_entity_names == ["Acme Corp"]
    assert m.published_at == "2026-11-10"


async def test_ac20c_rss_parsing_unchanged_and_unparseable_feed_not_a_failure(zero_retry_delays):
    rss_xml = (
        '<rss version="2.0"><channel><item>'
        "<title>Fed statement</title><link>https://r.example/1</link><description>Rates held</description>"
        "</item></channel></rss>"
    )
    source = RegulatoryRssSource(
        UA,
        feed_urls=["https://r.example/feed"],
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, text=rss_xml)),
    )
    mentions = await source.fetch(SINCE)

    assert len(mentions) == 1
    m = mentions[0]
    assert m.source_type.value == "regulatory_rss"
    assert m.title == "Fed statement"
    assert m.text == "Rates held"
    assert m.url == "https://r.example/1"
    assert m.published_at is None
    assert m.published_at_is_estimated is True
    assert source.failed_requests == 0

    # A 200 response with garbage XML gives 0 entries and is NOT counted as a failure.
    broken_xml = RegulatoryRssSource(
        UA,
        feed_urls=["https://r.example/bad", "https://r.example/500"],
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, text="<<<not xml>>>")
            if req.url.path == "/bad"
            else httpx.Response(500)
        ),
    )
    assert await broken_xml.fetch(datetime.now(UTC) - timedelta(days=1)) == []
    assert broken_xml.failed_requests == 1
