"""Tests for the M1 acceptance rows (spec lab/early-warning/specs/m1-corpus-replay.md).

Run: cd lab/early-warning/m1_corpus_replay && python3 -m pytest test_m1.py -q
Rows on the full pilot corpus (AC-2, AC-3, AC-13, AC-22) are recorded in README.md; small-corpus versions of
AC-3, AC-13 and AC-15 run here.
"""

import json
import subprocess
import sys
import zlib
from datetime import date
from pathlib import Path

import pytest

import corpus
import replay
from phrases import phrases

HERE = Path(__file__).parent
WEEK = "2010-03-07"   # Sunday: now window 2009-03-09..2010-03-07, prior 2008-03-10..2009-03-08
NOW_DAY, PRIOR_DAY = "2010-01-10", "2008-06-01"


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "DATA", tmp_path)
    return tmp_path


def add(doc_id: str, published_at: str, cik: str, text: str, source: str = "10k_item1") -> None:
    db = corpus.connect()
    db.execute("INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
               (doc_id, source, published_at, cik, f"Co {cik}", f"https://example.test/{doc_id}", "test",
                zlib.compress(text.encode())))
    db.commit()
    db.close()


def prior_companies(texts: list[str], total: int = 30) -> None:
    """`total` companies in the prior window; the first len(texts) use the given texts, the rest filler."""
    for i in range(total):
        add(f"p{i}", PRIOR_DAY, f"P{i}", texts[i] if i < len(texts) else "Widget sales.")


def now_companies(texts: list[str], day: str = NOW_DAY, prefix: str = "N") -> None:
    for i, text in enumerate(texts):
        add(f"{prefix.lower()}{i}", day, f"{prefix}{i}", text)


def run_week(run_id: str = "t") -> tuple[list[dict], dict]:
    replay.replay(date.fromisoformat(WEEK), date.fromisoformat(WEEK), run_id)
    out = corpus.DATA / "runs" / run_id
    flags = [json.loads(line) for line in (out / "flags.jsonl").open()]
    return flags, json.loads((out / "run.json").read_text())


def lines_for(flags, phrase):
    return [f for f in flags if f["phrase"] == phrase]


def test_ac1_read_stops_at_as_of(data):
    for i, day in enumerate(["2010-03-08", "2010-03-01", "2010-03-07"]):
        add(f"d{i}", day, "1", "text")
    got = [d.published_at for d in corpus.read(date(2010, 3, 7))]
    assert got == ["2010-03-01", "2010-03-07"]


def test_ac3_same_input_same_flags(data):
    prior_companies(["Big data."])
    now_companies(["Big data."] * 6)
    replay.replay(date(2010, 2, 28), date(2010, 3, 14), "a")
    replay.replay(date(2010, 2, 28), date(2010, 3, 14), "b")

    def strip(run_id):
        return [{k: v for k, v in json.loads(line).items() if k != "run_id"}
                for line in (data / "runs" / run_id / "flags.jsonl").open()]

    assert strip("a") == strip("b") and strip("a")


def test_ac4_no_model_or_database_module_loaded(data):
    prior_companies(["Big data."])
    now_companies(["Big data."] * 6)
    code = (f"import sys, json, replay; replay.main(['run', '--from', '{WEEK}', '--to', '{WEEK}', '--run-id', 'm']);"
            " print(json.dumps(sorted(sys.modules)))")
    result = subprocess.run([sys.executable, "-c", code], cwd=HERE, capture_output=True, text=True, check=True,
                            env={"FORESIGHT_DATA": str(data), "PATH": "/usr/bin:/bin"})
    loaded = json.loads(result.stdout.strip().splitlines()[-1])
    banned = ("arp", "fastembed", "anthropic", "google.genai", "openai", "psycopg", "sqlalchemy")
    assert not [m for m in loaded if any(m == b or m.startswith(b + ".") for b in banned)]


def test_ac5_flag_with_counts(data):
    prior_companies(["Big data."])
    now_companies(["Big data."] * 6)
    flags, _ = run_week()
    [flag] = lines_for(flags, "big data")
    assert (flag["now"], flag["prior"], flag["burst"]) == (6, 1, 3.5)


def test_ac6_no_flag_below_burst(data):
    prior_companies(["Big data."] * 5)
    now_companies(["Big data."] * 6)
    flags, _ = run_week()
    assert not lines_for(flags, "big data")


def test_ac7_budget_keeps_the_20_highest(data):
    # phrase i has prior 1 and now 2b-1, so burst b = i + 3 (3.0 .. 27.0)
    words = [f"w{i}x w{i}y" for i in range(25)]
    prior_companies(["\n".join(w + "." for w in words)])
    now_counts = [2 * (i + 3) - 1 for i in range(25)]
    now_companies(["\n".join(w + "." for w, n in zip(words, now_counts) if c < n) for c in range(max(now_counts))])
    flags, _ = run_week()
    assert len(flags) == 20
    assert {f["phrase"] for f in flags} == set(words[5:])


def test_ac8_contained_phrase_is_folded(data):
    prior_companies(["Big data analytics."] + ["Data analytics."] * 9)
    now_companies(["Big data analytics."] * 7 + ["Big data."] * 2)
    flags, run = run_week()
    assert [f["phrase"] for f in flags] == ["big data"]
    assert run["folded"] == 1


def test_ac9_boilerplate_never_flags(data):
    prior_companies(["Smart grid."] * 21, total=100)
    now_companies(["Smart grid."] * 70)
    flags, _ = run_week()
    assert not lines_for(flags, "smart grid")


def test_ac17_twenty_percent_is_not_boilerplate(data):
    prior_companies(["Smart grid."] * 20, total=100)
    now_companies(["Smart grid."] * 70)
    flags, _ = run_week()
    assert len(lines_for(flags, "smart grid")) == 1


def test_ac14_documents_after_as_of_are_not_counted(data):
    prior_companies(["Big data."])
    now_companies(["Big data."] * 6)
    now_companies(["Big data."] * 3, day="2010-03-08", prefix="L")
    flags, _ = run_week()
    assert lines_for(flags, "big data")[0]["now"] == 6


def test_ac25_containment_is_on_whole_tokens(data):
    prior_companies(["Big data.", "Big database."])
    now_companies(["Big data."] * 9 + ["Big database."] * 7)
    flags, run = run_week()
    assert sorted(f["phrase"] for f in flags) == ["big data", "big database"]
    assert run["folded"] == 0


def test_ac13_check_finds_a_leak(data, capsys):
    prior_companies(["Big data."])
    now_companies(["Big data."] * 6)
    run_week("leak")
    assert replay.check("leak") == 0
    path = data / "runs" / "leak" / "flags.jsonl"
    flag = json.loads(path.read_text())
    flag["evidence"][0]["published_at"] = "2010-03-08"
    path.write_text(json.dumps(flag) + "\n")
    capsys.readouterr()
    assert replay.check("leak") == 1
    assert capsys.readouterr().out == "leak: 1\nbudget: 0\n"


def test_ac15_check_finds_a_budget_overrun(data, capsys):
    run = data / "runs" / "b"
    run.mkdir(parents=True)
    run.joinpath("flags.jsonl").write_text("".join(
        json.dumps({"as_of": "2010-03-07", "phrase": f"p{i}", "evidence": []}) + "\n" for i in range(21)))
    assert replay.check("b") == 1
    assert capsys.readouterr().out == "leak: 0\nbudget: 1\n"


@pytest.mark.parametrize("args, message", [
    (["--from", "2014-12-07", "--to", "2015-01-04"], "test window starts 2015-01-01: replay it in M3"),  # AC-10
    (["--from", "2010-03-06", "--to", "2010-03-07"], "2010-03-06 is not a Sunday"),                      # AC-20
])
def test_ac10_ac20_refused_runs(data, capsys, args, message):
    with pytest.raises(SystemExit) as exit_:
        replay.main(["run", *args, "--run-id", "t"])
    assert exit_.value.code == 2
    assert capsys.readouterr().err.strip() == message
    assert not (data / "runs" / "t").exists()


def test_ac21_existing_run_is_refused(data, capsys):
    (data / "runs" / "t").mkdir(parents=True)
    (data / "runs" / "t" / "flags.jsonl").write_text("keep\n")
    with pytest.raises(SystemExit) as exit_:
        replay.main(["run", "--from", WEEK, "--to", WEEK, "--run-id", "t"])
    assert exit_.value.code == 2
    assert capsys.readouterr().err.strip() == "run t exists"
    assert (data / "runs" / "t" / "flags.jsonl").read_text() == "keep\n"


# --- ingest with local stubs ------------------------------------------------------------------------------------

def form_idx(rows: list[tuple[str, str, str, str, str]]) -> str:
    head = "Form Type   Company Name                                                  CIK         Date Filed  File Name\n"
    lines = [f"{form:<12}{company:<62}{cik:<12}{filed:<12}{file}" for form, company, cik, filed, file in rows]
    return "Description: stub\n\n" + head + "-" * 120 + "\n" + "\n".join(lines) + "\n"


@pytest.fixture
def stubs(data, tmp_path, monkeypatch):
    hf, edgar = tmp_path / "hf", tmp_path / "edgar"
    monkeypatch.setattr(corpus, "HF_BASE", str(hf))
    monkeypatch.setattr(corpus, "EDGAR_BASE", str(edgar))

    def put(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def ten_k(year: int, idx: dict[str, list]) -> None:
        put(hf / str(year) / "train.jsonl", "".join(
            json.dumps({"filename": f"{cik}_{year}.htm", "cik": cik, "year": str(year), "section_1": f"Item 1 of {cik}."}) + "\n"
            for cik in ("123", "456")))
        for idx_year, rows in idx.items():
            put(edgar / "edgar" / "full-index" / str(idx_year) / "QTR1" / "form.idx", form_idx(rows))

    return put, ten_k, edgar


def test_ac16_ten_k_dated_by_latest_filing_of_next_year(stubs, capsys):
    _, ten_k, _ = stubs
    ten_k(2004, {
        2004: [("10-K", "ONE", "123", "2004-03-15", "edgar/data/123/a.txt"),
               ("10-K", "TWO", "456", "2004-03-20", "edgar/data/456/b.txt")],
        2005: [("10-K405", "ONE", "123", "2005-03-10", "edgar/data/123/c.txt"),
               ("10-K", "ONE", "123", "2005-06-01", "edgar/data/123/d.txt")],
    })
    corpus.ingest_10k(2004, 2004)
    docs = {d.doc_id: d for d in corpus.read(date(2030, 1, 1))}
    assert list(docs) == ["10k:123:2004"]
    assert docs["10k:123:2004"].published_at == "2005-06-01"
    assert "skipped_no_filing_date 1" in corpus.stats()


def test_ac11_ac12_ingest_is_resumable(stubs, capsys):
    _, ten_k, _ = stubs
    ten_k(2010, {2011: [("10-K405", "ONE", "123", "2011-03-10", "edgar/data/123/c.txt"),
                        ("10-K", "ONE", "123", "2011-06-01", "edgar/data/123/d.txt")]})
    corpus.ingest_10k(2010, 2010)
    assert capsys.readouterr().out.strip().splitlines()[-1] == "10k_item1: 1 new"
    count = len(list(corpus.read(date(2030, 1, 1))))
    corpus.ingest_10k(2010, 2010)
    assert capsys.readouterr().out.strip().splitlines()[-1] == "10k_item1: 0 new"   # AC-11
    assert len(list(corpus.read(date(2030, 1, 1)))) == count == 1                    # AC-12


def test_ac18_eight_k_exhibits(stubs, capsys):
    put, _, edgar = stubs
    acc = "0000000000-15-000001"
    put(edgar / "edgar" / "full-index" / "2015" / "QTR1" / "form.idx",
        form_idx([("8-K", "ONE", "123", "2015-02-02", f"edgar/data/123/{acc}.txt")]))

    def doc(kind, seq, text):
        return f"<DOCUMENT>\n<TYPE>{kind}\n<SEQUENCE>{seq}\n<FILENAME>x\n<TEXT>\n{text}\n</TEXT>\n</DOCUMENT>\n"

    put(edgar / "edgar" / "data" / "123" / f"{acc}.txt", "<SEC-DOCUMENT>\n" + doc("8-K", 1, "Item 7.01") +
        doc("EX-99.1", 2, "<html><body><p>R&amp;D</p><p>growth</p></body></html>") +
        doc("EX-99.2", 3, "Plain   text\nrelease") + doc("EX-10.1", 4, "Contract") + "</SEC-DOCUMENT>\n")
    corpus.ingest_8k("2015Q1")
    docs = {d.doc_id: d for d in corpus.read(date(2030, 1, 1))}
    assert sorted(docs) == [f"8k:{acc}:2", f"8k:{acc}:3"]
    assert {d.published_at for d in docs.values()} == {"2015-02-02"}
    assert docs[f"8k:{acc}:2"].text == "R&D growth"


def test_ac19_stats_lines(data):
    for i, day in enumerate(["2010-02-01", "2010-03-01", "2010-04-01", "2011-02-01", "2011-03-01"]):
        add(f"k{i}", day, str(i), "x")
    add("e0", "2015-02-02", "9", "x", source="8k_ex99")
    assert corpus.stats() == ["10k_item1 2010 3", "10k_item1 2011 2", "8k_ex99 2015 1",
                              "skipped_no_filing_date 0", "skipped_empty 0"]


def test_ac23_changes_only_under_lab_early_warning():
    out = subprocess.run(["git", "diff", "--name-only", "origin/main...HEAD"], cwd=HERE, capture_output=True,
                         text=True, check=True).stdout.split()
    assert out and all(p.startswith("lab/early-warning/") for p in out)


def test_ac24_phrases_respect_segments_and_tokens():
    assert phrases("Big data; database. 5G and covid-19 in 19 sites") == {"big data", "5g and covid-19"}


def test_ac26_non_token_words_end_a_run():
    assert phrases("The company's cloud services & research and development") == {
        "cloud services", "services research", "cloud services research", "research and development"}


def test_ac27_empty_quarter_falls_back_to_daily_indexes(stubs, capsys):
    put, ten_k, edgar = stubs
    ten_k(2011, {2012: []})  # QTR1 form.idx with no rows, like SEC's 2012 Q2-Q4 files
    daily = form_idx([("10-K", "ONE", "123", "20120402", "edgar/data/123/e.txt")])
    put(edgar / "edgar" / "daily-index" / "2012" / "QTR2" / "form.20120402.idx", daily)
    put(edgar / "edgar" / "daily-index" / "2012" / "QTR2" / "index.json",
        json.dumps({"directory": {"item": [{"name": "form.20120402.idx"}, {"name": "master.20120402.idx"}]}}))
    corpus.ingest_10k(2011, 2011)
    assert [(d.doc_id, d.published_at) for d in corpus.read(date(2030, 1, 1))] == [("10k:123:2011", "2012-04-02")]
