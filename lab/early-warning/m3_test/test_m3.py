"""Tests for the M3 acceptance rows (spec lab/early-warning/specs/m3-test.md).

Run: cd lab/early-warning/m3_test && python3 -m pytest test_m3.py -q
Pilot rows (AC-13, AC-14, AC-15, AC-15b) are recorded in README.md; AC-14b runs here when the pilot corpus is
present. The rest use stub folders.
"""

import hashlib
import json
import sqlite3
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "m1_corpus_replay")]

import corpus

import edgar10k

REAL_DATA = corpus.DATA
ITEM1 = "Item 1. Business Acme makes drones. "


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "DATA", tmp_path)
    monkeypatch.setattr(corpus, "EDGAR_BASE", str(tmp_path / "edgar"))
    corpus.connect().close()
    return tmp_path


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def form_idx(rows) -> str:
    head = "Form Type   Company Name                                                  CIK         Date Filed  File Name\n"
    lines = [f"{form:<12}{company:<62}{cik:<12}{filed:<12}{file}" for form, company, cik, filed, file in rows]
    return "Description: stub\n\n" + head + "-" * 120 + "\n" + "\n".join(lines) + "\n"


def zip_entries(data: Path, entries: dict[str, dict]) -> None:
    (data / "sec-bulk").mkdir(exist_ok=True)
    with zipfile.ZipFile(data / "sec-bulk" / "submissions.zip", "w") as zf:
        for name, body in entries.items():
            zf.writestr(name, json.dumps(body))


def acme(data: Path, document: str | None, listed: str = "recent", sic: dict | None = None) -> None:
    """AC-1's stubs: CIK 100 files 10-Ks A1 (2022-03-01) and A2 (2022-11-15); A2's document is `document`."""
    put(data / "edgar" / "edgar" / "full-index" / "2022" / "QTR1" / "form.idx",
        form_idx([("10-K", "ACME", "100", "2022-03-01", "edgar/data/100/0000000100-22-000001.txt")]))
    put(data / "edgar" / "edgar" / "full-index" / "2022" / "QTR4" / "form.idx",
        form_idx([("10-K", "ACME", "100", "2022-11-15", "edgar/data/100/0000000100-22-000002.txt")]))
    table = {"accessionNumber": ["0000000100-22-000002"], "primaryDocument": ["x10k.htm"]}
    main = {"cik": "100", **(sic or {}), "filings": {"recent": table if listed == "recent" else
                                                     {"accessionNumber": [], "primaryDocument": []}}}
    entries = {"CIK0000000100.json": main}
    if listed == "overflow":
        main["filings"]["files"] = [{"name": "CIK0000000100-submissions-001.json"}]
        entries["CIK0000000100-submissions-001.json"] = table
    zip_entries(data, entries)
    if document is not None:
        put(data / "edgar" / "edgar" / "data" / "100" / "000000010022000002" / "x10k.htm", document)


def item(length: int) -> str:
    return ITEM1 + "x" * (length - len(ITEM1))


def ingest(capsys) -> list[str]:
    edgar10k.main(["ingest", "--fiscal", "2021", "--to", "2021"])
    return capsys.readouterr().out.strip().splitlines()


def stored() -> dict[str, tuple]:
    db = corpus.connect()
    got = {d: (p, zlib.decompress(t).decode()) for d, p, t in db.execute("SELECT doc_id, published_at, text FROM documents")}
    db.close()
    return got


def test_ac1_latest_10k_item1(data, capsys):
    acme(data, item(600) + " Item 1A. Risk Factors Bad things.")
    lines = ingest(capsys)
    docs = stored()
    assert list(docs) == ["10k:100:2021"]
    published, text = docs["10k:100:2021"]
    assert (published, len(text), text.startswith(ITEM1.strip())) == ("2022-11-15", 600, True)
    assert lines[0] == "fiscal 2021: 1 filings, 1 new, 0 no primary, 0 missing, 0 empty"


def test_ac2_table_of_contents_is_skipped(data, capsys):
    acme(data, "Item 1. Business 3 Item 1A. Risk Factors 9 " + item(800) + " Item 1A. Risk Factors Bad.")
    ingest(capsys)
    assert len(stored()["10k:100:2021"][1]) == 800


def test_ac3_short_item1_is_empty(data, capsys):
    acme(data, item(300) + " Item 1A. Risk Factors Bad.")
    assert ingest(capsys)[0] == "fiscal 2021: 1 filings, 0 new, 0 no primary, 0 missing, 1 empty"
    assert stored() == {}


def test_ac4_no_primary(data, capsys):
    acme(data, item(600) + " Item 1A. Risk Factors.", listed="none")
    assert ingest(capsys)[0] == "fiscal 2021: 1 filings, 0 new, 1 no primary, 0 missing, 0 empty"
    assert stored() == {}


def test_ac4b_overflow_file(data, capsys):
    acme(data, item(600) + " Item 1A. Risk Factors.", listed="overflow")
    ingest(capsys)
    assert list(stored()) == ["10k:100:2021"]


def test_ac4c_missing_document(data, capsys):
    acme(data, None)
    assert ingest(capsys)[0] == "fiscal 2021: 1 filings, 0 new, 0 no primary, 1 missing, 0 empty"


def test_ac4d_late_reference_without_end(data, capsys):
    acme(data, item(600) + " Item 1A. Risk Factors Bad. More text, see Item 1. Business " + "y" * 5000)
    ingest(capsys)
    assert len(stored()["10k:100:2021"][1]) == 600


def test_ac4e_combined_items_are_empty(data, capsys):
    acme(data, "Items 1 and 2. Business and Properties " + "z" * 900)
    assert ingest(capsys)[0] == "fiscal 2021: 1 filings, 0 new, 0 no primary, 0 missing, 1 empty"


def test_ac5_second_ingest_requests_nothing(data, capsys, monkeypatch):
    acme(data, item(600) + " Item 1A. Risk Factors.")
    ingest(capsys)
    paths = []
    real = corpus.edgar_get
    monkeypatch.setattr(corpus, "edgar_get", lambda path: paths.append(path) or real(path))
    lines = ingest(capsys)
    assert all("/full-index/" in p or "/daily-index/" in p for p in paths)
    assert lines == ["fiscal 2021: 1 filings, 0 new, 0 no primary, 0 missing, 0 empty", "10k_item1: 0 new"]


def test_ac6_sic_for_new_companies(data, capsys):
    zip_entries(data, {"CIK0000000100.json": {"sic": "3711"}, "CIK0000000200.json": {"name": "B"}})
    db = corpus.connect()
    db.executemany("INSERT INTO documents VALUES (?, '10k_item1', '2022-03-01', ?, 'Co', 'u', 't', ?)",
                   [(f"10k:{c}:2021", c, zlib.compress(b"x")) for c in ("100", "200", "300")])
    db.execute("CREATE TABLE company_sic (cik TEXT PRIMARY KEY, sic TEXT)")
    db.execute("INSERT INTO company_sic VALUES ('300', '2834')")
    db.commit()
    db.close()
    edgar10k.main(["sic"])
    assert capsys.readouterr().out.strip().splitlines()[-1] == "sic: 2 added, 1 without code"


def test_drop_8k(data, capsys):
    db = corpus.connect()
    db.execute("INSERT INTO documents VALUES ('8k:1', '8k_ex99', '2015-02-01', '1', 'Co', 'u', 't', ?)",
               (zlib.compress(b"x"),))
    db.commit()
    db.close()
    edgar10k.main(["drop-8k"])
    assert capsys.readouterr().out.strip().splitlines()[-1] == "8k_ex99: 1 deleted"


def test_ac7_test_terms_frozen():
    digest = hashlib.sha256((HERE / "test_terms.csv").read_bytes()).hexdigest()
    assert digest == "09e7633c97b057bbf7a30951c3486a9b47bb43606ddbfc410873ea5d08fee3cf"
    lines = (HERE / "test_terms.csv").read_text().splitlines()[1:]
    assert (len(lines), len({line.split(",")[0] for line in lines})) == (121, 30)


def test_ac16_m3_commits_stay_in_m3():
    out = subprocess.run(["git", "log", "--format=", "--name-only", "--grep", "^M3:"], capture_output=True,
                         text=True, cwd=HERE, check=True).stdout.split()
    assert all(p.startswith("lab/early-warning/m3_test/") or p == "lab/early-warning/specs/m3-test.md" for p in out)


@pytest.mark.skipif(not (REAL_DATA / "corpus.db").exists(), reason="pilot corpus missing")
def test_ac14b_pre_2015_corpus_unchanged():
    db = sqlite3.connect(REAL_DATA / "corpus.db")
    rows = db.execute("SELECT doc_id, published_at FROM documents WHERE published_at < '2015-01-01' ORDER BY doc_id")
    digest = hashlib.sha256("".join(f"{d}\t{p}\n" for d, p in rows).encode()).hexdigest()
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    db.close()
    assert digest == "53b18db10692e061b07d7b2cbeecb6f5fb17e4706364b2f5ddc214779ec2d78d"
    assert tables == ["company_sic", "documents", "fetched_filings", "ingest_skips"]
