"""The evidence service: find_evidence, `arp evidence search` and the Argus field path on it
(spec central-evidence-pipeline, slice 3)."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select
from typer.testing import CliRunner

from arp.cli import app as cli
from arp.config import Settings
from arp.db.postgres_models import DocumentChunkModel, SectionHitModel
from arp.db.session import transaction
from arp.extraction.field_graph import extract_one_field, field_evidence
from arp.retrieval import rerank
from arp.retrieval.evidence import EvidenceRequest, context_window, find_evidence, first_passages
from arp.retrieval.index import index_documents
from arp.schemas.common import DocType, SourceDocument
from arp.schemas.datapoints import FieldDataType, FieldDefinition

STATIONS = "# Item 1. Business\nWe operate 774 gas stations. We also sell coffee.\n"


@pytest.fixture
def settings(pg, tmp_path):
    return Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store")


def source(doc_id: str, text: str, company: str = "c1") -> SourceDocument:
    return SourceDocument(doc_id=doc_id, company_id=company, doc_type=DocType.ANNUAL_REPORT_10K, title=doc_id,
                          full_text=text, content_key=f"key_{doc_id}", parser_version="pv1")


def indexed(settings, *docs: SourceDocument) -> None:
    index_documents(list(docs), settings, embed=True)


def search(settings, **kw) -> object:
    return find_evidence(EvidenceRequest(company_id="c1", **kw), settings)


def sectioned(heading: str, sentences: list[str]) -> str:
    return f"# {heading}\n" + " ".join(sentences) + "\n"


def wide_section(heading: str, tag: str, chunks: int) -> str:
    """A section of about `chunks` chunks (the test tokenizer counts words, 128 to a chunk), every one matching `gas stations`."""
    return sectioned(heading, [f"Gas stations {tag}{i} " + "word " * 40 + "end." for i in range(chunks * 3)])


def test_fulltext_profile_finds_the_sentence_and_runs_no_vector_stage(settings):
    indexed(settings, source("d1", STATIONS))
    pkg = search(settings, query="gas stations operated", profile="fulltext")
    assert (pkg.profile, pkg.stages, pkg.fallbacks) == ("fulltext", ["sections", "fulltext"], [])
    assert "774 gas stations" in pkg.passages[0].text
    assert all(p.scores.vector is None and p.scores.rrf is None for p in pkg.passages)


def test_lean_profile_fuses_and_sorts_by_the_fused_score(settings):
    sentences = [f"Station {i} sells fuel. Gas stations open {i} days." for i in range(20)]
    indexed(settings, source("d1", sectioned("Business", sentences)))
    pkg = search(settings, query="gas stations", profile="lean", section_map=False, k=8)
    rrf = [p.scores.rrf for p in pkg.passages]
    assert pkg.stages == ["fulltext", "vector", "fuse"] and pkg.fallbacks == []
    assert 0 < len(pkg.passages) <= 8 and rrf == sorted(rrf, reverse=True)
    assert len({p.chunk_id for p in pkg.passages}) == len(pkg.passages)


def test_a_failing_vector_stage_falls_back_to_fulltext_order(settings, monkeypatch):
    indexed(settings, source("d1", STATIONS))
    monkeypatch.setenv("ARP_EVIDENCE_FAIL", "vector")
    pkg = search(settings, query="gas stations", profile="lean", section_map=False)
    scores = [p.scores.fulltext for p in pkg.passages]
    assert (pkg.stages, pkg.fallbacks) == (["fulltext"], ["vector_unavailable"]) and scores == sorted(scores, reverse=True)


def test_a_failing_reranker_keeps_the_fused_order(settings, monkeypatch):
    indexed(settings, source("d1", STATIONS))
    monkeypatch.setenv("ARP_EVIDENCE_FAIL", "rerank")
    pkg = search(settings, query="gas stations", profile="rerank", section_map=False)
    rrf = [p.scores.rrf for p in pkg.passages]
    assert (pkg.stages, pkg.fallbacks) == (["fulltext", "vector", "fuse"], ["rerank_unavailable"]) and rrf == sorted(rrf, reverse=True)


def test_the_reranker_reorders_the_top_chunks(settings, monkeypatch):
    sentences = [f"Gas stations number {i}." for i in range(6)]
    indexed(settings, source("d1", sectioned("Business", sentences)))
    monkeypatch.setattr(rerank, "_score", lambda query, texts: [float(i) for i in range(len(texts))])
    pkg = search(settings, query="gas stations", profile="rerank", section_map=False)
    scores = [p.scores.rerank for p in pkg.passages]
    assert pkg.stages == ["fulltext", "vector", "fuse", "rerank"] and scores == sorted(scores, reverse=True)


def test_a_chunk_without_a_stored_vector_is_ranked_by_text_alone(settings):
    index_documents([source("d1", STATIONS)], settings, embed=False)
    pkg = search(settings, query="gas stations", profile="lean", section_map=False)
    assert (pkg.stages, pkg.fallbacks) == (["fulltext"], ["vector_unavailable"])


def test_the_default_profile_is_lean(settings):
    indexed(settings, source("d1", STATIONS))
    assert search(settings, query="gas stations").profile == "lean"


def test_a_chunk_sharing_no_word_with_the_query_is_never_returned(settings):
    indexed(settings, source("d1", STATIONS))
    assert search(settings, query="submarine cables", keywords=["quartz"]).passages == []


def test_a_multi_word_keyword_matches_as_a_phrase(settings):
    indexed(settings, source("d1", "# Business\nStations gas. Gas stations. Coffee shops.\n"))
    pkg = search(settings, query="zzz", keywords=["gas stations"], profile="fulltext", section_map=False)
    assert len(pkg.passages) == 1 and pkg.passages[0].scores.fulltext > 0
    assert search(settings, query="zzz", keywords=["shops coffee"], profile="fulltext").passages == []


def test_the_ranked_sections_hold_k_minus_the_reserved_places_and_the_rest_come_from_outside(settings):
    text = "".join(wide_section(f"Section {name}", name, 4) for name in "ABCDE")
    indexed(settings, source("d1", text))
    pkg = search(settings, query="gas stations", profile="fulltext", section_map=True, k=8)
    ranked = {p.section_id for p in pkg.passages[:6]}
    assert len(pkg.passages) == 8 and len(ranked) <= 3
    assert all(p.section_id not in ranked for p in pkg.passages[6:])


def test_confirmed_hits_put_the_field_sections_first(settings):
    text = wide_section("Segment information", "S", 1) + "".join(wide_section(f"Other {i}", f"O{i}x ", 1) for i in range(8))
    indexed(settings, source("d1", text))
    with transaction(settings.postgres_dsn) as session:
        session.add(SectionHitModel(field_id="F", doc_type=DocType.ANNUAL_REPORT_10K.value, role="segment information",
                                    doc_id="d1", section_id="x"))
    pkg = search(settings, query="gas stations", profile="fulltext", field_id="F", k=8)
    inside = [p.role == "segment information" for p in pkg.passages]
    assert len(pkg.passages) == 8 and inside == sorted(inside, reverse=True) and any(inside) and not all(inside)


def test_a_passage_carries_a_context_window_inside_its_section(settings):
    indexed(settings, source("d1", sectioned("Business", [f"Gas stations number {i} are open." for i in range(300)])))
    pkg = search(settings, query="gas stations", profile="fulltext")
    with transaction(settings.postgres_dsn) as session:
        spans = {c.chunk_id: (c.char_start, c.char_end) for c in session.scalars(select(DocumentChunkModel))}
    for p in pkg.passages:
        assert p.context_char_end - p.context_char_start <= 3500
        assert p.context_char_start <= p.char_start and p.char_end <= p.context_char_end
        assert spans[p.chunk_id] == (p.char_start, p.char_end)


@pytest.mark.parametrize(("chunk", "section", "expected"), [
    ((100, 120), (0, 1000), (0, 220)),      # width left over is split both sides
    ((10, 30), (0, 1000), (0, 220)),        # the section start cuts the left side: the right side takes it
    ((980, 990), (0, 1000), (780, 1000)),   # the section end cuts the right side: the left side takes it
    ((0, 50), (0, 60), (0, 60)),            # the section is narrower than the window
])
def test_context_window_stays_in_the_section_and_keeps_its_width(chunk, section, expected):
    assert context_window(*chunk, *section, 220 if section[1] > 100 else 200) == expected


def test_search_takes_company_or_documents_not_both_or_neither(settings):
    for kw in ({}, {"company_id": "c1", "doc_ids": ["d1"]}):
        with pytest.raises(ValueError, match="exactly one"):
            find_evidence(EvidenceRequest(query="gas", **kw), settings)


def test_search_can_be_limited_to_documents_and_document_types(settings):
    indexed(settings, source("d1", STATIONS), source("d2", STATIONS.replace("774", "9")))
    by_doc = find_evidence(EvidenceRequest(doc_ids=["d2"], query="gas stations", profile="fulltext"), settings)
    assert {p.doc_id for p in by_doc.passages} == {"d2"}
    assert search(settings, query="gas stations", doc_types=["press_release"], profile="fulltext").passages == []


def test_first_passages_follow_the_document_order(settings):
    indexed(settings, source("d1", "# A\nFirst. Second.\n"), source("d2", "# B\nThird.\n"))
    assert [p.doc_id for p in first_passages({"d2": "pv1", "d1": "pv1"}, 2, settings)] == ["d2", "d1"]


def test_cli_prints_the_package_as_json(settings, monkeypatch):
    monkeypatch.setenv("ARP_POSTGRES_DSN", settings.postgres_dsn)
    from arp.config import get_settings
    get_settings.cache_clear()
    company = "11111111-1111-1111-1111-111111111111"
    indexed(settings, source("d1", STATIONS, company=company))
    result = CliRunner().invoke(cli, ["evidence", "search", "--company", company, "--query", "gas stations operated",
                                      "--profile", "fulltext", "--json"])
    assert result.exit_code == 0, result.output
    package = json.loads(result.output)
    assert package["stages"] == ["sections", "fulltext"] and "774 gas stations" in package["passages"][0]["text"]
    assert {"chunk_id", "doc_id", "doc_type", "section_id", "role", "heading_path", "page", "char_start", "char_end",
            "context_char_start", "context_char_end", "text", "scores"} <= package["passages"][0].keys()


def _field(**kw) -> FieldDefinition:
    return FieldDefinition(field_id="stations", name="Gas stations", description="How many gas stations are operated",
                           data_type=FieldDataType.NUMBER, extraction_instructions="count", seed_keywords=["gas stations"], **kw)


def test_field_evidence_indexes_the_documents_and_returns_stored_chunks_in_their_context(settings):
    doc = source("d1", STATIONS)
    explain: dict = {}
    evidence = field_evidence(_field(), [doc], settings, explain=explain)
    with transaction(settings.postgres_dsn) as session:
        stored = set(session.scalars(select(DocumentChunkModel.chunk_id)))
    assert evidence and {c.chunk_id for c in evidence} <= stored
    assert all(c.text == doc.full_text[c.char_start:c.char_end] for c in evidence)
    assert explain["method"] == "lean" and set(explain["scores"]) >= {c.chunk_id for c in evidence}


def test_a_high_risk_field_with_no_match_reads_the_first_chunks(settings):
    unranked: list[bool] = []
    field = _field(high_risk=True).model_copy(update={"seed_keywords": ["zzzz"], "name": "Zzzz", "description": "Zzzz"})
    evidence = field_evidence(field, [source("d1", STATIONS)], settings, lambda: unranked.append(True))
    assert unranked == [True] and "gas stations" in evidence[0].text
    assert field_evidence(field.model_copy(update={"high_risk": False}), [source("d1", STATIONS)], settings) == []


async def test_a_grounded_citation_names_the_stored_chunk_it_starts_in(settings, fake_llm):
    from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
    from arp.extraction.verifier_agent import VerifierOutput
    from arp.schemas.common import Citation

    doc = source("d1", STATIONS)
    cite = Citation(doc_id="d1", doc_type=doc.doc_type, quote="We operate 774 gas stations.")
    draft = ExtractionDraft(values=[PeriodValue(value=774, raw_value_text="774", citations=[cite])], confidence=0.9)
    llm = fake_llm({"ExtractionDraft": [draft], "VerifierOutput": [VerifierOutput(agrees=True, confidence=0.9, notes="ok")]})
    fields, _, _ = await extract_one_field(
        "Acme", _field(), documents=[doc], documents_by_id={"d1": doc}, llm=llm, verifier_llm=llm, settings=settings,
        fuzzy_threshold=0.9, confidence_review_threshold=0.6)
    cites = [c for f in fields for c in f.citations if c.grounded]
    with transaction(settings.postgres_dsn) as session:
        stored = set(session.scalars(select(DocumentChunkModel.chunk_id)))
    assert cites and all(c.chunk_id in stored for c in cites)


def test_a_later_lean_run_embeds_chunks_that_were_indexed_without_vectors(settings):
    doc = source("d1", STATIONS)
    index_documents([doc], settings, embed=False)
    assert search(settings, query="gas stations", profile="lean").fallbacks == ["vector_unavailable"]
    again = index_documents([doc], settings, embed=True)
    assert again.unchanged == 1 and search(settings, query="gas stations", profile="lean").fallbacks == []


def own_chunk(sentence: str) -> str:
    """A sentence padded to fill a chunk by itself (the test tokenizer counts words, 128 to a chunk)."""
    return sentence + " " + "pad " * 130


def test_words_every_chunk_has_do_not_make_a_candidate(settings):
    indexed(settings, source("d1", sectioned("Business", [own_chunk("The coffee is for sale."), own_chunk("We operate gas stations.")])))
    pkg = search(settings, query="the gas for", profile="fulltext", section_map=False)
    assert len(pkg.passages) == 1 and "gas stations" in pkg.passages[0].text and pkg.candidates == 1


def test_a_rare_keyword_outranks_a_common_one(settings):
    sentences = [own_chunk(f"Fuel sales rose in quarter {i}.") for i in range(6)] + [own_chunk("Hydrogen sales began.")]
    indexed(settings, source("d1", sectioned("Business", sentences)))
    pkg = search(settings, query="sales", keywords=["fuel", "hydrogen"], profile="fulltext", section_map=False, context_chars=1)
    assert "Hydrogen" in pkg.passages[0].text


def test_a_query_word_that_is_no_keyword_makes_a_candidate_but_ranks_below_keyword_matches(settings):
    indexed(settings, source("d1", sectioned("Business", [own_chunk("Coffee shops opened."), own_chunk("Gas stations opened.")])))
    pkg = search(settings, query="coffee", keywords=["gas stations"], profile="fulltext", section_map=False)
    assert ["Gas" in p.text for p in pkg.passages] == [True, False] and len(pkg.passages) == 2


def test_spread_skips_a_chunk_next_to_a_better_one(settings):
    sentences = [own_chunk("Gas stations here.")] * 3 + [own_chunk("Filler.")] * 4 + [own_chunk("Gas stations far away.")]
    indexed(settings, source("d1", sectioned("Business", sentences)))
    ask = dict(query="gas stations", profile="fulltext", section_map=False, k=3, context_chars=6000)
    close = [p.char_start for p in search(settings, **ask).passages]
    spread = [p.char_start for p in search(settings, **ask, spread=True).passages]
    assert min(abs(a - b) for a in close for b in close if a != b) < 2000  # neighbours
    assert len(spread) == 2 and min(abs(a - b) for a in spread for b in spread if a != b) >= 2000  # one neighbour, and the far one


def reparsed(doc_id: str, text: str) -> SourceDocument:
    return source(doc_id, text).model_copy(update={"parser_version": "pv2", "content_key": f"key_{doc_id}_v2"})


def test_a_reparsed_document_is_searched_in_the_version_in_hand_only(settings):
    old = "# Business\n" + "Gas stations of the old parser. " * 40 + "\n"
    indexed(settings, source("d1", old))
    indexed(settings, reparsed("d1", "# Business\nGas stations of the new parser.\n"))
    ask = dict(doc_ids=["d1"], query="gas stations", profile="fulltext", section_map=False, k=20)
    every = find_evidence(EvidenceRequest(**ask), settings)
    current = find_evidence(EvidenceRequest(**ask, parser_versions={"d1": "pv2"}), settings)
    assert {p.chunk_id.split("_")[2] for p in every.passages} == {"pv1", "pv2"}
    assert [p.text for p in current.passages] == ["# Business\nGas stations of the new parser.\n"]
    assert [p.chunk_id.split("_")[2] for p in first_passages({"d1": "pv2"}, 5, settings)] == ["pv2"]


def test_the_section_map_never_returns_more_than_k_passages(settings):
    indexed(settings, source("d1", wide_section("Business", "a", 6) + wide_section("Other", "b", 6)))
    assert len(search(settings, query="gas stations", profile="fulltext", k=1).passages) == 1


def test_spread_keeps_a_ranked_section_chunk_next_to_a_better_one_across_the_section_boundary(settings):
    # RWE's capex table: its section is ranked, but a better chunk sits right before it in the section next door
    text = sectioned("Other", [own_chunk("Gas stations gas stations gas stations.")]) + sectioned(
        "Segment information", [own_chunk("Gas stations.")])
    indexed(settings, source("d1", text))
    with transaction(settings.postgres_dsn) as session:
        session.add(SectionHitModel(field_id="F", doc_type=DocType.ANNUAL_REPORT_10K.value, role="segment information",
                                    doc_id="d1", section_id="x"))
    pkg = search(settings, query="gas stations", profile="fulltext", field_id="F", k=8, context_chars=6000, spread=True)
    assert [p.role for p in pkg.passages] == ["segment information", "other"]


def test_callers_of_the_service_no_longer_cut_documents_themselves():  # central-evidence-pipeline AC-32 (slice 4 adds match_graph, funnel)
    from pathlib import Path

    import arp
    root = Path(arp.__file__).parent
    for name in ("extraction/field_graph.py", "research_desk/turn.py", "domains/stewardiq/agents/research_agent.py"):
        assert "chunk_document(" not in (root / name).read_text(), name
