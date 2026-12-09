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


# --- counted run (run.py) -----------------------------------------------------------------------------------

import run

M2B_PROTOCOL = {"chosen": "g1.5-y1-s1-off-growth", "parameters": {"legal_tokens_sha256": "x"}}
M2_PROTOCOL = {"chosen": "r3.0-s1-n1.00-sic2", "parameters": {}}


def git(repo: Path, *args) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(data, monkeypatch):
    """A git repo holding a committed protocol.json and test_terms.csv; FORESIGHT_M3_DIR points at it."""
    folder = data / "repo"
    folder.mkdir()
    git(folder, "init", "-q")
    git(folder, "config", "user.email", "t@example.test")
    git(folder, "config", "user.name", "t")
    (folder / "test_terms.csv").write_bytes((HERE / "test_terms.csv").read_bytes())
    monkeypatch.setattr(run, "M3_DIR", folder)
    return folder


def commit_protocol(folder: Path, protocol: dict) -> Path:
    path = folder / "protocol.json"
    path.write_text(json.dumps(protocol))
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", "stub")
    return path


def stub_corpus() -> None:
    """Two filers per year 2009-2023, plus "drone delivery" in 6 companies from 2019 on."""
    db = corpus.connect()
    rows = [(f"f{y}-{i}", f"{y}-03-01", str(100 + i), f"Widget sales {y} {i}.") for y in range(2009, 2024)
            for i in range(2)]
    rows += [(f"d{y}-{i}", f"{y}-04-01", str(200 + i), f"Drone delivery {y} {i}.") for y in range(2019, 2024)
             for i in range(6)]
    db.executemany("INSERT INTO documents VALUES (?, '10k_item1', ?, ?, 'Co', 'u', 't', ?)",
                   [(a, b, c, zlib.compress(d.encode())) for a, b, c, d in rows])
    db.execute("CREATE TABLE company_sic (cik TEXT PRIMARY KEY, sic TEXT)")
    db.executemany("INSERT INTO company_sic VALUES (?, '3720')", sorted({(r[2],) for r in rows}))
    db.commit()
    db.close()


def run_lines(path: Path, capsys) -> list[str]:
    run.main(["--protocol", str(path)])
    return capsys.readouterr().out.strip().splitlines()


def runs_logged(folder: Path) -> int:
    log = folder / "test_runs.jsonl"
    return len(log.read_text().splitlines()) if log.exists() else 0


def test_ac8_uncommitted_protocol(repo, capsys):
    path = commit_protocol(repo, M2B_PROTOCOL)
    path.write_text("{}")
    assert exits(lambda: run.main(["--protocol", str(path)]), capsys) == (2, "protocol not committed")
    assert runs_logged(repo) == 0


def test_ac9_three_runs_used(repo, capsys):
    path = commit_protocol(repo, M2B_PROTOCOL)
    line = json.dumps({"run": 1, "protocol_sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    (repo / "test_runs.jsonl").write_text((line + "\n") * 3)
    assert exits(lambda: run.main(["--protocol", str(path)]), capsys) == (2, "3 counted test runs used")


def test_ac10_aborted_run_counts(repo, capsys, monkeypatch):
    stub_corpus()
    path = commit_protocol(repo, M2B_PROTOCOL)

    def crash(first, last):
        raise RuntimeError("replay crashed after the first week")
    monkeypatch.setattr(run.m2_candidates, "run", crash)
    with pytest.raises(RuntimeError):
        run.main(["--protocol", str(path)])
    assert runs_logged(repo) == 1


def test_ac11_lead_in_months():
    themes = [{"theme": "Drones", "first_prospectus": "2021-12-22"}]
    flag = {"as_of": "2021-09-19", "phrase": "drone delivery", "c0": 6, "growth": 2.0, "sic2": 1}
    got = run.metrics([flag], themes, {"Drones": ["drone"]}, lambda f: growth_key(f), {})
    assert (got["themes_hit"], got["leads"]) == (1, {"Drones": 3.1})


def growth_key(f):
    return run.growth.rank_key("growth", f)


def test_ac11b_flag_before_the_test_window():
    themes = [{"theme": "Big data and data centers", "first_prospectus": "2015-05-01"}]
    flag = {"as_of": "2014-06-01", "phrase": "big data", "c0": 6, "growth": 2.0, "sic2": 1}
    got = run.metrics([flag], themes, {"Big data and data centers": ["big data"]}, growth_key, {})
    assert (got["themes_hit"], got["leads"]) == (1, {"Big data and data centers": 11.0})


def test_ac12_unmatched_flag_counts_in_precision():
    themes = [{"theme": "Drones", "first_prospectus": "2021-12-22"}]
    flag = {"as_of": "2016-05-01", "phrase": "cloud computing", "c0": 6, "growth": 2.0, "sic2": 1}
    got = run.metrics([flag], themes, {"Drones": ["drone"]}, growth_key, {})
    assert (got["themes_hit"], got["precision_taken"], got["precision_strict"]) == (0, 1, 0.0)


RESULT_KEYS = ["b1", "leads", "lift_interval", "lift_points", "median_lead_months", "precision_10",
               "precision_hits", "precision_strict", "precision_taken", "recall_3m", "recall_3m_interval",
               "themes_hit"]


@pytest.mark.parametrize("protocol", [M2B_PROTOCOL, M2_PROTOCOL], ids=["m2b", "m2"])
def test_ac12b_ac12c_ac12g_full_run(repo, capsys, protocol):
    stub_corpus()
    lines = run_lines(commit_protocol(repo, protocol), capsys)
    out = corpus.DATA / "m3" / "run-1"
    assert sorted(p.name for p in out.iterdir()) == ["growth.db", "m2.db", "result.json", "result_seam.json"]
    assert json.loads((corpus.DATA / "runs" / "m3-1-chosen" / "run.json").read_text())["setting"] == protocol["chosen"]
    assert [line.split()[0] for line in lines[-5:]] == ["go:"] * 4 + ["run"] and lines[-1] == "run 1 done"
    result = json.loads((out / "result.json").read_text())
    seam = json.loads((out / "result_seam.json").read_text())
    assert sorted(result) == sorted(seam) == RESULT_KEYS
    if protocol is M2B_PROTOCOL:  # "drone delivery" grows from 2019 and hits Drones (2021-12-22)
        assert (result["themes_hit"], result["recall_3m"], seam["recall_3m"]) == (1, 0.033, 0.034)


def test_ac12d_protocol_differs_from_run_1(repo, capsys):
    path = commit_protocol(repo, M2B_PROTOCOL)
    (repo / "test_runs.jsonl").write_text(json.dumps({"run": 1, "protocol_sha256": "x"}) + "\n")
    assert exits(lambda: run.main(["--protocol", str(path)]), capsys) == (2, "protocol differs from run 1")
    assert runs_logged(repo) == 1


def test_ac12e_test_terms_changed(repo, capsys):
    with (repo / "test_terms.csv").open("a") as fh:
        fh.write("Drones,quadcopter\n")
    path = commit_protocol(repo, M2B_PROTOCOL)
    assert exits(lambda: run.main(["--protocol", str(path)]), capsys) == (2, "test terms changed")


def test_ac12f_refuses_8k_until_dropped(repo, capsys):
    stub_corpus()
    db = corpus.connect()
    db.execute("INSERT INTO documents VALUES ('8k:1', '8k_ex99', '2015-02-01', '100', 'Co', 'u', 't', ?)",
               (zlib.compress(b"x"),))
    db.commit()
    db.close()
    path = commit_protocol(repo, M2B_PROTOCOL)
    message = "8-K documents in corpus: run edgar10k.py drop-8k"
    assert exits(lambda: run.main(["--protocol", str(path)]), capsys) == (2, message)
    edgar10k.main(["drop-8k"])
    assert capsys.readouterr().out.strip().splitlines()[-1] == "8k_ex99: 1 deleted"
    assert run_lines(path, capsys)[-1] == "run 1 done"


def test_ac17_no_model_or_arp_modules(repo):
    stub_corpus()
    path = commit_protocol(repo, M2B_PROTOCOL)
    script = f"""
import sys
sys.path[:0] = [{str(HERE)!r}]
import run
run.main(['--protocol', {str(path)!r}])
print(sorted(sys.modules))
"""
    env = {"FORESIGHT_DATA": str(corpus.DATA), "FORESIGHT_M3_DIR": str(repo), "PATH": "/usr/bin:/bin"}
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True, env=env).stdout
    modules = eval(out.strip().splitlines()[-1])
    banned = ("arp", "fastembed", "anthropic", "google.genai", "openai", "psycopg", "sqlalchemy")
    assert not [m for m in modules if any(m == b or m.startswith(b + ".") for b in banned)]


def exits(fn, capsys) -> tuple[int, str]:
    with pytest.raises(SystemExit) as e:
        fn()
    return e.value.code, capsys.readouterr().err.strip()
