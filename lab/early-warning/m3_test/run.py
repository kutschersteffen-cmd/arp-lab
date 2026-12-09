"""Counted test run on the 30 test themes (spec lab/early-warning/specs/m3-test.md, Design §4).

Replays the weeks 2014-01-05 to 2023-12-31 with the registered protocol and with B1 (the M1 rule), matches
the flags to the test themes by the registered test terms and reports the four go lines. At most 3 runs are
ever counted; each is logged in test_runs.jsonl before the replay starts, so an aborted run still counts.

    python3 run.py --protocol ../m2b_growth/protocol.json
"""

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import sqlite3
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[1:1] = [str(HERE.parent / "m1_corpus_replay"), str(HERE.parent / "m2_tuning"), str(HERE.parent / "m2b_growth")]
import corpus
import growth
import growth_candidates
import replay
import tune

_spec = importlib.util.spec_from_file_location("m2_candidates", HERE.parent / "m2_tuning" / "candidates.py")
m2_candidates = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m2_candidates)

M3_DIR = Path(os.environ.get("FORESIGHT_M3_DIR", HERE))
FIRST, LAST = date(2014, 1, 5), date(2023, 12, 31)
TEST_FIRST, TEST_LAST = "2015-01-01", "2023-12-31"
PRECISION_FIRST, PRECISION_LAST = "2015-01-01", "2020-12-31"
TERMS_SHA256 = "09e7633c97b057bbf7a30951c3486a9b47bb43606ddbfc410873ea5d08fee3cf"
SEAM_THEME, SEAM_DAY = "Defense technology", "2022-01-01"
MAX_RUNS = 3


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _committed(path: Path) -> bool:
    def ok(*args):
        return subprocess.run(["git", "-C", str(path.parent), *args], capture_output=True, check=False).returncode == 0
    return ok("ls-files", "--error-unmatch", path.name) and ok("diff", "--quiet", "HEAD", "--", path.name)


def load_test_themes() -> list[dict]:
    with tune.THEMES.open(newline="", encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh) if TEST_FIRST <= r["first_prospectus"] <= TEST_LAST]


def load_test_terms() -> dict[str, list[str]]:
    terms = defaultdict(list)
    with (M3_DIR / "test_terms.csv").open(newline="") as fh:
        for row in csv.DictReader(fh):
            terms[row["theme"]].append(row["term"])
    return dict(terms)


def metrics(flags: list[dict], themes: list[dict], terms: dict, rank_key, crossings: dict) -> dict:
    """Recall@3M and lead over every flag; both precisions over the top 10 of each quarter 2015Q1-2020Q4."""
    leads = tune._hits(flags, themes, terms)
    launches = {t["theme"]: date.fromisoformat(t["first_prospectus"]) for t in themes}
    by_quarter = defaultdict(list)
    for f in flags:
        if PRECISION_FIRST <= f["as_of"] <= PRECISION_LAST:
            by_quarter[replay._quarter(date.fromisoformat(f["as_of"]))].append(f)
    taken = hits = strict = 0
    for quarter_flags in by_quarter.values():
        for f in sorted(quarter_flags, key=rank_key)[:10]:
            day = date.fromisoformat(f["as_of"])
            taken += 1
            hits += growth.adopted_later(f["phrase"], f["as_of"], crossings)
            strict += any(day < launches[m] <= day + timedelta(days=tune.HORIZON_DAYS)
                          for m in tune.matches(f["phrase"], terms) if m in launches)
    return {
        "recall_3m": len(leads) / len(themes),
        "themes_hit": len(leads),
        "leads": {t: round(v, 1) for t, v in leads.items()},
        "median_lead_months": statistics.median(leads.values()) if leads else None,
        "precision_10": hits / taken if taken else None,
        "precision_hits": hits,
        "precision_taken": taken,
        "precision_strict": strict / taken if taken else None,
        "_hit_set": set(leads),
    }


def result(chosen: dict, b1: dict, themes: list[dict]) -> dict:
    def r(v, digits):
        return None if v is None else round(v, digits)
    recall_iv, lift_iv = tune.intervals(themes, chosen["_hit_set"], b1["_hit_set"])
    return {
        "recall_3m": r(chosen["recall_3m"], 3), "recall_3m_interval": recall_iv, "themes_hit": chosen["themes_hit"],
        "leads": chosen["leads"], "median_lead_months": r(chosen["median_lead_months"], 1),
        "precision_10": r(chosen["precision_10"], 3), "precision_hits": chosen["precision_hits"],
        "precision_taken": chosen["precision_taken"], "precision_strict": r(chosen["precision_strict"], 3),
        "lift_points": round((chosen["recall_3m"] - b1["recall_3m"]) * 100, 1), "lift_interval": lift_iv,
        "b1": {"recall_3m": r(b1["recall_3m"], 3), "themes_hit": b1["themes_hit"],
               "median_lead_months": r(b1["median_lead_months"], 1), "precision_10": r(b1["precision_10"], 3),
               "precision_strict": r(b1["precision_strict"], 3)},
    }


def _refusals(protocol_path: Path, runs_log: Path) -> None:
    terms_path = M3_DIR / "test_terms.csv"
    if not _committed(protocol_path):
        replay._refuse("protocol not committed")
    if not _committed(terms_path):
        replay._refuse("test terms not committed")
    runs = [json.loads(line) for line in runs_log.read_text().splitlines()] if runs_log.exists() else []
    if runs and runs[0]["protocol_sha256"] != _sha(protocol_path):
        replay._refuse("protocol differs from run 1")
    if _sha(terms_path) != TERMS_SHA256:
        replay._refuse("test terms changed")
    if len(runs) >= MAX_RUNS:
        replay._refuse(f"{MAX_RUNS} counted test runs used")
    db = corpus.connect()
    try:
        missing = db.execute("SELECT 1 FROM documents WHERE source = '10k_item1'"
                             " AND cik NOT IN (SELECT cik FROM company_sic) LIMIT 1").fetchone()
    except sqlite3.OperationalError:  # no company_sic table
        missing = True
    eight_k = db.execute("SELECT 1 FROM documents WHERE source = '8k_ex99' LIMIT 1").fetchone()
    db.close()
    if missing:
        replay._refuse("company_sic incomplete: run edgar10k.py sic")
    if eight_k:
        replay._refuse("8-K documents in corpus: run edgar10k.py drop-8k")


def run(protocol_path: Path) -> list[str]:
    runs_log = M3_DIR / "test_runs.jsonl"
    _refusals(protocol_path, runs_log)
    n = len(runs_log.read_text().splitlines()) + 1 if runs_log.exists() else 1
    commit = subprocess.run(["git", "-C", str(protocol_path.parent), "rev-parse", "HEAD"], capture_output=True,
                            text=True, check=False).stdout.strip()
    with runs_log.open("a") as fh:
        fh.write(json.dumps({"run": n, "protocol": str(protocol_path), "protocol_sha256": _sha(protocol_path),
                             "test_terms_sha256": _sha(M3_DIR / "test_terms.csv"), "commit": commit,
                             "started": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")

    protocol = json.loads(protocol_path.read_text())
    setting, is_m2b = protocol["chosen"], "legal_tokens_sha256" in protocol["parameters"]
    out = corpus.DATA / "m3" / f"run-{n}"
    out.mkdir(parents=True)
    m2_candidates.OUT = out / "m2.db"
    m2_candidates.run(FIRST, LAST)
    growth_candidates.run(FIRST, LAST, out / "growth.db")

    b1_flags = tune.flag(out / "m2.db", tune.B1)
    if is_m2b:
        flags = growth.flag(out / "growth.db", setting)
        rank = growth.SETTINGS[setting][4]

        def rank_key(f):
            return growth.rank_key(rank, f)
    else:
        flags = tune.flag(out / "m2.db", setting)
        rank = tune.SETTINGS[setting][3]

        def rank_key(f):
            return tune.rank_key(rank, f["phrase"], f["now"], f["prior"], f["sic2"])

    def b1_key(f):
        return tune.rank_key("burst", f["phrase"], f["now"], f["prior"], f["sic2"])
    themes, terms = load_test_themes(), load_test_terms()
    crossings = growth.load_crossings(out / "growth.db")
    res = result(metrics(flags, themes, terms, rank_key, crossings),
                 metrics(b1_flags, themes, terms, b1_key, crossings), themes)
    seam_themes = [t for t in themes if t["theme"] != SEAM_THEME]
    seam_crossings = {p: [c for c in rows if c[0] < SEAM_DAY] for p, rows in crossings.items()}
    seam = result(metrics(flags, seam_themes, terms, rank_key, seam_crossings),
                  metrics(b1_flags, seam_themes, terms, b1_key, seam_crossings), seam_themes)
    (out / "result.json").write_text(json.dumps(res, indent=2, sort_keys=True) + "\n")
    (out / "result_seam.json").write_text(json.dumps(seam, indent=2, sort_keys=True) + "\n")
    (growth.write_run if is_m2b else tune._write_run)(f"m3-{n}-chosen", setting, flags)
    tune._write_run(f"m3-{n}-b1", tune.B1, b1_flags)
    return [*tune.go_lines({"tuning": res}), f"run {n} done"]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--protocol", required=True)
    args = parser.parse_args(argv)
    print("\n".join(run(Path(args.protocol).resolve())))


if __name__ == "__main__":
    main()
