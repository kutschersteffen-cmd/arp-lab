from __future__ import annotations

import asyncio
import logging
import time
from datetime import date
from typing import TypedDict

from pydantic import ValidationError

from arp.config import Settings, get_settings
from arp.extraction.adjudicator import AdjudicatorOutput, adjudicate, disagreement
from arp.extraction.aggregator import build_extracted_fields, no_evidence_field
from arp.extraction.evidence_gate import GateResult, current_gate
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue, extract_field
from arp.extraction.graph_shape import build_extract_verify_graph
from arp.extraction.verifier_agent import DisagreementType, VerifierOutput, blind_verify, verify_extraction
from arp.extraction.vision_check import check_on_page
from arp.ingestion.xbrl import FactSource, XbrlFact
from arp.job_runtime import run_trace, trace
from arp.job_runtime.step_tally import run_graph
from arp.normalise.value import typed_value
from arp.planning.doc_routing import route_documents
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.retrieval.evidence import EvidencePackage, EvidenceRequest, Passage, chunk_ids_at, find_evidence, first_passages
from arp.retrieval.index import index_documents
from arp.retrieval.keywords_de import with_german
from arp.schemas.common import Citation, DocumentChunk, ProvenanceInfo, SourceDocument
from arp.schemas.datapoints import ExtractedField, FieldDefinition, ValueState
from arp.schemas.review import ReasonCode

logger = logging.getLogger(__name__)


class FieldState(TypedDict):
    company_name: str
    field: FieldDefinition
    documents: list[SourceDocument]
    documents_by_id: dict[str, SourceDocument]
    llm: LLMClient
    verifier_llm: LLMClient
    adjudicator_llm: LLMClient
    vision_llm: LLMClient
    settings: Settings | None
    fuzzy_threshold: float
    schema_version: str
    fiscal_year_end: str | None
    planned_periods: list[str] | None
    confidence_review_threshold: float
    evidence: list[DocumentChunk]
    evidence_unranked: bool
    draft: ExtractionDraft | None
    verifier: VerifierOutput | None
    adjudicator: AdjudicatorOutput | None
    usages: list[LLMUsage]
    extractor_usage: LLMUsage | None
    verifier_usage: LLMUsage | None
    adjudicator_usage: LLMUsage | None
    extracted: list[ExtractedField]
    needs_review: bool
    facts: FactSource | None
    grouped: tuple[ExtractionDraft, list[DocumentChunk], LLMUsage] | None  # draft, evidence and usage of a group call
    extract_failed: bool  # the answer never fit the field type: stored as not found, routed to review
    seen: dict | None  # walkthrough trace only: model answers the state does not keep (blind draft, page reading)
    explain: dict | None  # walkthrough trace only: how the evidence was ranked (select_relevant_chunks' explain)
    gate: GateResult | None  # what the evidence gate kept, when a run has one open (evidence_gate.gate_run)


def _tagged_field(state: FieldState, fact: XbrlFact, period_end: str) -> ExtractedField:
    field = state["field"]
    value, raw, unit_text, decimal = fact.reported()
    pv = PeriodValue(value=value, raw_value_text=raw, unit_text=unit_text, planned_period_end=period_end)
    tv = typed_value(field, pv, fiscal_year_end=state["fiscal_year_end"], planned={period_end}, decimal=decimal)
    return ExtractedField(
        field_id=field.field_id,
        field_name=field.name,
        value=tv.value,
        raw_value_text=raw,
        citations=[fact.as_citation()],
        confidence=1.0,
        grounded=True,  # the citation is the tagged fact itself (see XbrlFact.as_citation)
        verifier_notes=" ".join(tv.notes) or None,
        review_reasons=tv.reasons,
        provenance=ProvenanceInfo(schema_version=state["schema_version"], field_version=field.version),
        value_state=tv.value_state,
        unit=tv.unit,
        canonical_value=tv.canonical_value,
        canonical_unit=tv.canonical_unit,
        scale_applied=tv.scale_applied,
        period_text=tv.period_text,
        period_start=fact.period_start,
        period_end=tv.period_end,
        basis=tv.basis,
        qualifiers=tv.qualifiers,
        reported_precision=tv.reported_precision,
        fx_rate=tv.fx_rate,
        fx_rate_ref=tv.fx_rate_ref,
        method="tagged",
    )


MAX_END_DRIFT_DAYS = 7


def days_apart(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


async def _try_tagged(state: FieldState) -> dict:
    """E29: the filer's own XBRL fact for every planned period, or nothing (the
    model path then extracts as before). A fact must be for the planned fiscal
    year; one for another year never stands in for it."""
    field, facts, planned = state["field"], state["facts"], state["planned_periods"]
    if not (field.xbrl_tags and facts and planned):
        return {}
    found = {end: facts.fact_for_tags(field.xbrl_tags, fiscal_year=int(end[:4])) for end in planned}
    # The fact must cover the planned period itself: 52/53-week drift (a few days) is the
    # same period; a September year end against a planned December end is not.
    found = {end: f if f and f.period_end and days_apart(f.period_end, end) <= MAX_END_DRIFT_DAYS else None
             for end, f in found.items()}
    # ponytail: all periods or none; take the tagged ones and extract only the rest if comparatives often lack facts
    if not all(found.values()):
        return {}
    extracted = [_tagged_field(state, fact, end) for end, fact in found.items()]
    return {"extracted": extracted, "needs_review": any(f.review_reasons for f in extracted)}


def _route_after_tagged(state: FieldState) -> str:
    return "end" if state["extracted"] else "gather_evidence"


def field_evidence(
    field: FieldDefinition, documents: list[SourceDocument], settings: Settings | None, on_unranked_fallback=None,
    explain: dict | None = None,
) -> list[DocumentChunk]:
    """The ranked evidence one field's extraction sees: the documents are indexed once (arp/retrieval/index.py), then
    `find_evidence` ranks their stored chunks. Blocking (database and model calls); `golden-set retrieval` replays it,
    so the eval measures exactly this path. Each passage comes with its context window, which is what the prompt shows."""
    settings = settings or get_settings()
    index_documents(documents, settings, embed=settings.evidence_profile != "fulltext")
    routed = route_documents(field, documents)
    doc_ids = [d.doc_id for d in routed]
    versions = {d.doc_id: d.parser_version or "none" for d in routed}  # how index_documents keys a document without one
    package = find_evidence(EvidenceRequest(
        doc_ids=doc_ids, parser_versions=versions, query=f"{field.name} {field.description}", keywords=with_german(field.seed_keywords),
        field_id=field.field_id, k=settings.evidence_max_chunks, spread=True), settings)
    passages = package.passages
    if not passages and field.high_risk and doc_ids:  # a field that must be read gets the documents' first chunks
        passages = first_passages(versions, settings.evidence_max_chunks, settings)
        if on_unranked_fallback:
            on_unranked_fallback()
    by_id = {d.doc_id: d for d in routed}
    if explain is not None:
        _explain_package(explain, package, passages, by_id)
    return [_prompt_chunk(p, by_id[p.doc_id]) for p in passages]


def document_evidence(
    documents: list[SourceDocument], query: str, keywords: list[str], settings: Settings, explain: dict | None = None,
) -> list[DocumentChunk]:
    """The same service for a caller that has a question, not a field (the R&D Lab match graph): the documents are
    indexed once, then `find_evidence` ranks their stored chunks, `settings.evidence_max_chunks` of them."""
    index_documents(documents, settings, embed=settings.evidence_profile != "fulltext")
    package = find_evidence(EvidenceRequest(
        doc_ids=[d.doc_id for d in documents], parser_versions={d.doc_id: d.parser_version or "none" for d in documents},
        query=query, keywords=with_german(keywords), k=settings.evidence_max_chunks), settings)
    by_id = {d.doc_id: d for d in documents}
    if explain is not None:
        _explain_package(explain, package, package.passages, by_id)
    return [_prompt_chunk(p, by_id[p.doc_id]) for p in package.passages]


def _explain_package(explain: dict, package: EvidencePackage, passages: list[Passage], by_id: dict[str, SourceDocument]) -> None:
    explain.update(
        method=package.profile, reranked="rerank" in package.stages, candidates=package.candidates,
        fallbacks=package.fallbacks, near_misses=[p.chunk_id for p in package.near_misses],
        near_miss_chunks=[_prompt_chunk(p, by_id[p.doc_id]) for p in package.near_misses],
        scores={p.chunk_id: p.scores.model_dump(exclude_none=True) for p in [*passages, *package.near_misses]})


def _prompt_chunk(passage: Passage, doc: SourceDocument) -> DocumentChunk:
    """The passage as the prompts and grounding see it: its context window of the document text, the table's unit caption."""
    table = next((t for t in doc.table_spans if t.char_start <= passage.char_start < t.char_end), None)
    return DocumentChunk(
        chunk_id=passage.chunk_id, doc_id=passage.doc_id, company_id=doc.company_id, doc_type=doc.doc_type,
        section=" > ".join(passage.heading_path) or None, unit_note=table.unit_note if table else None, page=passage.page,
        text=doc.full_text[passage.context_char_start:passage.context_char_end],
        char_start=passage.context_char_start, char_end=passage.context_char_end)


def merge_evidence(rankings: list[list[DocumentChunk]], cap: int, source_out: dict[str, int] | None = None) -> list[DocumentChunk]:
    """Several fields' ranked evidence as one list: round-robin, so each field's best passages make the cut.
    `source_out`, when given, gets each kept chunk id -> the index of the ranking it was taken from."""
    seen: dict[str, DocumentChunk] = {}
    for rank in range(max(map(len, rankings), default=0)):
        for i, r in enumerate(rankings):
            if rank < len(r) and len(seen) < cap and r[rank].chunk_id not in seen:
                seen[r[rank].chunk_id] = r[rank]
                if source_out is not None:
                    source_out[r[rank].chunk_id] = i
    return list(seen.values())


async def _gather_evidence(state: FieldState) -> dict:
    gate = current_gate()
    if state.get("grouped"):
        evidence = state["grouped"][1]
        return {"evidence": evidence, "evidence_unranked": False, "gate": gate.skip(evidence, "grouped") if gate else None}
    unranked: list[bool] = []
    explain = None if state.get("seen") is None else {}  # recorded only for the walkthrough trace
    evidence = await asyncio.to_thread(  # keep the CPU-bound ranking off the event loop
        field_evidence, state["field"], state["documents"], state["settings"], lambda: unranked.append(True), explain
    )
    if gate is None:
        return {"evidence": evidence, "evidence_unranked": bool(unranked), "explain": explain}
    started = time.perf_counter()
    gated = await gate.apply(state["field"], evidence, unranked=bool(unranked))
    if state.get("seen") is not None:
        state["seen"].setdefault("sub_seconds", {})["gate"] = time.perf_counter() - started
    return {"evidence": gated.kept, "evidence_unranked": bool(unranked), "explain": explain, "gate": gated,
            "usages": state["usages"] + ([gated.usage] if gated.usage else [])}


def _route_after_evidence(state: FieldState) -> str:
    return "extract" if state["evidence"] else "finalize_no_evidence"


async def _finalize_no_evidence(state: FieldState) -> dict:
    extracted, needs_review = no_evidence_field(state["field"])
    return {"extracted": [extracted], "needs_review": needs_review}


async def _extract(state: FieldState) -> dict:
    gate, explain = state.get("gate"), state.get("explain") or {}
    run_trace.note_evidence(state["evidence"], [*(gate.dropped if gate else ()), *explain.get("near_miss_chunks", ())])
    if state.get("grouped"):  # extracted by the group call; its usage is counted once, by the caller
        draft, _, usage = state["grouped"]
        return {"draft": draft, "extractor_usage": usage}
    try:
        draft, usage = await extract_field(
            state["company_name"], state["field"], state["evidence"], state["llm"], state["planned_periods"]
        )
    except ValidationError:
        # shortcut: the failed calls' token usage is not counted (the error carries none); count it if cost tracking needs it
        logger.warning("extraction of %s never fit the field type", state["field"].field_id)
        return {"draft": ExtractionDraft(confidence=0.0), "extract_failed": True}
    return {"draft": draft, "usages": state["usages"] + [usage], "extractor_usage": usage}


async def _verify(state: FieldState) -> dict:
    seen = state["seen"]
    if state.get("extract_failed"):  # nothing to verify: the field stays not found, in review
        return {"verifier": VerifierOutput(agrees=True, confidence=0.0, notes="Not verified: the extraction failed."),
                "verifier_usage": None}
    if state["field"].high_risk:  # E38: re-extract without seeing the draft
        verifier, usage = await blind_verify(
            state["company_name"], state["field"], state["evidence"], state["draft"], state["verifier_llm"],
            state["planned_periods"], state["fiscal_year_end"],
            on_draft=None if seen is None else lambda d: seen.update(blind_draft=d),
        )
    else:
        verifier, usage = await verify_extraction(
            state["company_name"], state["field"], state["evidence"], state["draft"], state["verifier_llm"]
        )
    return {"verifier": verifier, "usages": state["usages"] + [usage], "verifier_usage": usage}


async def _adjudicate(state: FieldState) -> dict:
    """E40: a third call, on the verifier client unless the run names an adjudicator model."""
    out, usage = await adjudicate(
        state["company_name"], state["field"], state["evidence"], state["draft"], state["verifier"],
        state["adjudicator_llm"],
    )
    return {"adjudicator": out, "usages": state["usages"] + [usage], "adjudicator_usage": usage}


def _route_after_verify(state: FieldState) -> str:
    """Only a typed disagreement reaches the adjudicator."""
    return "aggregate" if disagreement(state["verifier"]) == DisagreementType.NONE else "adjudicate"


async def _aggregate(state: FieldState) -> dict:
    extracted = build_extracted_fields(
        state["field"],
        state["draft"],
        state["verifier"],
        state["documents_by_id"],
        state["fuzzy_threshold"],
        state["confidence_review_threshold"],
        passages={c.chunk_id: c for c in state["evidence"]},
        fiscal_year_end=state["fiscal_year_end"],
        planned_periods=state["planned_periods"],
        adjudicator=state["adjudicator"],
    )
    extractor_usage = state["extractor_usage"]
    verifier_usage = state["verifier_usage"]
    provenance = ProvenanceInfo(
        provider=extractor_usage.provider if extractor_usage else "",
        extractor_model=extractor_usage.model if extractor_usage else None,
        extractor_prompt_version=extractor_usage.prompt_version if extractor_usage else None,
        verifier_model=verifier_usage.model if verifier_usage else None,
        verifier_prompt_version=verifier_usage.prompt_version if verifier_usage else None,
        adjudicator_model=state["adjudicator_usage"].model if state["adjudicator_usage"] else None,
        schema_version=state["schema_version"],
        field_version=state["field"].version,
    )
    extracted = [f.model_copy(update={"provenance": provenance}) for f in extracted]
    if state["evidence_unranked"]:
        # Both passes saw the first chunks in document order (only a high-risk field falls back), so their
        # agreement that nothing is there proves nothing.
        extracted = [
            f.model_copy(update={"review_reasons": [*f.review_reasons, ReasonCode.HIGH_RISK_NOT_FOUND_UNRANKED]})
            if f.value_state == ValueState.NOT_FOUND else f
            for f in extracted
        ]
    if state.get("extract_failed"):
        extracted = [f.model_copy(update={"review_reasons": [*f.review_reasons, ReasonCode.EXTRACTION_FAILED]})
                     for f in extracted]
    usages = state["usages"]
    if state["settings"] and state["settings"].vision_fallback_enabled:
        passages = {c.chunk_id: c for c in state["evidence"]}
        seen = state["seen"]
        checked = []
        for f in extracted:
            if ReasonCode.NOT_GROUNDED in f.review_reasons:
                started = time.perf_counter()
                f, usage = await check_on_page(
                    state["company_name"], state["field"], f, passages, state["documents_by_id"], state["vision_llm"],
                    on_reading=None if seen is None else lambda r: seen.update(reading=r),
                )
                if seen is not None:
                    sub = seen.setdefault("sub_seconds", {})
                    sub["vision"] = sub.get("vision", 0.0) + time.perf_counter() - started
                usages = usages + [usage] if usage else usages
                if seen is not None and usage:
                    seen["vision_usage"] = usage
            checked.append(f)
        extracted = checked
    extracted = _with_chunk_ids(extracted, state["settings"] or get_settings())
    return {"extracted": extracted, "needs_review": any(f.review_reasons for f in extracted), "usages": usages}


def _with_chunk_ids(fields: list[ExtractedField], settings: Settings) -> list[ExtractedField]:
    """Each grounded citation gets the stored chunk its match starts in (Citation.chunk_id)."""
    cited = [c for f in fields for c in f.citations if _is_grounded(c)]
    chunk_ids = iter(chunk_ids_at(settings, [(c.doc_id, c.parser_version, c.char_start) for c in cited]))
    return [f.model_copy(update={"citations": [
        c.model_copy(update={"chunk_id": next(chunk_ids)}) if _is_grounded(c) else c for c in f.citations]}) for f in fields]


def _is_grounded(citation: Citation) -> bool:
    return citation.grounded and citation.char_start is not None


# Compiled once and reused across every field invocation -- this graph runs
# at companies x fields scale per extraction run.
_COMPILED_GRAPH = build_extract_verify_graph(
    FieldState,
    gather_evidence=_gather_evidence,
    route_after_evidence=_route_after_evidence,
    finalize_no_evidence=_finalize_no_evidence,
    extract=_extract,
    verify=_verify,
    aggregate=_aggregate,
    try_tagged=_try_tagged,
    route_after_tagged=_route_after_tagged,
    adjudicate=_adjudicate,
    route_after_verify=_route_after_verify,
)


def _with_gate(retrieval: dict | None, gated: GateResult | None) -> dict | None:
    return {**(retrieval or {}), "gate": gated.info} if gated else retrieval


def _trace_entry(state: FieldState, grouped: bool) -> dict:
    extracted, seen = state["extracted"], state["seen"]
    explain = state.get("explain")
    scores = (explain or {}).get("scores", {})
    gated = state.get("gate")
    if extracted and extracted[0].method == "tagged":
        skipped = "tagged"
    elif not state["evidence"]:
        skipped = "no_evidence"
    else:
        skipped = None
    if state["field"].high_risk:
        verifier = trace.verifier_call(
            state["verifier_usage"], seen.get("blind_draft"), blind=True, verdict=state["verifier"]
        )
    else:
        verifier = trace.verifier_call(state["verifier_usage"], state["verifier"], blind=False, verdict=None)
    return trace.field_entry(
        state["field"].field_id,
        grouped=grouped,
        skipped=skipped,
        passages=[trace.passage(c, scores.get(c.chunk_id, {}) if explain else None) for c in state["evidence"]],
        retrieval=_with_gate(trace.retrieval(explain), gated),
        gate=trace.call(gated.usage, gated.answer) if gated else None,
        gate_dropped=[trace.passage(c, scores.get(c.chunk_id, {})) for c in gated.dropped] if gated else (),
        seconds=(seen or {}).get("seconds"),
        near_misses=[trace.passage(c, scores.get(c.chunk_id, {})) for c in (explain or {}).get("near_miss_chunks", [])],
        extractor=trace.call(state["extractor_usage"], state["draft"]),
        verifier=verifier,
        adjudicator=trace.call(state["adjudicator_usage"], state["adjudicator"]),
        vision=trace.call(seen.get("vision_usage"), seen.get("reading")),
        not_found_reason=next((f.not_found_reason for f in extracted), None),
        ranking=None if grouped or trace.retrieval(explain) is None else
        {k: explain[k] for k in ("ranks", "ranked_count", "ranks_capped", "pieces") if k in explain},
        sub_seconds=(seen or {}).get("sub_seconds"),
    )


async def extract_one_field(
    company_name: str,
    field: FieldDefinition,
    *,
    documents: list[SourceDocument],
    documents_by_id: dict[str, SourceDocument],
    llm: LLMClient,
    verifier_llm: LLMClient | None = None,
    adjudicator_llm: LLMClient | None = None,
    vision_llm: LLMClient | None = None,
    settings: Settings | None = None,
    fuzzy_threshold: float,
    confidence_review_threshold: float,
    schema_version: str = "",
    fiscal_year_end: str | None = None,
    planned_periods: list[str] | None = None,
    facts: FactSource | None = None,
    grouped: tuple[ExtractionDraft, list[DocumentChunk], LLMUsage] | None = None,
    trace_sink: dict | None = None,
    grouped_explain: dict | None = None,
) -> tuple[list[ExtractedField], bool, list[LLMUsage]]:
    """Runs one field's evidence-gather -> extract -> independent-verify ->
    adjudicate (typed disagreements only) -> programmatic-grounding-check -> aggregate flow as a LangGraph graph.
    Returns (extracted_fields, needs_review, usages): one field per
    reported period, latest first.

    `verifier_llm` is a second, deliberately different-model client for the
    verify step -- decorrelates errors an identical extractor/verifier model
    pair would otherwise be prone to repeat. Defaults to `llm` (the old
    single-model behavior) only for callers that don't supply one. `adjudicator_llm` and `vision_llm` default to the
    verifier's client.

    `settings`, when supplied, additionally gates hybrid (BM25 + local
    multilingual embedding) evidence retrieval via
    settings.hybrid_retrieval_enabled -- omitted (None), evidence selection
    stays pure BM25, matching every caller written before this option
    existed.

    `facts` (the company's SEC companyfacts and/or ESEF filing facts), when
    supplied, lets a field with `xbrl_tags` take its tagged values with no model call.

    `grouped` (draft, evidence, usage): the field was already extracted by a group call
    (extractor_agent.extract_group); its evidence and draft are used as given, and verification,
    adjudication and grounding run on it as on any field. The usage is not added again.

    `grouped_explain`: for a grouped field, the shared evidence's retrieval and per-passage scores (each from
    the field ranking the passage was taken from), shown in the walkthrough trace.

    `trace_sink`, when supplied, gets `trace_sink[field.field_id]` = the field's walkthrough entry
    (passages and model answers), built from what the graph already holds: no extra model call.
    """
    initial: FieldState = {
        "company_name": company_name,
        "field": field,
        "documents": documents,
        "documents_by_id": documents_by_id,
        "llm": llm,
        "verifier_llm": verifier_llm or llm,
        "adjudicator_llm": adjudicator_llm or verifier_llm or llm,
        "vision_llm": vision_llm or verifier_llm or llm,
        "settings": settings,
        "fuzzy_threshold": fuzzy_threshold,
        "confidence_review_threshold": confidence_review_threshold,
        "schema_version": schema_version,
        "fiscal_year_end": fiscal_year_end,
        "planned_periods": planned_periods,
        "evidence": [],
        "evidence_unranked": False,
        "draft": None,
        "verifier": None,
        "adjudicator": None,
        "usages": [],
        "extractor_usage": None,
        "verifier_usage": None,
        "adjudicator_usage": None,
        "extracted": [],
        "needs_review": False,
        "facts": facts,
        "grouped": grouped,
        "extract_failed": False,
        "seen": {} if trace_sink is not None or run_trace.tracing() else None,
        "explain": grouped_explain if trace_sink is not None and grouped is not None else None,
        "gate": None,
    }
    async with run_trace.field_scope([field.field_id], seen=initial["seen"]):
        final_state = await run_graph(_COMPILED_GRAPH, initial)
    rows = final_state["extracted"]
    if any(f.value_state == ValueState.NOT_FOUND for f in rows):  # every not-found period row, not only all-missing
        reason = "passages_silent" if final_state["evidence"] else "no_passage"
        final_state["extracted"] = [f.model_copy(update={"not_found_reason": reason})
                                    if f.value_state == ValueState.NOT_FOUND else f for f in rows]
    if trace_sink is not None:
        try:
            trace_sink[field.field_id] = _trace_entry(final_state, grouped is not None)
        except Exception:  # the trace never fails a field
            logger.warning("no trace for field %s", field.field_id, exc_info=True)
    return final_state["extracted"], final_state["needs_review"], final_state["usages"]
