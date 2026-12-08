"""The full-text index of the latest annual reports (spec analyst-agent-lab, slice G: AC-18)."""

from __future__ import annotations

import csv
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select
from typer.testing import CliRunner

from arp.cli import app as cli
from arp.config import Settings
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.postgres_models import ChunkEmbeddingModel, DocumentChunkModel
from arp.db.session import transaction
from arp.retrieval import embeddings
from arp.retrieval import sections as sec
from arp.retrieval.annual_index import UnknownUniverse, coverage, index_latest_annual_reports
from arp.retrieval.evidence import EvidenceRequest, find_evidence
from arp.retrieval.index import index_documents
from arp.schemas.common import DocType, SourceDocument
from arp.storage.document_store import DocumentContentStore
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


def register(dsn: str, store: DocumentContentStore, company, key: str, published: date, doc_type: str = "10-K") -> str:
    """A registry row whose parsed text is already in the content store, as after `arp documents warm`."""
    store.store(key, key_kind="file_bytes", parser_version="pv1", source_suffix=".htm", byte_size=1, text=TEXT + key,
                page_breaks=[], table_spans=[], parse_report={})
    with transaction(dsn) as s:
        s.add(m.Document(doc_id=f"doc_{key}", company_id=company, doc_type=doc_type, title=key, content_key=key,
                         published_at=published))
    return f"doc_{key}"


def chunk_docs(dsn: str) -> set[str]:
    with transaction(dsn) as s:
        return set(s.scalars(select(DocumentChunkModel.doc_id).distinct()))


def test_only_the_latest_report_of_each_universe_company_is_indexed(settings, store, ledger):
    report = index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    assert (report.indexed, report.no_report, report.failed) == (1, 2, [])  # Beta's report is too old, Gamma has none
    assert chunk_docs(settings.postgres_dsn) == {"doc_alpha-new"}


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
    """Stands in for the document sources: serves Gamma's report, fails for Beta."""

    def __init__(self, dsn, store, ids):
        self.dsn, self.store, self.ids, self.asked = dsn, store, ids, []

    async def fetch_each(self, company, doc_types=None):
        self.asked.append((company.name, company.entity_id, doc_types))
        if company.name == "Beta":
            raise RuntimeError("EDGAR unreachable")
        register(self.dsn, self.store, company.entity_id, "gamma-new", AS_OF - timedelta(days=10))
        return [], []


def test_fetch_asks_the_sources_only_for_companies_without_a_recent_report(settings, store, ledger):
    registry = FakeRegistry(settings.postgres_dsn, store, ledger)
    report = index_latest_annual_reports(settings, store, "msci_world", AS_OF, registry=registry)
    assert sorted(name for name, *_ in registry.asked) == ["Beta", "Gamma"]
    assert registry.asked[0][1:] == (ledger[registry.asked[0][0]], [DocType.ANNUAL_REPORT_10K])
    assert report.indexed == 2 and report.no_report == 1
    assert len(report.failed) == 1 and report.failed[0].startswith("Beta: fetch")
    assert chunk_docs(settings.postgres_dsn) == {"doc_alpha-new", "doc_gamma-new"}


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


def test_cli_coverage_prints_the_count_and_writes_the_missing(settings, store, ledger, tmp_path):
    index_latest_annual_reports(settings, store, "msci_world", AS_OF)
    out = tmp_path / "missing.csv"
    res = CliRunner().invoke(cli, ["documents", "coverage", "--universe", "msci_world", "--as-of", "2026-12-08", "--missing", str(out)])
    assert res.exit_code == 0, res.output
    assert res.stdout == "msci_world: 1/3 companies with their latest annual report in the full-text index\n"
    assert [r["name"] for r in csv.DictReader(out.open())] == ["Beta", "Gamma"]
    assert next(csv.DictReader(out.open()))["isin"] == "XS0000000001"


def test_cli_rejects_an_unknown_universe(settings, store, ledger):
    res = CliRunner().invoke(cli, ["documents", "coverage", "--universe", "stoxx"])
    assert res.exit_code == 2 and "unknown universe stoxx" in res.output


def test_cli_annual_index_prints_a_summary(settings, store, ledger, monkeypatch):
    monkeypatch.setattr("arp.cli.documents._document_content_store", lambda: store)
    res = CliRunner().invoke(cli, ["documents", "annual-index", "--as-of", "2026-12-08"])
    assert res.exit_code == 0, res.output
    assert "3/3 companies" in res.output
    assert "1 indexed, 0 unchanged, 0 unreadable, 2 without a recent annual report, 0 failed" in res.output
