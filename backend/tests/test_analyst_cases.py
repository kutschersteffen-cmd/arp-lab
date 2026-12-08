"""AC-1: the 8 dev cases of the analyst eval have the agreed shape."""

import csv
import json
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "lab" / "analyst-agent" / "eval" / "cases.jsonl"
CATALOG = ROOT / "backend" / "arp" / "domains" / "rd_lab" / "data" / "catalog_seed.csv"
KEYS = {"id", "question", "catalog_theme", "core", "edge", "exclude", "top10", "facts"}
FACT_KEYS = {"company", "value", "unit", "doc", "page"}


def _cases() -> list[dict]:
    return [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_cases_have_the_agreed_shape():
    cases = _cases()
    assert len(cases) == 8
    assert len({c["id"] for c in cases}) == 8
    for c in cases:
        assert set(c) >= KEYS, c["id"]
        assert 15 <= len(c["core"]) <= 30, c["id"]
        assert len(c["exclude"]) >= 5, c["id"]
        assert len(c["top10"]) == 10 and set(c["top10"]) <= set(c["core"]), c["id"]
        assert not set(c["core"]) & set(c["exclude"]) and not set(c["edge"]) & set(c["exclude"]), c["id"]
        assert not set(c["core"]) & set(c["edge"]), c["id"]
        assert len(c["facts"]) == 5, c["id"]
        for fact in c["facts"]:
            assert set(fact) >= FACT_KEYS, (c["id"], fact)
            assert isinstance(fact["value"], int | float) and fact["unit"], (c["id"], fact)
            assert fact["doc"] and isinstance(fact["page"], int) and fact["page"] > 0, (c["id"], fact)
            assert fact["company"] in c["core"], (c["id"], fact["company"])


def test_every_fact_document_is_listed_in_sources():
    sources = (CASES.parent / "SOURCES.md").read_text(encoding="utf-8")
    for c in _cases():
        for fact in c["facts"]:
            assert f"| {fact['doc']} |" in sources, fact["doc"]


def _workbook_names(stem: str) -> set[str]:
    sheet = openpyxl.load_workbook(ROOT / "data" / "holdings" / f"{stem}.xlsx", read_only=True).active
    return {row[1] for row in sheet.iter_rows(values_only=True) if isinstance(row[0], int) and isinstance(row[1], str)}


def test_catalog_theme_is_an_exact_catalog_name():
    with CATALOG.open(encoding="utf-8", newline="") as fh:
        names = {row["name"] for row in csv.DictReader(fh)}
    for c in _cases():
        assert c["catalog_theme"] in names, c["catalog_theme"]


def test_index_maps_every_company_to_an_exact_workbook_name():
    books = {"world": _workbook_names("MSCI_World"), "em": _workbook_names("MSCI_EM")}
    for c in _cases():
        listed = set(c["core"]) | set(c["edge"]) | set(c["exclude"]) | set(c["top10"])
        assert set(c["index"]) == listed, c["id"]
        for name, entry in c["index"].items():
            if entry["index"] == "other":
                assert entry["index_name"] is None, (c["id"], name)
            else:
                assert entry["index_name"] in books[entry["index"]], (c["id"], name, entry)
