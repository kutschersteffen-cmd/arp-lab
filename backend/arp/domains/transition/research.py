"""Research agents and the document stream (spec transition-intel-workbench §3, D27–D30).

A research session collects candidate sources (search results, uploaded PDFs) and the ones an analyst approved.
The three drafting agents (barrier, benchmark, indicator) each make one model call with `TransitionResearchDraft`,
see only approved sources, keep a field only when its quote is found verbatim in an approved source (D28), and
store what survives as a `proposed` overlay with origin `agent_draft`: they never ratify (N1).
"""

from __future__ import annotations

import base64
import hashlib
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy import select

from arp import standins
from arp.config import Settings, get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import ResearchSessionModel
from arp.db.session import require_dsn
from arp.domains.transition.overlays import (
    cell,
    indicator_id,
    indicators,
    pathways,
    propose_cell,
    propose_indicator,
    propose_pathway,
)
from arp.domains.transition.projects import get_project
from arp.domains.transition.store import Invalid, NotFound, Unsupported, now, tx
from arp.grounding import is_grounded
from arp.schemas.transition_barrier import Region
from arp.transition_barrier.dataset import load_criteria
from arp.transition_barrier.facts import pdf_pages
from arp.transition_data.benchmarks import load_benchmarks
from arp.transition_plan.indicators import load_indicators

Kind = Literal["barrier", "benchmark", "indicator"]
AGENT_DRAFT = "agent_draft"
DOCS_NAMESPACE = "transition_research_documents"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_SOURCE_CHARS = 60_000  # per source shown to the model
REGION_ALIASES = {"EU": "European Union", "US": "United States", "CN": "China"}


class TransitionResearchDraft(BaseModel):
    """The one model answer of every drafting agent (D27): proposed values and, per value, its verbatim quote."""

    values: dict[str, Any] = Field(default_factory=dict, description="Proposed value per field; leave a field out "
                                   "when the sources do not support it.")
    quotes: dict[str, str] = Field(default_factory=dict, description="Per key of `values`, the exact sentence copied "
                                   "from a source that supports it.")


# The D23 fields each agent may draft, with the type a value must have to be kept.
_LIST_OF_DICTS = TypeAdapter(list[dict])
_TYPES: dict[str, dict[str, TypeAdapter]] = {
    "barrier": {"rating": TypeAdapter(Literal["H", "M", "L"]),
                "confidence": TypeAdapter(Literal["high", "medium", "low"]),
                "evidence": TypeAdapter(str), "rationale": TypeAdapter(str)},
    "benchmark": {"low_carbon_capex_pct": TypeAdapter(float), "rd_tests": _LIST_OF_DICTS, "redlines": _LIST_OF_DICTS,
                  "delivery_kpis": _LIST_OF_DICTS, "scenario_prices": _LIST_OF_DICTS},
    "indicator": {"category": TypeAdapter(Literal["target", "governance", "strategy", "tracking"]),
                  "classification": TypeAdapter(Literal["walk", "talk"]),
                  "data_type": TypeAdapter(Literal["boolean", "percentage", "number", "currency_amount", "enum"]),
                  "question": TypeAdapter(str), "guideline": TypeAdapter(str), "rules": _LIST_OF_DICTS},
}
FIELDS: dict[str, tuple[str, ...]] = {kind: tuple(types) for kind, types in _TYPES.items()}

SYSTEM = (
    "You are a transition research analyst's drafting assistant. Draft only from the sources given; never use "
    "outside knowledge. For every value you give, copy into `quotes` under the same key one exact sentence from a "
    "source that supports it, character for character. Leave out any field the sources do not support. Your draft "
    "is a proposal an analyst reviews; it changes nothing by itself."
)


# --- the drafting agents (no database: the API and the golden set both call `draft`) -----------------------


def normalise_target(kind: Kind, target: dict) -> dict:
    """The target with its required keys checked; a barrier region may be given as EU / US / CN."""
    keys = {"barrier": ("criterion_code", "region"), "benchmark": ("sector",), "indicator": ("field_id",)}[kind]
    missing = [k for k in keys if not isinstance(target.get(k), str) or not target[k]]
    if missing:
        raise Invalid(f"target needs {', '.join(missing)}")
    out = {k: target[k] for k in keys}
    if kind == "barrier":
        out["region"] = REGION_ALIASES.get(out["region"], out["region"])
        if out["region"] not in {r.value for r in Region}:
            raise NotFound(f"unknown region {out['region']}")
    return out


def _context(kind: Kind, target: dict) -> str:
    """What the agent drafts, from the bundled data (a custom target is named by its id only)."""
    if kind == "barrier":
        crit = next((c for c in load_criteria() if c.code == target["criterion_code"]), None)
        lines = [f"Draft the feasibility rating of barrier criterion {target['criterion_code']} in {target['region']}."]
        if crit is not None:
            rubric = "; ".join(f"{r.value}: {text}" for r, text in crit.rating_rubric.items())
            lines += [f"Sector: {crit.sector}. Barrier type: {crit.category.value}. Criterion: {crit.criterion}.",
                      f"Metric: {crit.metric}.", f"Rating rubric: {rubric}."]
        lines.append("Fields: rating (H = feasible today / low barrier, M = partly feasible, L = major barrier), "
                     "confidence (high, medium, low), evidence (the facts found, one or two sentences), "
                     "rationale (why they give that rating).")
        return "\n".join(lines)
    if kind == "benchmark":
        sector = load_benchmarks().sectors.get(target["sector"])
        lines = [f"Draft the sector pathway benchmark for {target['sector']}."]
        if sector is not None:
            lines.append(f"Current low-carbon capex share: {sector.capex.value}%.")
        lines.append("Fields: low_carbon_capex_pct (number, percent of capex that must be low-carbon), rd_tests, "
                     "redlines, delivery_kpis, scenario_prices (lists of objects, as the source states them).")
        return "\n".join(lines)
    ind = next((i for i in load_indicators() if indicator_id(i.identifier) == target["field_id"]), None)
    lines = [f"Draft the transition-plan indicator {target['field_id']}."]
    if ind is not None:
        lines.append(f"Current question: {ind.question}\nCurrent category: {ind.category.value}; "
                     f"classification: {ind.walk_or_talk.value}.")
    lines.append("Fields: category (target, governance, strategy, tracking), classification (walk = implemented "
                 "action, talk = commitment or disclosure), data_type (boolean, percentage, number, currency_amount, "
                 "enum), question, guideline (extraction guidance for an analyst), rules (list of objects).")
    return "\n".join(lines)


def _prompt(kind: Kind, target: dict, sources: list[tuple[str, str]]) -> str:
    shown = "\n\n".join(f"[{sid}]\n{text[:MAX_SOURCE_CHARS]}" for sid, text in sources)
    return f"{_context(kind, target)}\n\nApproved sources:\n\n{shown}"


def _kept(kind: Kind, key: str, value: Any) -> tuple[bool, Any]:
    try:
        return True, _TYPES[kind][key].validate_python(value)
    except ValidationError:
        return False, None


async def draft(kind: Kind, target: dict, sources: list[tuple[str, str]], *, llm, fuzzy_threshold: float,
                ground_texts: list[str] | None = None) -> dict:
    """One model call; `{"value", "ungrounded", "quotes"}` with only the fields whose quote is found in one of
    `ground_texts` (default: the sources shown). A field of the wrong type counts as ungrounded too."""
    texts = ground_texts if ground_texts is not None else [t for _, t in sources]
    out, _ = await llm.complete_structured(system=SYSTEM, prompt=_prompt(kind, target, sources),
                                           output_model=TransitionResearchDraft)
    value, quotes, ungrounded = {}, {}, []
    for key in FIELDS[kind]:
        if key not in out.values:
            continue
        quote = (out.quotes.get(key) or "").strip()
        ok, typed = _kept(kind, key, out.values[key])
        if ok and quote and any(is_grounded(quote, t, fuzzy_threshold) for t in texts):
            value[key], quotes[key] = typed, quote
        else:
            ungrounded.append(key)
    return {"value": value, "ungrounded": ungrounded, "quotes": quotes}


# --- sessions and sources ----------------------------------------------------------------------------------


def _session(session, project_id: str, session_id: str) -> ResearchSessionModel:
    row = session.get(ResearchSessionModel, session_id)
    if row is None or row.project_id != project_id:
        raise NotFound(f"unknown research session {session_id}")
    return row


def _payload(row: ResearchSessionModel) -> dict:
    return {"candidates": {}, "approved": {}, **(row.payload or {})}


def create_session(project_id: str, by: str) -> dict:
    get_project(project_id)
    session_id = f"rs_{uuid.uuid4().hex[:12]}"
    with tx() as session:
        session.add(ResearchSessionModel(session_id=session_id, project_id=project_id,
                                         payload={"created_by": by, "candidates": {}, "approved": {}}))
    return {"session_id": session_id}


def latest_session(project_id: str) -> dict:
    """The project's most recent research session with its approved sources (no text), so a reload or another
    analyst picks up where the last one left off; `session_id` is None when the project has none yet."""
    get_project(project_id)
    with tx() as session:
        row = session.scalars(select(ResearchSessionModel).where(ResearchSessionModel.project_id == project_id)
                              .order_by(ResearchSessionModel.created_at.desc()).limit(1)).first()
        if row is None:
            return {"session_id": None, "approved": []}
        approved = _payload(row)["approved"]
        return {"session_id": row.session_id,
                "approved": [{k: a.get(k) for k in ("source_id", "doc_id", "title", "url")} for a in approved.values()]}


def _add_candidates(project_id: str, session_id: str, found: dict[str, dict]) -> None:
    with tx() as session:
        row = _session(session, project_id, session_id)
        payload = _payload(row)
        row.payload = {**payload, "candidates": {**payload["candidates"], **found}}


# Publishers the spec names as authoritative (§2 Screen 2), best first; anything else scores by its domain type.
_AUTHORITIES = {
    "eur-lex.europa.eu": 98, "iea.org": 96, "irena.org": 95, "federalregister.gov": 95, "imo.org": 94,
    "actinitiative.org": 93, "sciencebasedtargets.org": 93, "sciencebasedtargetsnetwork.org": 92, "tnfd.global": 92,
    "gccassociation.org": 90, "ifrs.org": 90, "efrag.org": 90, "transitiontaskforce.net": 90, "gfanzero.com": 88,
}


def authority_score(url: str) -> int:
    host = url.split("//", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower()
    for domain, score in _AUTHORITIES.items():
        if host == domain or host.endswith("." + domain):
            return score
    if host.endswith((".gov", ".europa.eu", ".int")) or ".gov." in host:
        return 80
    if host.endswith((".org", ".edu")):
        return 55
    return 30


def source_id_for(url: str) -> str:
    return "src_" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]


async def search(project_id: str, session_id: str, query: str, settings: Settings | None = None) -> dict:
    from arp.discovery.site_finder import build_web_search_client

    settings = settings or get_settings()
    with tx() as session:
        _session(session, project_id, session_id)
    hits = await build_web_search_client(settings.discovery_user_agent).search(query, max_results=10)
    results = [{"source_id": source_id_for(h.url), "title": h.title, "url": h.url, "snippet": h.snippet,
                "authority_score": authority_score(h.url)} for h in hits]
    results.sort(key=lambda r: -r["authority_score"])
    _add_candidates(project_id, session_id, {r["source_id"]: {**r, "kind": "url"} for r in results})
    return {"results": results}


async def _fetch_url_text(url: str) -> str | None:
    if (folder := standins.active_dir()) is not None:
        return await standins.fetch_text(folder, url)
    from arp.transition_barrier import fetching

    try:
        async with fetching.build_client() as client:
            texts, _ = fetching.parse(await fetching.fetch(url, client=client))
    except fetching.FetchSkipped:
        return None
    return "\n".join(texts)


def _candidate(project_id: str, session_id: str, source_id: str) -> dict | None:
    """The search result `source_id` names, from this session or, failing that, any session of the project
    (a source id is the same for the same URL in every session)."""
    with tx() as session:
        found = _payload(_session(session, project_id, session_id))["candidates"].get(source_id)
        if found is not None:
            return found
        rows = session.scalars(select(ResearchSessionModel).where(ResearchSessionModel.project_id == project_id))
        return next((c for r in rows if (c := (r.payload or {}).get("candidates", {}).get(source_id))), None)


async def approve_source(project_id: str, session_id: str, source_id: str, by: str) -> dict:
    candidate = _candidate(project_id, session_id, source_id)
    pages = None
    if candidate is not None and candidate.get("kind") == "url":
        text = await _fetch_url_text(candidate["url"])
        entry = {"source_id": source_id, "doc_id": None, "title": candidate.get("title"), "url": candidate["url"]}
    else:
        doc = _docs().get(source_id)
        if doc is None or doc.get("project_id") != project_id:
            raise NotFound(f"unknown source {source_id}")
        text, pages = doc.get("text"), doc.get("pages")
        entry = {"source_id": source_id, "doc_id": source_id, "title": doc.get("filename"), "url": None}
    if not text or not text.strip():
        raise Invalid(f"source text unavailable: {source_id}")
    with tx() as session:
        row = _session(session, project_id, session_id)
        current = _payload(row)
        row.payload = {**current, "approved": {**current["approved"],
                                               source_id: {**entry, "text": text, "pages": pages,
                                                           "approved_by": by, "at": now()}}}
    return {"session_id": session_id, **entry, "status": "approved"}


def _approved(project_id: str, session_id: str) -> dict[str, dict]:
    with tx() as session:
        return _payload(_session(session, project_id, session_id))["approved"]


def _chosen(approved: dict[str, dict], source_ids: list[str]) -> list[str]:
    for sid in source_ids:
        if sid not in approved:
            raise Invalid(f"source not approved: {sid}")
    chosen = source_ids or list(approved)
    if not chosen:
        raise Invalid("no approved sources in this session")
    return chosen


def extract(project_id: str, session_id: str, source_ids: list[str], quote: str, settings: Settings | None = None) -> dict:
    """The analyst's highlighted passage checked against the chosen approved sources (verbatim grounding)."""
    settings = settings or get_settings()
    approved = _approved(project_id, session_id)
    found = next((sid for sid in _chosen(approved, source_ids)
                  if is_grounded(quote, approved[sid]["text"], settings.grounding_fuzzy_threshold)), None)
    return {"quote": quote, "grounded": found is not None, "source_id": found}


# --- the drafting endpoints --------------------------------------------------------------------------------


def _check_target(project_id: str, kind: Kind, target: dict) -> None:
    """404 before the model call when the target does not exist in the project."""
    if kind == "barrier":
        cell(project_id, target["criterion_code"], target["region"])
    elif kind == "benchmark":
        if not any(p["sector"] == target["sector"] for p in pathways(project_id)):
            raise NotFound(f"unknown sector {target['sector']}")
    elif not any(i["id"] == target["field_id"] for i in indicators(project_id)):
        raise NotFound(f"unknown indicator {target['field_id']}")


def _store(project_id: str, kind: Kind, target: dict, value: dict, by: str, sources: list[dict]) -> dict:
    if kind == "barrier":
        return propose_cell(project_id, target["criterion_code"], target["region"], value, by,
                            origin=AGENT_DRAFT, approved_sources=sources)
    if kind == "benchmark":
        return propose_pathway(project_id, target["sector"], value, by, origin=AGENT_DRAFT,
                               approved_sources=sources)
    return propose_indicator(project_id, target["field_id"], value, by, origin=AGENT_DRAFT,
                             approved_sources=sources)


def _citations(approved: dict[str, dict], chosen: list[str], quotes: dict[str, str], threshold: float) -> list[dict]:
    """One `approved_sources` entry per kept field: `{source_id, doc_id, page, quote, field, title, url}`, citing the
    approved source the quote was found in (the requested ones first) and, for an uploaded PDF, its 1-based page."""
    order = [*chosen, *(sid for sid in approved if sid not in chosen)]
    out = []
    for field, quote in quotes.items():
        sid = next((s for s in order if is_grounded(quote, approved[s]["text"], threshold)), None)
        if sid is None:
            continue
        src = approved[sid]
        page = next((n for n, t in enumerate(src.get("pages") or [], 1) if is_grounded(quote, t, threshold)), None)
        out.append({"source_id": sid, "doc_id": src.get("doc_id"), "page": page, "quote": quote, "field": field,
                    "title": src.get("title"), "url": src.get("url")})
    return out


async def draft_for_session(project_id: str, kind: Kind, session_id: str, source_ids: list[str], target: dict,
                            by: str, *, llm=None, settings: Settings | None = None) -> dict:
    """D30: `{"value", "ungrounded", "proposal"}`; the proposal is stored only when a field (for a barrier: the
    rating) is grounded, and holds only the grounded fields."""
    settings = settings or get_settings()
    target = normalise_target(kind, target)
    approved = _approved(project_id, session_id)
    chosen = _chosen(approved, source_ids)
    _check_target(project_id, kind, target)
    if llm is None:
        from arp.llm.factory import build_llm_client

        llm = build_llm_client(settings)
    result = await draft(kind, target, [(sid, approved[sid]["text"]) for sid in chosen], llm=llm,
                         fuzzy_threshold=settings.grounding_fuzzy_threshold,
                         ground_texts=[s["text"] for s in approved.values()])
    value, ungrounded = result["value"], result["ungrounded"]
    sources = _citations(approved, chosen, result["quotes"], settings.grounding_fuzzy_threshold)
    storable = "rating" in value if kind == "barrier" else bool(value)
    proposal = None
    if storable:
        try:
            proposal = _store(project_id, kind, target, value, by, sources)
        except Invalid:
            if kind != "indicator" or "rules" not in value:
                raise
            value.pop("rules")  # a drafted rule that does not validate is dropped, not the whole draft
            result["quotes"].pop("rules", None)
            sources = [c for c in sources if c["field"] != "rules"]
            ungrounded.append("rules")
            proposal = _store(project_id, kind, target, value, by, sources) if value else None
    return {"value": value, "ungrounded": ungrounded, "quotes": result["quotes"], "proposal": proposal}


# --- uploads and the document stream -----------------------------------------------------------------------


def _docs() -> JsonDocumentRepo:
    return JsonDocumentRepo(require_dsn(get_settings()), DOCS_NAMESPACE)


def upload(project_id: str, filename: str, data: bytes, by: str, session_id: str | None = None) -> dict:
    """Stores an uploaded PDF (bytes and extracted text) in Postgres; anything else is 415."""
    get_project(project_id)
    if not data.startswith(b"%PDF-"):
        raise Unsupported("only PDF documents can be uploaded")
    if len(data) > MAX_UPLOAD_BYTES:
        raise Invalid("document is over 50 MB")
    try:
        pages = pdf_pages(data)
    except Exception:  # pypdf raises many types on a damaged file
        raise Invalid("unreadable PDF") from None
    text = "\n".join(pages)
    doc_id = f"doc_{uuid.uuid4().hex[:12]}"
    _docs().put(doc_id, {"project_id": project_id, "filename": filename or f"{doc_id}.pdf",
                         "content_type": "application/pdf", "size": len(data),
                         "sha256": hashlib.sha256(data).hexdigest(), "uploaded_by": by, "at": now(),
                         "text": text, "pages": pages, "data_b64": base64.b64encode(data).decode("ascii")})
    if session_id:
        _add_candidates(project_id, session_id, {doc_id: {"source_id": doc_id, "kind": "upload", "title": filename,
                                                          "url": None, "snippet": text[:300],
                                                          "authority_score": None}})
    return {"doc_id": doc_id}


def document(project_id: str, doc_id: str) -> tuple[bytes, str, str]:
    """(bytes, content type, filename) of an uploaded document of this project."""
    get_project(project_id)
    doc = _docs().get(doc_id)
    if doc is None or doc.get("project_id") != project_id:
        raise NotFound(f"unknown document {doc_id}")
    return base64.b64decode(doc["data_b64"]), doc["content_type"], doc["filename"]

