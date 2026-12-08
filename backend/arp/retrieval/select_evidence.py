from __future__ import annotations

import hashlib
import logging
import threading
from collections.abc import Callable

import numpy as np

import arp.compute_client as compute_client
from arp.core.model_registry import entry, model_header
from arp.retrieval.index_cache import INDEX_CACHE
from arp.retrieval.rerank import RERANK_KEYS, rerank
from arp.schemas.common import DocType, DocumentChunk
from arp.storage.document_store import DocumentContentStore

_RRF_K = 60
TRACE_RANK_CAP = 100  # explain["ranks"] keeps this many of the cut order's ranked chunks, plus the returned ones
# Concurrent fields (worker threads) share a document's chunks: one embeds the missing ones, the rest reuse them.
_EMBED_LOCK = threading.Lock()
_FALLBACK_WARNING = "arp-models unavailable; embedding with MiniLM"

logger = logging.getLogger(__name__)


# Set once the embedding model failed to load in this process; hybrid search is then BM25 only (as rerank.py does).
_embeddings_unavailable = False


def _rrf_fuse(rankings: list[list[str]], k: int = _RRF_K, scores_out: dict[str, float] | None = None) -> list[str]:
    """Reciprocal rank fusion: each ranking contributes 1/(k + rank) to a
    chunk_id's score (0 if absent from that ranking -- not a penalty),
    summed across rankings, highest-score-first."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank + 1)
    if scores_out is not None:
        scores_out.update(scores)
    return sorted(scores, key=lambda cid: scores[cid], reverse=True)


def _drop_overlaps(chunks: list[DocumentChunk]) -> list[DocumentChunk]:
    """`chunks` in order, without each one that an earlier kept chunk of the same document covers at least 80 % of."""
    kept: list[DocumentChunk] = []
    for b in chunks:
        if not any(
            a.doc_id == b.doc_id
            and 5 * max(0, min(a.char_end, b.char_end) - max(a.char_start, b.char_start)) >= 4 * (b.char_end - b.char_start)
            for a in kept
        ):
            kept.append(b)
    return kept


def _piece_texts(
    pool: list[DocumentChunk], candidates: list[DocumentChunk], parents: dict[str, DocumentChunk],
    piece_scores: dict[str, float], limit: int,
) -> list[str]:
    """Per pool parent: its best piece's text (highest piece score, ties to the lowest char_start), cut to `limit`."""
    pieces_by_id = {c.chunk_id: c for c in candidates}
    best: dict[str, tuple[tuple[float, int], str]] = {}
    for cid, score in piece_scores.items():
        pid, key = parents[cid].chunk_id, (score, -pieces_by_id[cid].char_start)
        if pid not in best or key > best[pid][0]:
            best[pid] = (key, pieces_by_id[cid].text)
    return [(best[c.chunk_id][1] if c.chunk_id in best else c.text)[:limit] for c in pool]


def _embedding_key(chunk: DocumentChunk, text: str) -> str:
    """Cache key of a chunk's vector. The chunk's own text is fixed by its id (doc + offsets), so the id alone
    keys it, as before; any other index text (context headers) adds a hash of the exact text embedded, so
    the two never share a vector."""
    if text == chunk.text:
        return chunk.chunk_id
    return f"{chunk.chunk_id}#{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}"


def _vector_ranking(
    candidates: list[DocumentChunk], query_text: str, content_store: DocumentContentStore,
    texts: dict[str, str] | None = None,
) -> list[str]:
    """Cosine-similarity ranking of `candidates` against `query_text`
    using local ONNX embeddings, cached in `content_store` per chunk_id (+ text hash for index text)
    (see DocumentContentStore.lookup_embeddings/store_embeddings) -- a
    chunk's embedding is a pure function of its text, so it's computed
    once and reused by every later run/field/activity that selects from
    it, not just within this one call."""
    from arp.retrieval.embeddings import EMBED_MODEL_NAME, embed_texts

    texts = texts or {c.chunk_id: c.text for c in candidates}
    keys = {c.chunk_id: _embedding_key(c, texts[c.chunk_id]) for c in candidates}
    cached = content_store.lookup_embeddings(list(keys.values()), EMBED_MODEL_NAME)
    if any(k not in cached for k in keys.values()):
        with _EMBED_LOCK:
            cached = content_store.lookup_embeddings(list(keys.values()), EMBED_MODEL_NAME)  # another field may have stored them
            missing = [c for c in candidates if keys[c.chunk_id] not in cached]
            if missing:
                vectors = embed_texts([texts[c.chunk_id] for c in missing])
                new_vectors = {keys[c.chunk_id]: vectors[i] for i, c in enumerate(missing)}
                content_store.store_embeddings(new_vectors, EMBED_MODEL_NAME)
                cached.update(new_vectors)

    # a field's query is the same on every selection: cached beside the chunks, under its own model tag
    query_key, query_model = f"query#{hashlib.sha256(query_text.encode('utf-8')).hexdigest()[:16]}", f"{EMBED_MODEL_NAME}#query"
    query_vec = content_store.lookup_embeddings([query_key], query_model).get(query_key)
    if query_vec is None:
        query_vec = embed_texts([query_text])[0]
        content_store.store_embeddings({query_key: query_vec}, query_model)
    return _cosine_ranking(candidates, keys, cached, query_vec)


def _cosine_ranking(
    candidates: list[DocumentChunk], keys: dict[str, str], cached: dict[str, np.ndarray], query_vec: np.ndarray
) -> list[str]:
    query_norm = float(np.linalg.norm(query_vec)) or 1.0
    scored: list[tuple[str, float]] = []
    for c in candidates:
        vec = cached.get(keys[c.chunk_id])
        if vec is None:
            continue
        vec_norm = float(np.linalg.norm(vec)) or 1.0
        similarity = float(np.dot(query_vec, vec)) / (query_norm * vec_norm)
        scored.append((c.chunk_id, similarity))
    scored.sort(key=lambda pair: pair[1], reverse=True)
    return [chunk_id for chunk_id, _ in scored]


def _model_vector_ranking(
    candidates: list[DocumentChunk], query_text: str, content_store: DocumentContentStore,
    texts: dict[str, str], key: str,
) -> list[str] | None:
    """_vector_ranking with registry embed model `key` on arp-models: vectors cached under the same keys as
    MiniLM's, with the model's hf_id. None when arp-models is not configured or any call fails or answers
    vectors of the wrong size, so the caller ranks the whole field with MiniLM; vectors that did come back
    stay stored."""
    from arp.retrieval.embeddings import PREFIXES

    if not compute_client.models_configured():
        return None
    e = entry(key)
    query_prefix, passage_prefix = PREFIXES.get(key, ("", ""))

    def remote(batch: list[str], query: bool) -> np.ndarray | None:
        try:
            vectors = compute_client.embed([(query_prefix if query else passage_prefix) + t for t in batch], model_header(e), e.dim)
        except Exception as exc:  # noqa: BLE001 - an outage costs the better model, never the run
            logger.warning("arp-models embed failed (%s: %s).", type(exc).__name__, exc)
            return None
        vectors = None if vectors is None else np.asarray(vectors, dtype=np.float32)
        return vectors if vectors is not None and vectors.shape == (len(batch), e.dim) else None

    return _remote_vector_ranking(candidates, query_text, content_store, texts, e.hf_id, compute_client.EMBED_BATCH, remote)


# Set once a Gemini embedding call failed in this process: every later field is ranked with MiniLM, without a retry.
_gemini_embed_failed = False
_gemini_clients: dict[tuple, object] = {}  # one SDK client per sign-in, reused by every field


def _gemini_vector_ranking(
    candidates: list[DocumentChunk], query_text: str, content_store: DocumentContentStore, texts: dict[str, str],
) -> list[str] | None:
    """_vector_ranking with Settings.gemini_embed_model at gemini_embed_dim, through the Gemini sign-in. Cached under
    `<model>@<dim>`. None (rank with MiniLM) when Gemini is not configured or a call failed in this process."""
    global _gemini_embed_failed
    from arp.config import get_settings
    from arp.llm.factory import build_gemini_embed_client

    settings = get_settings()
    if _gemini_embed_failed:
        return None
    if not settings.gemini_available:
        _gemini_embed_failed = True
        logger.warning("ARP_EMBED_MODEL is gemini but no Gemini sign-in is configured; embedding with MiniLM.")
        return None
    dim = settings.gemini_embed_dim
    client_key = (settings.gemini_embed_model, settings.gemini_base_url, settings.gemini_token_provider, settings.gemini_use_vertex)
    if client_key not in _gemini_clients:
        try:
            _gemini_clients[client_key] = build_gemini_embed_client(settings)
        except Exception as exc:  # noqa: BLE001 - e.g. gcloud missing: the field is ranked with MiniLM, never fails
            _gemini_embed_failed = True
            logger.warning("Gemini embedding client for %s failed (%s: %s); embedding with MiniLM.", settings.gemini_embed_model, type(exc).__name__, exc)
            return None
    client = _gemini_clients[client_key]

    def remote(batch: list[str], query: bool) -> np.ndarray | None:
        global _gemini_embed_failed
        try:
            vectors = np.asarray(
                client.embed(batch, task_type="RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT", dim=dim), dtype=np.float32
            )
        except Exception as exc:  # noqa: BLE001 - an outage costs the better model, never the run
            logger.warning("Gemini embedding with %s failed (%s: %s); embedding with MiniLM.", settings.gemini_embed_model, type(exc).__name__, exc)
            vectors = None
        if vectors is None or vectors.shape != (len(batch), dim):
            _gemini_embed_failed = True
            return None
        return vectors

    tag = f"{settings.gemini_embed_model}@{dim}"
    return _remote_vector_ranking(candidates, query_text, content_store, texts, tag, settings.gemini_embed_batch, remote)


def _remote_vector_ranking(
    candidates: list[DocumentChunk], query_text: str, content_store: DocumentContentStore, texts: dict[str, str],
    tag: str, batch_size: int, remote: Callable[[list[str], bool], np.ndarray | None],
) -> list[str] | None:
    """Cosine ranking with vectors from `remote(texts, is_query)`, cached under `tag` per chunk. None as soon as a
    call returns None; vectors that did come back stay stored."""
    keys = {c.chunk_id: _embedding_key(c, texts[c.chunk_id]) for c in candidates}
    cached = content_store.lookup_embeddings(list(keys.values()), tag)
    if any(k not in cached for k in keys.values()):
        with _EMBED_LOCK:
            cached = content_store.lookup_embeddings(list(keys.values()), tag)
            missing = [c for c in candidates if keys[c.chunk_id] not in cached]
            for start in range(0, len(missing), batch_size):  # each batch stored as it arrives
                batch = missing[start : start + batch_size]
                vectors = remote([texts[c.chunk_id] for c in batch], False)
                if vectors is None:
                    return None
                new_vectors = {keys[c.chunk_id]: vectors[i] for i, c in enumerate(batch)}
                content_store.store_embeddings(new_vectors, tag)
                cached.update(new_vectors)
    query_vec = remote([query_text], True)
    return None if query_vec is None else _cosine_ranking(candidates, keys, cached, query_vec[0])


def _record_explain(
    explain: dict | None,
    method: str,
    picked: list[DocumentChunk],
    rest: list[DocumentChunk],
    *,
    candidate_count: int,
    scores: dict[str, dict],
    ran: dict[str, str | None],
    reranked: bool = False,
    order: list[DocumentChunk] = (),
    rankings: dict[str, list[str]] | None = None,
    parents: dict[str, DocumentChunk] | None = None,
    piece_rankings: dict[str, list[str]] | None = None,
) -> list[DocumentChunk]:
    if explain is not None:
        near = [c.chunk_id for c in rest[:3]]
        keep = [c.chunk_id for c in picked] + near
        ranks: dict[str, dict[str, int]] = {}
        for name, ids in (rankings or {}).items():
            for rank, cid in enumerate(ids, start=1):
                ranks.setdefault(cid, {})[name] = rank
        kept = [c.chunk_id for c in order if c.chunk_id in ranks][:TRACE_RANK_CAP] + [c.chunk_id for c in picked]
        capped = {cid: ranks[cid] for cid in kept if cid in ranks}
        explain.update(
            method=method, reranked=reranked, candidates=candidate_count,
            scores={cid: scores[cid] for cid in keep if scores.get(cid)}, near_misses=near, **ran,
            ranks=capped, ranked_count=len(ranks), ranks_capped=len(capped) < len(ranks),
        )
        explain.pop("pieces", None)
        if parents:
            piece_of: dict[str, dict[str, str]] = {}
            for name, ids in (piece_rankings or {}).items():
                for cid in ids:
                    piece_of.setdefault(parents[cid].chunk_id, {}).setdefault(name, cid)
            explain["pieces"] = {c.chunk_id: piece_of[c.chunk_id] for c in picked if c.chunk_id in piece_of}
    return picked


def _finalize_ranking(
    ranked: list[DocumentChunk],
    method: str,
    *,
    query_text: str,
    max_chunks: int,
    rerank_candidates: int | None,
    rerank_model: str,
    explain: dict | None,
    candidate_count: int,
    scores: dict[str, dict],
    ran: dict[str, str | None],
    rankings: dict[str, list[str]],
    parents: dict[str, DocumentChunk] | None,
    piece_rankings: dict[str, list[str]],
    candidates: list[DocumentChunk] = (),
    piece_scores: dict[str, float] | None = None,
    rerank_pieces: int | None = None,
    drop_overlaps: bool = False,
) -> list[DocumentChunk]:
    if rerank_candidates is None:
        kept = _drop_overlaps(ranked) if drop_overlaps else ranked
        return _record_explain(
            explain, method, kept[:max_chunks], kept[max_chunks:],
            candidate_count=candidate_count, scores=scores, ran=ran,
            order=ranked, rankings=rankings, parents=parents, piece_rankings=piece_rankings,
        )
    pool = ranked[:rerank_candidates]
    rerank_texts = (
        _piece_texts(pool, candidates, parents, piece_scores or {}, rerank_pieces) if rerank_pieces and parents else None
    )
    rerank_scores: dict[str, float] | None = {} if explain is not None else None
    picked = rerank(
        query_text, pool, len(pool) if drop_overlaps else max_chunks, scores_out=rerank_scores, model=rerank_model,
        texts=rerank_texts,
    )
    rest = pool[max_chunks:]
    if drop_overlaps:
        picked = _drop_overlaps(picked)
        picked, rest = picked[:max_chunks], picked[max_chunks:]
    if not rerank_scores:  # not recording, or the model did not score
        return _record_explain(
            explain, method, picked, rest,
            candidate_count=candidate_count, scores=scores, ran=ran,
            order=ranked, rankings=rankings, parents=parents, piece_rankings=piece_rankings,
        )
    ran["rerank_model"] = RERANK_KEYS[rerank_model]
    for cid, score in rerank_scores.items():
        scores.setdefault(cid, {})["rerank"] = score
    chosen = {c.chunk_id for c in picked}
    if not drop_overlaps:
        rest = sorted((c for c in pool if c.chunk_id not in chosen), key=lambda c: rerank_scores[c.chunk_id], reverse=True)
    rankings["rerank"] = [c.chunk_id for c in sorted(pool, key=lambda c: rerank_scores[c.chunk_id], reverse=True)]
    return _record_explain(
        explain, method, picked, rest,
        candidate_count=candidate_count, scores=scores, ran=ran, reranked=True,
        order=ranked, rankings=rankings, parents=parents, piece_rankings=piece_rankings,
    )


def _bm25_score(
    candidates: list[DocumentChunk],
    query_text: str,
    texts: dict[str, str],
    *,
    require_hit: bool,
    parents: dict[str, DocumentChunk] | None,
    piece_rankings: dict[str, list[str]] | None = None,
    piece_scores: dict[str, float] | None = None,
) -> tuple[list[tuple[str, float]], dict[str, DocumentChunk]]:
    key = INDEX_CACHE.make_key(candidates, texts)
    retriever, by_id = INDEX_CACHE.get_or_build(key, candidates, texts)
    scored = retriever.retrieve(query_text)

    if require_hit:
        scored = [(chunk_id, score) for chunk_id, score in scored if score > 0.0]
    if parents:
        if piece_rankings is not None:
            piece_rankings["bm25"] = [chunk_id for chunk_id, _ in scored]
        if piece_scores is not None:
            piece_scores.update(scored)
        best: dict[str, float] = {}
        for chunk_id, score in scored:  # highest first, so the first piece seen is the parent's best
            best.setdefault(parents[chunk_id].chunk_id, score)
        scored = list(best.items())
        by_id = {p.chunk_id: p for p in parents.values()}
    return scored, by_id


def _hybrid_fuse(
    candidates: list[DocumentChunk],
    query_text: str,
    content_store: DocumentContentStore,
    texts: dict[str, str],
    bm25_ranking: list[str],
    *,
    embed_model: str,
    has_index_texts: bool,
    parents: dict[str, DocumentChunk] | None,
    scores: dict[str, dict],
    rankings: dict[str, list[str]] | None = None,
    piece_rankings: dict[str, list[str]] | None = None,
    piece_scores: dict[str, float] | None = None,
) -> tuple[list[str], str]:
    from arp.retrieval.embeddings import EMBED_KEYS

    embed_key = EMBED_KEYS[embed_model]
    if embed_key == "gemini":
        vector_ranking = _gemini_vector_ranking(candidates, query_text, content_store, texts)
    else:
        vector_ranking = (
            _model_vector_ranking(candidates, query_text, content_store, texts, embed_key) if embed_key != "embed" else None
        )
    if vector_ranking is None:
        if embed_key not in ("embed", "gemini") and _FALLBACK_WARNING not in compute_client._warned:  # once per process
            compute_client._warned.add(_FALLBACK_WARNING)
            logger.warning(_FALLBACK_WARNING)
        embed_key = "embed"
        vector_ranking = (
            _vector_ranking(candidates, query_text, content_store, texts=texts) if has_index_texts
            else _vector_ranking(candidates, query_text, content_store)
        )
    if parents:
        if piece_rankings is not None:
            piece_rankings["vector"] = vector_ranking
            if piece_scores is not None:
                piece_scores.clear()
                _rrf_fuse([piece_rankings["bm25"], vector_ranking], scores_out=piece_scores)
        vector_ranking = list(dict.fromkeys(parents[chunk_id].chunk_id for chunk_id in vector_ranking))
    rrf: dict[str, float] = {}
    fused = _rrf_fuse([bm25_ranking, vector_ranking], scores_out=rrf)
    if rankings is not None:
        rankings["vector"], rankings["fused"] = vector_ranking, fused
    for rank, chunk_id in enumerate(vector_ranking, start=1):
        scores.setdefault(chunk_id, {})["vector_rank"] = rank
    for chunk_id, score in rrf.items():
        scores.setdefault(chunk_id, {})["rrf"] = score
    return fused, embed_key


def select_relevant_chunks(
    chunks: list[DocumentChunk],
    query_terms: list[str],
    *,
    doc_type_filter: list[DocType] | None = None,
    max_chunks: int = 10,
    require_hit: bool = True,
    fallback_to_all: bool = False,
    hybrid_retrieval_enabled: bool = False,
    content_store: DocumentContentStore | None = None,
    rerank_candidates: int | None = None,
    on_unranked_fallback: Callable[[], None] | None = None,
    index_texts: dict[str, str] | None = None,
    explain: dict | None = None,
    parents: dict[str, DocumentChunk] | None = None,
    embed_model: str = "minilm",
    rerank_model: str = "cross-encoder",
    dense_query: str | None = None,
    rerank_pieces: int | None = None,
    drop_overlaps: bool = False,
) -> list[DocumentChunk]:
    """BM25-ranked evidence selection applied before any extraction/
    matching LLM call, so a call's context stays small (higher precision,
    lower cost) instead of dumping an entire filing at it -- what makes
    per-field/per-activity evidence gathering affordable at a
    4000-company batch scale. Replaces what were four independent,
    duplicated keyword-hit-count selectors across the codebase with one
    shared implementation, backed by real BM25 relevance ranking instead
    of a raw hit-count sort -- still deterministic and embedding-free by
    default, so no added LLM/API cost versus what this app already paid
    for retrieval.

    - `doc_type_filter`: keep only chunks whose doc_type is in this list
      (None = no filter).
    - `query_terms`: empty means no ranking -- just doc_type_filter + a
      cap at `max_chunks`, in original order (matches call sites that pass
      no keywords at all, e.g. proxy-statement proposal extraction, where
      nothing to rank against exists).
    - `require_hit`: when query_terms is non-empty, drop chunks that
      scored 0 (no term overlap at all) before ranking/capping -- matches
      "only chunks that actually mention this" filtering used by most
      callers.
    - `fallback_to_all`: if `require_hit` filtering leaves nothing, fall
      back to the full (doc-type-filtered) candidate set instead of
      returning empty -- matches callers that would rather hand the LLM
      unranked evidence than none at all.
    - `hybrid_retrieval_enabled` / `content_store`: opt-in, both default
      to off/None, and every existing caller leaves them there -- so this
      is a strict addition, never a change to current behavior. When both
      are supplied, fuses BM25's ranking with a local-embedding cosine-
      similarity ranking via reciprocal rank fusion, so a company that
      describes a theme in vocabulary the seed keywords don't cover (e.g.
      "e-mobility transition" vs ["electrification"]) can still surface
      as evidence. `require_hit`'s zero-BM25-overlap filter still applies
      to BM25's contribution to the fusion, but not to the vector
      ranking -- catching exactly that vocabulary gap is the point.
      Grounding is unaffected either way: citations are still exact-
      matched against full_text regardless of which chunks were selected.
    - `rerank_candidates`: when set, the top `rerank_candidates` of the final
      ranking (fused, BM25, or the `fallback_to_all` candidates) are reordered
      by the local cross-encoder (see arp/retrieval/rerank.py) and the best
      `max_chunks` kept. None (default) leaves the ranking untouched.
    - `on_unranked_fallback`: called when `fallback_to_all` returns candidates
      that nothing ranked (no keyword hit, no vector ranking, no reranker), i.e.
      the first chunks in document order.
    - `index_texts`: chunk_id -> the text BM25 and the embedding ranking index (see
      arp/retrieval/index_text.py); a chunk not in it is indexed by its own text. Never changes the
      chunks returned, only their ranking.
    - `explain`: when given, filled with why these chunks were picked (the Argus
      Walkthrough shows it): `method`, `reranked`, `candidates`, per-chunk `scores`
      (`bm25`, `vector_rank`, `rrf`, `rerank`, each only when computed) for the
      returned chunks and `near_misses`, the up to 3 chunk ids ranked right after
      the cut, plus `ranks`, `ranked_count`, `ranks_capped`, and (with `parents`)
      `pieces`. The return value is the same with or without it.
    - `parents`: small-to-big (candidate id -> the chunk returned in its place). Each ranking becomes a
      ranking of parents before fusion: a parent takes its best candidate's rank (and BM25 score), its other
      candidates drop out. Scores, near-misses and the reranker then see parents.
    - `embed_model` / `rerank_model`: Settings.embed_model / rerank_model. A model other than minilm that
      can't run (no arp-models, or a failed call) ranks the field with MiniLM; colbert that can't run keeps
      the order. `explain` gets `embed_model` and `rerank_model`: the registry key that ranked, else None.
    - `dense_query`: when non-empty, the embedding ranking's and the reranker's query; BM25 keeps the terms.
    - `rerank_pieces`: with `parents` and a reranker, each pool parent is scored on its best piece (highest BM25,
      or fused, piece score; ties to the lowest char_start), cut to this many characters.
    - `drop_overlaps`: before the cut, drop each chunk that a better-ranked kept chunk of the same document
      covers at least 80 % of (the reranker then orders the whole pool first).
    """
    scores: dict[str, dict] = {}
    ran: dict[str, str | None] = {"embed_model": None, "rerank_model": None}
    rankings: dict[str, list[str]] = {}  # ranking name -> chunk ids, best first (for explain["ranks"])
    piece_rankings: dict[str, list[str]] = {}  # small-to-big: the same rankings before the collapse to parents
    piece_scores: dict[str, float] = {}  # small-to-big: piece id -> BM25 (or fused) score, for rerank_pieces
    candidates = [c for c in chunks if c.doc_type in doc_type_filter] if doc_type_filter else chunks
    if not candidates:
        return []
    if not query_terms:
        return _record_explain(
            explain, "none", candidates[:max_chunks], [],
            candidate_count=len(candidates), scores=scores, ran=ran, parents=parents,
        )

    query_text = " ".join(query_terms)
    dense_text = dense_query or query_text
    texts = {c.chunk_id: (index_texts or {}).get(c.chunk_id, c.text) for c in candidates}
    scored, by_id = _bm25_score(
        candidates, query_text, texts,
        require_hit=require_hit, parents=parents, piece_rankings=piece_rankings, piece_scores=piece_scores,
    )
    for chunk_id, score in scored:
        scores.setdefault(chunk_id, {})["bm25"] = float(score)
    rankings["bm25"] = [chunk_id for chunk_id, _ in scored]

    global _embeddings_unavailable
    fused = None
    if hybrid_retrieval_enabled and content_store is not None and not _embeddings_unavailable:
        try:
            fused, ran["embed_model"] = _hybrid_fuse(
                candidates, dense_text, content_store, texts, [chunk_id for chunk_id, _ in scored],
                embed_model=embed_model, has_index_texts=bool(index_texts), parents=parents, scores=scores,
                rankings=rankings, piece_rankings=piece_rankings, piece_scores=piece_scores,
            )
        except Exception as exc:  # no [embeddings] extra, or its model isn't cached and can't be downloaded (offline)
            _embeddings_unavailable = True
            logger.warning("Hybrid search is on but embeddings are not usable (%s: %s); evidence is ranked by BM25 only",
                           type(exc).__name__, exc)
    if fused is not None:
        if not fused and fallback_to_all:
            ranked, method = candidates, "unranked"
        else:
            ranked = [by_id[chunk_id] for chunk_id in fused]
            method = "hybrid"
    elif require_hit and not scored and fallback_to_all:
        if on_unranked_fallback is not None and rerank_candidates is None:
            on_unranked_fallback()
        ranked, method = candidates, "unranked"
    else:
        ranked, method = [by_id[chunk_id] for chunk_id, _ in scored], "bm25"

    return _finalize_ranking(
        ranked, method,
        query_text=dense_text, max_chunks=max_chunks, rerank_candidates=rerank_candidates,
        rerank_model=rerank_model, explain=explain, candidate_count=len(candidates), scores=scores, ran=ran,
        rankings=rankings, parents=parents, piece_rankings=piece_rankings,
        candidates=candidates, piece_scores=piece_scores, rerank_pieces=rerank_pieces, drop_overlaps=drop_overlaps,
    )
