"""Tests for the M2 acceptance rows (spec lab/early-warning/specs/m2-tuning.md).

Run: cd lab/early-warning/m2_tuning && python3 -m pytest test_m2.py -q
Rows on the full pilot corpus (AC-1, AC-2, AC-3, AC-19, AC-20, AC-24, AC-25, AC-28) are recorded in README.md;
AC-1 also runs here when the pilot data is present. The rest use stub corpora and stub candidates.db files.
"""

import csv
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import zlib
from datetime import date
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m1_corpus_replay"))
sys.path.insert(0, str(HERE))

import corpus
import replay

import candidates
import sic
import tune

REAL_DATA = corpus.DATA
REAL_THEMES = tune.THEMES
WEEK = "2010-03-07"   # Sunday: now window 2009-03-09..2010-03-07, prior 2008-03-10..2009-03-08
NOW_DAY, PRIOR_DAY = "2010-01-10", "2008-06-01"


@pytest.fixture
def data(tmp_path, monkeypatch):
    m2 = tmp_path / "m2dir"
    m2.mkdir()
    shutil.copy(HERE / "theme_terms.csv", m2 / "theme_terms.csv")
    monkeypatch.setattr(corpus, "DATA", tmp_path)
    monkeypatch.setattr(candidates, "OUT", tmp_path / "m2" / "candidates.db")
    monkeypatch.setattr(tune, "CANDIDATES", tmp_path / "m2" / "candidates.db")
    monkeypatch.setattr(tune, "SWEEP", tmp_path / "m2" / "sweep.csv")
    monkeypatch.setattr(tune, "M2_DIR", m2)
    corpus.connect().close()
    return tmp_path


# --- stub builders ------------------------------------------------------------------------------------------

def add_docs(rows) -> None:
    """rows: (doc_id, published_at, cik, text[, source])."""
    db = corpus.connect()
    db.executemany("INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   [(r[0], r[4] if len(r) > 4 else "10k_item1", r[1], r[2], f"Co {r[2]}",
                     f"https://example.test/{r[0]}", "test", zlib.compress(r[3].encode())) for r in rows])
    db.commit()
    db.close()


def stub_corpus(now_texts: list[str], prior_texts: list[str] = (), fillers: int = 1000) -> None:
    """The acceptance default: 30 prior companies, the named now documents plus `fillers` other companies."""
    add_docs([(f"p{i}", PRIOR_DAY, f"P{i}", prior_texts[i] if i < len(prior_texts) else "Widget sales.")
              for i in range(30)])
    add_docs([(f"n{i}", NOW_DAY, f"N{i}", t) for i, t in enumerate(now_texts)])
    add_docs([(f"f{i}", NOW_DAY, f"F{i}", "Widget sales.") for i in range(fillers)])


def fill_sic(codes: dict[str, str] | None = None, skip: str | None = None) -> None:
    db = corpus.connect()
    db.execute("CREATE TABLE IF NOT EXISTS company_sic (cik TEXT PRIMARY KEY, sic TEXT)")
    ciks = [r[0] for r in db.execute("SELECT DISTINCT cik FROM documents")]
    db.executemany("INSERT INTO company_sic VALUES (?, ?)",
                   [(c, (codes or {}).get(c, "")) for c in ciks if c != skip])
    db.commit()
    db.close()


def candidate_rows(as_of: str = WEEK) -> dict[str, tuple]:
    db = sqlite3.connect(candidates.OUT)
    got = {r[0]: r[1:] for r in db.execute("SELECT phrase, now, prior, sic2 FROM candidates WHERE as_of = ?", (as_of,))}
    db.close()
    return got


def stub_db(rows, now_total: int = 1000, weeks=None) -> Path:
    """A candidates.db with (as_of, phrase, now, prior, sic2) rows; one weeks row per distinct as_of."""
    path = candidates.OUT
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript("CREATE TABLE weeks (as_of TEXT PRIMARY KEY, now_total INTEGER, prior_total INTEGER);"
                     "CREATE TABLE candidates (as_of TEXT, phrase TEXT, now INTEGER, prior INTEGER, sic2 INTEGER,"
                     " PRIMARY KEY (as_of, phrase));")
    db.executemany("INSERT INTO weeks VALUES (?, ?, 30)", [(w, now_total) for w in sorted(weeks or {r[0] for r in rows})])
    db.executemany("INSERT INTO candidates VALUES (?, ?, ?, ?, ?)", rows)
    db.commit()
    db.close()
    return path


def sweep_rows() -> list[dict]:
    with tune.SWEEP.open(newline="") as fh:
        return list(csv.DictReader(fh))


def row_of(setting: str) -> dict:
    return next(r for r in sweep_rows() if r["setting"] == setting)


def run_sweep(capsys) -> str:
    tune.main(["sweep"])
    return capsys.readouterr().out.strip().splitlines()[-1]


def exits(fn, capsys) -> tuple[int, str]:
    with pytest.raises(SystemExit) as e:
        fn()
    return e.value.code, capsys.readouterr().err.strip()


EARLY = "2006-01-08"  # before every tuning theme's first prospectus


def burst7(phrase: str, as_of: str = EARLY) -> tuple:
    return (as_of, phrase, 6, 0, 5)   # burst 7.0, 6 of 1,000 companies, 5 industries


def burst2(phrase: str, as_of: str = EARLY) -> tuple:
    return (as_of, phrase, 6, 2, 5)   # burst 7/3 = 2.33: only rising_at 2.0 keeps it


THIRTEEN = ["luxury goods", "crop yields", "uranium mining", "solar panels", "wind turbines", "smart grid",
            "rare earth", "lithium batteries", "cloud computing", "social media", "industrial robots",
            "cyber attacks", "climate change"]


# --- pilot --------------------------------------------------------------------------------------------------

@pytest.mark.skipif(not (REAL_DATA / "runs" / "m2-b1" / "flags.jsonl").exists(), reason="pilot sweep not run")
def test_ac1_b1_reproduces_m1_pilot():
    def strip(run_id):
        return [{k: v for k, v in json.loads(line).items() if k != "run_id"}
                for line in (REAL_DATA / "runs" / run_id / "flags.jsonl").open()]
    assert strip("m2-b1") == strip("pilot-1")


# --- candidate pass -----------------------------------------------------------------------------------------

def run_candidates(first: str = WEEK, last: str = WEEK) -> None:
    candidates.main(["run", "--from", first, "--to", last])


def test_ac5_refuses_test_window(data, capsys):
    fill_sic()
    code, err = exits(lambda: run_candidates("2014-12-07", "2015-01-04"), capsys)
    assert (code, err) == (2, "test window starts 2015-01-01: replay it in M3")
    assert not candidates.OUT.exists()


def test_ac6_candidate_rows(data):
    stub_corpus(["Smart grid."] * 8 + ["Grid modernization."] * 6, ["Smart grid."] * 2 + ["Grid modernization."] * 2)
    fill_sic()
    run_candidates()
    rows = candidate_rows()
    assert rows["smart grid"][:2] == (8, 2) and rows["grid modernization"][:2] == (6, 2)


def test_ac7_below_candidate_burst(data):
    stub_corpus(["Smart grid."] * 8 + ["Energy storage."] * 6, ["Smart grid."] * 2 + ["Energy storage."] * 3)
    fill_sic()
    run_candidates()
    assert "energy storage" not in candidate_rows()


def test_ac9_sic2_counts_industries(data):
    stub_corpus(["Smart grid."] * 5)
    fill_sic({"N0": "4911", "N1": "4931", "N2": "3825"})
    run_candidates()
    assert candidate_rows()["smart grid"] == (5, 0, 2)


def test_ac33_refuses_incomplete_sic(data, capsys):
    stub_corpus(["Smart grid."] * 8, ["Smart grid."] * 2, fillers=0)
    fill_sic(skip="N3")
    code, err = exits(run_candidates, capsys)
    assert (code, err) == (2, "company_sic incomplete: run sic.py fetch")
    assert not candidates.OUT.exists()


# --- flagging -----------------------------------------------------------------------------------------------

def phrases_of(flags) -> list[str]:
    return [f["phrase"] for f in flags]


def test_ac8_min_sic2_one_keeps_rows_without_industry(data):
    db = stub_db([(WEEK, "smart grid", 6, 0, 0)])
    assert len(tune.flag(db, "r3.0-s1-n1.00-burst")) == 1
    assert tune.flag(db, "r3.0-s3-n1.00-burst") == []


def test_ac10_max_now_share(data):
    db = stub_db([(WEEK, "smart grid", 15, 0, 1), (WEEK, "cloud computing", 25, 0, 1)])
    assert phrases_of(tune.flag(db, "r3.0-s1-n0.02-burst")) == ["smart grid"]


def test_ac11_rank_orders(data):
    db = stub_db([(WEEK, "alpha one", 9, 0, 2), (WEEK, "beta two", 6, 0, 6), (WEEK, "gamma three", 7, 0, 6)])
    assert phrases_of(tune.flag(db, "r3.0-s1-n1.00-burst")) == ["alpha one", "gamma three", "beta two"]
    assert phrases_of(tune.flag(db, "r3.0-s1-n1.00-sic2")) == ["gamma three", "beta two", "alpha one"]


def test_flag_folds_and_budget_like_m1(data):
    rows = [(WEEK, "big data", 9, 1, 1), (WEEK, "big data analytics", 8, 1, 1)]
    rows += [(WEEK, f"phrase{i} word{i}", 6, 0, 1) for i in range(25)]
    flags = tune.flag(stub_db(rows), "r3.0-s1-n1.00-burst")
    assert "big data analytics" not in phrases_of(flags) and len(flags) == 20


# --- matching and metrics -----------------------------------------------------------------------------------

def test_ac12_matching_by_tokens():
    terms = {"Wind energy": ["wind energy"]}
    assert tune.matches("wind energy projects", terms) == {"Wind energy"}
    assert tune.matches("wind down", terms) == set()
    assert tune.matches("energy wind", terms) == set()


def flag_at(phrase: str, as_of: str, now: int = 6) -> dict:
    return {"as_of": as_of, "phrase": phrase, "now": now, "prior": 0, "sic2": 1}


def test_ac13_recall_needs_91_days():
    themes = [{"theme": "Smart grid", "first_prospectus": "2009-08-25"}]
    terms = {"Smart grid": ["smart grid"]}
    hit = tune.metrics([flag_at("smart grid", "2009-05-24")], themes, terms, tune.B1)
    assert hit["themes_hit"] == 1 and hit["leads"] == {"Smart grid": 3.1}
    assert tune.metrics([flag_at("smart grid", "2009-05-31")], themes, terms, tune.B1)["themes_hit"] == 0


def test_ac14_precision_top_ten():
    themes = [{"theme": "T1", "first_prospectus": "2010-10-06"}, {"theme": "T2", "first_prospectus": "2007-05-17"},
              {"theme": "T3", "first_prospectus": "2009-04-06"}]
    terms = {"T1": ["alpha"], "T2": ["beta"], "T3": ["gamma"]}
    names = ["alpha one", "beta two"] + [f"delta{i} x" for i in range(8)] + ["gamma one", "gamma two"]
    flags = [flag_at(p, "2008-04-06", now=30 - i) for i, p in enumerate(names)]   # rank = list order
    m = tune.metrics(flags, themes, terms, tune.B1)
    assert (m["precision_hits"], m["precision_taken"]) == (1, 10)


def test_ac17_choose_tie_breaks():
    rows = [{"setting": s, "recall_3m": "0.100", "median_lead_months": "", "precision_10": ""}
            for s in tune.GRID_IDS]
    rows[1].update(recall_3m="0.500", median_lead_months="8.0", precision_10="0.100")
    rows[29].update(recall_3m="0.500", median_lead_months="8.0", precision_10="0.200")
    assert tune.choose(rows) == tune.GRID_IDS[29]


def test_ac30_go_lines():
    protocol = {"tuning": {"recall_3m": 0.538, "median_lead_months": 5.9, "precision_10": None, "lift_points": 10.0}}
    assert tune.go_lines(protocol) == ["go: yes recall_3m 0.538 >= 0.5", "go: no median_lead_months 5.9 >= 6.0",
                                       "go: no precision_10 null >= 0.3", "go: yes lift_points 10.0 >= 10.0"]


# --- sweep --------------------------------------------------------------------------------------------------

def test_ac4_test_window_rows_change_nothing(data, capsys, tmp_path, monkeypatch):
    stub_db([(WEEK, "cloud computing", 6, 0, 5)])
    run_sweep(capsys)
    first = tune.SWEEP.read_bytes()
    lines = REAL_THEMES.read_bytes().decode().splitlines()
    copy = [lines[0]] + [ln for ln in lines[1:] if ln and ln.split(",")[1] < "2015-01-01"]
    copy.append("Cloud computing,2016-01-01,X,X,1")
    (tmp_path / "themes.csv").write_text("\r\n".join(copy) + "\r\n")
    monkeypatch.setattr(tune, "THEMES", tmp_path / "themes.csv")
    (tune.M2_DIR / "protocol.json").unlink()
    shutil.rmtree(data / "runs")
    run_sweep(capsys)
    assert tune.SWEEP.read_bytes() == first
    assert row_of(tune.B1)["themes_hit"] == "1"


def test_ac3_two_sweeps_identical(data, capsys):
    stub_db([burst7(p) for p in THIRTEEN[:4]] + [burst2(p) for p in THIRTEEN[4:8]])
    run_sweep(capsys)
    first_csv, first_protocol = tune.SWEEP.read_bytes(), json.loads((tune.M2_DIR / "protocol.json").read_text())
    (tune.M2_DIR / "protocol.json").unlink()
    shutil.rmtree(data / "runs")
    run_sweep(capsys)
    second_protocol = json.loads((tune.M2_DIR / "protocol.json").read_text())
    assert tune.SWEEP.read_bytes() == first_csv
    assert {k: v for k, v in first_protocol.items() if k != "commit"} == \
           {k: v for k, v in second_protocol.items() if k != "commit"}


def test_ac15_precision_empty_without_quarters(data, capsys):
    stub_db([burst7("solar panels", "2012-01-08")])
    run_sweep(capsys)
    assert {r["precision_10"] for r in sweep_rows()} == {""}


def test_ac16_lift(data, capsys):
    stub_db([burst7("solar panels"), burst7("wind turbines")]
            + [burst2(p) for p in ("smart grid", "cloud computing", "social media")])
    run_sweep(capsys)
    assert row_of(tune.B1)["themes_hit"] == "2"
    assert row_of("r2.0-s3-n0.02-sic2")["themes_hit"] == "5"
    assert row_of("r2.0-s3-n0.02-sic2")["lift_points"] == "23.1"


def test_ac31_lift_rounds_unrounded_recalls(data, capsys):
    stub_db([burst7("solar panels")] + [burst2(p) for p in ("wind turbines", "smart grid", "cloud computing",
                                                             "social media", "lithium batteries", "cyber attacks")])
    chosen = run_sweep(capsys).split(": ")[1]
    assert row_of(chosen)["themes_hit"] == "7" and row_of(chosen)["lift_points"] == "46.2"


def test_ac20_last_line_is_choose(data, capsys):
    stub_db([burst7("solar panels")] + [burst2("wind turbines")])
    assert run_sweep(capsys) == f"chosen: {tune.choose(sweep_rows())}"


def test_ac19_protocol_shape(data, capsys):
    stub_db([burst7("solar panels")])
    run_sweep(capsys)
    protocol = json.loads((tune.M2_DIR / "protocol.json").read_text())
    assert sorted(protocol) == ["b1", "chosen", "commit", "counted_test_runs_allowed", "go_threshold", "grid",
                                "parameters", "terms_sha256", "themes_sha256", "tuning"]
    assert protocol["grid"] == tune.GRID_IDS and len(tune.GRID_IDS) == 36
    assert tune.GRID_IDS[:3] == ["r3.0-s1-n1.00-burst", "r3.0-s1-n1.00-sic2", "r3.0-s1-n0.02-burst"]
    assert tune.GRID_IDS[-1] == "r2.0-s5-n0.01-sic2"
    assert protocol["terms_sha256"] == hashlib.sha256((tune.M2_DIR / "theme_terms.csv").read_bytes()).hexdigest()
    lines = REAL_THEMES.read_bytes().decode().split("\r\n")
    tuning = [ln for ln in lines[1:] if ln and "2007-01-01" <= ln.split(",")[1] < "2015-01-01"]
    assert len(tuning) == 13
    assert protocol["themes_sha256"] == hashlib.sha256("\n".join([lines[0], *tuning]).encode()).hexdigest()


def test_ac21_all_hit_intervals(data, capsys):
    stub_db([burst7(p) for p in THIRTEEN])
    run_sweep(capsys)
    protocol = json.loads((tune.M2_DIR / "protocol.json").read_text())
    assert {r["themes_hit"] for r in sweep_rows()} == {"13"}
    assert protocol["tuning"]["recall_3m_interval"] == [1.0, 1.0]
    assert protocol["tuning"]["lift_interval"] == [0.0, 0.0]


def test_ac32_bootstrap_interval(data, capsys, tmp_path, monkeypatch):
    lines = REAL_THEMES.read_bytes().decode().splitlines()
    keep = [ln for ln in lines[1:] if ln.split(",")[0] in ("Solar energy", "Wind energy", "Smart grid and electrification")]
    (tmp_path / "themes.csv").write_text("\n".join([lines[0], *keep]) + "\n")
    monkeypatch.setattr(tune, "THEMES", tmp_path / "themes.csv")
    stub_db([burst7("solar panels"), burst2("wind turbines"), burst2("smart grid")])
    run_sweep(capsys)
    protocol = json.loads((tune.M2_DIR / "protocol.json").read_text())
    assert protocol["tuning"]["recall_3m_interval"] == [1.0, 1.0]
    assert protocol["tuning"]["lift_interval"] == [33.3, 100.0]


def test_ac29_already_on_market_never_hits(data, capsys):
    stub_db([("2006-03-05", "clean energy", 6, 0, 5)])
    run_sweep(capsys)
    b1 = row_of(tune.B1)
    assert (b1["themes_hit"], b1["precision_hits"], b1["precision_taken"]) == ("0", "0", "1")


def test_ac26_refuses_existing_run(data, capsys):
    stub_db([burst7("solar panels")])
    (data / "runs" / "m2-b1").mkdir(parents=True)
    code, err = exits(lambda: tune.main(["sweep"]), capsys)
    assert (code, err) == (2, "run m2-b1 exists")
    assert not (tune.M2_DIR / "protocol.json").exists() and not tune.SWEEP.exists()


def test_ac27_refuses_existing_protocol(data, capsys):
    (tune.M2_DIR / "protocol.json").write_text("{}")
    code, err = exits(lambda: tune.main(["sweep"]), capsys)
    assert (code, err) == (2, "protocol.json exists")
    assert (tune.M2_DIR / "protocol.json").read_text() == "{}"


def test_evidence_and_check(data, capsys):
    """Sweep runs carry M1 evidence (documents up to as_of only), so replay.py check passes on them."""
    add_docs([(f"n{i}", "2005-06-01", f"N{i}", "We build solar panels.") for i in range(6)]
             + [("late", "2006-02-01", "N9", "Solar panels again.")])
    stub_db([burst7("solar panels")])
    run_sweep(capsys)
    flags = [json.loads(line) for line in (data / "runs" / "m2-b1" / "flags.jsonl").open()]
    assert [e["doc_id"] for e in flags[0]["evidence"]] == ["n0", "n1", "n2"]
    assert flags[0]["evidence"][0]["sentence"] == "We build solar panels."
    assert replay.check("m2-b1") == 0


# --- SIC codes ----------------------------------------------------------------------------------------------

@pytest.fixture
def submissions(data, tmp_path, monkeypatch):
    folder = tmp_path / "sec" / "submissions"
    folder.mkdir(parents=True)
    for cik, code in (("320193", "3571"), ("100", "100"), ("555", "1311"), ("777", "1311")):
        (folder / f"CIK{int(cik):010d}.json").write_text(json.dumps({"sic": code}))
    monkeypatch.setattr(sic, "SEC_DATA_BASE", str(tmp_path / "sec"))
    add_docs([("a", "2010-03-01", "320193", "x"), ("b", "2010-03-01", "100", "x"), ("c", "2010-03-01", "999", "x"),
              ("d", "2015-03-02", "555", "x"), ("e", "2015-02-02", "777", "x", "8k_ex99")])


def fetch_last_line(capsys) -> str:
    sic.main(["fetch"])
    return capsys.readouterr().out.strip().splitlines()[-1]


def test_ac18a_fetch_counts(submissions, capsys):
    assert fetch_last_line(capsys) == "sic: 3 fetched, 1 without code"


def test_ac18b_fetch_rows(submissions, capsys):
    fetch_last_line(capsys)
    db = corpus.connect()
    assert sorted(db.execute("SELECT cik, sic FROM company_sic")) == [("100", "0100"), ("320193", "3571"), ("999", "")]
    db.close()


def test_ac18c_fetch_resumes(submissions, capsys):
    fetch_last_line(capsys)
    assert fetch_last_line(capsys) == "sic: 0 fetched, 1 without code"


# --- isolation ----------------------------------------------------------------------------------------------

def test_ac22_no_model_or_arp_modules(tmp_path):
    script = f"""
import shutil, sys, zlib
sys.path[:0] = [{str(HERE)!r}, {str(HERE.parent / 'm1_corpus_replay')!r}]
import corpus, candidates, tune
from pathlib import Path
corpus.DATA = Path({str(tmp_path)!r})
candidates.OUT = tune.CANDIDATES = corpus.DATA / 'm2' / 'candidates.db'
tune.SWEEP = corpus.DATA / 'm2' / 'sweep.csv'
tune.M2_DIR = corpus.DATA / 'm2dir'
tune.M2_DIR.mkdir()
shutil.copy({str(HERE / 'theme_terms.csv')!r}, tune.M2_DIR)
db = corpus.connect()
rows = [(f'p{{i}}', '2008-06-01', f'P{{i}}', 'Smart grid.' if i < 2 else 'Widget sales.') for i in range(30)]
rows += [(f'n{{i}}', '2010-01-10', f'N{{i}}', 'Smart grid.') for i in range(8)]
db.executemany("INSERT INTO documents VALUES (?, '10k_item1', ?, ?, 'Co', 'u', 't', ?)",
               [(a, b, c, zlib.compress(d.encode())) for a, b, c, d in rows])
db.execute("CREATE TABLE company_sic (cik TEXT PRIMARY KEY, sic TEXT)")
db.executemany("INSERT INTO company_sic VALUES (?, '4911')", [(r[2],) for r in rows])
db.commit()
candidates.main(['run', '--from', '2010-03-07', '--to', '2010-03-07'])
tune.main(['sweep'])
print(sorted(sys.modules))
"""
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True).stdout
    modules = eval(out.strip().splitlines()[-1])
    banned = ("arp", "fastembed", "anthropic", "google.genai", "openai", "psycopg", "sqlalchemy")
    assert not [m for m in modules if any(m == b or m.startswith(b + ".") for b in banned)]


def test_ac23_diff_stays_in_lab_and_off_m1():
    out = subprocess.run(["git", "diff", "--name-only", "582d4fe...HEAD"], capture_output=True, text=True,
                         cwd=HERE, check=True).stdout.split()
    assert all(p.startswith("lab/early-warning/") for p in out)
    assert not [p for p in out if p.startswith("lab/early-warning/m1_corpus_replay/")]


def test_flag_dates_are_sundays(data):
    assert date.fromisoformat(EARLY).weekday() == 6 and date.fromisoformat(WEEK).weekday() == 6
