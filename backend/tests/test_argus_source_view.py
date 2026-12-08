"""The full-page source viewer's data: the pages the run found passages on, and a search over the document's text."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from arp.api.auth import current_user
from arp.api.main import app
from arp.argus.source_view import search_document, source_passages
from tests.test_review_context import CAROL, KEY, env  # noqa: F401 - the review tests' seeded run

PAGES = ["capex 1\n", "nothing\n", "Capex and CAPEX again\n", "end\n"]
TEXT = "".join(PAGES)
BREAKS = [0, len(PAGES[0]), len(PAGES[0]) + len(PAGES[1]), len(PAGES[0]) + len(PAGES[1]) + len(PAGES[2])]
DOC = {"doc_id": "d1", "doc_type": "10-K", "title": "AR", "company_id": "c", "source_filename": "ar.pdf", "content_key": "ck", "parser_version": "p", "pages": 4}


class Store:
    def lookup(self, key, version):
        return SimpleNamespace(full_text=TEXT, page_breaks=BREAKS)


def walk(page: int, rerank: float | None, rrf: float | None = None):
    start = BREAKS[page - 1]
    return {"doc_id": "d1", "char_start": start, "char_end": start + 3, "scores": {"rerank": rerank, "rrf": rrf}}


BUNDLE = {"documents": [DOC], "evidence": [{"doc_id": "d1", "page": 3}]}


def test_the_pages_are_listed_best_first_with_the_one_it_was_read_from_marked():  # AC-38
    out = source_passages(BUNDLE, [walk(1, 0.41), walk(3, 0.91), walk(4, 0.52)], Store())
    assert [(p["page"], p["score"], p["used"]) for p in out["passages"]] == [(3, 0.91, True), (4, 0.52, False), (1, 0.41, False)]
    assert out["pages"] == 4 and out["used_page"] == 3


def test_one_page_with_two_passages_keeps_the_better_score_and_a_missing_used_page_is_listed():
    out = source_passages(BUNDLE, [walk(1, 0.2), walk(1, 0.7, None)], Store())
    assert [(p["page"], p["score"], p["used"]) for p in out["passages"]] == [(1, 0.7, False), (3, None, True)]


def test_a_run_without_rerank_scores_ranks_by_the_fused_rank():
    out = source_passages(BUNDLE, [walk(1, None, 0.033)], Store())
    assert out["passages"][0]["score"] == 0.03


def test_search_finds_every_match_in_reading_order_ignoring_case():  # AC-40
    assert search_document(BUNDLE, "d1", "capex", Store()) == [{"page": 1, "offset": 0}, {"page": 3, "offset": 0}, {"page": 3, "offset": 10}]
    assert search_document(BUNDLE, "d1", "  ", Store()) == []
    assert search_document(BUNDLE, "other", "capex", Store()) is None


def test_the_routes_read_a_real_open_value(env):  # noqa: F811
    app.dependency_overrides[current_user] = lambda: CAROL
    client = TestClient(app)
    passages = client.get(f"/api/argus/runs/ext1/items/{KEY}/passages")
    assert passages.status_code == 200, passages.text
    assert passages.json()["doc_id"] == "d1" and passages.json()["used_page"] == 1 and passages.json()["passages"][0]["used"]
    found = client.get(f"/api/argus/runs/ext1/items/{KEY}/search", params={"doc_id": "d1", "q": "scope"})
    assert found.status_code == 200 and [m["page"] for m in found.json()["matches"]] == [1, 1]
    assert client.get(f"/api/argus/runs/ext1/items/{KEY}/search", params={"doc_id": "zz", "q": "x"}).status_code == 404
    assert client.get("/api/argus/runs/ext1/items/nope/passages").status_code == 404
