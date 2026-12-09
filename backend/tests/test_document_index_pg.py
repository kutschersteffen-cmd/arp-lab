"""The stored document index: indexing, the CLI and the sections endpoint (spec central-evidence-pipeline, slice 2)."""

from __future__ import annotations

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from typer.testing import CliRunner

from arp.api.deps import settings_dep
from arp.api.main import app as api
from arp.cli import app as cli
from arp.config import Settings, get_settings
from arp.db.postgres_models import ChunkEmbeddingModel, DocumentChunkModel, DocumentSectionModel, SectionHitModel
from arp.db.session import transaction
from arp.retrieval import embeddings
from arp.retrieval import sections as sec
from arp.retrieval.index import index_documents
from arp.schemas.common import DocType, SourceDocument
from arp.storage.document_store import DocumentContentStore, derive_doc_id
from tests.test_document_sections import WordTokenizer

TEXT_A = "Cover.\n# Item 1. Business\nWe make steel. We sell steel in Europe.\n# Item 7A. Market risk\nPrices may fall.\n"
TEXT_B = "# Note 4 – Segments\nTwo segments. One is large.\n"


@pytest.fixture(autouse=True)
def offline_models(monkeypatch):
    monkeypatch.setattr(sec, "_tokenizer", lambda: WordTokenizer())
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts: np.ones((len(texts), 384), dtype=np.float32))


@pytest.fixture
def settings(pg, tmp_path):
    return Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store")


def source(doc_id: str, full_text: str, company: str = "c1") -> SourceDocument:
    return SourceDocument(doc_id=doc_id, company_id=company, doc_type=DocType.ANNUAL_REPORT_10K, title=doc_id,
                          full_text=full_text, content_key=f"key_{doc_id}", parser_version="pv1")


def rows(dsn: str, model) -> int:
    with transaction(dsn) as session:
        return session.scalar(select(func.count()).select_from(model))


def test_indexing_stores_sections_chunks_and_vectors_once(settings):
    docs = [source("d1", TEXT_A), source("d2", TEXT_B), source("d3", TEXT_B + "More.\n")]
    first = index_documents(docs, settings, embed=True)
    sections, chunks = rows(settings.postgres_dsn, DocumentSectionModel), rows(settings.postgres_dsn, DocumentChunkModel)
    assert (first.documents, first.sections, first.chunks) == (3, sections, chunks)
    assert rows(settings.postgres_dsn, ChunkEmbeddingModel) == chunks
    again = index_documents(docs, settings, embed=True)
    assert (again.documents, again.sections, again.chunks, again.unchanged) == (0, 0, 0, 3)
    assert rows(settings.postgres_dsn, DocumentChunkModel) == chunks


def test_a_chunk_holds_its_document_text_inside_its_section(settings):
    index_documents([source("d1", TEXT_A)], settings, embed=False)
    with transaction(settings.postgres_dsn) as session:
        found = session.execute(select(
            DocumentChunkModel.char_start, DocumentChunkModel.char_end, DocumentChunkModel.text,
            DocumentSectionModel.char_start, DocumentSectionModel.char_end,
        ).join(DocumentSectionModel, DocumentSectionModel.section_id == DocumentChunkModel.section_id)).all()
        tsv_hits = session.scalar(text("SELECT count(*) FROM document_chunks WHERE tsv @@ to_tsquery('simple', 'steel')"))
    assert found and all(TEXT_A[a:b] == body for a, b, body, _, _ in found)
    assert all(sa <= a and b <= sb for a, b, _, sa, sb in found)
    assert tsv_hits >= 1


def test_the_unreadable_and_the_no_vector_cases(settings):
    counts = index_documents([source("blank", "  \n"), source("d1", TEXT_B)], settings, embed=False)
    assert (counts.documents, counts.unreadable) == (1, 1)
    assert rows(settings.postgres_dsn, ChunkEmbeddingModel) == 0


def test_a_nul_byte_in_a_freshly_parsed_text_is_stored_as_a_space(settings):
    counts = index_documents([source("d1", TEXT_B.replace("Two", "Two\x00"))], settings, embed=False)
    assert counts.documents == 1
    with transaction(settings.postgres_dsn) as s:
        texts = s.scalars(select(DocumentChunkModel.text).where(DocumentChunkModel.doc_id == "d1")).all()
    assert any("Two " in t for t in texts) and not any("\x00" in t for t in texts)


def test_a_failing_embedder_leaves_nothing_half_indexed(settings, monkeypatch):
    def boom(texts):
        raise RuntimeError("model down")

    monkeypatch.setattr(embeddings, "embed_texts", boom)
    with pytest.raises(RuntimeError):
        index_documents([source("d1", TEXT_B)], settings, embed=True)
    assert rows(settings.postgres_dsn, DocumentChunkModel) == 0


def test_two_documents_with_the_same_text_share_their_sections(settings):
    a, b = source("d1", TEXT_B), source("d2", TEXT_B)
    a.content_key = b.content_key = "same"
    counts = index_documents([a, b], settings, embed=False)
    assert (counts.sections, counts.chunks) == (1, 2)  # one shared section, one chunk per document
    assert rows(settings.postgres_dsn, DocumentSectionModel) == 1


# --- the registry and the CLI --------------------------------------------------------------------------------------


@pytest.fixture
def registry(pg, tmp_path, monkeypatch):
    monkeypatch.setenv("ARP_DOCUMENT_STORE_DIR", str(tmp_path / "store"))
    get_settings.cache_clear()
    store = DocumentContentStore(tmp_path / "store", dsn=pg)

    def add(company: str, name: str, body: str) -> str:
        key = f"key_{name}"
        store.store(key, key_kind="file_bytes", parser_version="pv1", source_suffix=".txt", byte_size=len(body),
                    text=body, page_breaks=[], table_spans=[])
        doc_id = derive_doc_id(company, "10-K", key)
        store.register_document(doc_id=doc_id, company_id=company, doc_type="10-K", content_key=key, title=name,
                                local_path=None, source_url=None)
        return doc_id

    return add


def run_index(*args: str):
    result = CliRunner().invoke(cli, ["documents", "index", *args])
    return result, result.output.strip().splitlines()[-1] if result.output.strip() else ""


def test_cli_indexes_the_registry_and_skips_what_is_done(registry, pg):
    registry("acme", "a", TEXT_A), registry("acme", "b", TEXT_B), registry("beta", "c", TEXT_B + "More.\n")
    result, last = run_index("--all")
    assert result.exit_code == 0, result.output
    sections, chunks = rows(pg, DocumentSectionModel), rows(pg, DocumentChunkModel)
    assert last == f"indexed 3 documents, {sections} sections, {chunks} chunks (0 unchanged, 0 unreadable)"
    assert rows(pg, ChunkEmbeddingModel) == chunks
    _, last = run_index("--all")
    assert last == "indexed 0 documents, 0 sections, 0 chunks (3 unchanged, 0 unreadable)"


def test_cli_company_option_takes_a_universe_id_and_counts_unparsed_documents_unreadable(registry, pg):
    registry("acme", "a", TEXT_A)
    registry("beta", "c", TEXT_B)
    with transaction(pg) as session:  # a registered document nobody parsed
        session.execute(text("UPDATE documents SET content_key = 'never_parsed' WHERE title = 'c'"))
    _, last = run_index("--company", "acme", "--no-embed")
    assert last.startswith("indexed 1 documents") and last.endswith("(0 unchanged, 0 unreadable)")
    _, last = run_index("--company", "beta")
    assert last == "indexed 0 documents, 0 sections, 0 chunks (0 unchanged, 1 unreadable)"


def test_cli_asks_for_a_scope_and_rejects_an_unknown_company(registry):
    assert run_index()[0].exit_code == 2
    result, _ = run_index("--company", "nobody")
    assert result.exit_code == 2 and "nobody" in result.output


def test_cli_parses_a_local_file_nobody_parsed(pg, tmp_path, monkeypatch):
    monkeypatch.setenv("ARP_DOCUMENT_STORE_DIR", str(tmp_path / "store"))
    get_settings.cache_clear()
    store = DocumentContentStore(tmp_path / "store", dsn=pg)
    path = tmp_path / "report.txt"
    path.write_text(TEXT_B)
    key = store.content_key_for_file(path)
    store.register_document(doc_id=derive_doc_id("acme", "10-K", key), company_id="acme", doc_type="10-K",
                            content_key=key, title="report.txt", local_path=str(path), source_url=None)
    result, last = run_index("--all", "--no-embed")
    assert result.exit_code == 0, result.output
    assert last.startswith("indexed 1 documents") and store.latest(key) is not None


# --- the sections endpoint -------------------------------------------------------------------------------------------


@pytest.fixture
def client(settings):
    api.dependency_overrides[settings_dep] = lambda: settings
    yield TestClient(api)
    api.dependency_overrides.pop(settings_dep, None)


def test_sections_endpoint_lists_sections_with_chunk_and_hit_counts(client, registry, settings):
    doc_id = registry("acme", "a", TEXT_A)
    registry("acme", "z", "# Other\nNot indexed.\n")
    result, _ = run_index("--company", "acme", "--no-embed")
    assert result.exit_code == 0
    with transaction(settings.postgres_dsn) as session:
        first = session.scalars(select(DocumentSectionModel).where(DocumentSectionModel.role == "business")).one()
        session.add(SectionHitModel(field_id="f", doc_type="10-K", role="business", doc_id=doc_id, section_id=first.section_id))
    body = client.get(f"/api/documents/{doc_id}/sections").json()
    assert [s["role"] for s in body] == ["untitled", "business", "market risk"]
    assert set(body[0]) == {"section_id", "role", "heading_path", "page_start", "page_end", "char_start", "char_end",
                            "chunk_count", "confirmed_hits"}
    assert [s["confirmed_hits"] for s in body] == [0, 1, 0]
    with transaction(settings.postgres_dsn) as session:
        total = session.scalar(select(func.count()).select_from(DocumentChunkModel).where(DocumentChunkModel.doc_id == doc_id))
    assert sum(s["chunk_count"] for s in body) == total


def test_sections_endpoint_answers_404_for_an_unknown_document_and_empty_for_an_unindexed_one(client, registry):
    doc_id = registry("acme", "a", TEXT_A)
    assert client.get("/api/documents/doc_nope/sections").status_code == 404
    unindexed = client.get(f"/api/documents/{doc_id}/sections")
    assert (unindexed.status_code, unindexed.json()) == (200, [])
