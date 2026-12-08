"""Tests for the M2b acceptance rows (spec lab/early-warning/specs/m2b-growth.md).

Run: cd lab/early-warning/m2b_growth && python3 -m pytest test_m2b.py -q
Pilot rows (AC-1, AC-2, AC-3, AC-25) are recorded in README.md; AC-21 and AC-24 also run here when the pilot
outputs are present. The rest use stub corpora and stub candidates.db files.
"""

import hashlib
import json
import sqlite3
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "m1_corpus_replay"), str(HERE.parent / "m2_tuning")]

import corpus
import tune

import growth
import growth_candidates as gc
import term_years

REAL_DATA = corpus.DATA
M2_DIR = HERE.parent / "m2_tuning"
WEEK = "2010-03-07"
DAYS = ["2009-06-01", "2008-06-01", "2007-06-01", "2006-06-01"]  # one day inside w0..w3 of WEEK


@pytest.fixture
def data(tmp_path, monkeypatch):
    m2b = tmp_path / "m2bdir"
    m2b.mkdir()
    monkeypatch.setattr(corpus, "DATA", tmp_path)
    monkeypatch.setattr(gc, "OUT", tmp_path / "m2b" / "candidates.db")
    monkeypatch.setattr(growth, "CANDIDATES", tmp_path / "m2b" / "candidates.db")
    monkeypatch.setattr(growth, "SWEEP", tmp_path / "m2b" / "sweep.csv")
    monkeypatch.setattr(growth, "B1_FLAGS", tmp_path / "runs" / "m2-b1" / "flags.jsonl")
    monkeypatch.setattr(growth, "M2B_DIR", m2b)
    corpus.connect().close()
    return tmp_path


# --- stub builders ------------------------------------------------------------------------------------------

def add_docs(rows) -> None:
    """rows: (doc_id, published_at, cik, text)."""
    db = corpus.connect()
    db.executemany("INSERT INTO documents VALUES (?, '10k_item1', ?, ?, 'Co', ?, 'test', ?)",
                   [(r[0], r[1], r[2], f"https://example.test/{r[0]}", zlib.compress(r[3].encode())) for r in rows])
    db.commit()
    db.close()


def fillers(days=DAYS, per_window: int = 100) -> None:
    """100 companies per window using none of the rows' phrases; every text differs, so none is co-filed."""
    add_docs([(f"f{k}-{i}", day, str(10_000 + 1000 * k + i), f"Widget sales {k} {i}.")
              for k, day in enumerate(days) for i in range(per_window)])


def fill_sic() -> None:
    db = corpus.connect()
    db.execute("CREATE TABLE IF NOT EXISTS company_sic (cik TEXT PRIMARY KEY, sic TEXT)")
    db.executemany("INSERT INTO company_sic VALUES (?, '')", db.execute("SELECT DISTINCT cik FROM documents").fetchall())
    db.commit()
    db.close()


def run_pass(first: str = WEEK, last: str = WEEK) -> None:
    gc.main(["run", "--from", first, "--to", last])


def rows_of(phrase: str) -> list[tuple]:
    db = sqlite3.connect(gc.OUT)
    got = list(db.execute("SELECT as_of, c0, c1, c2, c3 FROM candidates WHERE phrase = ? ORDER BY as_of", (phrase,)))
    db.close()
    return got


def crossings_of(phrase: str) -> list[tuple]:
    db = sqlite3.connect(gc.OUT)
    got = list(db.execute("SELECT as_of, up FROM crossings WHERE phrase = ? ORDER BY as_of", (phrase,)))
    db.close()
    return got


def stub_db(rows, t=(100, 100, 100, 100), as_of: str = WEEK) -> Path:
    """A candidates.db with one week: rows are (phrase, c0, c1, c2, c3, sic2)."""
    gc.OUT.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(gc.OUT)
    db.executescript("CREATE TABLE weeks (as_of TEXT PRIMARY KEY, t0 INTEGER, t1 INTEGER, t2 INTEGER, t3 INTEGER);"
                     "CREATE TABLE candidates (as_of TEXT, phrase TEXT, c0 INTEGER, c1 INTEGER, c2 INTEGER,"
                     " c3 INTEGER, sic2 INTEGER, PRIMARY KEY (as_of, phrase));"
                     "CREATE TABLE crossings (phrase TEXT, as_of TEXT, up INTEGER, PRIMARY KEY (phrase, as_of));")
    db.execute("INSERT INTO weeks VALUES (?, ?, ?, ?, ?)", (as_of, *t))
    db.executemany("INSERT INTO candidates VALUES (?, ?, ?, ?, ?, ?, ?)", [(as_of, *r) for r in rows])
    db.commit()
    db.close()
    return gc.OUT


def phrases_of(flags) -> list[str]:
    return [f["phrase"] for f in flags]


def exits(fn, capsys) -> tuple[int, str]:
    with pytest.raises(SystemExit) as e:
        fn()
    return e.value.code, capsys.readouterr().err.strip()


def wind_corpus() -> None:
    """AC-6: "wind energy" in 9, 6, 4, 3 companies of w0..w3, plus 100 other companies per window."""
    fillers()
    add_docs([(f"w{k}-{i}", day, str(500 + i), f"We sell wind energy {i}.")
              for k, (day, n) in enumerate(zip(DAYS, (9, 6, 4, 3))) for i in range(n)])
    fill_sic()


# --- candidate pass -----------------------------------------------------------------------------------------

def smart_grid_corpus(extra_space: bool) -> None:
    fillers()
    copy = "Smart grid projects."
    add_docs([("s300", "2009-06-01", "300", copy + (" " if extra_space else "")),
              ("s200", "2009-06-01", "200", copy), ("s100", "2009-06-01", "100", copy)])
    add_docs([(f"o{i}", "2009-06-01", str(700 + i), f"Smart grid work {i}.") for i in range(4)])
    fill_sic()


def test_ac4_co_filed_text_counts_once(data):
    smart_grid_corpus(extra_space=False)
    run_pass()
    assert rows_of("smart grid")[0][1] == 5


def test_ac5_different_bytes_count_twice(data):
    smart_grid_corpus(extra_space=True)
    run_pass()
    assert rows_of("smart grid")[0][1] == 6


def test_ac6_four_window_counts(data):
    wind_corpus()
    run_pass()
    assert rows_of("wind energy") == [(WEEK, 9, 6, 4, 3)]


def data_analytics_corpus() -> list[str]:
    """AC-15: 6, 11, 9, 13 of exactly 1,000 w0 filers in four weeks; groups enter and leave in equal numbers."""
    weeks = ["2010-03-07", "2010-03-14", "2010-03-21", "2010-03-28"]
    groups = [  # (published_at, size, users): L1..L3 leave w0 one week apart, E1..E3 enter
        ("2009-03-10", 5, 0), ("2009-03-17", 2, 2), ("2009-03-24", 4, 0),
        ("2010-03-10", 5, 5), ("2010-03-17", 2, 0), ("2010-03-24", 4, 4),
        ("2009-10-01", 989, 4),
    ]
    rows = []
    for g, (day, size, users) in enumerate(groups):
        rows += [(f"d{g}-{i}", day, str(1000 * (g + 1) + i),
                  f"We use data analytics {g} {i}." if i < users else f"Widget sales {g} {i}.") for i in range(size)]
    add_docs(rows)
    fill_sic()
    return weeks


def test_ac15_crossings_up_down_up(data):
    weeks = data_analytics_corpus()
    run_pass(weeks[0], weeks[-1])
    db = sqlite3.connect(gc.OUT)
    assert [r[0] for r in db.execute("SELECT t0 FROM weeks ORDER BY as_of")] == [1000] * 4
    db.close()
    assert crossings_of("data analytics") == [(weeks[1], 1), (weeks[2], 0), (weeks[3], 1)]


def test_ac15b_adopted_in_first_week(data):
    add_docs([(f"d{i}", "2009-10-01", str(100 + i), f"We use data analytics {i}." if i < 12 else f"Widget {i}.")
              for i in range(1000)])
    fill_sic()
    run_pass()
    assert crossings_of("data analytics") == [(WEEK, 1)]


def test_ac18_refuses_test_window(data, capsys):
    fill_sic()
    code, err = exits(lambda: run_pass("2014-12-28", "2015-01-04"), capsys)
    assert (code, err) == (2, "test window starts 2015-01-01: replay it in M3")
    assert not gc.OUT.exists()


def test_ac19_later_documents_never_read(data):
    fillers(["2014-06-01", "2013-06-01", "2012-06-01", "2011-06-01"])
    add_docs([(f"fc{i}", "2015-02-01", str(900 + i), f"Fuel cells {i}.") for i in range(50)])
    fill_sic()
    run_pass("2014-12-28", "2014-12-28")
    db = sqlite3.connect(gc.OUT)
    assert not db.execute("SELECT 1 FROM candidates WHERE phrase LIKE '%fuel cells%'").fetchone()
    assert not db.execute("SELECT 1 FROM crossings WHERE phrase LIKE '%fuel cells%'").fetchone()
    assert db.execute("SELECT t0 FROM weeks").fetchone() == (100,)
    db.close()


def test_ac20c_refuses_existing_candidates(data, capsys):
    wind_corpus()
    gc.OUT.parent.mkdir(parents=True)
    gc.OUT.write_bytes(b"x")
    code, err = exits(run_pass, capsys)
    assert (code, err) == (2, "candidates.db exists")
    assert gc.OUT.read_bytes() == b"x"


def test_refuses_incomplete_sic(data, capsys):
    wind_corpus()
    db = corpus.connect()
    db.execute("DELETE FROM company_sic WHERE cik = '500'")
    db.commit()
    db.close()
    code, err = exits(run_pass, capsys)
    assert (code, err) == (2, "company_sic incomplete: run ../m2_tuning/sic.py fetch")
    assert not gc.OUT.exists()


def test_refuses_weekday(data, capsys):
    assert exits(lambda: run_pass("2010-03-08", WEEK), capsys) == (2, "2010-03-08 is not a Sunday")


# --- flagging -----------------------------------------------------------------------------------------------

def test_ac7_one_year_growth_too_small(data):
    wind_corpus()
    run_pass()
    assert "wind energy" not in phrases_of(growth.flag(gc.OUT, "g1.5-y1-s1-off-growth"))


def test_ac8_two_and_three_year_growth(data):
    wind_corpus()
    run_pass()

    def wind(setting):
        return [f["growth"] for f in growth.flag(gc.OUT, setting) if f["phrase"] == "wind energy"]
    assert wind("g1.5-y2-s1-off-growth") == [1.9083]
    assert wind("g2.0-y2-s1-off-growth") == []
    assert wind("g2.0-y3-s1-off-growth") == [2.3624]


def test_ac9_not_steady(data):
    db = stub_db([("solar modules", 9, 6, 7, 3, 5)])
    assert growth.flag(db, "g1.5-y3-s1-off-growth") == []


def test_ac10_stoplist(data):
    db = stub_db([("sarbanes-oxley compliance", 9, 4, 2, 1, 5), ("cloud services", 9, 4, 2, 1, 5)])
    assert sorted(phrases_of(growth.flag(db, "g1.5-y1-s1-off-growth"))) == ["cloud services",
                                                                          "sarbanes-oxley compliance"]
    assert phrases_of(growth.flag(db, "g1.5-y1-s1-on-growth")) == ["cloud services"]


def test_ac11_rank_orders(data):
    db = stub_db([("aa bb", 8, 2, 1, 0, 2), ("bb cc", 9, 4, 2, 1, 9), ("cc dd", 9, 3, 2, 1, 9)])
    assert phrases_of(growth.flag(db, "g1.5-y1-s1-off-growth")) == ["aa bb", "cc dd", "bb cc"]
    assert phrases_of(growth.flag(db, "g1.5-y1-s1-off-sic2")) == ["cc dd", "bb cc", "aa bb"]


def test_ac11b_min_sic2(data):
    db = stub_db([("dd ee", 9, 4, 2, 1, 4), ("ee ff", 9, 4, 2, 1, 5)])
    assert phrases_of(growth.flag(db, "g1.5-y1-s5-off-growth")) == ["ee ff"]


def test_min_sic2_one_keeps_rows_without_industry(data):
    db = stub_db([("ee ff", 9, 4, 2, 1, 0)])
    assert phrases_of(growth.flag(db, "g1.5-y1-s1-off-growth")) == ["ee ff"]


# --- metrics and choosing -----------------------------------------------------------------------------------

THEMES = [{"theme": "Smart grid", "first_prospectus": "2014-06-01"}]
TERMS = {"Smart grid": ["smart meters"]}
FLAG = {"as_of": "2008-03-02", "week": "2008-W09", "phrase": "smart meters", "c0": 9, "c1": 4, "c2": 2, "c3": 1,
        "growth": 2.0, "sic2": 5}


def precision_hits(crossings) -> int:
    return growth.metrics([FLAG], THEMES, TERMS, "g1.5-y1-s1-off-growth", crossings)["precision_hits"]


def test_ac12_adopted_within_36_months():
    assert precision_hits({"smart meters": [("2010-06-06", 1)]}) == 1


def test_ac13_adopted_too_late():
    assert precision_hits({"smart meters": [("2011-03-06", 1)]}) == 0


def test_ac14_already_adopted():
    assert precision_hits({"smart meters": [("2007-09-02", 1), ("2010-06-06", 1)]}) == 0


def test_ac15c_precision_strict():
    def strict(launch):
        themes = [{"theme": "Smart grid", "first_prospectus": launch}]
        return growth.metrics([FLAG], themes, TERMS, "g1.5-y1-s1-off-growth", {})["precision_strict"]
    assert strict("2010-09-01") == 1.0   # 913 days after 2008-03-02
    assert strict("2011-03-06") == 0.0   # 1,099 days


def grid_rows(values: dict[int, tuple]) -> list[dict]:
    """values: 1-based grid place -> (recall, lead, precision); other rows recall 0.000, rest empty."""
    return [{"setting": s, "recall_3m": values.get(i + 1, ("0.000", "", ""))[0],
             "median_lead_months": values.get(i + 1, ("0.000", "", ""))[1],
             "precision_10": values.get(i + 1, ("0.000", "", ""))[2]} for i, s in enumerate(growth.GRID_IDS)]


def test_grid_places():
    assert len(growth.GRID_IDS) == 48
    assert (growth.GRID_IDS[0], growth.GRID_IDS[2], growth.GRID_IDS[6], growth.GRID_IDS[8], growth.GRID_IDS[11]) == (
        "g2.0-y1-s1-off-growth", "g2.0-y1-s1-on-growth", "g2.0-y1-s5-on-growth", "g2.0-y2-s1-off-growth",
        "g2.0-y2-s1-on-sic2")


def test_ac16_choose_needs_precision():
    rows = grid_rows({3: ("0.538", "20.0", "0.250"), 7: ("0.462", "20.0", "0.310"), 9: ("0.385", "20.0", "0.400")})
    assert growth.choose(rows) == "g2.0-y1-s5-on-growth"


def test_ac17_choose_without_precision():
    rows = grid_rows({4: ("0.231", "15.0", "0.100"), 12: ("0.231", "15.0", "0.200")})
    assert growth.choose(rows) == "g2.0-y2-s1-on-sic2"


# --- sweep refusals -----------------------------------------------------------------------------------------

def test_ac20_refuses_existing_protocol(data, capsys):
    (growth.M2B_DIR / "protocol.json").write_text("{}")
    code, err = exits(lambda: growth.main(["sweep"]), capsys)
    assert (code, err) == (2, "protocol.json exists")
    assert (growth.M2B_DIR / "protocol.json").read_text() == "{}"


def test_ac20b_refuses_missing_b1(data, capsys):
    code, err = exits(lambda: growth.main(["sweep"]), capsys)
    assert (code, err) == (2, "run m2-b1 missing")
    assert not (growth.M2B_DIR / "protocol.json").exists()


# --- term years ---------------------------------------------------------------------------------------------

def test_ac26_term_years(data, monkeypatch):
    themes = data / "themes.csv"
    themes.write_text("theme,first_prospectus,first_fund,first_tickers,funds\n"
                      "Wind energy,2008-05-01,F,T,1\nUranium and nuclear,2010-02-01,G,U,1\n")
    (data / "m2dir").mkdir()
    (data / "m2dir" / "theme_terms.csv").write_text("theme,term\nWind energy,wind turbine\nUranium and nuclear,nuclear\n")
    monkeypatch.setattr(tune, "THEMES", themes)
    monkeypatch.setattr(tune, "M2_DIR", data / "m2dir")
    add_docs([("a100", "2005-04-01", "100", "Our wind turbine plant."), ("a101", "2005-04-01", "101",
              "Our wind turbine plant."), ("b", "2005-05-01", "200", "A wind turbine order."),
              ("c", "2005-06-01", "300", "Wind turbine blades."), ("d", "2006-03-01", "400", "Wind turbine sales."),
              ("e", "2005-07-01", "500", "We run non-nuclear plants.")])
    lines = [line.split("\t") for line in term_years.table()]
    header = lines[0]
    by_theme = {row[0]: dict(zip(header[1:], row[1:])) for row in lines[1:]}
    assert (by_theme["Wind energy"]["2005"], by_theme["Wind energy"]["2006"]) == ("3", "1")
    assert by_theme["Uranium and nuclear"]["2005"] == "0"


# --- isolation and pilot ------------------------------------------------------------------------------------

def test_ac22_no_model_or_arp_modules(tmp_path):
    m2dir, m2bdir = tmp_path / "m2dir", tmp_path / "m2bdir"
    m2dir.mkdir()
    m2bdir.mkdir()
    for name in ("protocol.json", "theme_terms.csv"):
        (m2dir / name).write_bytes((M2_DIR / name).read_bytes())
    (tmp_path / "runs" / "m2-b1").mkdir(parents=True)
    (tmp_path / "runs" / "m2-b1" / "flags.jsonl").write_text(json.dumps(
        {"as_of": "2008-03-02", "week": "2008-W09", "phrase": "smart grid", "now": 6, "prior": 0}) + "\n")
    script = f"""
import sys, zlib
sys.path[:0] = [{str(HERE)!r}, {str(HERE.parent / 'm1_corpus_replay')!r}]
import corpus
db = corpus.connect()
days = {DAYS!r}
rows = [(f'f{{k}}-{{i}}', day, str(10000 + 1000 * k + i), f'Widget sales {{k}} {{i}}.')
        for k, day in enumerate(days) for i in range(100)]
rows += [(f'w{{k}}-{{i}}', day, str(500 + i), f'We sell wind energy {{i}}.')
         for k, (day, n) in enumerate(zip(days, (9, 6, 4, 3))) for i in range(n)]
db.executemany("INSERT INTO documents VALUES (?, '10k_item1', ?, ?, 'Co', 'u', 't', ?)",
               [(a, b, c, zlib.compress(d.encode())) for a, b, c, d in rows])
db.execute("CREATE TABLE company_sic (cik TEXT PRIMARY KEY, sic TEXT)")
db.executemany("INSERT INTO company_sic VALUES (?, '4911')", sorted({{(r[2],) for r in rows}}))
db.commit()
import growth_candidates, growth
growth_candidates.main(['run', '--from', '2010-03-07', '--to', '2010-03-07'])
growth.main(['sweep'])
print(sorted(sys.modules))
"""
    env = {"FORESIGHT_DATA": str(tmp_path), "FORESIGHT_M2_DIR": str(m2dir), "FORESIGHT_M2B_DIR": str(m2bdir),
           "PATH": "/usr/bin:/bin"}
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True, env=env).stdout
    modules = eval(out.strip().splitlines()[-1])
    banned = ("arp", "fastembed", "anthropic", "google.genai", "openai", "psycopg", "sqlalchemy")
    assert not [m for m in modules if any(m == b or m.startswith(b + ".") for b in banned)]
    protocol = json.loads((m2bdir / "protocol.json").read_text())
    assert sorted(protocol) == ["b1", "chosen", "commit", "counted_test_runs_allowed", "go_threshold", "grid",
                                "m2_chosen", "parameters", "terms_sha256", "themes_sha256", "tuning"]
    assert "precision_strict" in protocol["m2_chosen"] and "precision_10" not in protocol["m2_chosen"]


def test_ac23_diff_stays_in_lab_and_off_earlier_milestones():
    # the branch's own commits since 60bdfb4; merges of arp-lab main (lab CI fixes) are not part of M2b
    out = subprocess.run(["git", "log", "--first-parent", "--no-merges", "--format=", "--name-only", "60bdfb4..HEAD"],
                         capture_output=True, text=True, cwd=HERE, check=True).stdout.split()
    assert all(p.startswith("lab/early-warning/") for p in out)
    assert not [p for p in out if p.startswith(("lab/early-warning/m0_ground_truth/",
                                                "lab/early-warning/m1_corpus_replay/", "lab/early-warning/m2_tuning/"))]


@pytest.mark.skipif(not (HERE / "protocol.json").exists(), reason="pilot sweep not run")
def test_ac21_protocol_keys():
    protocol = json.loads((HERE / "protocol.json").read_text())
    round1 = json.loads((M2_DIR / "protocol.json").read_text())
    assert sorted(protocol) == ["b1", "chosen", "commit", "counted_test_runs_allowed", "go_threshold", "grid",
                                "m2_chosen", "parameters", "terms_sha256", "themes_sha256", "tuning"]
    assert (protocol["terms_sha256"], protocol["themes_sha256"]) == (round1["terms_sha256"], round1["themes_sha256"])
    assert protocol["parameters"]["legal_tokens_sha256"] == hashlib.sha256(
        (HERE / "legal_tokens.txt").read_bytes()).hexdigest()


@pytest.mark.skipif(not (REAL_DATA / "corpus.db").exists(), reason="pilot corpus missing")
def test_ac24_pre_2015_corpus_unchanged():
    db = sqlite3.connect(REAL_DATA / "corpus.db")
    rows = db.execute("SELECT doc_id, published_at FROM documents WHERE published_at < '2015-01-01' ORDER BY doc_id")
    digest = hashlib.sha256("".join(f"{d}\t{p}\n" for d, p in rows).encode()).hexdigest()
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    db.close()
    assert digest == "53b18db10692e061b07d7b2cbeecb6f5fb17e4706364b2f5ddc214779ec2d78d"
    assert tables == ["company_sic", "documents", "fetched_filings", "ingest_skips"]
