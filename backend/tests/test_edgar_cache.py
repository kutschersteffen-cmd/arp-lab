import hashlib
import json
import time

import httpx
import pytest

from arp.ingestion import edgar as edgar_module
from arp.ingestion.edgar import EdgarDocumentSource
from arp.platform.storage.document_blob_store import LocalBlobStore
from arp.platform.storage.indexing_config import IndexingConfig
from arp.schemas.common import CompanyRef, DocType
from arp.storage.document_store import DocumentContentStore, derive_doc_id
from tests.postgres_helpers import pg_dsn

pytestmark = pytest.mark.usefixtures("pg")


class _FailingClient:
    """Same shape as tests/test_source_fetch_cache.py's fake -- if a test
    using this reaches the network, .get() raises immediately rather than
    hanging in a sandboxed environment."""

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    async def get(self, *args, **kwargs):
        raise httpx.ConnectError("simulated network failure")


def _write_submissions_cache(cache_dir, cik10, submissions, fetched_at=None):
    cache_dir.mkdir(parents=True, exist_ok=True)
    payload = {"_fetched_at": fetched_at if fetched_at is not None else time.time(), "data": submissions}
    (cache_dir / f"submissions_{cik10}.json").write_text(json.dumps(payload))


_SUBMISSIONS = {
    "filings": {
        "recent": {
            "form": ["10-K"],
            "accessionNumber": ["0000320193-24-000001"],
            "primaryDocument": ["aapl-10k.htm"],
            "filingDate": ["2024-01-01"],
            "acceptanceDateTime": ["2024-01-01T16:30:12.000Z"],
        }
    }
}
_ACCESSION = "000032019324000001"
_PRIMARY_DOC = "aapl-10k.htm"


async def test_cached_submissions_and_filing_make_no_http_call(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    source = EdgarDocumentSource(user_agent="test-agent test@example.com", cache_dir=cache_dir, content_store=store)

    _write_submissions_cache(cache_dir, "0000320193", _SUBMISSIONS)
    content_key = hashlib.sha256(f"edgar:{_ACCESSION}/{_PRIMARY_DOC}".encode()).hexdigest()
    store.store(
        content_key,
        key_kind="edgar_accession",
        parser_version=edgar_module._edgar_parser_version(),
        source_suffix=".htm",
        byte_size=100,
        text="Cached filing text about green capex.",
        page_breaks=[],
    )

    monkeypatch.setattr(edgar_module.httpx, "AsyncClient", _FailingClient)

    company = CompanyRef(company_id="apple", name="Apple Inc.", cik="320193")
    docs = await source.fetch(company)

    assert len(docs) == 1
    assert docs[0].full_text == "Cached filing text about green capex."
    assert docs[0].published_at == "2024-01-01T16:30:12.000Z"  # acceptance time, not the filing date


async def test_expired_submissions_cache_is_refetched(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    source = EdgarDocumentSource(
        user_agent="test-agent test@example.com", cache_dir=cache_dir, content_store=store, submissions_ttl_hours=24.0
    )
    _write_submissions_cache(cache_dir, "0000320193", _SUBMISSIONS, fetched_at=time.time() - 25 * 3600)

    monkeypatch.setattr(edgar_module.httpx, "AsyncClient", _FailingClient)

    company = CompanyRef(company_id="apple", name="Apple Inc.", cik="320193")
    # The stale submissions cache is not used, so this must fall through
    # to a real network attempt -- which the fake client fails cleanly,
    # proving staleness (not just presence) gates the cache.
    try:
        await source.fetch(company)
        raised = False
    except httpx.ConnectError:
        raised = True
    assert raised


async def test_edgar_doc_id_is_stable_across_fetches(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    source = EdgarDocumentSource(user_agent="test-agent test@example.com", cache_dir=cache_dir, content_store=store)

    _write_submissions_cache(cache_dir, "0000320193", _SUBMISSIONS)
    content_key = hashlib.sha256(f"edgar:{_ACCESSION}/{_PRIMARY_DOC}".encode()).hexdigest()
    store.store(
        content_key,
        key_kind="edgar_accession",
        parser_version=edgar_module._edgar_parser_version(),
        source_suffix=".htm",
        byte_size=100,
        text="Filing text.",
        page_breaks=[],
    )
    monkeypatch.setattr(edgar_module.httpx, "AsyncClient", _FailingClient)

    company = CompanyRef(company_id="apple", name="Apple Inc.", cik="320193")
    first = await source.fetch(company)
    second = await source.fetch(company)

    assert first[0].doc_id == second[0].doc_id
    assert first[0].doc_id.startswith("doc_")


async def test_indexing_config_hooks_on_cache_hit_does_not_reupload(tmp_path, monkeypatch):
    """A parsed-content cache hit means the filing was already registered
    and archived on some earlier fetch -- there's no new raw_bytes to archive
    a second time."""
    upload_calls = []
    monkeypatch.setattr(
        "arp.platform.storage.document_blob_store.blob_store_for", lambda config: type("S", (), {"exists": lambda self, k: True})()
    )
    monkeypatch.setattr(
        "arp.platform.storage.document_blob_store.upload_or_fail", lambda *a, **k: upload_calls.append((a, k))
    )
    cache_dir = tmp_path / "cache"
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    config = IndexingConfig()
    source = EdgarDocumentSource(user_agent="test-agent test@example.com", cache_dir=cache_dir, content_store=store, indexing_config=config)

    _write_submissions_cache(cache_dir, "0000320193", _SUBMISSIONS)
    content_key = hashlib.sha256(f"edgar:{_ACCESSION}/{_PRIMARY_DOC}".encode()).hexdigest()
    store.store(
        content_key, key_kind="edgar_accession", parser_version=edgar_module._edgar_parser_version(),
        source_suffix=".htm", byte_size=100, text="Cached filing text.", page_breaks=[],
    )
    monkeypatch.setattr(edgar_module.httpx, "AsyncClient", _FailingClient)
    # Already registered and archived on an earlier fetch.
    doc_id = derive_doc_id("apple", DocType.ANNUAL_REPORT_10K.value, content_key)
    store.register_document(
        doc_id=doc_id, company_id="apple", doc_type=DocType.ANNUAL_REPORT_10K.value, content_key=content_key,
        title="t", local_path=None, source_url="u",
    )
    store.set_storage_uri(doc_id, "file:///already")

    company = CompanyRef(company_id="apple", name="Apple Inc.", cik="320193")
    await source.fetch(company)

    assert upload_calls == []


async def test_indexing_config_hooks_on_fresh_fetch_archives_raw_bytes(tmp_path, monkeypatch):
    upload_calls = []
    monkeypatch.setattr("arp.platform.storage.document_blob_store.blob_store_for", lambda config: None)
    monkeypatch.setattr(
        "arp.platform.storage.document_blob_store.upload_or_fail",
        lambda store, content_key, data: upload_calls.append((content_key, data)) or "s3://arp-documents/fake",
    )
    cache_dir = tmp_path / "cache"
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    config = IndexingConfig()
    source = EdgarDocumentSource(user_agent="test-agent test@example.com", cache_dir=cache_dir, content_store=store, indexing_config=config)
    _write_submissions_cache(cache_dir, "0000320193", _SUBMISSIONS)

    async def fake_get_and_extract_text(self, client, url):
        return "Freshly fetched filing text.", b"raw html bytes"

    monkeypatch.setattr(EdgarDocumentSource, "_get_and_extract_text", fake_get_and_extract_text)

    company = CompanyRef(company_id="apple", name="Apple Inc.", cik="320193")
    docs = await source.fetch(company)

    assert len(upload_calls) == 1
    assert upload_calls[0][1] == b"raw html bytes"
    assert store.resolve_document(docs[0].doc_id).storage_uri == "s3://arp-documents/fake"


async def test_unsafe_company_id_is_rejected_without_a_network_call(tmp_path, monkeypatch):
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    source = EdgarDocumentSource(user_agent="test-agent test@example.com", cache_dir=tmp_path / "cache", content_store=store)
    monkeypatch.setattr(edgar_module.httpx, "AsyncClient", _FailingClient)

    company = CompanyRef(company_id="../../../../etc/cron.d", name="Bad", cik="320193")
    docs = await source.fetch(company)

    assert docs == []


async def test_no_content_store_behaves_exactly_as_before(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    source = EdgarDocumentSource(user_agent="test-agent test@example.com", cache_dir=cache_dir)
    _write_submissions_cache(cache_dir, "0000320193", _SUBMISSIONS)

    async def fake_get_and_extract_text(self, client, url):
        return "Fresh text every time, no cache.", b"raw bytes"

    monkeypatch.setattr(EdgarDocumentSource, "_get_and_extract_text", fake_get_and_extract_text)

    company = CompanyRef(company_id="apple", name="Apple Inc.", cik="320193")
    docs = await source.fetch(company)

    assert len(docs) == 1
    assert docs[0].full_text == "Fresh text every time, no cache."
    # random default doc_id, exactly like before this phase
    assert docs[0].doc_id.startswith("doc_")


_TWO = {
    "filings": {
        "recent": {
            "form": ["10-K", "DEF 14A"],
            "accessionNumber": ["0000320193-24-000001", "0000320193-24-000002"],
            "primaryDocument": ["a.htm", "b.htm"],
            "filingDate": ["2024-01-01", "2024-02-01"],
        }
    }
}


def _setup(tmp_path, monkeypatch, submissions, blobs):
    cache_dir = tmp_path / "cache"
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    config = IndexingConfig(blob_store_dir=blobs)
    source = EdgarDocumentSource(user_agent="t t@example.com", cache_dir=cache_dir, content_store=store, indexing_config=config)
    _write_submissions_cache(cache_dir, "0000320193", submissions)

    async def fake(self, client, url):
        return f"text of {url}", f"bytes of {url}".encode()

    monkeypatch.setattr(EdgarDocumentSource, "_get_and_extract_text", fake)
    monkeypatch.setattr(edgar_module.httpx, "AsyncClient", lambda *a, **k: _FailingClient())
    return source, store


COMPANY = CompanyRef(company_id="apple", name="Apple Inc.", cik="320193")


async def test_edgar_real_store_keys_blob_by_sha256_of_bytes(tmp_path, monkeypatch):
    source, store = _setup(tmp_path, monkeypatch, _SUBMISSIONS, tmp_path / "blobs")
    (doc,) = await source.fetch(COMPANY)
    raw = f"bytes of {doc.source_url}".encode()
    key = hashlib.sha256(raw).hexdigest()
    assert LocalBlobStore(tmp_path / "blobs").get(key) == raw
    assert store.resolve_document(doc.doc_id).storage_uri.startswith("file://")


async def test_edgar_store_failure_then_retry_archives_before_returning(tmp_path, monkeypatch):
    blobs = tmp_path / "blobs"
    blobs.write_text("not a dir")  # store fails on the first fetch
    source, store = _setup(tmp_path, monkeypatch, _SUBMISSIONS, blobs)
    assert await source.fetch(COMPANY) == []
    blobs.unlink()
    (doc,) = await source.fetch(COMPANY)  # parse cache hit, but no blob yet -> re-fetch and archive
    assert store.resolve_document(doc.doc_id).storage_uri.startswith("file://")


async def test_edgar_one_failing_filing_does_not_abort_the_other(tmp_path, monkeypatch):
    source, _ = _setup(tmp_path, monkeypatch, _TWO, tmp_path / "blobs")
    from arp.platform.storage import document_blob_store as dbs
    orig = dbs.upload_or_fail

    def flaky(store, key, data):
        if b"b.htm" in data:
            raise dbs.CaptureStoreError("boom")
        return orig(store, key, data)

    monkeypatch.setattr(dbs, "upload_or_fail", flaky)
    docs = await source.fetch(COMPANY)
    assert [d.title for d in docs] == ["Apple Inc. 10-K (2024-01-01)"]


async def test_edgar_lost_blob_is_archived_again(tmp_path, monkeypatch):
    # The registry still names a storage_uri, but the blob itself is gone: re-fetch and re-archive.
    source, store = _setup(tmp_path, monkeypatch, _SUBMISSIONS, tmp_path / "blobs")
    (doc,) = await source.fetch(COMPANY)
    key = hashlib.sha256(f"bytes of {doc.source_url}".encode()).hexdigest()
    blob = tmp_path / "blobs" / key[:2] / key
    blob.unlink()
    (doc,) = await source.fetch(COMPANY)
    assert blob.read_bytes() == f"bytes of {doc.source_url}".encode()


async def test_edgar_document_reads_us_number_convention(tmp_path, monkeypatch):
    from arp.extraction.aggregator import build_extracted_fields
    from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
    from arp.extraction.verifier_agent import VerifierOutput
    from arp.schemas.common import Citation
    from arp.schemas.datapoints import FieldDefinition
    from arp.schemas.review import ReasonCode

    cache_dir = tmp_path / "cache"
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    source = EdgarDocumentSource(user_agent="test-agent test@example.com", cache_dir=cache_dir, content_store=store)
    _write_submissions_cache(cache_dir, "0000320193", _SUBMISSIONS)
    content_key = hashlib.sha256(f"edgar:{_ACCESSION}/{_PRIMARY_DOC}".encode()).hexdigest()
    text = "Total net sales were $383,285 million."
    store.store(content_key, key_kind="edgar_accession", parser_version=edgar_module._edgar_parser_version(),
                source_suffix=".htm", byte_size=100, text=text, page_breaks=[])
    monkeypatch.setattr(edgar_module.httpx, "AsyncClient", _FailingClient)
    [doc] = await source.fetch(CompanyRef(company_id="apple", name="Apple Inc.", cik="320193"))
    assert (doc.language, doc.decimal) == ("en", "point")

    field = FieldDefinition(field_id="rev", name="Revenue", description="d", data_type="currency_amount",
                            extraction_instructions="x", unit="USD")
    cit = Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote=text)
    draft = ExtractionDraft(values=[PeriodValue(value=383285.0, raw_value_text="$383,285 million", citations=[cit])],
                            confidence=0.9)
    [f] = build_extracted_fields(field, draft, VerifierOutput(agrees=True, confidence=0.9, notes=""),
                                 {doc.doc_id: doc}, fuzzy_threshold=0.9, confidence_review_threshold=0.6)
    assert ReasonCode.NUMBER_LOCALE_AMBIGUOUS not in f.review_reasons


async def test_text_cached_under_an_older_parser_version_is_parsed_again(tmp_path, monkeypatch):  # spec 2026-11-04 AC-6
    ixbrl = (
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"><body>'
        "<p>(In millions)</p><table><tr><td>Research and development</td><td>"
        '<ix:nonFraction name="us-gaap:ResearchAndDevelopmentExpense" contextRef="c-1">1,894</ix:nonFraction>'
        "</td></tr></table></body></html>"
    )

    class _Client(_FailingClient):
        async def get(self, url, *args, **kwargs):
            if url.endswith(_PRIMARY_DOC):
                return httpx.Response(200, text=ixbrl)
            raise httpx.ConnectError("simulated network failure")

    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    source = EdgarDocumentSource(
        user_agent="test-agent test@example.com", cache_dir=tmp_path / "cache", content_store=store,
        request_delay_seconds=0,
    )
    _write_submissions_cache(tmp_path / "cache", "0000320193", _SUBMISSIONS)
    content_key = hashlib.sha256(f"edgar:{_ACCESSION}/{_PRIMARY_DOC}".encode()).hexdigest()
    old_version = edgar_module._edgar_parser_version().replace("logic=3", "logic=2")
    assert old_version != edgar_module._edgar_parser_version()
    store.store(content_key, key_kind="edgar_accession", parser_version=old_version,
                source_suffix=".htm", byte_size=100, text="STALE", page_breaks=[])
    monkeypatch.setattr(edgar_module.httpx, "AsyncClient", _Client)

    [doc] = await source.fetch(CompanyRef(company_id="apple", name="Apple Inc.", cik="320193"))

    assert "1,894" in doc.full_text
    assert "STALE" not in doc.full_text


class _BlockPageClient(_FailingClient):
    """A proxy that answers instead of refusing: `status`, and an HTML page where JSON should be."""

    status = 200

    async def get(self, *args, **kwargs):
        status = self.status

        class _Resp:
            status_code = status
            text = "<html>Blocked by policy</html>"

            def raise_for_status(self):
                if status >= 400 and status != 404:
                    raise httpx.HTTPStatusError("blocked", request=None, response=None)

            def json(self):
                return json.loads(self.text)

        return _Resp()


def _store_filing(store, key_name, text, last_seen=None):
    """A registered SEC 10-K of Apple; text=None leaves its parse out of the store."""
    content_key = hashlib.sha256(f"edgar:{key_name}/{_PRIMARY_DOC}".encode()).hexdigest()
    if text is not None:
        store.store(content_key, key_kind="edgar_accession", parser_version=edgar_module._edgar_parser_version(),
                    source_suffix=".htm", byte_size=100, text=text, page_breaks=[])
    url = f"https://www.sec.gov/Archives/edgar/data/320193/{key_name}/{_PRIMARY_DOC}"
    doc_id = store.register_document(
        doc_id=derive_doc_id("apple", DocType.ANNUAL_REPORT_10K.value, content_key), company_id="apple",
        doc_type=DocType.ANNUAL_REPORT_10K.value, content_key=content_key, title=f"Apple 10-K {key_name}",
        local_path=None, source_url=url)
    return doc_id, content_key


APPLE = CompanyRef(company_id="apple", name="Apple Inc.", cik="320193")


async def test_a_stored_filing_is_read_when_sec_cannot_be_reached(tmp_path, monkeypatch):
    """A locked-down network (the bank workspace): the 10-K registered and parsed earlier still serves a kept file."""
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    source = EdgarDocumentSource(user_agent="test-agent test@example.com", cache_dir=tmp_path / "cache", content_store=store)
    doc_id, content_key = _store_filing(store, _ACCESSION, "Nucor annual report text.")
    monkeypatch.setattr(edgar_module.httpx, "AsyncClient", _FailingClient)

    docs = await source.fetch(APPLE)

    assert [(d.doc_id, d.content_key, d.full_text) for d in docs] == [(doc_id, content_key, "Nucor annual report text.")]
    with pytest.raises(httpx.ConnectError):  # nothing stored for a proxy statement: the outage is reported, not hidden
        await source.fetch(APPLE, [DocType.PROXY_DEF14A])


@pytest.mark.parametrize("status", [200, 404, 403])
async def test_a_proxy_block_page_also_falls_back_to_the_stored_filing(tmp_path, monkeypatch, status):
    """A proxy may answer 404, 403, or 200 with an HTML page instead of refusing the connection."""
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    source = EdgarDocumentSource(user_agent="test-agent test@example.com", cache_dir=tmp_path / "cache", content_store=store)
    _store_filing(store, _ACCESSION, "Stored text.")
    monkeypatch.setattr(edgar_module.httpx, "AsyncClient", type("C", (_BlockPageClient,), {"status": status}))

    assert [d.full_text for d in await source.fetch(APPLE)] == ["Stored text."]


async def test_the_newest_stored_filing_with_text_wins(tmp_path, monkeypatch):
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    source = EdgarDocumentSource(user_agent="test-agent test@example.com", cache_dir=tmp_path / "cache", content_store=store)
    _store_filing(store, "000032019323000001", "Older filing text.")
    _store_filing(store, "000032019324000001", None)  # registered later, never parsed
    monkeypatch.setattr(edgar_module.httpx, "AsyncClient", _FailingClient)

    assert [d.full_text for d in await source.fetch(APPLE)] == ["Older filing text."]
