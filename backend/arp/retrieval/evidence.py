"""The evidence service: `find_evidence` returns cited passages from the stored document index to every workspace.

Owns the stages (section map, full-text, vector, fusion, rerank), their fallbacks and the answer shape. Cutting and
storing documents is `arp/retrieval/index.py`; what a caller asks for and what it does with the passages is the
caller's. Spec: central-evidence-pipeline, slice 3.
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import ColumnElement, func, select, tuple_

from arp.config import Settings
from arp.db.postgres_models import ChunkEmbeddingModel, DocumentChunkModel, DocumentSectionModel, SectionHitModel
from arp.db.session import require_dsn, transaction
from arp.retrieval import embeddings, rerank
from arp.retrieval.sections import CHUNKER_VERSION

Profile = Literal["fulltext", "lean", "rerank"]

EMBED_MODEL = "minilm"  # the key `chunk_embeddings.embed_model` holds the registry's MiniLM under
RRF_K = 60
RERANK_TOP = 30
RANKED_SECTIONS = 3  # sections whose best chunk scores highest, when no confirmed hit names a section
NEAR_MISSES = 5
CONTEXT_CHARS = 3500  # width of the text shown around a passage
# shortcut: only the best-scoring matches are candidates; a query whose words every chunk shares stops at this many
MAX_CANDIDATES = 1000
BM25_K1, BM25_B = 1.5, 0.75
QUERY_ONLY_WEIGHT = 0.05  # a word of the query that is no keyword still makes a chunk a candidate, but barely ranks it
FULLTEXT_WEIGHT = 0.5  # in the fusion; measured on the retrieval gold set, where the vector ranking is the better half
# words every chunk has: they match everywhere and say nothing (the `simple` search configuration drops none)
STOPWORDS = frozenset(re.findall(
    r"\w+", "a an the and or of to in on at by for with from as is are was were be been being does do did has have had it its this "
    "that these those which who whom what when where how not no than then there their they them his her he she we our us you "
    "your i if into over under about per also can could may might will would shall should s "
    "der die das den dem des ein eine einer einem einen und oder von zu im am auf bei für mit aus als ist sind war waren "
    "wird werden wurde wurden hat haben es sich dass nicht kein keine welche wie auch nach über unter durch zur zum"))


class EvidenceRequest(BaseModel):
    company_id: str | None = None  # exactly one of company_id and doc_ids
    doc_ids: list[str] | None = None  # search only these indexed documents
    parser_versions: dict[str, str] = {}  # doc_id -> the parser version to search; empty: every stored version of the documents
    query: str
    keywords: list[str] = []
    doc_types: list[str] = []
    field_id: str | None = None
    section_map: bool = True
    k: int = 8
    profile: Profile | None = None  # None: settings.evidence_profile
    context_chars: int = CONTEXT_CHARS
    spread: bool = False  # skip a chunk whose context window mostly repeats a better one's, so the k passages cover k places


class Scores(BaseModel):
    fulltext: float | None = None
    vector: float | None = None
    rrf: float | None = None
    rerank: float | None = None


class Passage(BaseModel):
    chunk_id: str
    doc_id: str
    doc_type: str
    section_id: str
    role: str
    heading_path: list[str]
    page: int
    char_start: int
    char_end: int
    text: str
    context_char_start: int
    context_char_end: int
    scores: Scores


class EvidencePackage(BaseModel):
    profile: Profile
    section_map: bool
    stages: list[str]
    fallbacks: list[str]
    passages: list[Passage]
    near_misses: list[Passage] = []  # the passages ranked just below `passages`, for the walkthrough trace
    candidates: int = 0  # chunks that matched a query word


@dataclass
class _Match:
    chunk_id: str
    section_id: str
    role: str
    doc_id: str = ""
    centre: int = 0  # middle of the chunk in its document
    scores: Scores = field(default_factory=Scores)


def find_evidence(req: EvidenceRequest, settings: Settings) -> EvidencePackage:
    if (req.company_id is None) == (req.doc_ids is None):
        raise ValueError("EvidenceRequest needs exactly one of company_id and doc_ids")
    profile = req.profile or settings.evidence_profile
    dsn = require_dsn(settings)
    found = _fulltext(dsn, req)
    stages = (["sections"] if req.section_map else []) + ["fulltext"]
    fallbacks: list[str] = []
    ranked = _ranked_sections(dsn, req, found) if req.section_map else None
    order = found
    if profile != "fulltext" and found:
        order = _vector_and_fuse(dsn, req, found, stages, fallbacks)
        if profile == "rerank" and "fuse" in stages:
            order = _rerank(dsn, req, order, stages, fallbacks)
    picked, near = _select(_spread(order, req.context_chars // 3) if req.spread else order, ranked, req.k)
    passages = _passages(dsn, req.context_chars, picked + near)
    return EvidencePackage(
        profile=profile, section_map=req.section_map, stages=stages, fallbacks=fallbacks,
        passages=passages[: len(picked)], near_misses=passages[len(picked):], candidates=len(found))


def first_passages(parser_versions: dict[str, str], n: int, settings: Settings) -> list[Passage]:
    """The first `n` chunks of the documents (doc_id -> parser version), in the order given: what a field that must be read
    gets when nothing matched."""
    c, dsn = DocumentChunkModel, require_dsn(settings)
    chunk_ids: list[str] = []
    with transaction(dsn) as session:
        for doc_id, version in parser_versions.items():
            stmt = select(c.chunk_id).where(
                c.chunker_version == CHUNKER_VERSION, c.doc_id == doc_id, c.parser_version == version).order_by(c.char_start)
            chunk_ids += session.scalars(stmt.limit(n - len(chunk_ids)))
    return _passages(dsn, CONTEXT_CHARS, [_Match(chunk_id, "", "") for chunk_id in chunk_ids])


def chunk_ids_at(settings: Settings, spans: list[tuple[str, str | None, int]]) -> list[str | None]:
    """For each (doc_id, parser_version, offset) the stored chunk holding that offset, None when the document is not indexed."""
    c = DocumentChunkModel
    with transaction(require_dsn(settings)) as session:
        return [session.scalar(select(c.chunk_id).where(
            c.doc_id == doc_id, c.parser_version == (version or "none"), c.chunker_version == CHUNKER_VERSION,
            c.char_start <= offset, offset < c.char_end).limit(1)) for doc_id, version, offset in spans]


# --- stage `fulltext`: the candidates -------------------------------------------------------------------------------


def _scope(req: EvidenceRequest) -> list[ColumnElement[bool]]:
    c = DocumentChunkModel
    where: list[ColumnElement[bool]] = [c.chunker_version == CHUNKER_VERSION]
    where.append(c.doc_id.in_(req.doc_ids) if req.doc_ids is not None else c.company_id == req.company_id)
    if req.parser_versions:  # a re-parsed document keeps its old chunks: their offsets do not fit the text in hand
        where.append(tuple_(c.doc_id, c.parser_version).in_(list(req.parser_versions.items())))
    if req.doc_types:
        where.append(c.doc_type.in_(req.doc_types))
    return where


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def _content_words(text: str) -> list[str]:
    return [w for w in _words(text) if w not in STOPWORDS and len(w) > 1]


def _tsquery(req: EvidenceRequest) -> str | None:
    """Every content word of the query and every keyword, OR-joined; a multi-word keyword is a phrase. None: nothing to search."""
    keywords = [_words(k) for k in req.keywords]
    phrases = (" <-> ".join(w) for w in keywords if len(w) > 1)
    singles = (w for k in keywords if len(k) == 1 for w in _content_words(k[0]))
    terms = {*_content_words(req.query), *singles, *phrases}
    return " | ".join(sorted(terms)) or None


def keyword_tsquery(keywords: list[str]) -> str | None:
    """The OR query `find_evidence` builds from keywords alone; None when there is nothing to search."""
    return _tsquery(EvidenceRequest(company_id="", query="", keywords=keywords))


def _term_weights(req: EvidenceRequest) -> dict[str, float]:
    """The words that rank a chunk: the keywords' at full weight, the query's other words at a trickle (all at full weight
    when there are no keywords)."""
    keyword_words = {w for k in req.keywords for w in _content_words(k)}
    query_weight = QUERY_ONLY_WEIGHT if keyword_words else 1.0
    return {w: 1.0 if w in keyword_words else query_weight for w in sorted({*keyword_words, *_content_words(req.query)})}


def _matches(tsquery: str) -> ColumnElement[bool]:
    return DocumentChunkModel.tsv.op("@@")(func.to_tsquery("simple", tsquery))


def _fulltext(dsn: str, req: EvidenceRequest) -> list[_Match]:
    """The chunks that share a word with the query or keywords, best BM25 first. Only these are ever returned."""
    query = _tsquery(req)
    if query is None:
        return []
    weights = _term_weights(req)
    c, s = DocumentChunkModel, DocumentSectionModel
    with transaction(dsn) as session:
        total = session.scalar(select(func.count()).where(*_scope(req)).select_from(c))
        containing = session.execute(select(*(func.count().filter(_matches(w)) for w in weights)).where(*_scope(req))).one()
        rows = session.execute(select(c.chunk_id, c.section_id, s.role, c.doc_id, c.char_start, c.char_end, c.text)
                               .join(s, s.section_id == c.section_id).where(*_scope(req), _matches(query))).all()
    return _bm25(rows, weights, dict(zip(weights, containing, strict=True)), total)


def _bm25(rows: list, weights: dict[str, float], doc_freq: dict[str, int], total: int) -> list[_Match]:
    """`rows` (chunks that match) scored by BM25 over the weighted words, best first. `doc_freq`: how many of the `total`
    chunks in scope hold each word."""
    if not rows:
        return []
    counts = [Counter(_words(row.text)) for row in rows]
    lengths = [sum(count.values()) for count in counts]
    average = sum(lengths) / len(lengths) or 1.0
    idf = {w: math.log(1 + (total - n + 0.5) / (n + 0.5)) for w, n in doc_freq.items()}
    found = []
    for row, count, length in zip(rows, counts, lengths, strict=True):
        norm = BM25_K1 * (1 - BM25_B + BM25_B * length / average)
        score = sum(weights[w] * idf[w] * count[w] * (BM25_K1 + 1) / (count[w] + norm) for w in weights if count[w])
        if score > 0:
            found.append(_Match(row.chunk_id, row.section_id, row.role, row.doc_id, (row.char_start + row.char_end) // 2,
                                Scores(fulltext=score)))
    return sorted(found, key=lambda m: (-m.scores.fulltext, m.chunk_id))[:MAX_CANDIDATES]


# --- stage `sections`: which sections get the places ----------------------------------------------------------------


def _ranked_sections(dsn: str, req: EvidenceRequest, found: list[_Match]) -> set[str]:
    """Sections of roles where this field's confirmed values were found, else the sections of the best chunks."""
    from_hits = _sections_of_confirmed_roles(dsn, req)
    if from_hits:
        return from_hits
    best_first = list(dict.fromkeys(m.section_id for m in found))
    return set(best_first[:RANKED_SECTIONS])


def _sections_of_confirmed_roles(dsn: str, req: EvidenceRequest) -> set[str]:
    if req.field_id is None:
        return set()
    h, c, s = SectionHitModel, DocumentChunkModel, DocumentSectionModel
    hits = select(h.role).where(h.field_id == req.field_id)
    if req.doc_types:
        hits = hits.where(h.doc_type.in_(req.doc_types))
    stmt = select(s.section_id).distinct().join(c, c.section_id == s.section_id).where(*_scope(req), s.role.in_(hits))
    with transaction(dsn) as session:
        return set(session.scalars(stmt))


# --- stages `vector` and `fuse` -------------------------------------------------------------------------------------


def _call(stage: Literal["vector", "rerank"], fn: Callable, *args):
    """Calls an embedding or rerank model; `ARP_EVIDENCE_FAIL` (comma list of stage names) makes the call raise, for tests
    that run outside this process."""
    if stage in os.environ.get("ARP_EVIDENCE_FAIL", "").replace(" ", "").split(","):
        raise RuntimeError(f"{stage} failed on request (ARP_EVIDENCE_FAIL)")
    return fn(*args)


def _vector_and_fuse(dsn: str, req: EvidenceRequest, found: list[_Match], stages: list[str], fallbacks: list[str]) -> list[_Match]:
    """The candidates in fused order; unchanged order when no vector can rank them."""
    try:
        query_vector = _call("vector", embeddings.embed_texts, [req.query])[0]
    except Exception:  # noqa: BLE001 - a model outage degrades to full-text order, never stops a caller
        query_vector = None
    similarity = {} if query_vector is None else _stored_similarities(dsn, [m.chunk_id for m in found], query_vector.tolist())
    if not similarity:
        fallbacks.append("vector_unavailable")
        return found
    for m in found:
        m.scores.vector = similarity.get(m.chunk_id)
    by_vector = sorted((m for m in found if m.scores.vector is not None), key=lambda m: -m.scores.vector)
    for weight, ranking in ((FULLTEXT_WEIGHT, found), (1.0, by_vector)):
        for rank, m in enumerate(ranking, start=1):
            m.scores.rrf = (m.scores.rrf or 0.0) + weight / (RRF_K + rank)
    stages += ["vector", "fuse"]
    return sorted(found, key=lambda m: -m.scores.rrf)  # stable: ties keep full-text order


def _stored_similarities(dsn: str, chunk_ids: list[str], query_vector: list[float]) -> dict[str, float]:
    e = ChunkEmbeddingModel
    similarity = 1 - e.embedding.cosine_distance(query_vector)
    stmt = select(e.chunk_id, similarity).where(e.embed_model == EMBED_MODEL, e.chunk_id.in_(chunk_ids))
    with transaction(dsn) as session:
        return {cid: float(sim) for cid, sim in session.execute(stmt) if sim is not None}


# --- stage `rerank` ---------------------------------------------------------------------------------------------------


def _rerank(dsn: str, req: EvidenceRequest, order: list[_Match], stages: list[str], fallbacks: list[str]) -> list[_Match]:
    """The top fused chunks reordered by the cross-encoder; the rest follow in fused order."""
    top, rest = order[:RERANK_TOP], order[RERANK_TOP:]
    texts = _texts(dsn, [m.chunk_id for m in top])
    try:
        scores = _call("rerank", rerank._score, req.query, [texts[m.chunk_id] for m in top])
    except Exception:  # noqa: BLE001 - the reranker is a precision boost, never a hard dependency
        fallbacks.append("rerank_unavailable")
        return order
    for m, score in zip(top, scores, strict=True):
        m.scores.rerank = score
    stages.append("rerank")
    return sorted(top, key=lambda m: -m.scores.rerank) + rest


def _texts(dsn: str, chunk_ids: list[str]) -> dict[str, str]:
    c = DocumentChunkModel
    with transaction(dsn) as session:
        return {cid: text for cid, text in session.execute(select(c.chunk_id, c.text).where(c.chunk_id.in_(chunk_ids)))}


# --- the answer ---------------------------------------------------------------------------------------------------------


def _spread(order: list[_Match], gap: int) -> list[_Match]:
    """`order` without the chunks that sit within `gap` characters of a better one in the same section: their context
    windows would mostly show the same text. Windows are clipped to their section, so neighbours across a section
    boundary both stay (a ranked section must not lose its chunks to the section next door)."""
    kept: list[_Match] = []
    for m in order:
        if all(k.section_id != m.section_id or abs(k.centre - m.centre) >= gap for k in kept):
            kept.append(m)
    return kept


def _select(order: list[_Match], ranked: set[str] | None, k: int) -> tuple[list[_Match], list[_Match]]:
    """The `k` passages and the next few below them. With ranked sections, `max(2, k // 4)` places are kept for chunks
    outside them (the ranked ones may be wrong); places the outside cannot fill go back to the ranked sections."""
    if ranked is None:
        picked = order[:k]
    else:
        inside = [m for m in order if m.section_id in ranked]
        outside = [m for m in order if m.section_id not in ranked]
        quota = max(0, k - max(2, k // 4))
        picked = inside[:quota]
        picked += outside[: k - len(picked)]
        picked += inside[quota:][: k - len(picked)]  # the outside ran out: its places go back to the ranked sections
    taken = {m.chunk_id for m in picked}
    return picked, [m for m in order if m.chunk_id not in taken][:NEAR_MISSES]


def _passages(dsn: str, context_chars: int, matches: list[_Match]) -> list[Passage]:
    c, s = DocumentChunkModel, DocumentSectionModel
    stmt = select(c, s).join(s, s.section_id == c.section_id).where(c.chunk_id.in_([m.chunk_id for m in matches]))
    with transaction(dsn) as session:
        rows = {chunk.chunk_id: (chunk, section) for chunk, section in session.execute(stmt)}
        out = []
        for m in matches:
            chunk, section = rows[m.chunk_id]
            start, end = context_window(chunk.char_start, chunk.char_end, section.char_start, section.char_end, context_chars)
            out.append(Passage(
                chunk_id=chunk.chunk_id, doc_id=chunk.doc_id, doc_type=chunk.doc_type, section_id=chunk.section_id,
                role=section.role, heading_path=section.heading_path, page=chunk.page, char_start=chunk.char_start,
                char_end=chunk.char_end, text=chunk.text, context_char_start=start, context_char_end=end, scores=m.scores))
    return out


def context_window(start: int, end: int, section_start: int, section_end: int, width: int) -> tuple[int, int]:
    """At most `width` characters around [start, end), inside the section; width the section boundary cuts off goes to the other side."""
    extra = max(0, width - (end - start))
    lo, hi = start - extra // 2, end + extra - extra // 2
    if lo < section_start:
        lo, hi = section_start, hi + section_start - lo
    if hi > section_end:
        lo, hi = lo - (hi - section_end), section_end
    return max(lo, section_start), hi
