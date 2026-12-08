"""Agent layer part 5: `search_sections` and the PARENT_OF / PPA_SUPPLIES_TO relations (spec agent-strata-reads)."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import current_user
from arp.api.main import app
from arp.config import get_settings
from arp.core.auth import Principal
from arp.db import models as m
from arp.db.postgres_models import DocumentChunkModel, DocumentSectionModel
from arp.db.session import transaction
from arp.platform.semantic.query_engine import UNRESOLVED_REFERENCE
from arp.retrieval.sections import CHUNKER_VERSION

SEARCH = "/api/semantic/query/search-sections"
TRAVERSE = "/api/semantic/query/traverse-relations"


@pytest.fixture
def client(pg, monkeypatch, tmp_path):
    from arp.runtime.container import wire

    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("ARP_TAXONOMIES_DIR", str(tmp_path / "tax"))
    monkeypatch.delenv("ARP_VALUE_CHAIN_DIR", raising=False)
    get_settings.cache_clear()
    wire()
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="v", role="viewer", roles=[])
    yield TestClient(app)
    app.dependency_overrides.pop(current_user, None)
    get_settings.cache_clear()


def _company(s, name: str, isin: str | None = None) -> str:
    c = m.Company(name=name)
    s.add(c)
    s.flush()
    if isin:
        s.add(m.CompanyIdentifier(company_id=c.id, scheme="ISIN", value=isin))
    return str(c.id)


def _chunk(s, chunk_id, company, doc, doc_type, section, page, text, version=CHUNKER_VERSION):
    s.add(DocumentChunkModel(
        chunk_id=chunk_id, doc_id=doc, company_id=company, doc_type=doc_type, content_key=f"k_{doc}",
        parser_version="p1", chunker_version=version, section_id=section, char_start=0, char_end=len(text), page=page,
        token_count=5, text=text))


@pytest.fixture
def docs(pg, client):
    """Spec fixture: companies A and B, sections sA1/sA2/sB1, chunks c1..c4 (+ c5 under an old chunker version)."""
    with transaction(pg) as s:
        a, b = _company(s, "Company A"), _company(s, "Company B", "DE000B00001")
        for sid, key, heading, path, ordinal in (("sA1", "k_dA1", "Hydrogen", ["Strategy", "Hydrogen"], 1),
                                                 ("sA2", "k_dA1", "Wind", ["Wind"], 2), ("sB1", "k_dB1", "Supply", ["Supply"], 1)):
            s.add(DocumentSectionModel(section_id=sid, content_key=key, parser_version="p1", ordinal=ordinal,
                                       heading=heading, heading_path=path, role=heading.lower(), level=1, kind="text",
                                       char_start=0, char_end=10, page_start=1, page_end=1))
        s.flush()
        _chunk(s, "c1", a, "dA1", "10-K", "sA1", 12, "Electrolyser capacity reached 2 GW. Electrolyser orders rose.")
        _chunk(s, "c2", a, "dA2", "sustainability_report", "sA1", 3, "Electrolyser pilot started.")
        _chunk(s, "c3", b, "dB1", "10-K", "sB1", 7, "Electrolyser supply agreement signed.")
        _chunk(s, "c4", a, "dA1", "10-K", "sA2", 20, "Offshore wind turbines installed.")
        _chunk(s, "c5", a, "dA1", "10-K", "sA1", 12, "Electrolyser stack replaced.", version="old-0")
    return a, b


def _ids(resp) -> list[str]:
    assert resp.status_code == 200, resp.text
    return [h["chunk_id"] for h in resp.json()["hits"]]


def test_search_ranks_and_returns_the_chunk_with_its_section(client, docs):  # AC-3, AC-4, AC-36
    a, _b = docs
    resp = client.post(SEARCH, json={"query": "electrolyser"})
    assert _ids(resp) == ["c1", "c2", "c3"] and resp.json()["unmapped_ids"] == []
    assert {k: v for k, v in resp.json()["hits"][0].items() if k != "rank"} == {
        "chunk_id": "c1", "doc_id": "dA1", "company_id": a, "doc_type": "10-K", "section_id": "sA1",
        "heading": "Hydrogen", "heading_path": ["Strategy", "Hydrogen"], "page": 12,
        "text": "Electrolyser capacity reached 2 GW. Electrolyser orders rose."}


def test_search_filters_and_query_syntax(client, docs):  # AC-5..AC-10, AC-30
    a, _b = docs
    assert _ids(client.post(SEARCH, json={"query": "electrolyser", "company_ids": [a]})) == ["c1", "c2"]
    assert _ids(client.post(SEARCH, json={"query": "electrolyser", "doc_types": ["10-K"]})) == ["c1", "c3"]
    assert _ids(client.post(SEARCH, json={"query": "electrolyser", "limit": 1})) == ["c1"]
    assert _ids(client.post(SEARCH, json={"query": "electrolyser -pilot"})) == ["c1", "c3"]
    assert _ids(client.post(SEARCH, json={"query": '"supply agreement"'})) == ["c3"]
    assert _ids(client.post(SEARCH, json={"query": "!!!"})) == []
    assert _ids(client.post(SEARCH, json={"query": "electrolyser", "company_ids": [], "doc_types": []})) == ["c1", "c2", "c3"]


def test_search_resolves_company_ids_and_reports_unmapped_ones(client, docs):  # AC-12, AC-31
    assert _ids(client.post(SEARCH, json={"query": "electrolyser", "company_ids": ["ISIN:DE000B00001"]})) == ["c3"]
    for unknown in ("ISIN:XX0000000000", "00000000-0000-0000-0000-000000000001"):
        resp = client.post(SEARCH, json={"query": "electrolyser", "company_ids": [unknown]})
        assert (resp.status_code, resp.json()) == (200, {"hits": [], "unmapped_ids": [unknown]})


def test_search_refuses_bad_requests(client, docs):  # AC-11, AC-13, AC-28, AC-29, AC-38
    resp = client.post(SEARCH, json={"query": "electrolyser", "company_ids": ["not-a-company"]})
    assert (resp.status_code, resp.json()["detail"]) == (422, UNRESOLVED_REFERENCE)
    for body in ({"query": ""}, {"query": "electrolyser", "limit": 51}, {"query": "electrolyser", "doc_types": ["foo"]},
                 {"query": "electrolyser", "company_ids": [str(uuid.uuid4()) for _ in range(51)]}):
        assert client.post(SEARCH, json=body).status_code == 422


def _relations(pg) -> dict[str, str]:
    with transaction(pg) as s:
        ids = {n: _company(s, n) for n in ("P", "C1", "C2", "S", "O1")}
        for subject, obj, kind, share, eff, pub in (
                ("P", "C1", "parent_of", 100, date(2024, 1, 1), date(2024, 3, 1)),
                ("C1", "C2", "parent_of", 51, date(2024, 1, 1), date(2024, 3, 1)),
                ("P", "C1", "parent_of", 60, date(2025, 1, 1), date(2025, 3, 1)),
                ("S", "O1", "ppa_supplier_of", None, date(2024, 1, 1), date(2024, 3, 1)),
                ("S", "C1", "parent_of", 100, date(2024, 1, 1), date(2024, 3, 1)),
                ("S", "C2", "supplier_of", 30, date(2024, 1, 1), date(2024, 3, 1))):
            s.add(m.CompanyRelation(subject_id=ids[subject], object_id=ids[obj], kind=kind, share_pct=share,
                                    source="test", effective_date=eff, published_at=pub))
    return ids


def _edges(client, rel, start, **kw) -> list[tuple[int, str, str, dict]]:
    resp = client.post(TRAVERSE, json={"start_ids": [start], "relations": [rel], **kw})
    assert resp.status_code == 200, resp.text
    return [(e["hop"], e["source"], e["target"], e["attributes"]) for e in resp.json()["relations"][rel]["edges"]]


def test_parent_of_and_ppa_walk_company_relations(pg, client):  # AC-17..AC-20, AC-24, AC-25
    ids = _relations(pg)
    p, c1, c2 = ids["P"], ids["C1"], ids["C2"]
    assert _edges(client, "PARENT_OF", p, depth=2, as_of="2024-06-30") == [
        (1, p, c1, {"share_pct": 100.0}), (2, c1, c2, {"share_pct": 51.0})]
    assert _edges(client, "PARENT_OF", p, depth=1, as_of="2024-06-30") == [(1, p, c1, {"share_pct": 100.0})]
    assert _edges(client, "PARENT_OF", p, as_of="2025-06-30") == [(1, p, c1, {"share_pct": 60.0})]
    assert _edges(client, "PPA_SUPPLIES_TO", ids["S"]) == [(1, ids["S"], ids["O1"], {"share_pct": None})]
    assert _edges(client, "SUPPLIES_TO", ids["S"]) == [(1, ids["S"], c2, {"revenue_share": 0.3})]


def test_parent_of_from_another_start_kind_warns(client):  # AC-22
    resp = client.post(TRAVERSE, json={"start_kind": "ValueChainSector", "start_ids": ["x"], "relations": ["PARENT_OF"]})
    body = resp.json()
    assert resp.status_code == 200 and body["relations"]["PARENT_OF"]["edges"] == []
    assert "PARENT_OF starts at Company, not ValueChainSector" in body["provenance"]["warnings"]


def test_a_relation_stops_at_500_edges(pg, client):  # AC-33
    with transaction(pg) as s:
        p = _company(s, "P")
        for i in range(501):
            s.add(m.CompanyRelation(subject_id=uuid.UUID(p), object_id=uuid.UUID(_company(s, f"K{i}")), kind="parent_of",
                                    share_pct=10, source="test", effective_date=date(2024, 1, 1), published_at=date(2024, 1, 1)))
    resp = client.post(TRAVERSE, json={"start_ids": [p], "relations": ["PARENT_OF"], "as_of": "2024-06-30"})
    assert len(resp.json()["relations"]["PARENT_OF"]["edges"]) == 500
    assert "edge_cap_reached:PARENT_OF" in resp.json()["provenance"]["warnings"]


def test_ontology_skeleton_and_explore_rules_name_the_new_pieces():  # AC-16, AC-23, AC-37
    from arp.agent.explorations import SDK_RULES
    from arp.platform.semantic.ontology import build_ontology, compact_skeleton

    rels = {r.kind: r for r in build_ontology(value_chain_built=False).relation_kinds}
    for kind in ("PARENT_OF", "PPA_SUPPLIES_TO"):
        r = rels[kind]
        assert (r.from_kind, r.to_kind, r.attributes, r.store, r.optional, r.available) == (
            "Company", "Company", ["share_pct", "effective_date", "published_at"], "company_relations", True, True)
    assert ("Company-[SUPPLIES_TO?]->Company; Company-[PPA_SUPPLIES_TO?]->Company; Company-[PARENT_OF?]->Company; "
            "ValueChainSector-[FLOWS_TO?]->ValueChainSector") in compact_skeleton()
    assert "the chunk, not the whole section" in SDK_RULES and "`search_sections`" in SDK_RULES
    assert "only `SUPPLIES_TO`, `PPA_SUPPLIES_TO`, `PARENT_OF` and `FLOWS_TO` can be traversed" in SDK_RULES
    assert "only `SUPPLIES_TO` and `FLOWS_TO` can be traversed" not in SDK_RULES


def test_the_sandbox_calls_search_sections_through_its_primitive(client, docs):  # AC-14 (primitive), AC-15 (handler)
    from arp.agent import sandbox
    from arp.platform.agent.catalog import catalog
    from arp.retrieval.section_search import SearchSectionsRequest

    _a, b = docs
    who = Principal(user_id="v", name="v", role="viewer", roles=[])
    args = SearchSectionsRequest(query="electrolyser", company_ids=[b])
    assert [h.chunk_id for h in sandbox.PRIMITIVES["search_sections"](args, who).hits] == ["c3"]
    cap = next(c for c in catalog() if c.id == "search_sections")
    assert cap.handler(args, who)["hits"][0]["chunk_id"] == "c3" and cap.lane == "sandbox"
