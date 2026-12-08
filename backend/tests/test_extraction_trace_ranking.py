"""Extraction trace ranking and sub-step times (extraction-trace-parse-report spec, Slice A)."""

from __future__ import annotations

import time

import pytest

from arp.config import Settings
from arp.extraction import evidence_gate, field_graph
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.field_graph import extract_one_field
from arp.extraction.verifier_agent import VerifierOutput
from arp.extraction.vision_check import PageReading
from arp.ingestion.parsing import chunk_document
from arp.ingestion.xbrl import CompanyFactsSource
from arp.job_runtime import trace
from arp.platform.llm.base import LLMUsage
from arp.retrieval import rerank
from arp.retrieval.select_evidence import TRACE_RANK_CAP, select_relevant_chunks
from arp.schemas.common import Citation
from tests.test_evidence_gate import GateAnswer, Stub, _gate
from tests.test_select_evidence_explain import F1, _chunk, _f1, scorer, vectors  # noqa: F401 - fixtures
from tests.test_walkthrough_api import _hand_run, _ok, _row
from tests.test_walkthrough_field_graph import (  # noqa: F401 - pdf_doc is a fixture
    _LONG_DOC,
    _agreeing_llm,
    _field,
    _vision_entry,
    pdf_doc,
)

pytestmark = pytest.mark.usefixtures("pg")  # field_evidence reads the stored document index

F150 = [_chunk(" ".join(["capex"] * (151 - i)) + f" filler {i}") for i in range(150)] + [
    _chunk(f"unrelated text {i}") for i in range(150, 160)
]
HYBRID = {"hybrid_retrieval_enabled": True, "content_store": object()}

P1, P2, P3 = _chunk("parent one"), _chunk("parent two"), _chunk("parent three")
A1 = _chunk("capex filler filler filler filler filler")
A2 = _chunk("capex capex capex filler")
B1 = _chunk("capex filler filler filler")
CS = [_chunk(f"unrelated words {k}") for k in range(1, 7)]
STB = [A1, A2, B1, *CS]
PARENTS = {A1.chunk_id: P1, A2.chunk_id: P1, B1.chunk_id: P2} | {c.chunk_id: P3 for c in CS}


def _stb(explain=None, **kw):
    explain = {} if explain is None else explain
    return select_relevant_chunks(STB, ["capex"], max_chunks=5, parents=PARENTS, explain=explain, **kw), explain


def test_bm25_ranks_every_hit():  # AC-1
    _, ex = _f1()
    assert ex["ranked_count"] == 10 and ex["ranks_capped"] is False
    assert ex["ranks"] == {F1[i].chunk_id: {"bm25": i + 1} for i in range(10)}


@pytest.mark.usefixtures("vectors")
def test_hybrid_ranks():  # AC-2
    out, ex = _f1(**HYBRID)
    assert ex["ranked_count"] == 20 and set(ex["ranks"]) == {c.chunk_id for c in F1}
    assert all(isinstance(r["vector"], int) and isinstance(r["fused"], int) for r in ex["ranks"].values())
    assert {cid for cid, r in ex["ranks"].items() if "bm25" in r} == {c.chunk_id for c in F1[:10]}
    assert all(ex["ranks"][c.chunk_id]["vector"] == ex["scores"][c.chunk_id]["vector_rank"] for c in out)
    assert [ex["ranks"][c.chunk_id]["fused"] for c in out] == [1, 2, 3, 4, 5]


@pytest.mark.usefixtures("scorer")
def test_rerank_ranks():  # AC-3
    out, ex = _f1(rerank_candidates=10)
    reranked = {cid: r["rerank"] for cid, r in ex["ranks"].items() if "rerank" in r}
    assert set(reranked) == {c.chunk_id for c in F1[:10]} and set(reranked.values()) == set(range(1, 11))
    assert [ex["ranks"][c.chunk_id]["rerank"] for c in out] == [1, 2, 3, 4, 5]


def test_cap_bm25():  # AC-4
    ex: dict = {}
    select_relevant_chunks(F150, ["capex"], max_chunks=12, explain=ex)
    assert (ex["ranked_count"], ex["ranks_capped"], len(ex["ranks"])) == (150, True, 100)
    assert set(ex["ranks"]) == {F150[i].chunk_id for i in range(100)}


def test_cap_exact_boundary():
    assert TRACE_RANK_CAP == 100
    exact_100 = F150[:100]
    ex_100: dict = {}
    select_relevant_chunks(exact_100, ["capex"], max_chunks=5, explain=ex_100)
    assert (ex_100["ranked_count"], ex_100["ranks_capped"], len(ex_100["ranks"])) == (100, False, 100)

    over_101 = F150[:101]
    ex_101: dict = {}
    select_relevant_chunks(over_101, ["capex"], max_chunks=5, explain=ex_101)
    assert (ex_101["ranked_count"], ex_101["ranks_capped"], len(ex_101["ranks"])) == (101, True, 100)
    assert F150[100].chunk_id not in ex_101["ranks"]


@pytest.mark.usefixtures("vectors", "scorer")
def test_cap_keeps_returned_chunks():  # AC-5
    ex: dict = {}
    out = select_relevant_chunks(F150, ["capex"], max_chunks=12, rerank_candidates=120, explain=ex, **HYBRID)
    assert (ex["ranked_count"], ex["ranks_capped"], len(ex["ranks"])) == (160, True, 112)
    assert all(c.chunk_id in ex["ranks"] for c in out)


def test_no_terms_and_unranked():  # AC-6, AC-7
    ex: dict = {}
    select_relevant_chunks(F1, [], max_chunks=5, explain=ex)
    assert (ex["ranks"], ex["ranked_count"], ex["ranks_capped"]) == ({}, 0, False) and "pieces" not in ex
    ex = {}
    select_relevant_chunks(F1[10:], ["capex"], max_chunks=5, fallback_to_all=True, explain=ex)
    assert (ex["method"], ex["ranks"], ex["ranked_count"], ex["ranks_capped"]) == ("unranked", {}, 0, False)
    empty_ex: dict = {"sentinel": True}
    assert select_relevant_chunks([], ["capex"], max_chunks=5, explain=empty_ex) == []
    assert empty_ex == {"sentinel": True}


def test_rerank_ties_preserve_pool_order_and_unranked_rerank(monkeypatch):
    monkeypatch.setattr(rerank, "_unavailable", False)
    monkeypatch.setattr(rerank.compute_client, "models_configured", lambda: False)
    monkeypatch.setattr(rerank, "_score", lambda q, texts: [1.0, 2.0, 2.0, 0.5, 0.5][: len(texts)])
    ex: dict = {}
    out = select_relevant_chunks(F1[10:15], ["capex"], max_chunks=3, fallback_to_all=True, rerank_candidates=5, explain=ex)
    assert ex["method"] == "unranked" and ex["reranked"] is True
    assert [c.chunk_id for c in out] == [F1[11].chunk_id, F1[12].chunk_id, F1[10].chunk_id]
    assert ex["ranks"] == {
        F1[10].chunk_id: {"rerank": 3},
        F1[11].chunk_id: {"rerank": 1},
        F1[12].chunk_id: {"rerank": 2},
        F1[13].chunk_id: {"rerank": 4},
        F1[14].chunk_id: {"rerank": 5},
    }


def test_small_to_big_pieces():  # AC-8, AC-10
    out, ex = _stb()
    assert out == [P1, P2]
    assert ex["ranks"] == {P1.chunk_id: {"bm25": 1}, P2.chunk_id: {"bm25": 2}}
    assert ex["pieces"] == {P1.chunk_id: {"bm25": A2.chunk_id}, P2.chunk_id: {"bm25": B1.chunk_id}}
    assert "pieces" not in _f1()[1]


@pytest.mark.usefixtures("vectors")
def test_small_to_big_pieces_hybrid():  # AC-9
    out, ex = _stb(**HYBRID)
    assert out == [P1, P2, P3]
    assert ex["pieces"] == {
        P1.chunk_id: {"bm25": A2.chunk_id, "vector": A2.chunk_id},
        P2.chunk_id: {"bm25": B1.chunk_id, "vector": B1.chunk_id},
        P3.chunk_id: {"vector": CS[-1].chunk_id},
    }


def test_second_call_on_one_explain():  # AC-11
    _, ex = _stb()
    select_relevant_chunks(F1, ["capex"], max_chunks=5, explain=ex)
    fresh = _f1()[1]
    assert "pieces" not in ex
    assert all(ex[k] == fresh[k] for k in ("ranks", "ranked_count", "ranks_capped"))


@pytest.mark.usefixtures("vectors", "scorer")
def test_explain_never_changes_the_pick():  # AC-12
    cases = [
        (F1, 5, {}), (F1, 5, HYBRID), (F1, 5, {"rerank_candidates": 10}),
        (F150, 12, {**HYBRID, "rerank_candidates": 120}),
        (STB, 5, {"parents": PARENTS}), (STB, 5, {"parents": PARENTS, **HYBRID}),
    ]
    for chunks, n, kw in cases:
        with_explain = select_relevant_chunks(chunks, ["capex"], max_chunks=n, explain={}, **kw)
        assert [c.chunk_id for c in with_explain] == [c.chunk_id for c in select_relevant_chunks(chunks, ["capex"], max_chunks=n, **kw)]


async def _long_entry(fake_llm, settings=None):
    llm, sink = _agreeing_llm(fake_llm), {}
    await extract_one_field(
        "Acme", _field(), documents=[_LONG_DOC], documents_by_id={_LONG_DOC.doc_id: _LONG_DOC}, llm=llm,
        verifier_llm=llm, fuzzy_threshold=0.9, confidence_review_threshold=0.6, trace_sink=sink, settings=settings,
    )
    return sink["scope1"]


async def test_entry_passages_carry_the_evidence_services_scores(fake_llm):  # replaces AC-13, AC-14, AC-18 (BM25 ranks, pieces)
    e = await _long_entry(fake_llm)
    assert e["retrieval"]["method"] == "lean" and e["retrieval"]["candidates"] >= len(e["passages"])
    assert e["passages"] and all({"fulltext", "vector", "rrf"} <= set(p["scores"]) for p in e["passages"])
    assert e["ranking"] == {} and e["sub_seconds"] == {}


async def test_grouped_and_tagged_ranking_is_none(fake_llm):  # AC-15
    chunks = chunk_document(_LONG_DOC, keywords=["emissions"])[:2]
    draft = ExtractionDraft(values=[PeriodValue(
        value=120, raw_value_text="120", citations=[Citation(doc_id=_LONG_DOC.doc_id, doc_type=_LONG_DOC.doc_type, quote="120")],
    )], confidence=0.9)
    grouped_llm = fake_llm({"VerifierOutput": [VerifierOutput(agrees=True, confidence=0.9, notes="ok")]})
    grouped_sink: dict = {}
    await extract_one_field(
        "Acme", _field(), documents=[_LONG_DOC], documents_by_id={_LONG_DOC.doc_id: _LONG_DOC},
        llm=grouped_llm, verifier_llm=grouped_llm, fuzzy_threshold=0.9, confidence_review_threshold=0.6,
        grouped=(draft, chunks, LLMUsage(model="m", prompt_version="p")),
        grouped_explain={"method": "bm25", "reranked": False, "candidates": 2, "scores": {}, "ranks": {"x": {"bm25": 1}},
                         "ranked_count": 1, "ranks_capped": False},
        trace_sink=grouped_sink,
    )
    assert grouped_sink["scope1"]["grouped"] is True
    assert grouped_sink["scope1"]["ranking"] is None

    row = {"start": "2024-01-01", "end": "2024-12-31", "val": 120, "fy": 2024, "fp": "FY", "form": "10-K",
           "filed": "2025-02-01", "accn": "0001-24-000001"}
    facts = CompanyFactsSource({"facts": {"us-gaap": {"Revenues": {"units": {"USD": [row]}}}}}, "0000000001")
    tagged_sink: dict = {}
    await extract_one_field(
        "Acme", _field(xbrl_tags=["us-gaap:Revenues"]), documents=[_LONG_DOC], documents_by_id={_LONG_DOC.doc_id: _LONG_DOC},
        llm=fake_llm({}), verifier_llm=fake_llm({}), fuzzy_threshold=0.9, confidence_review_threshold=0.6,
        facts=facts, planned_periods=["2024-12-31"], trace_sink=tagged_sink,
    )
    assert tagged_sink["scope1"]["skipped"] == "tagged"
    assert tagged_sink["scope1"]["ranking"] is None


@pytest.mark.usefixtures("pg")
def test_walkthrough_api_omits_ranking_and_sub_seconds(run_store):  # AC-16
    with_keys = trace.field_entry(
        "f1",
        retrieval={"method": "bm25", "reranked": False, "candidates": 10},
        seconds={"gather_evidence": 0.4},
        ranking={"ranks": {"c1": {"bm25": 1}}, "ranked_count": 1, "ranks_capped": False},
        sub_seconds={"gate": 0.12, "vision": 0.08},
    )
    without_keys = {k: v for k, v in with_keys.items() if k not in ("ranking", "sub_seconds")}
    _hand_run(run_store, "r-ac16", fields=[_row()], trace_data={"fields": {"f1": with_keys}})
    body_with = _ok(run_store, "r-ac16", "f1", period_end="2025-12-31")
    trace.write_trace(run_store, "r-ac16", "c1", {"fields": {"f1": without_keys}})
    body_without = _ok(run_store, "r-ac16", "f1", period_end="2025-12-31")
    assert body_with == body_without
    assert "ranking" not in body_with and "sub_seconds" not in body_with


async def test_gate_time(fake_llm):  # AC-17
    token = evidence_gate._current.set(_gate(Stub(GateAnswer(keep=[5]))))
    try:
        e = await _long_entry(fake_llm)
    finally:
        evidence_gate._current.reset(token)
    assert set(e["sub_seconds"]) == {"gate"}
    assert isinstance(e["sub_seconds"]["gate"], float)
    assert round(e["sub_seconds"]["gate"], 2) == e["sub_seconds"]["gate"]
    assert 0 <= e["sub_seconds"]["gate"] <= e["seconds"]["gather_evidence"]
    assert set(e["seconds"]) == {"try_tagged", "gather_evidence", "extract", "verify", "aggregate"}


async def test_vision_time(fake_llm, request):  # AC-19
    e, _ = await _vision_entry(fake_llm, request.getfixturevalue("pdf_doc"), enabled=True)
    assert set(e["sub_seconds"]) == {"vision"}
    assert isinstance(e["sub_seconds"]["vision"], float)
    assert round(e["sub_seconds"]["vision"], 2) == e["sub_seconds"]["vision"]
    assert 0 <= e["sub_seconds"]["vision"] <= e["seconds"]["aggregate"]


async def test_vision_time_sums_multiple_periods(fake_llm, request, monkeypatch):
    doc = request.getfixturevalue("pdf_doc")
    [chunk] = [c for c in chunk_document(doc) if "Spills" in c.text]
    draft = ExtractionDraft(values=[
        PeriodValue(
            value=7, raw_value_text="7", period_text="FY2024",
            citations=[Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote="Spills total seven",
                                passage_id=chunk.chunk_id)],
        ),
        PeriodValue(
            value=9, raw_value_text="9", period_text="FY2023",
            citations=[Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote="Spills total nine",
                                passage_id=chunk.chunk_id)],
        ),
    ], confidence=0.9)
    reading = PageReading(found=True, figure_text="7", notes="row 3")
    llm = fake_llm({
        "ExtractionDraft": [draft],
        "VerifierOutput": [VerifierOutput(agrees=True, confidence=0.9, notes="ok")],
        "PageReading": [reading, reading],
    })
    ticks = iter([10.0, 10.12, 20.0, 20.23])
    monkeypatch.setattr(field_graph.time, "perf_counter", lambda: next(ticks))
    sink: dict = {}
    await extract_one_field(
        "Acme", _field(field_id="spills", seed_keywords=["spills"]), documents=[doc],
        documents_by_id={doc.doc_id: doc}, llm=llm, verifier_llm=llm,
        settings=Settings(hybrid_retrieval_enabled=False, vision_fallback_enabled=True),
        fuzzy_threshold=0.92, confidence_review_threshold=0.6, trace_sink=sink,
    )
    assert sink["spills"]["sub_seconds"] == {"vision": 0.35}


async def test_trace_sink_preserves_prompts_and_extracted_fields(fake_llm):  # AC-20
    async def run_pair(with_gate: bool):
        llm_traced, llm_plain = _agreeing_llm(fake_llm), _agreeing_llm(fake_llm)
        results = []
        for llm, sink in ((llm_traced, {}), (llm_plain, None)):
            token = evidence_gate._current.set(_gate(Stub(GateAnswer(keep=[5])))) if with_gate else None
            try:
                rows, _, _ = await extract_one_field(
                    "Acme", _field(), documents=[_LONG_DOC], documents_by_id={_LONG_DOC.doc_id: _LONG_DOC},
                    llm=llm, verifier_llm=llm, fuzzy_threshold=0.9, confidence_review_threshold=0.6,
                    trace_sink=sink, settings=None,
                )
            finally:
                if token is not None:
                    evidence_gate._current.reset(token)
            results.append(rows)
        assert llm_traced.prompts == llm_plain.prompts
        assert [
            (r.value, r.value_state, r.citations, r.review_reasons) for r in results[0]
        ] == [
            (r.value, r.value_state, r.citations, r.review_reasons) for r in results[1]
        ]

    await run_pair(with_gate=False)
    await run_pair(with_gate=True)


def test_trace_field_entry_defaults_and_sub_seconds_rounding():  # AC-21
    entry = trace.field_entry("f1")
    assert set(entry) == {
        "field_id", "grouped", "skipped", "passages", "extractor", "verifier", "adjudicator", "vision",
        "retrieval", "near_misses", "not_found_reason", "seconds", "gate", "gate_dropped",
        "ranking", "sub_seconds",
    }
    assert entry == {
        "field_id": "f1",
        "grouped": False,
        "skipped": None,
        "passages": [],
        "extractor": None,
        "verifier": None,
        "adjudicator": None,
        "vision": None,
        "retrieval": None,
        "near_misses": [],
        "not_found_reason": None,
        "seconds": {},
        "gate": None,
        "gate_dropped": [],
        "ranking": None,
        "sub_seconds": {},
    }
    ranked = {"ranks": {"c1": {"bm25": 1}}, "ranked_count": 1, "ranks_capped": False}
    custom = trace.field_entry("f2", ranking=ranked, sub_seconds={"gate": 0.126, "vision": 0.004})
    assert custom["ranking"] == ranked
    assert custom["sub_seconds"] == {"gate": 0.13, "vision": 0.0}
    assert trace.retrieval(None) is None
    assert trace.retrieval({"method": "bm25", "reranked": False, "candidates": 3, "embed_model": None}) == {
        "method": "bm25", "reranked": False, "candidates": 3, "embed_model": None,
    }
    assert trace.passage(F1[0], {"bm25": 1.5})["scores"] == {"bm25": 1.5}
    assert isinstance(time.perf_counter(), float)
