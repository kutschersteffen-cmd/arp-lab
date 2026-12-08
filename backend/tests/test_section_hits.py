"""Section-map learning (spec central-evidence-pipeline, slice 6): accepted facts leave `section_hits`; search uses them."""

from __future__ import annotations

from sqlalchemy import select

from arp.config import Settings
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.documents import DocumentRegistry
from arp.db.observations import CitationIn, ObservationIn, record
from arp.db.postgres_models import DocumentChunkModel, SectionHitModel
from arp.db.session import transaction
from arp.retrieval.evidence import EvidenceRequest, find_evidence
from arp.retrieval.index import index_documents, sections_of_document
from arp.schemas.common import DocType, SourceDocument

REPORT = (
    "# Business\nWe operate gas stations. " + "Filler " * 20 + "\n"
    "# Segment information\nRevenue by segment was 774 million. " + "Filler " * 20 + "\n"
)


def _settings(pg, tmp_path) -> Settings:
    return Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store")


def _index(settings: Settings, doc_id: str, company: str, text: str = REPORT, parser_version: str = "pv1") -> None:
    doc = SourceDocument(doc_id=doc_id, company_id=company, doc_type=DocType.ANNUAL_REPORT_10K, title=doc_id,
                         full_text=text, content_key=f"key_{doc_id}", parser_version=parser_version)
    index_documents([doc], settings, embed=False)


def _record(pg: str, doc_id: str, char_start: int | None, route: m.Route | None, passage_id: str | None = None) -> None:
    """One value for field segment_revenue cited at `char_start` of the (registered) document."""
    with transaction(pg) as s:
        company = resolve(s, [(m.IdScheme.UNIVERSE, "c1")], name="C1", allow_create=True).company_id
    DocumentRegistry(pg).register_document(doc_id=doc_id, company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K,
                                           content_key=f"key_{doc_id}", title=doc_id, local_path=None, source_url=None)
    with transaction(pg) as s:
        record(s, [ObservationIn(
            company_id=company, field_id="segment_revenue", field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=None,
            value="774", value_state=m.ValueState.FOUND, route=route,
            citations=[CitationIn(doc_id=doc_id, char_start=char_start, passage_id=passage_id)])])


def _hits(pg: str) -> list[tuple]:
    h = SectionHitModel
    with transaction(pg) as s:
        return [tuple(r) for r in s.execute(select(h.field_id, h.doc_type, h.role, h.doc_id))]


def test_an_accepted_value_leaves_one_hit_in_the_section_it_was_cited_in(pg, tmp_path):
    settings = _settings(pg, tmp_path)
    _index(settings, "d1", "c1")
    _record(pg, "d1", REPORT.index("774"), route=None)
    assert _hits(pg) == [("segment_revenue", DocType.ANNUAL_REPORT_10K.value, "segment information", "d1")]
    with transaction(pg) as s:
        shown = {sec["role"]: sec["confirmed_hits"] for sec in sections_of_document(s, "d1")}
    assert shown["segment information"] == 1 and shown["business"] == 0


def test_a_value_in_review_leaves_no_hit(pg, tmp_path):
    settings = _settings(pg, tmp_path)
    _index(settings, "d1", "c1")
    _record(pg, "d1", REPORT.index("774"), route=m.Route.REVIEW)
    assert _hits(pg) == []


def test_a_citation_without_offset_or_outside_an_indexed_section_leaves_no_hit(pg, tmp_path):
    settings = _settings(pg, tmp_path)
    _index(settings, "d1", "c1")
    _record(pg, "d1", None, route=None)
    assert _hits(pg) == []
    _record(pg, "d1", len(REPORT) + 500, route=None)
    assert _hits(pg) == []


def test_the_next_company_is_searched_in_the_confirmed_role_first(pg, tmp_path):
    settings = _settings(pg, tmp_path)
    _index(settings, "d1", "c1")
    _record(pg, "d1", REPORT.index("774"), route=None)
    other = ("# Business\nSegment segment segment gas gas. " + "Filler " * 20 + "\n"
             "# Segment information\nOne segment only. " + "Filler " * 20 + "\n")
    _index(settings, "d2", "c2", other)
    ask = {"company_id": "c2", "query": "revenue by segment", "field_id": "segment_revenue", "profile": "fulltext", "k": 4}
    on = find_evidence(EvidenceRequest(**ask, section_map=True), settings)
    off = find_evidence(EvidenceRequest(**ask, section_map=False), settings)
    assert on.passages[0].role == "segment information"
    assert off.passages[0].role == "business"  # the higher full-text score, the other role


def test_hits_do_not_change_the_result_when_every_candidate_fits(pg, tmp_path):
    settings = _settings(pg, tmp_path)
    _index(settings, "d1", "c1")
    ask = {"company_id": "c1", "query": "gas stations segment", "field_id": "segment_revenue", "profile": "fulltext", "k": 8}
    without = find_evidence(EvidenceRequest(**ask), settings)
    _record(pg, "d1", REPORT.index("774"), route=None)
    with_hits = find_evidence(EvidenceRequest(**ask), settings)
    assert {p.chunk_id for p in without.passages} == {p.chunk_id for p in with_hits.passages}


def test_after_a_reparse_the_citation_counts_in_the_version_it_was_grounded_on(pg, tmp_path):
    settings = _settings(pg, tmp_path)
    _index(settings, "d1", "c1", parser_version="logic=9")
    new_text = "# Risk factors\nSome risk. " + "Filler " * 20 + "\n" + REPORT
    _index(settings, "d1", "c1", new_text, parser_version="logic=10")  # "logic=9" sorts after "logic=10" as a string
    at = new_text.index("774")
    with transaction(pg) as s:
        chunk = s.scalar(select(DocumentChunkModel.chunk_id).where(
            DocumentChunkModel.parser_version == "logic=10", DocumentChunkModel.char_start <= at,
            at < DocumentChunkModel.char_end))
    _record(pg, "d1", at, route=None, passage_id=chunk)
    assert [role for _, _, role, _ in _hits(pg)] == ["segment information"]


def test_two_versions_and_no_grounded_chunk_leave_no_hit(pg, tmp_path):
    settings = _settings(pg, tmp_path)
    _index(settings, "d1", "c1", parser_version="logic=9")
    _index(settings, "d1", "c1", "# Risk factors\nSome risk.\n" + REPORT, parser_version="logic=10")
    _record(pg, "d1", REPORT.index("774"), route=None)
    assert _hits(pg) == []
