"""The stored document index: cuts documents into sections and chunks once and keeps them in Postgres.

Owns writing `document_sections`, `document_chunks` and the MiniLM vectors, and reading a document's sections back.
The cut itself is `arp/retrieval/sections.py`; searching the index is slice 3 (`find_evidence`).
Spec: central-evidence-pipeline, slice 2.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from uuid import UUID

import numpy as np
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from arp.config import Settings
from arp.db.companies import lookup
from arp.db.models import Document, IdScheme
from arp.db.postgres_models import ChunkEmbeddingModel, DocumentChunkModel, DocumentSectionModel, SectionHitModel
from arp.db.session import require_dsn, transaction
from arp.ingestion.outline import page_at, page_starts, text_page_breaks
from arp.retrieval import embeddings
from arp.retrieval.sections import CHUNKER_VERSION, Chunk, Section, chunks_of, embedded_string, sections_of
from arp.schemas.common import DocType, SourceDocument
from arp.storage.document_store import DocumentContentStore
from arp.storage.postgres_embeddings import PgVectorEmbeddingsStore

logger = logging.getLogger(__name__)

EMBED_MODEL = "minilm"  # the key `chunk_embeddings.embed_model` uses for the registry's MiniLM
_EMBED_BATCH = 64
_INSERT_BATCH = 1000


@dataclass
class IndexCounts:
    documents: int = 0  # newly indexed
    sections: int = 0
    chunks: int = 0
    unchanged: int = 0
    unreadable: int = 0

    def add(self, other: IndexCounts) -> None:
        for name in ("documents", "sections", "chunks", "unchanged", "unreadable"):
            setattr(self, name, getattr(self, name) + getattr(other, name))

    def summary(self) -> str:
        return (f"indexed {self.documents} documents, {self.sections} sections, {self.chunks} chunks "
                f"({self.unchanged} unchanged, {self.unreadable} unreadable)")


def index_documents(documents: list[SourceDocument], settings: Settings, *, embed: bool) -> IndexCounts:
    """Indexes the given documents by `doc_id`, registry rows or not. A document that already has chunks for its
    parser and chunker version is skipped. Every insert is `ON CONFLICT DO NOTHING`, so concurrent calls are safe."""
    dsn, counts = require_dsn(settings), IndexCounts()
    for doc in documents:
        if not doc.full_text.strip():
            counts.unreadable += 1
            continue
        if "\x00" in doc.full_text:  # Postgres text cannot hold NUL (a run's freshly parsed PDF can have it); a space keeps every offset
            doc = doc.model_copy(update={"full_text": doc.full_text.replace("\x00", " ")})
        with _doc_lock(doc.doc_id):  # a run's fields ask for the same documents at once: the first indexes, the rest wait
            if _is_indexed(dsn, doc):
                if embed:
                    _embed_missing(dsn, doc)  # indexed earlier with --no-embed
                counts.unchanged += 1
            else:
                counts.add(_index_one(dsn, doc, embed))
    return counts


@cache
def _doc_lock(doc_id: str) -> threading.Lock:
    return threading.Lock()


def _identity(doc: SourceDocument) -> tuple[str, str]:
    """(content_key, parser_version); a document without them is keyed by its text's hash and `none`."""
    return doc.content_key or hashlib.sha256(doc.full_text.encode("utf-8")).hexdigest(), doc.parser_version or "none"


def _is_indexed(dsn: str, doc: SourceDocument) -> bool:
    _, version = _identity(doc)
    with transaction(dsn) as session:
        return session.scalar(select(select(DocumentChunkModel.chunk_id).where(
            DocumentChunkModel.doc_id == doc.doc_id, DocumentChunkModel.parser_version == version,
            DocumentChunkModel.chunker_version == CHUNKER_VERSION).exists())) is True


def indexed_content_keys(settings: Settings, doc_ids: list[str]) -> dict[tuple[str, str], str]:
    """(doc_id, parser_version) -> content_key for the given documents that have chunks of the current chunker version."""
    if not doc_ids:
        return {}
    stmt = select(DocumentChunkModel.doc_id, DocumentChunkModel.parser_version, DocumentChunkModel.content_key).where(
        DocumentChunkModel.doc_id.in_(doc_ids), DocumentChunkModel.chunker_version == CHUNKER_VERSION).distinct()
    with transaction(require_dsn(settings)) as session:
        return {(doc_id, version): key for doc_id, version, key in session.execute(stmt).all()}


def _index_one(dsn: str, doc: SourceDocument, embed: bool) -> IndexCounts:
    key, version = _identity(doc)
    sections = sections_of(doc)
    chunks = chunks_of(doc, sections)
    vectors = _vectors(chunks, sections) if embed else {}  # before any write: a model failure leaves nothing half-indexed
    section_rows = [{
        "section_id": _section_id(key, version, s.ordinal), "content_key": key, "parser_version": version,
        "ordinal": s.ordinal, "heading": s.heading, "heading_path": s.heading_path, "role": s.role, "level": s.level,
        "kind": s.kind, "char_start": s.char_start, "char_end": s.char_end, "page_start": s.page_start,
        "page_end": s.page_end} for s in sections]
    chunk_rows = [{
        "chunk_id": _chunk_id(doc.doc_id, version, c), "doc_id": doc.doc_id, "company_id": doc.company_id,
        "doc_type": doc.doc_type.value, "content_key": key, "parser_version": version,
        "chunker_version": CHUNKER_VERSION, "section_id": _section_id(key, version, c.section_ordinal),
        "char_start": c.char_start, "char_end": c.char_end, "page": c.page, "token_count": c.token_count,
        "text": c.text} for c in chunks]
    with transaction(dsn) as session:
        new_sections = _insert(session, DocumentSectionModel, section_rows, "section_id")
        new_chunks = _insert(session, DocumentChunkModel, chunk_rows, "chunk_id")
    if vectors:
        PgVectorEmbeddingsStore(dsn).store_embeddings(
            {_chunk_id(doc.doc_id, version, c): v for c, v in zip(chunks, vectors, strict=True)}, EMBED_MODEL)
    return IndexCounts(documents=1, sections=new_sections, chunks=new_chunks)


def _embed_missing(dsn: str, doc: SourceDocument) -> None:
    """Stores the vectors of the document's chunks that have none: a `lean` search ranks by vector too."""
    _, version = _identity(doc)
    c, s, e = DocumentChunkModel, DocumentSectionModel, ChunkEmbeddingModel
    stmt = (select(c.chunk_id, s.heading_path, c.text).join(s, s.section_id == c.section_id)
            .outerjoin(e, (e.chunk_id == c.chunk_id) & (e.embed_model == EMBED_MODEL))
            .where(c.doc_id == doc.doc_id, c.parser_version == version, c.chunker_version == CHUNKER_VERSION, e.chunk_id.is_(None)))
    with transaction(dsn) as session:
        missing = session.execute(stmt).all()
    if missing:
        texts = [embedded_string(path, text) for _, path, text in missing]
        vectors = [v for i in range(0, len(texts), _EMBED_BATCH) for v in embeddings.embed_texts(texts[i:i + _EMBED_BATCH])]
        PgVectorEmbeddingsStore(dsn).store_embeddings({cid: v for (cid, _, _), v in zip(missing, vectors, strict=True)}, EMBED_MODEL)


def _section_id(content_key: str, parser_version: str, ordinal: int) -> str:
    return f"sec_{content_key}_{parser_version}_{ordinal}"


def _chunk_id(doc_id: str, parser_version: str, chunk: Chunk) -> str:
    return f"chk_{doc_id}_{parser_version}_{CHUNKER_VERSION}_{chunk.char_start}_{chunk.char_end}"


def _insert(session: Session, model, rows: list[dict], key: str) -> int:
    """Inserts the rows nobody wrote before; returns how many that were."""
    added = 0
    for i in range(0, len(rows), _INSERT_BATCH):
        stmt = insert(model).values(rows[i:i + _INSERT_BATCH]).on_conflict_do_nothing().returning(getattr(model, key))
        added += len(session.execute(stmt).all())
    return added


def _vectors(chunks: list[Chunk], sections: list[Section]) -> list[np.ndarray]:
    texts = [embedded_string(sections[c.section_ordinal].heading_path, c.text) for c in chunks]
    out: list[np.ndarray] = []
    for i in range(0, len(texts), _EMBED_BATCH):
        out.extend(embeddings.embed_texts(texts[i:i + _EMBED_BATCH]))
    return out


# --- the `documents` registry (arp documents index) -----------------------------------------------------------


def index_registry(settings: Settings, store: DocumentContentStore, *, companies: list[UUID] | None, embed: bool) -> IndexCounts:
    """Indexes every registered document (of these companies, or all). One document is held in memory at a time."""
    return index_rows(settings, store, _registry_rows(require_dsn(settings), companies), embed=embed)


def index_rows(settings: Settings, store: DocumentContentStore, rows: Iterable[Document], *, embed: bool) -> IndexCounts:
    """Indexes the given registry rows, one document in memory at a time."""
    counts = IndexCounts()
    for row in rows:
        doc = _load(row, store)
        if doc is None:
            counts.unreadable += 1
        else:
            counts.add(index_documents([doc], settings, embed=embed))
    return counts


def resolve_company(settings: Settings, ref: str) -> UUID | None:
    """A registry company from its UUID, universe id or ticker."""
    with transaction(require_dsn(settings)) as session:
        try:
            return UUID(ref)
        except ValueError:
            return lookup(session, IdScheme.UNIVERSE, ref) or lookup(session, IdScheme.TICKER, ref)


def _registry_rows(dsn: str, companies: list[UUID] | None) -> Iterator[Document]:
    with transaction(dsn) as session:
        query = select(Document).order_by(Document.doc_id)
        if companies is not None:
            query = query.where(Document.company_id.in_(companies))
        rows = session.scalars(query).all()
        session.expunge_all()
    yield from rows


def _load(row: Document, store: DocumentContentStore) -> SourceDocument | None:
    """The document's parsed text from the content store, parsing its local file first when the cache has none.
    shortcut: a web-sourced document nobody parsed yet counts as unreadable; fetching it is `arp documents warm`."""
    cached = store.latest(row.content_key) or _parse_local(row, store)
    if cached is None:
        return None
    version, parsed = cached
    # An HTML filing has no pages: numbered text pages stand in, so a hit still says roughly where in the report it sits.
    page_breaks = parsed.page_breaks or (text_page_breaks(parsed.full_text) if _is_html(row) else [])
    full_text = parsed.full_text.replace("\x00", " ")  # Postgres text cannot hold NUL; a space keeps every offset
    return SourceDocument(
        doc_id=row.doc_id, company_id=str(row.company_id), doc_type=DocType(row.doc_type), title=row.title,
        full_text=full_text, content_key=row.content_key, parser_version=version,
        page_breaks=page_breaks, table_spans=parsed.table_spans)


def _is_html(row: Document) -> bool:
    return (row.local_path or row.source_url or "").lower().split("?")[0].endswith((".htm", ".html", ".xhtml"))


def repage_row(settings: Settings, store: DocumentContentStore, row: Document) -> int:
    """Brings the page numbers of an already indexed HTML document up to its text pages (it was indexed when every
    chunk said page 1); returns how many chunks changed. Writes nothing for a document with real pages."""
    c, s = DocumentChunkModel, DocumentSectionModel
    dsn = require_dsn(settings)
    if not _is_html(row):
        return 0
    with transaction(dsn) as session:
        if (session.scalar(select(func.max(c.page)).where(c.doc_id == row.doc_id)) or 1) > 1:
            return 0  # numbered already
    doc = _load(row, store)
    if doc is None:
        return 0
    starts, key, version = page_starts(doc), *_identity(doc)
    with transaction(dsn) as session:
        chunks = [{"chunk_id": cid, "page": page_at(starts, at)} for cid, at, page in session.execute(
            select(c.chunk_id, c.char_start, c.page).where(c.doc_id == doc.doc_id, c.parser_version == version)).all()
            if page != page_at(starts, at)]
        sections = [{"section_id": sid, "page_start": page_at(starts, a), "page_end": page_at(starts, max(a, b - 1))}
                    for sid, a, b in session.execute(select(s.section_id, s.char_start, s.char_end).where(
                        s.content_key == key, s.parser_version == version)).all()]
        if chunks:  # an empty list would run a bare UPDATE
            session.execute(update(c), chunks)
            session.execute(update(s), sections)
    return len(chunks)


def _parse_local(row: Document, store: DocumentContentStore):
    from arp.ingestion.local_files import parse_file_with_report, parser_version

    path = Path(row.local_path) if row.local_path else None
    if path is None or not path.is_file():
        return None
    try:
        text, page_breaks, table_spans, report = parse_file_with_report(path)
    except Exception:  # noqa: BLE001 - a file no parser reads is "unreadable", whatever the parser raised
        logger.warning("Cannot parse %s for the document index", path, exc_info=True)
        return None
    version = parser_version()  # read after the parse: a failed docling run falls back to pypdf and changes it
    parsed = store.store(
        row.content_key, key_kind="file_bytes", parser_version=version, source_suffix=path.suffix.lower(),
        byte_size=path.stat().st_size, text=text, page_breaks=page_breaks, table_spans=table_spans, parse_report=report)
    return version, parsed


# --- reading a document's sections back --------------------------------------------------------------------------


def sections_of_document(session: Session, doc_id: str) -> list[dict]:
    """The sections the document's chunks sit in, in ordinal order, with the document's chunk and hit counts.
    shortcut: after a parser upgrade and a re-index, both parser versions are listed."""
    chunks = (select(DocumentChunkModel.section_id, func.count().label("n"))
              .where(DocumentChunkModel.doc_id == doc_id).group_by(DocumentChunkModel.section_id).subquery())
    hits = (select(SectionHitModel.section_id, func.count().label("n"))
            .where(SectionHitModel.doc_id == doc_id).group_by(SectionHitModel.section_id).subquery())
    s = DocumentSectionModel
    rows = session.execute(
        select(s, chunks.c.n, func.coalesce(hits.c.n, 0))
        .join(chunks, chunks.c.section_id == s.section_id).outerjoin(hits, hits.c.section_id == s.section_id)
        .order_by(s.parser_version, s.ordinal)).all()
    return [{
        "section_id": sec.section_id, "role": sec.role, "heading_path": sec.heading_path, "page_start": sec.page_start,
        "page_end": sec.page_end, "char_start": sec.char_start, "char_end": sec.char_end, "chunk_count": n,
        "confirmed_hits": confirmed} for sec, n, confirmed in rows]
