"""AC-1: the 8 dev cases of the analyst eval have the agreed shape."""

import json
from pathlib import Path

CASES = Path(__file__).resolve().parents[2] / "lab" / "analyst-agent" / "eval" / "cases.jsonl"
KEYS = {"id", "question", "catalog_theme", "core", "edge", "exclude", "top10", "facts"}
FACT_KEYS = {"company", "value", "unit", "doc", "page"}


def _cases() -> list[dict]:
    return [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_cases_have_the_agreed_shape():
    cases = _cases()
    assert len(cases) == 8
    assert len({c["id"] for c in cases}) == 8
    for c in cases:
        assert KEYS <= set(c), c["id"]
        assert 15 <= len(c["core"]) <= 30, c["id"]
        assert len(c["exclude"]) >= 5, c["id"]
        assert len(c["top10"]) == 10 and set(c["top10"]) <= set(c["core"]), c["id"]
        assert not set(c["core"]) & set(c["exclude"]) and not set(c["edge"]) & set(c["exclude"]), c["id"]
        assert not set(c["core"]) & set(c["edge"]), c["id"]
        assert len(c["facts"]) == 5, c["id"]
        for fact in c["facts"]:
            assert FACT_KEYS <= set(fact), (c["id"], fact)
            assert isinstance(fact["value"], int | float) and fact["unit"], (c["id"], fact)
            assert fact["doc"] and isinstance(fact["page"], int) and fact["page"] > 0, (c["id"], fact)
            assert fact["company"] in c["core"], (c["id"], fact["company"])


def test_every_fact_document_is_listed_in_sources():
    sources = (CASES.parent / "SOURCES.md").read_text(encoding="utf-8")
    for c in _cases():
        for fact in c["facts"]:
            assert f"| {fact['doc']} |" in sources, fact["doc"]
