"""The full-page source viewer of one open value: the passages the run found in its document and a text search.

Everything is read from what the review context already holds (the value's grounded citation, the document's stored
text) and from the run's trace; nothing is recomputed."""

from __future__ import annotations

from typing import Any

from arp.review.context import page_of, page_window

MAX_MATCHES = 500
QUOTE_CHARS = 240  # what a passage offers as the quote of a correction


def _score(passage: dict) -> float | None:
    """The score a passage ranked with: the re-ranker's, else the fused rank's; None for a run that kept none."""
    scores = passage.get("scores") or {}
    value = scores.get("rerank") if scores.get("rerank") is not None else scores.get("rrf")
    return round(float(value), 2) if value is not None else None


def _document(bundle: dict, doc_id: str | None) -> dict | None:
    docs = bundle.get("documents") or []
    return next((d for d in docs if d["doc_id"] == doc_id), None) or (docs[0] if docs else None)


def source_passages(bundle: dict, walk_passages: list[dict], content_store: Any) -> dict | None:
    """The document the value was read from, its page count, and one entry per page the run found a passage on
    (the best score), best first; the page the value was read from is marked `used`, and listed even when the
    retrieval kept no passage there. None when the value has no stored document."""
    evidence = (bundle.get("evidence") or [None])[0]
    doc = _document(bundle, evidence["doc_id"] if evidence else None)
    if doc is None:
        return None
    stored = content_store.lookup(doc["content_key"], doc["parser_version"]) if doc.get("content_key") and doc.get("parser_version") else None
    best: dict[int, float | None] = {}
    quotes: dict[int, str] = {}
    if stored is not None:
        for p in walk_passages:
            if p.get("doc_id") != doc["doc_id"]:
                continue
            page = page_of(stored.full_text, stored.page_breaks, p["char_start"])
            score = _score(p)
            if page not in best or (score or 0) > (best[page] or 0):
                best[page] = score
                quotes[page] = " ".join(stored.full_text[p["char_start"]:p["char_end"]].split())[:QUOTE_CHARS]
    used = evidence["page"] if evidence and evidence["doc_id"] == doc["doc_id"] else None
    if used is not None:
        best.setdefault(used, None)
        quotes.setdefault(used, " ".join(str(evidence.get("quote") or "").split())[:QUOTE_CHARS])
    ranked = sorted(best.items(), key=lambda kv: (-(kv[1] if kv[1] is not None else -1), kv[0]))
    return {
        "doc_id": doc["doc_id"], "doc_type": doc.get("doc_type"), "company_id": doc.get("company_id"),
        "source_filename": doc.get("source_filename"), "title": doc.get("title"), "pages": doc.get("pages"),
        "used_page": used,
        "passages": [{"page": page, "score": score, "used": page == used, "quote": quotes.get(page, "")} for page, score in ranked],
    }


def search_document(bundle: dict, doc_id: str, q: str, content_store: Any) -> list[dict] | None:
    """Every case-insensitive match of `q` in the document's text, in reading order, as (page, character offset in
    the page); None when the document is not one of the value's or has no stored text."""
    doc = next((d for d in bundle.get("documents") or [] if d["doc_id"] == doc_id), None)
    if doc is None or not q.strip() or not doc.get("content_key") or not doc.get("parser_version"):
        return None if doc is None or not doc.get("content_key") else []
    stored = content_store.lookup(doc["content_key"], doc["parser_version"])
    if stored is None:
        return None
    text, needle, out, at = stored.full_text.lower(), q.strip().lower(), [], 0
    while len(out) < MAX_MATCHES and (at := text.find(needle, at)) >= 0:
        page = page_of(stored.full_text, stored.page_breaks, at)
        out.append({"page": page, "offset": at - page_window(stored.full_text, stored.page_breaks, page)[0]})
        at += len(needle)
    return out
