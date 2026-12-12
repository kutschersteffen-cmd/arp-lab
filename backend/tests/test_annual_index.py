"""The full-text index of the latest annual reports (spec analyst-agent-lab, slice G: AC-18)."""

from __future__ import annotations

import csv
from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import func, select
from typer.testing import CliRunner

from arp.cli import app as cli
from arp.config import Settings
from arp.db import models as m
from arp.db.companies import lookup, resolve
from arp.db.postgres_models import ChunkEmbeddingModel, DocumentChunkModel, DocumentSectionModel
from arp.db.session import transaction
from arp.retrieval import embeddings
from arp.retrieval import sections as sec
from arp.retrieval.annual_index import UnknownUniverse, coverage, index_latest_annual_reports
from arp.retrieval.evidence import EvidenceRequest, find_evidence
from arp.retrieval.index import index_documents
from arp.schemas.common import DocType, SourceDocument
from arp.storage.document_store import DocumentContentStore, derive_doc_id
from tests.test_document_sections import WordTokenizer

AS_OF = date(2026, 12, 8)
TEXT = "# Item 1. Business\nWe build grid-scale battery storage systems.\n# Item 7A. Market risk\nLithium prices may fall.\n"
COMPANIES = ("Alpha", "Beta", "Gamma", "Delta")  # the first three are MSCI World; Delta is not


@pytest.fixture(autouse=True)
def offline_models(monkeypatch):
    monkeypatch.setattr(sec, "_tokenizer", lambda: WordTokenizer())

    def no_vectors(texts):
        raise AssertionError("the annual-report index must not embed")

    monkeypatch.setattr(embeddings, "embed_texts", no_vectors)


@pytest.fixture
def settings(pg, tmp_path):
    return Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store")


@pytest.fixture
def store(settings):
    return DocumentContentStore(settings.document_store_dir, dsn=settings.postgres_dsn)


@pytest.fixture
def ledger(pg, store):
    """Alpha has a recent 10-K and an older one, Beta only a 2-year-old report, Gamma none, Delta (not MSCI) a recent one."""
    ids = {}
    with transaction(pg) as s:
        for i, name in enumerate(COMPANIES):
            c = resolve(s, [(m.IdScheme.ISIN, f"XS000000000{i}")], name=name, allow_create=True)
            ids[name] = c.company_id
            if name != "Delta":
                s.add(m.CompanyClassification(company_id=c.company_id, scheme="GICS", code="2010", basis="reported",
                                              source="strata_msci_world"))
    register(pg, store, ids["Alpha"], "alpha-new", AS_OF - timedelta(days=90))
    register(pg, store, ids["Alpha"], "alpha-old", AS_OF - timedelta(days=450))
    register(pg, store, ids["Beta"], "beta-old", AS_OF - timedelta(days=730))
    register(pg, store, ids["Delta"], "delta", AS_OF - timedelta(days=30))
    return ids


def register(dsn: str, store: DocumentContentStore, company, key: str, published: date, doc_type: str = "10-K",
             text: str | None = None, source_url: str | None = None) -> str:
    """A registry row whose parsed text is already in the content store, as after `arp documents warm`."""
    store.store(key, key_kind="file_bytes", parser_version="pv1", source_suffix=".htm", byte_size=1, text=text or TEXT + key,
                page_breaks=[], table_spans=[], parse_report={})
    with transaction(dsn) as s:
        s.add(m.Document(doc_id=f"doc_{key}", company_id=company, doc_type=doc_type, title=key, content_key=key,
                         published_at=published, source_url=source_url))
    return f"doc_{key}"


def chunk_docs(dsn: str) -> set[str]:
    with transaction(dsn) as s:
        return set(s.scalars(select(DocumentChunkModel.doc_id).distinct()))


def test_only_the_latest_report_of_each_universe_company_is_indexed(settings, store, ledger):
    report = index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    assert (report.indexed, report.no_report, report.failed) == (1, 2, [])  # Beta's report is too old, Gamma has none
    assert chunk_docs(settings.postgres_dsn) == {"doc_alpha-new"}


def test_a_missing_company_says_why(settings, store, ledger, tmp_path):
    index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    with transaction(settings.postgres_dsn) as s:
        why = {c.name: c.reason for c in coverage(s, "msci_world", AS_OF).missing}
    assert why == {"Beta": f"latest annual report too old ({AS_OF - timedelta(days=730)})", "Gamma": "no annual report registered"}
    register(settings.postgres_dsn, store, ledger["Gamma"], "gamma-new", AS_OF - timedelta(days=10))
    with transaction(settings.postgres_dsn) as s:
        assert {c.reason for c in coverage(s, "msci_world", AS_OF).missing if c.name == "Gamma"} == {"registered, not indexed"}


def test_a_report_older_than_a_year_and_a_half_is_never_indexed_however_it_got_registered(settings, store, ledger):
    register(settings.postgres_dsn, store, ledger["Gamma"], "gamma-2011", date(2011, 6, 24), doc_type="20-F")
    report = index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    assert report.no_report == 2 and "doc_gamma-2011" not in chunk_docs(settings.postgres_dsn)


def test_a_rerun_skips_what_is_indexed_and_no_vectors_are_stored(settings, store, ledger, monkeypatch):
    index_latest_annual_reports(settings, store, "msci_world", AS_OF)

    def not_loaded(*args):
        raise AssertionError("an indexed report must not be loaded again")

    monkeypatch.setattr("arp.retrieval.index._load", not_loaded)
    again = index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    assert (again.indexed, again.unchanged) == (0, 1)
    with transaction(settings.postgres_dsn) as s:
        assert s.scalar(select(func.count()).select_from(ChunkEmbeddingModel)) == 0


def test_the_index_answers_a_full_text_query(settings, store, ledger):
    index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    package = find_evidence(EvidenceRequest(company_id=str(ledger["Alpha"]), query="battery storage", profile="fulltext"), settings)
    assert package.passages and package.passages[0].doc_id == "doc_alpha-new"


def test_coverage_counts_indexed_companies_and_lists_the_rest(settings, store, ledger):
    with transaction(settings.postgres_dsn) as s:
        assert coverage(s, "msci_world", AS_OF).indexed == 0
    index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    with transaction(settings.postgres_dsn) as s:
        found = coverage(s, "msci_world", AS_OF)
        assert (found.total, found.indexed, [c.name for c in found.missing]) == (3, 1, ["Beta", "Gamma"])


def test_a_document_indexed_by_another_job_counts_as_covered(settings, store, ledger):
    doc = SourceDocument(doc_id="doc_alpha-new", company_id=str(ledger["Alpha"]), doc_type=DocType.ANNUAL_REPORT_10K, title="t",
                         full_text=TEXT, content_key="alpha-new", parser_version="pv1")
    index_documents([doc], settings, embed=False)
    with transaction(settings.postgres_dsn) as s:
        assert coverage(s, "msci_world", AS_OF).indexed == 1


def test_an_unknown_universe_is_refused(settings, store, ledger):
    with pytest.raises(UnknownUniverse, match="known: msci_world"):
        index_latest_annual_reports(settings, store, "stoxx", AS_OF)


class FakeRegistry:
    """Stands in for the document sources, files what it fetches the way EDGAR does: `register_document` under the ref's
    `company_id`, no `published_at`, the filing date in `fiscal_period`. Serves the companies in `serves`; Beta's sources fail."""

    def __init__(self, store, serves=("Gamma",)):
        self.store, self.serves, self.asked = store, serves, []

    async def fetch_each(self, company, doc_types=None):
        self.asked.append((company.name, company.entity_id, doc_types))
        if company.name == "Beta":
            raise RuntimeError("EDGAR unreachable")
        if company.name not in self.serves:
            return [], ["esef"]
        key = f"{company.name.lower().replace(' ', '-')}-new"
        self.store.store(key, key_kind="file_bytes", parser_version="pv1", source_suffix=".htm", byte_size=1, text=TEXT + key,
                         page_breaks=[], table_spans=[], parse_report={})
        doc_id = self.store.register_document(
            doc_id=derive_doc_id(company.company_id, "10-K", key), company_id=company.company_id, doc_type="10-K", title=key,
            content_key=key, local_path=None, source_url="https://www.sec.gov/Archives/x")
        filed = (AS_OF - timedelta(days=10)).isoformat()
        return [SourceDocument(doc_id=doc_id, company_id=company.company_id, doc_type=DocType.ANNUAL_REPORT_10K, title=key,
                               full_text=TEXT, fiscal_period=filed)], []


def test_fetch_asks_the_sources_only_for_companies_without_a_recent_report(settings, store, ledger):
    registry = FakeRegistry(store)
    report = index_latest_annual_reports(settings, store, "msci_world", AS_OF, registry=registry)
    assert sorted(name for name, *_ in registry.asked) == ["Beta", "Gamma"]
    assert registry.asked[0][1:] == (ledger[registry.asked[0][0]], [DocType.ANNUAL_REPORT_10K])
    assert report.indexed == 2 and report.no_report == 1
    assert len(report.failed) == 1 and report.failed[0].startswith("Beta: fetch")
    assert "doc_alpha-new" in chunk_docs(settings.postgres_dsn) and len(chunk_docs(settings.postgres_dsn)) == 2


def test_a_fetched_report_lands_on_the_ledger_company_and_counts_as_covered(settings, store, ledger):
    """The sources file a document under the ref's `company_id` as a UNIVERSE id and write no `published_at`."""
    with transaction(settings.postgres_dsn) as s:
        companies_before = s.scalar(select(func.count()).select_from(m.Company))
    registry = FakeRegistry(store, serves=("Gamma", "Beta"))
    report = index_latest_annual_reports(settings, store, "msci_world", AS_OF, registry=registry)
    with transaction(settings.postgres_dsn) as s:
        assert s.scalar(select(func.count()).select_from(m.Company)) == companies_before  # no company named after a UUID
        gamma_docs = list(s.scalars(select(m.Document).where(m.Document.company_id == ledger["Gamma"])))
        assert [d.published_at for d in gamma_docs] == [AS_OF - timedelta(days=10)]
        found = coverage(s, "msci_world", AS_OF)
        assert (found.indexed, [c.name for c in found.missing]) == (2, ["Beta"])  # Beta's sources failed
    assert report.indexed == 2 and [f.split(":")[0] for f in report.failed] == ["Beta"]


def test_a_source_that_fails_for_one_company_is_named(settings, store, ledger):
    report = index_latest_annual_reports(settings, store, "msci_world", AS_OF, registry=FakeRegistry(store, serves=()))
    assert "Gamma: sources failed: esef" in report.failed


def test_one_company_failing_to_index_does_not_stop_the_others(settings, store, ledger, monkeypatch):
    real = index_documents

    def flaky(docs, settings_, *, embed):
        if docs[0].content_key == "alpha-new":
            raise RuntimeError("parser exploded")
        return real(docs, settings_, embed=embed)

    register(settings.postgres_dsn, store, ledger["Gamma"], "gamma-new", AS_OF - timedelta(days=10))
    monkeypatch.setattr("arp.retrieval.index.index_documents", flaky)
    report = index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    assert (report.indexed, len(report.failed)) == (1, 1) and report.failed[0].startswith("Alpha: ")
    assert chunk_docs(settings.postgres_dsn) == {"doc_gamma-new"}


def test_limit_and_progress(settings, store, ledger):
    seen = []
    report = index_latest_annual_reports(settings, store, "msci_world", AS_OF, limit=1, progress=lambda d, t: seen.append((d, t)))
    assert seen == [(1, 1)] and report.indexed == 1  # Alpha comes first by name


LONG = "".join(f"Paragraph {i} about grid-scale battery storage and lithium supply. " * 3 + "\n" for i in range(150))


def pages_of(dsn: str, doc_id: str) -> list[int]:
    with transaction(dsn) as s:
        return sorted(set(s.scalars(select(DocumentChunkModel.page).where(DocumentChunkModel.doc_id == doc_id))))


def test_text_page_breaks_cut_at_line_breaks_and_cover_the_text():
    from arp.ingestion.outline import text_page_breaks

    breaks = text_page_breaks(LONG)
    assert breaks[0] == 0 and breaks == sorted(set(breaks)) and breaks[-1] < len(LONG)
    assert all(LONG[b - 1] == "\n" for b in breaks[1:])
    assert all(b - a <= 3_000 for a, b in zip(breaks, [*breaks[1:], len(LONG)], strict=True))
    assert text_page_breaks("short text") == [0]


def test_an_html_filing_gets_text_pages_and_a_file_without_markup_keeps_page_one(settings, store, ledger):
    register(settings.postgres_dsn, store, ledger["Gamma"], "gamma-10k", AS_OF - timedelta(days=5), text=LONG,
             source_url="https://www.sec.gov/Archives/edgar/data/1/000000000026000001/gamma-20251231.htm")
    index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    assert len(pages_of(settings.postgres_dsn, "doc_gamma-10k")) > 3
    assert pages_of(settings.postgres_dsn, "doc_alpha-new") == [1]  # no source_url: not known to be HTML


def test_a_nul_byte_in_the_text_does_not_stop_the_report_from_being_indexed(settings, store, ledger):
    register(settings.postgres_dsn, store, ledger["Gamma"], "gamma-nul", AS_OF - timedelta(days=5), text="# Item 1\nbattery\x00storage systems\n")
    report = index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    assert report.failed == [] and "doc_gamma-nul" in chunk_docs(settings.postgres_dsn)


def test_a_report_indexed_on_page_one_gets_its_text_pages_on_the_next_run(settings, store, ledger):
    doc_id = register(settings.postgres_dsn, store, ledger["Gamma"], "gamma-10k", AS_OF - timedelta(days=5), text=LONG,
                      source_url="https://www.sec.gov/Archives/edgar/data/1/000000000026000001/gamma-20251231.htm")
    index_documents([SourceDocument(doc_id=doc_id, company_id=str(ledger["Gamma"]), doc_type=DocType.ANNUAL_REPORT_10K, title="t",
                                    full_text=LONG, content_key="gamma-10k", parser_version="pv1")], settings, embed=False)
    assert pages_of(settings.postgres_dsn, doc_id) == [1]
    again = index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    assert again.repaged > 0 and len(pages_of(settings.postgres_dsn, doc_id)) > 3
    with transaction(settings.postgres_dsn) as s:
        assert s.scalar(select(func.max(DocumentSectionModel.page_end))) > 3
    assert index_latest_annual_reports(settings, store, "msci_world", AS_OF).repaged == 0


def fake_vectors(texts):
    import numpy as np

    return np.ones((len(texts), 384), dtype=np.float32)


def vector_count(dsn: str) -> int:
    with transaction(dsn) as s:
        return s.scalar(select(func.count()).select_from(ChunkEmbeddingModel))


def test_embed_stores_a_vector_per_chunk_and_adds_them_to_an_index_without(settings, store, ledger, monkeypatch):
    index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    assert vector_count(settings.postgres_dsn) == 0
    monkeypatch.setattr(embeddings, "embed_texts", fake_vectors)
    again = index_latest_annual_reports(settings, store, "msci_world", AS_OF, embed=True)
    with transaction(settings.postgres_dsn) as s:
        chunks = s.scalar(select(func.count()).select_from(DocumentChunkModel))
    assert (again.indexed, again.unchanged) == (0, 1) and vector_count(settings.postgres_dsn) == chunks > 0
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts: (_ for _ in ()).throw(AssertionError("all chunks have vectors")))
    assert index_latest_annual_reports(settings, store, "msci_world", AS_OF, embed=True).unchanged == 1


def test_cli_coverage_prints_the_count_and_writes_the_missing(settings, store, ledger, tmp_path):
    index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    out = tmp_path / "missing.csv"
    res = CliRunner().invoke(cli, ["documents", "coverage", "--universe", "msci_world", "--as-of", "2026-12-08", "--missing", str(out)])
    assert res.exit_code == 0, res.output
    assert res.stdout == "msci_world: 1/3 companies with their latest annual report in the full-text index\n"
    assert [r["name"] for r in csv.DictReader(out.open())] == ["Beta", "Gamma"]
    assert next(csv.DictReader(out.open()))["isin"] == "XS0000000001"
    assert [r["reason"] for r in csv.DictReader(out.open())][1] == "no annual report registered"


def test_cli_rejects_an_unknown_universe(settings, store, ledger):
    res = CliRunner().invoke(cli, ["documents", "coverage", "--universe", "stoxx"])
    assert res.exit_code == 2 and "unknown universe stoxx" in res.output


def test_cli_annual_index_prints_a_summary(settings, store, ledger, monkeypatch):
    monkeypatch.setattr("arp.cli.documents._document_content_store", lambda: store)
    res = CliRunner().invoke(cli, ["documents", "annual-index", "--as-of", "2026-12-08"])
    assert res.exit_code == 0, res.output
    assert "3/3 companies" in res.output
    assert "1 indexed, 0 unchanged, 0 unreadable, 2 without a recent annual report, 0 failed" in res.output


def write_index_xlsx(path):
    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append([None] * 11)
    sheet.append(["Disclaimer text"])
    sheet.append([None] * 11)
    sheet.append([None, "Name", "ISIN", "Country", "Currency", "Exchange", "Type of Security", "Rating", "Listing", "Industry", "Weighting"])
    sheet.append([1, "Emerging B", "KR0000000002", "Süd Korea", "KRW", "-", "Aktien", "-", "-", "IT", 0.2])
    sheet.append([2, "Emerging A", "TW0000000001", "Taiwan", "TWD", "-", "Aktien", "-", "-", "IT", 0.1])
    sheet.append([3, "Thai Receipt NVDR", "TH0000000003", "Thailand", "THB", "-", "Depository Receipts", "-", "-", "IT", 0.05])
    sheet.append([4, "Kia Preferred", "KR0000000004", "Süd Korea", "KRW", "-", "Preferred Stock", "-", "-", "IT", 0.01])
    sheet.append([5, "US DOLLAR", "_CURRENCYUSD", "Vereinigte Staaten", "USD", "-", "Cash", "-", "-", "-", 0.01])
    sheet.append([6, "MSCI EM FUTURE", "XX0000000006", "-", "USD", "-", "Future", "-", "-", "-", 0.0])
    sheet.append([7, "Some Fund", "LU0000000007", "Luxemburg", "EUR", "-", "Mutual Fund", "-", "-", "-", 0.0])
    sheet.append([8, "Some Right", "XX0000000008", "-", "USD", "-", "Right", "-", "-", "-", 0.0])
    book.save(path)


def test_an_index_file_registers_its_companies_in_file_order(settings, store, tmp_path):
    from arp.retrieval.annual_index import read_universe_file, register_universe_file

    path = tmp_path / "MSCI_EM.xlsx"
    write_index_xlsx(path)
    assert [(r.name, r.isin) for r in read_universe_file(path)] == [  # shares only: no cash, future, fund or right
        ("Emerging B", "KR0000000002"), ("Emerging A", "TW0000000001"), ("Thai Receipt NVDR", "TH0000000003"),
        ("Kia Preferred", "KR0000000004")]
    with transaction(settings.postgres_dsn) as s:
        first = [c.id for c in register_universe_file(s, path)]
    with transaction(settings.postgres_dsn) as s:
        assert [c.id for c in register_universe_file(s, path)] == first  # known by ISIN the second time: no duplicates
        assert s.scalar(select(func.count()).select_from(m.Company)) == 4


def test_a_file_universe_is_indexed_and_counted_apart_from_the_named_one(settings, store, ledger, tmp_path):
    path = tmp_path / "other.csv"
    path.write_text("company_id,name,isin,cik,country\nfluence,Fluence Energy,US0000000009,1868941,United States\n"
                    "nocik,No Report Inc,,,Canada\n")
    registry = FakeRegistry(store, serves=())
    report = index_latest_annual_reports(settings, store, "other", AS_OF, universe_file=path, registry=registry)
    assert sorted(name for name, *_ in registry.asked) == ["Fluence Energy", "No Report Inc"]
    assert (report.indexed, report.no_report) == (0, 2)  # the fake serves neither
    with transaction(settings.postgres_dsn) as s:
        found = coverage(s, "other", AS_OF, path)
        assert (found.indexed, found.total) == (0, 2)
        assert coverage(s, "msci_world", AS_OF).total == 3


def test_cli_coverage_of_a_file_universe_is_labelled(settings, store, ledger, tmp_path):
    path = tmp_path / "MSCI_EM.xlsx"
    write_index_xlsx(path)
    res = CliRunner().invoke(cli, ["documents", "coverage", "--universe", "em", "--universe-file", str(path), "--as-of", "2026-12-08"])
    assert res.exit_code == 0, res.output
    assert res.stdout == "em: 0/4 companies with their latest annual report in the full-text index\n"


def test_coverage_of_a_file_creates_no_ledger_company_and_lists_the_unknown_as_missing(settings, store, ledger, tmp_path):
    path = tmp_path / "MSCI_EM.xlsx"
    write_index_xlsx(path)
    out = tmp_path / "missing.csv"
    with transaction(settings.postgres_dsn) as s:
        before = s.scalar(select(func.count()).select_from(m.Company))
    res = CliRunner().invoke(cli, ["documents", "coverage", "--universe", "em", "--universe-file", str(path),
                                   "--as-of", "2026-12-08", "--missing", str(out)])
    assert res.exit_code == 0, res.output
    with transaction(settings.postgres_dsn) as s:
        assert s.scalar(select(func.count()).select_from(m.Company)) == before
    rows = list(csv.DictReader(out.open()))
    assert [(r["name"], r["isin"], r["country"]) for r in rows][:2] == [
        ("Emerging B", "KR0000000002", "Süd Korea"), ("Emerging A", "TW0000000001", "Taiwan")]
    assert len(rows) == 4


def test_coverage_of_a_file_counts_the_companies_the_job_registered(settings, store, tmp_path):
    path = tmp_path / "MSCI_EM.xlsx"
    write_index_xlsx(path)
    index_latest_annual_reports(settings, store, "em", AS_OF, universe_file=path)  # the job registers them; no report exists
    with transaction(settings.postgres_dsn) as s:
        found = coverage(s, "em", AS_OF, path)
        assert (found.indexed, found.total, len(s.scalars(select(m.Company)).all())) == (0, 4, 4)


def test_cli_rejects_an_unreadable_universe_file(settings, store, ledger, tmp_path):
    path = tmp_path / "bad.xlsx"
    path.write_bytes(b"not a workbook")
    res = CliRunner().invoke(cli, ["documents", "coverage", "--universe", "em", "--universe-file", str(path)])
    assert res.exit_code != 0


def local_registry(documents_dir, store):
    from arp.ingestion.local_files import LocalFileDocumentSource
    from arp.ingestion.registry import DocumentSourceRegistry

    return DocumentSourceRegistry([LocalFileDocumentSource(documents_dir, content_store=store)])


def write_manifest(path, rows):
    path.write_text("isin,file,published,title,url\n" + "".join(",".join(r) + "\n" for r in rows))


def test_downloaded_reports_are_registered_under_the_ledger_company_and_indexed(settings, store, ledger, tmp_path):
    from arp.retrieval.local_ingest import ingest_local_reports

    files = tmp_path / "dl"
    files.mkdir()
    (files / "gamma.txt").write_text(TEXT + "gamma annual report")
    manifest = tmp_path / "manifest.csv"
    write_manifest(manifest, [
        ("XS0000000002", "gamma.txt", (AS_OF - timedelta(days=40)).isoformat(), "Gamma AR 2025", "https://example.test/gamma.pdf"),
        ("XS0000000002", "missing.txt", "2026-01-01", "", ""),
        ("XS9999999999", "gamma.txt", "2026-01-01", "", ""),
        ("XS0000000002", "gamma.txt", "01.02.2026", "", "")])
    with transaction(settings.postgres_dsn) as s:
        companies_before = s.scalar(select(func.count()).select_from(m.Company))
    report = ingest_local_reports(settings.postgres_dsn, local_registry(tmp_path / "docs", store), tmp_path / "docs", manifest, files)
    assert report.registered == 1
    assert [p.split(": ")[1] for p in report.problems] == [
        "file not found in the folder", "company not in the ledger", "published must be YYYY-MM-DD, got '01.02.2026'"]
    with transaction(settings.postgres_dsn) as s:
        assert s.scalar(select(func.count()).select_from(m.Company)) == companies_before
        doc = s.scalars(select(m.Document).where(m.Document.company_id == ledger["Gamma"])).one()
        assert (doc.published_at, doc.title, doc.source_url, doc.doc_type) == (
            AS_OF - timedelta(days=40), "Gamma AR 2025", "https://example.test/gamma.pdf", "10-K")
    indexed = index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    assert indexed.indexed == 2  # Alpha and the ingested Gamma report
    with transaction(settings.postgres_dsn) as s:
        assert coverage(s, "msci_world", AS_OF).indexed == 2


def test_a_report_of_a_company_without_isin_is_registered_by_its_company_id(settings, store, ledger, tmp_path):
    from arp.retrieval.local_ingest import ingest_local_reports

    with transaction(settings.postgres_dsn) as s:
        resolve(s, [(m.IdScheme.UNIVERSE, "calb")], name="CALB", allow_create=True)
    files = tmp_path / "dl"
    files.mkdir()
    (files / "calb.txt").write_text(TEXT + "calb")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("isin,company_id,file,published,title,url\n,calb,calb.txt,2026-04-29,CALB AR,\n,nobody,calb.txt,2026-04-29,,\n")
    report = ingest_local_reports(settings.postgres_dsn, local_registry(tmp_path / "docs", store), tmp_path / "docs", manifest, files)
    assert report.registered == 1 and [p.split(": ")[1] for p in report.problems] == ["company not in the ledger"]
    with transaction(settings.postgres_dsn) as s:
        assert s.scalars(select(m.Document.title).where(m.Document.published_at == date(2026, 4, 29))).all() == ["CALB AR"]


def test_an_ingested_report_is_found_by_the_ledger_uuid_the_theme_run_uses(settings, store, ledger, tmp_path):
    """A company with its own universe id (not its UUID): the file lives in the UUID folder, and a fetch by UUID finds it
    on the ledger company without creating another one."""
    import asyncio

    from arp.retrieval.local_ingest import ingest_local_reports
    from arp.schemas.common import CompanyRef

    with transaction(settings.postgres_dsn) as s:
        resolve(s, [(m.IdScheme.UNIVERSE, "calb"), (m.IdScheme.ISIN, "CNE100000000")], name="CALB", allow_create=True)
        calb = lookup(s, m.IdScheme.UNIVERSE, "calb")
        companies_before = s.scalar(select(func.count()).select_from(m.Company))
    files = tmp_path / "dl"
    files.mkdir()
    (files / "calb.txt").write_text(TEXT + "calb")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("isin,company_id,file,published,title,url\n,calb,calb.txt,2026-04-29,CALB AR,\n")
    registry = local_registry(tmp_path / "docs", store)
    assert ingest_local_reports(settings.postgres_dsn, registry, tmp_path / "docs", manifest, files).registered == 1
    assert (tmp_path / "docs" / str(calb) / "10-K" / "calb.txt").is_file()
    found = asyncio.run(registry.fetch_all(CompanyRef(company_id=str(calb), name="CALB")))  # what a theme run does
    assert [d.local_path.rsplit("/", 1)[-1] for d in found] == ["calb.txt"]
    with transaction(settings.postgres_dsn) as s:
        assert s.scalar(select(func.count()).select_from(m.Company)) == companies_before
        assert s.scalars(select(m.Document.company_id).where(m.Document.published_at == date(2026, 4, 29))).all() == [calb]


def test_a_phantom_company_holding_the_uuid_is_a_row_problem_not_a_crash(settings, store, ledger, tmp_path):
    from arp.retrieval.local_ingest import ingest_local_reports

    with transaction(settings.postgres_dsn) as s:
        resolve(s, [(m.IdScheme.UNIVERSE, "calb"), (m.IdScheme.ISIN, "CNE100000000")], name="CALB", allow_create=True)
        resolve(s, [(m.IdScheme.UNIVERSE, str(lookup(s, m.IdScheme.UNIVERSE, "calb")))], name="Phantom CALB", allow_create=True)
    files = tmp_path / "dl"
    files.mkdir()
    (files / "calb.txt").write_text(TEXT + "calb")
    (files / "gamma.txt").write_text(TEXT + "gamma")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("isin,company_id,file,published,title,url\n,calb,calb.txt,2026-04-29,,\nXS0000000002,,gamma.txt,2026-04-29,,\n")
    report = ingest_local_reports(settings.postgres_dsn, local_registry(tmp_path / "docs", store), tmp_path / "docs", manifest, files)
    assert report.registered == 1  # Gamma, the row after the failing one
    assert [p.split(": ")[1] for p in report.problems] == [
        "UUID already used as universe id by company Phantom CALB (merge the phantom first)"]


def test_a_manifest_without_the_required_columns_is_refused(tmp_path):
    from arp.retrieval.local_ingest import ManifestError, read_manifest

    path = tmp_path / "m.csv"
    path.write_text("isin,file\nX,y\n")
    with pytest.raises(ManifestError, match="missing column published"):
        read_manifest(path)


def test_a_file_outside_the_folder_is_not_copied(settings, store, ledger, tmp_path):
    from arp.retrieval.local_ingest import ingest_local_reports

    files = tmp_path / "dl"
    files.mkdir()
    (tmp_path / "secret.txt").write_text(TEXT)
    manifest = tmp_path / "manifest.csv"
    write_manifest(manifest, [("XS0000000002", "../secret.txt", "2026-01-01", "", "")])
    report = ingest_local_reports(settings.postgres_dsn, local_registry(tmp_path / "docs", store), tmp_path / "docs", manifest, files)
    assert report.registered == 0 and not (tmp_path / "docs").exists()


def gleif(answers: dict[str, str | None], resets: int = 0, limited: int = 0):
    """A GLEIF stand-in: ISIN -> LEI (None: no record); the first `resets` calls drop the connection, then `limited` get HTTP 429."""
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= resets:
            raise httpx.ReadError("Connection reset by peer")
        if calls["n"] <= resets + limited:
            return httpx.Response(429)
        lei = answers.get(request.url.params["filter[isin]"], "ERR")
        if lei == "ERR":
            return httpx.Response(500)
        return httpx.Response(200, json={"data": [{"id": lei}] if lei else []})

    return httpx.Client(transport=httpx.MockTransport(handler))


def leis(dsn: str) -> dict[str, str]:
    with transaction(dsn) as s:
        rows = s.execute(select(m.Company.name, m.CompanyIdentifier.value).join(m.CompanyIdentifier).where(
            m.CompanyIdentifier.scheme == "LEI", m.CompanyIdentifier.valid_to.is_(None)))
        return dict(rows.all())


def test_leis_are_looked_up_by_isin_and_recorded(settings, ledger, monkeypatch):
    from arp.retrieval.annual_index import universe_companies
    from arp.retrieval.lei import resolve_leis

    monkeypatch.setattr("arp.retrieval.lei.time.sleep", lambda s: None)
    with transaction(settings.postgres_dsn) as s:
        companies = universe_companies(s, "msci_world")
        s.expunge_all()
    http = gleif({"XS0000000000": "LEIALPHA0000000000001", "XS0000000001": None, "XS0000000002": "LEIALPHA0000000000001"}, resets=1, limited=1)
    report = resolve_leis(settings.postgres_dsn, companies, http)
    assert (report.found, report.unknown, report.shared, report.failed) == (1, 1, 1, [])  # Beta: no record; Gamma: Alpha's issuer
    assert leis(settings.postgres_dsn) == {"Alpha": "LEIALPHA0000000000001"}
    again = resolve_leis(settings.postgres_dsn, companies, gleif({"XS0000000001": "LEIBETA00000000000001"}))
    assert (again.already, again.found) == (1, 1)  # Alpha is kept; Beta is looked up again; Gamma shares nothing new


def test_a_lei_lookup_that_keeps_failing_is_listed_and_the_others_go_on(settings, ledger, monkeypatch):
    from arp.retrieval.annual_index import universe_companies
    from arp.retrieval.lei import resolve_leis

    monkeypatch.setattr("arp.retrieval.lei.time.sleep", lambda s: None)
    with transaction(settings.postgres_dsn) as s:
        companies = universe_companies(s, "msci_world")
        s.expunge_all()
    report = resolve_leis(settings.postgres_dsn, companies, gleif({"XS0000000001": "LEIBETA00000000000001"}))  # Alpha, Gamma: HTTP 500
    assert report.found == 1 and [line.split(":")[0] for line in report.failed] == ["Alpha", "Gamma"]


SEC_TABLE = {"0": {"cik_str": 1868941, "ticker": "FLNC", "title": "Fluence Energy, Inc."},
             "1": {"cik_str": 895051, "ticker": "ENR", "title": "Energizer Holdings, Inc."}}


class FakeEdgar:
    """EDGAR stand-in: registers a recent 10-K for a company with a CIK, as the real source does (no published_at)."""

    def __init__(self, dsn, store):
        self.dsn, self.store, self.asked = dsn, store, []

    async def fetch_each(self, ref, doc_types):
        self.asked.append(ref.cik)
        key = f"edgar-{ref.cik}"
        self.store.store(key, key_kind="file_bytes", parser_version="pv1", source_suffix=".htm", byte_size=1, text=TEXT + key,
                         page_breaks=[], table_spans=[], parse_report={})
        with transaction(self.dsn) as s:
            s.add(m.Document(doc_id=f"doc_{key}", company_id=ref.entity_id, doc_type="10-K", title=key, content_key=key,
                             published_at=None))
        return [SourceDocument(company_id=ref.company_id, doc_id=f"doc_{key}", doc_type=DocType.ANNUAL_REPORT_10K, title=key,
                               published_at=(AS_OF - timedelta(days=60)).isoformat(), sha256=key, full_text=TEXT)], []


def sec_http(calls: list):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.headers["user-agent"])
        return httpx.Response(200, json=SEC_TABLE)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_a_proposal_is_the_sec_company_only_when_ticker_and_name_agree():
    from arp.retrieval.sec_proposals import Listing, is_us_listing, same_company

    assert same_company("Fluence Energy", "Fluence Energy, Inc.") and same_company("ChargePoint Holdings", "CHARGEPOINT HOLDINGS, INC.")
    assert same_company("Eos Energy", "EOS ENERGY ENTERPRISES, INC.")  # the shorter name's words are all in the longer
    assert not same_company("Siemens Energy", "Energizer Holdings, Inc.") and not same_company("", "Fluence")
    assert is_us_listing(Listing("A", "A", country="USA")) and is_us_listing(Listing("B", "B", exchange="Nasdaq GM"))
    assert not is_us_listing(Listing("C", "C", country="Germany", exchange="XETRA")) and not is_us_listing(Listing("D", None, country="US"))


def test_us_proposals_are_registered_by_cik_fetched_from_edgar_and_indexed(settings, store, ledger, tmp_path):
    from arp.retrieval.sec_proposals import Listing, index_us_proposals

    object.__setattr__(settings, "cache_dir", tmp_path / "cache")
    calls: list = []
    edgar = FakeEdgar(settings.postgres_dsn, store)
    listings = [Listing("Fluence Energy", "FLNC", "USA", "NASDAQ"), Listing("Siemens Energy", "ENR", "Germany", "XETRA"),
                Listing("Nowhere Inc", "ZZZZ", "USA", "NYSE")]
    with sec_http(calls) as http:
        found = index_us_proposals(settings, store, listings, AS_OF, registry=edgar, http=http)
        again = index_us_proposals(settings, store, listings[:1], AS_OF, registry=edgar, http=http)
    assert list(found) == ["Fluence Energy"] and again == found  # Siemens Energy: not a US listing; Nowhere: not in the SEC list
    assert calls == [settings.edgar_user_agent] and edgar.asked == ["1868941"]  # the SEC list is fetched once, the report once
    with transaction(settings.postgres_dsn) as s:
        company = s.get(m.Company, found["Fluence Energy"])
        assert company.name == "Fluence Energy" and s.scalar(select(func.count()).select_from(m.Company).where(m.Company.name == "Nowhere Inc")) == 0
        assert s.scalar(select(m.Document.published_at).where(m.Document.company_id == company.id)) == AS_OF - timedelta(days=60)
    assert chunk_docs(settings.postgres_dsn) == {"doc_edgar-1868941"}


def test_a_us_proposal_the_ledger_knows_by_cik_is_that_ledger_company(settings, store, ledger, tmp_path):
    from arp.retrieval.sec_proposals import Listing, index_us_proposals

    object.__setattr__(settings, "cache_dir", tmp_path / "cache")
    with transaction(settings.postgres_dsn) as s:
        known = resolve(s, [(m.IdScheme.CIK, "1868941")], name="FLUENCE ENERGY INC", allow_create=True).company_id
    with sec_http([]) as http:
        found = index_us_proposals(settings, store, [Listing("Fluence Energy", "FLNC", "USA", "NASDAQ")], AS_OF,
                                   registry=FakeEdgar(settings.postgres_dsn, store), http=http)
    assert found == {"Fluence Energy": str(known)}
