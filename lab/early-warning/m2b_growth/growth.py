"""Flag, measure and choose an M2b setting on the tuning window (spec lab/early-warning/specs/m2b-growth.md, §4-§8).

Flags each of the 48 grid settings from candidates.db, matches the flags to the tuning themes with M2's
terms, measures Recall@3M, lead, Precision@10 (adoption by 1 % of filers within 36 months) and the strict
precision of round 1, picks one setting by the spec's rule and writes protocol.json for M3.

    python3 growth.py sweep
"""

import argparse
import csv
import hashlib
import heapq
import json
import os
import sqlite3
import statistics
import sys
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[1:1] = [str(HERE.parent / "m1_corpus_replay"), str(HERE.parent / "m2_tuning")]
import corpus
import replay
import tune

M2B_DIR = Path(os.environ.get("FORESIGHT_M2B_DIR", HERE))
LEGAL_TOKENS = HERE / "legal_tokens.txt"
CANDIDATES = corpus.DATA / "m2b" / "candidates.db"
SWEEP = corpus.DATA / "m2b" / "sweep.csv"
B1_FLAGS = corpus.DATA / "runs" / "m2-b1" / "flags.jsonl"
COLUMNS = ["setting", "flags", "recall_3m", "themes_hit", "median_lead_months", "precision_10", "precision_hits",
           "precision_taken", "precision_strict", "lift_points"]
ADOPTION_SHARE = 0.01

LEGAL = frozenset(LEGAL_TOKENS.read_text().split())


# --- settings -----------------------------------------------------------------------------------------------

def setting_id(g: float, n: int, min_sic2: int, stop: str, rank: str) -> str:
    return f"g{g:.1f}-y{n}-s{min_sic2}-{stop}-{rank}"


GRID = [(g, n, s, stop, rank) for g in (2.0, 1.5) for n in (1, 2, 3) for s in (1, 5) for stop in ("off", "on")
        for rank in ("growth", "sic2")]
GRID_IDS = [setting_id(*x) for x in GRID]
SETTINGS = dict(zip(GRID_IDS, GRID))


def rank_key(rank: str, flag: dict) -> tuple:
    growth_order = (-flag["growth"], -flag["c0"], flag["phrase"])
    return growth_order if rank == "growth" else (-flag["sic2"], *growth_order)


def is_legal(phrase: str) -> bool:
    return any(tok in LEGAL for tok in phrase.split())


def growths(c: tuple, t: tuple) -> list[tuple[int, float] | None]:
    """Per n = 1, 2, 3: (level, g_n rounded to 4) when the phrase grew steadily over n years, else None.

    level 2: g_n >= 2.0, 1: g_n >= 1.5, 0: below; compared in integers so 1.5 and 2.0 are exact."""
    out: list[tuple[int, float] | None] = [None, None, None]
    for n in range(1, 4):
        if not t[n] or (c[n - 1] + 1) * t[n] <= (c[n] + 1) * t[n - 1]:
            break
        a, b = (c[0] + 1) * t[n], (c[n] + 1) * t[0]  # g_n = a / b
        level = 2 if a >= 2 * b else 1 if 2 * a >= 3 * b else 0
        out[n - 1] = (level, round(a / b, 4))
    return out


def _weeks(db_path) -> Iterator[tuple[str, tuple, list[tuple]]]:
    """(as_of, (t0..t3), rows) per replayed week in date order; a row is (phrase, c, sic2, legal, growths).

    Streams one week at a time: the tuning pass has about 60 million candidate rows."""
    db = sqlite3.connect(db_path)
    weeks = db.execute("SELECT as_of, t0, t1, t2, t3 FROM weeks ORDER BY as_of").fetchall()
    cur = db.execute("SELECT as_of, phrase, c0, c1, c2, c3, sic2 FROM candidates ORDER BY as_of, phrase")
    pending = next(cur, None)
    for as_of, *t in weeks:
        rows = []
        while pending is not None and pending[0] == as_of:
            _, phrase, *c, sic2 = pending
            rows.append((phrase, c, sic2, is_legal(phrase), growths(c, t)))
            pending = next(cur, None)
        yield as_of, tuple(t), rows
    db.close()


class _Flagger:
    """M1's flag rules for one setting, fed one week at a time."""

    def __init__(self, setting: str):
        g, self.n, self.min_sic2, stop, self.rank = SETTINGS[setting]
        self.level, self.stop = (2 if g == 2.0 else 1), stop == "on"
        self.flagged: set[str] = set()
        self.inside_flagged: set[str] = set()  # every sub-run of a flagged phrase: p folds when it is one of these
        self.per_quarter: dict[str, int] = defaultdict(int)
        self.flags: list[dict] = []

    def week(self, as_of: str, rows: list[tuple]) -> None:
        day = date.fromisoformat(as_of)
        quarter = replay._quarter(day)
        if self.per_quarter[quarter] >= replay.BUDGET_PER_QUARTER:
            return  # nothing can be flagged; a fold skipped here is found again later, as flagged only grows
        heap = []
        for phrase, c, sic2, legal, grow in rows:
            gn = grow[self.n - 1]
            if (gn is None or gn[0] < self.level or (self.min_sic2 > 1 and sic2 < self.min_sic2)
                    or (self.stop and legal) or phrase in self.flagged):
                continue
            key = (-gn[1], -c[0], phrase)
            heap.append(((-sic2, *key) if self.rank == "sic2" else key, phrase, c, sic2, gn[1]))
        heapq.heapify(heap)
        iso = day.isocalendar()
        while heap and self.per_quarter[quarter] < replay.BUDGET_PER_QUARTER:
            _, phrase, c, sic2, growth = heapq.heappop(heap)
            if phrase in self.inside_flagged or tune._subruns(phrase) & self.flagged:
                continue  # folded
            self.per_quarter[quarter] += 1
            self.flagged.add(phrase)
            self.inside_flagged |= tune._subruns(phrase)
            self.flags.append({"as_of": as_of, "week": f"{iso.year}-W{iso.week:02d}", "phrase": phrase,
                               "c0": c[0], "c1": c[1], "c2": c[2], "c3": c[3], "growth": growth, "sic2": sic2})


def flag_all(db_path, settings: list[str]) -> dict[str, list[dict]]:
    """Flags of each setting in the order written, from one pass over candidates.db."""
    flaggers = {s: _Flagger(s) for s in settings}
    for as_of, _, rows in _weeks(db_path):
        for f in flaggers.values():
            f.week(as_of, rows)
    return {s: f.flags for s, f in flaggers.items()}


def flag(db_path, setting: str) -> list[dict]:
    """Flags of one setting in the order written: M1's once-per-phrase, folding and budget rules."""
    return flag_all(db_path, [setting])[setting]


# --- metrics ------------------------------------------------------------------------------------------------

def load_crossings(db_path) -> dict[str, list[tuple[str, int]]]:
    db = sqlite3.connect(db_path)
    out = defaultdict(list)
    for phrase, as_of, up in db.execute("SELECT phrase, as_of, up FROM crossings ORDER BY phrase, as_of"):
        out[phrase].append((as_of, up))
    db.close()
    return dict(out)


def adopted_later(phrase: str, as_of: str, crossings: dict) -> bool:
    """Not adopted at as_of, and an up crossing after as_of and at most 1,096 days later."""
    rows = crossings.get(phrase, [])
    i = bisect_right(rows, (as_of, 2))  # rows on or before as_of
    if i and rows[i - 1][1] == 1:
        return False
    horizon = (date.fromisoformat(as_of) + timedelta(days=tune.HORIZON_DAYS)).isoformat()
    return any(up == 1 and day <= horizon for day, up in rows[i:])


def metrics(flags: list[dict], themes: list[dict], terms: dict, setting: str, crossings: dict) -> dict:
    if setting == "b1":
        def key(f):
            return tune.rank_key("burst", f["phrase"], f["now"], f["prior"], 0)
    else:
        rank = SETTINGS[setting][4]

        def key(f):
            return rank_key(rank, f)
    leads = tune._hits(flags, themes, terms)
    launches = {t["theme"]: date.fromisoformat(t["first_prospectus"]) for t in themes}
    by_quarter = defaultdict(list)
    for f in flags:
        if tune.PRECISION_FIRST <= f["as_of"] <= tune.PRECISION_LAST:
            by_quarter[replay._quarter(date.fromisoformat(f["as_of"]))].append(f)
    taken = hits = strict = 0
    for quarter_flags in by_quarter.values():
        for f in sorted(quarter_flags, key=key)[:10]:
            day = date.fromisoformat(f["as_of"])
            taken += 1
            hits += adopted_later(f["phrase"], f["as_of"], crossings)
            strict += any(day < launches[m] <= day + timedelta(days=tune.HORIZON_DAYS)
                          for m in tune.matches(f["phrase"], terms) if m in launches)
    return {
        "recall_3m": len(leads) / len(themes),
        "themes_hit": len(leads),
        "median_lead_months": statistics.median(leads.values()) if leads else None,
        "precision_10": hits / taken if taken else None,
        "precision_hits": hits,
        "precision_taken": taken,
        "precision_strict": strict / taken if taken else None,
        "leads": {t: round(v, 1) for t, v in leads.items()},
        "_hit_set": set(leads),
    }


def choose(rows: list[dict]) -> str:
    """Highest recall among rows with precision_10 >= 0.300 (all rows when none), then lead, precision, grid order."""
    def num(v: str) -> float:
        return float(v) if v != "" else float("-inf")
    pool = [i for i, r in enumerate(rows) if num(r["precision_10"]) >= 0.3] or list(range(len(rows)))
    best = max(pool, key=lambda i: (num(rows[i]["recall_3m"]), num(rows[i]["median_lead_months"]),
                                    num(rows[i]["precision_10"]), -i))
    return rows[best]["setting"]


# --- sweep --------------------------------------------------------------------------------------------------

def write_run(run_id: str, setting: str, flags: list[dict]) -> None:
    """flags.jsonl in M1's line format (now = c0, prior = c1), so replay.py check runs on it."""
    tune._write_run(run_id, setting, [{**f, "now": f["c0"], "prior": f["c1"],
                                       "burst": round(replay._ratio(f["c0"], f["c1"]), 4)} for f in flags])


def _b1_flags() -> list[dict]:
    with B1_FLAGS.open() as fh:
        return [json.loads(line) for line in fh]


def sweep() -> str:
    protocol_path = M2B_DIR / "protocol.json"
    if protocol_path.exists():
        replay._refuse("protocol.json exists")
    if (corpus.DATA / "runs" / "m2b-chosen").exists():
        replay._refuse("run m2b-chosen exists")
    if not B1_FLAGS.exists():
        replay._refuse("run m2-b1 missing")
    themes, _, themes_sha = tune.load_themes()
    terms = tune.load_terms()
    crossings = load_crossings(CANDIDATES)
    flags = flag_all(CANDIDATES, GRID_IDS)
    results = {s: metrics(flags[s], themes, terms, s, crossings) for s in GRID_IDS}
    b1 = metrics(_b1_flags(), themes, terms, "b1", crossings)

    def lift(m):
        return round((m["recall_3m"] - b1["recall_3m"]) * 100, 1)
    rows = []
    for s in GRID_IDS:
        m = results[s]
        rows.append({"setting": s, "flags": str(len(flags[s])), "recall_3m": tune._fmt(m["recall_3m"], 3),
                     "themes_hit": str(m["themes_hit"]), "median_lead_months": tune._fmt(m["median_lead_months"], 1),
                     "precision_10": tune._fmt(m["precision_10"], 3), "precision_hits": str(m["precision_hits"]),
                     "precision_taken": str(m["precision_taken"]),
                     "precision_strict": tune._fmt(m["precision_strict"], 3), "lift_points": tune._fmt(lift(m), 1)})
    SWEEP.parent.mkdir(parents=True, exist_ok=True)
    with SWEEP.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    chosen = choose(rows)
    c = results[chosen]
    recall_iv, lift_iv = tune.intervals(themes, c["_hit_set"], b1["_hit_set"])

    def r(v, digits):
        return None if v is None else round(v, digits)
    m2_tuning = json.loads((tune.M2_DIR / "protocol.json").read_text())["tuning"]
    m2_tuning["precision_strict"] = m2_tuning.pop("precision_10")
    g, n, min_sic2, stop, rank = SETTINGS[chosen]
    protocol = {
        "chosen": chosen,
        "parameters": {"growth_at": g, "years": n, "min_sic2": min_sic2, "stop": stop, "rank": rank,
                       "min_companies": replay.MIN_COMPANIES, "boilerplate_share": replay.BOILERPLATE_SHARE,
                       "budget_per_quarter": replay.BUDGET_PER_QUARTER, "window_days": replay.NOW_DAYS + 1,
                       "adoption_share": ADOPTION_SHARE,
                       "legal_tokens_sha256": hashlib.sha256(LEGAL_TOKENS.read_bytes()).hexdigest(),
                       "filer_rule": "same published_at and text sha256"},
        "grid": GRID_IDS,
        "terms_sha256": hashlib.sha256((tune.M2_DIR / "theme_terms.csv").read_bytes()).hexdigest(),
        "themes_sha256": themes_sha,
        "tuning": {"recall_3m": r(c["recall_3m"], 3), "recall_3m_interval": recall_iv,
                   "median_lead_months": r(c["median_lead_months"], 1), "precision_10": r(c["precision_10"], 3),
                   "precision_strict": r(c["precision_strict"], 3), "lift_points": lift(c),
                   "lift_interval": lift_iv},
        "b1": {"recall_3m": r(b1["recall_3m"], 3), "median_lead_months": r(b1["median_lead_months"], 1),
               "precision_10": r(b1["precision_10"], 3), "precision_strict": r(b1["precision_strict"], 3)},
        "m2_chosen": m2_tuning,
        "go_threshold": tune.GO_THRESHOLD,
        "counted_test_runs_allowed": 3,
        "commit": replay._commit(),
    }
    write_run("m2b-chosen", chosen, flags[chosen])
    protocol_path.write_text(json.dumps(protocol, indent=2, sort_keys=True) + "\n")
    return chosen


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_subparsers(dest="command", required=True).add_parser("sweep")
    parser.parse_args(argv)
    print(f"chosen: {sweep()}")


if __name__ == "__main__":
    main()
