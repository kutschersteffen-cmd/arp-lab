"""Tune the radar on the tuning window and register the protocol (spec lab/early-warning/specs/m2-tuning.md).

Flags each of the 36 grid settings from candidates.db, matches the flags to the tuning themes by the
registered terms, measures Recall@3M, lead, Precision@10 and lift over B1 (the M1 rule), picks one setting by
the rule in the spec and writes protocol.json, which M3 runs on the test window.

    python3 tune.py sweep
"""

import argparse
import csv
import hashlib
import json
import os
import random
import sqlite3
import statistics
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "m1_corpus_replay"))
import corpus
import replay
from phrases import contains, phrases, sentence_with

M2_DIR = Path(os.environ.get("FORESIGHT_M2_DIR", Path(__file__).resolve().parent))
THEMES = Path(os.environ.get("FORESIGHT_THEMES",
                             Path(__file__).resolve().parent.parent / "m0_ground_truth" / "themes.csv"))
CANDIDATES = corpus.DATA / "m2" / "candidates.db"
SWEEP = corpus.DATA / "m2" / "sweep.csv"

TUNING_START, TEST_START = "2007-01-01", "2015-01-01"
EARLY_DAYS = 91  # "at least 3 months before the first prospectus"
HORIZON_DAYS = 1096  # 36 months for Precision@10
PRECISION_FIRST, PRECISION_LAST = "2006-01-01", "2011-12-31"
DAYS_PER_MONTH = 30.44
GO_THRESHOLD = {"recall_3m": 0.5, "median_lead_months": 6.0, "precision_10": 0.3, "lift_points": 10.0}
COLUMNS = ["setting", "flags", "recall_3m", "themes_hit", "median_lead_months", "precision_10",
           "precision_hits", "precision_taken", "lift_points"]


# --- settings -----------------------------------------------------------------------------------------------

def setting_id(rising_at: float, min_sic2: int, max_now_share: float, rank: str) -> str:
    return f"r{rising_at:.1f}-s{min_sic2}-n{max_now_share:.2f}-{rank}"


GRID = [(r, s, n, k) for r in (3.0, 2.0) for s in (1, 3, 5) for n in (1.00, 0.02, 0.01) for k in ("burst", "sic2")]
GRID_IDS = [setting_id(*g) for g in GRID]
SETTINGS = dict(zip(GRID_IDS, GRID))
B1 = GRID_IDS[0]


def rank_key(rank: str, phrase: str, now: int, prior: int, sic2: int) -> tuple:
    burst_order = (-replay._ratio(now, prior), -now, phrase)
    return burst_order if rank == "burst" else (-sic2, *burst_order)


# --- flagging -----------------------------------------------------------------------------------------------

def _load(db_path: Path) -> tuple[list[tuple[str, int]], dict[str, list[tuple]]]:
    db = sqlite3.connect(db_path)
    weeks = list(db.execute("SELECT as_of, now_total FROM weeks ORDER BY as_of"))
    rows = defaultdict(list)
    for as_of, phrase, now, prior, sic2 in db.execute("SELECT as_of, phrase, now, prior, sic2 FROM candidates"):
        rows[as_of].append((phrase, now, prior, sic2, replay._ratio(now, prior)))
    db.close()
    return weeks, rows


def _subruns(phrase: str) -> set[str]:
    """All contiguous runs of 2 or more of the phrase's tokens, the phrase included."""
    t = phrase.split()
    return {" ".join(t[i:j]) for i in range(len(t)) for j in range(i + 2, len(t) + 1)}


def by_burst(row: tuple) -> tuple:
    """rank_key("burst", ...) for a loaded row (phrase, now, prior, sic2, burst)."""
    return (-row[4], -row[1], row[0])


def by_sic2(row: tuple) -> tuple:
    return (-row[3], -row[4], -row[1], row[0])


def flag(db_path, setting: str, loaded=None) -> list[dict]:
    """Flags of one setting, in the order written: M1's rules on the rows that pass the setting's filters."""
    rising_at, min_sic2, max_now_share, rank = SETTINGS[setting]
    weeks, rows = loaded or _load(Path(db_path))
    flagged: set[str] = set()
    inside_flagged: set[str] = set()  # every sub-run of a flagged phrase: p folds when it is one of these
    folded: set[str] = set()
    per_quarter: dict[str, int] = defaultdict(int)
    out = []
    for as_of, now_total in weeks:
        kept = [r for r in rows.get(as_of, ())
                if r[4] >= rising_at and (min_sic2 == 1 or r[3] >= min_sic2) and r[1] / now_total <= max_now_share
                and r[0] not in flagged and r[0] not in folded]
        kept.sort(key=by_burst if rank == "burst" else by_sic2)
        day = date.fromisoformat(as_of)
        quarter = replay._quarter(day)
        for phrase, now, prior, sic2, _ in kept:
            if phrase in inside_flagged or _subruns(phrase) & flagged:
                folded.add(phrase)
                continue
            if per_quarter[quarter] >= replay.BUDGET_PER_QUARTER:
                continue
            per_quarter[quarter] += 1
            flagged.add(phrase)
            inside_flagged |= _subruns(phrase)
            iso = day.isocalendar()
            out.append({"as_of": as_of, "week": f"{iso.year}-W{iso.week:02d}", "phrase": phrase, "now": now,
                        "prior": prior, "burst": round(replay._ratio(now, prior), 4), "sic2": sic2})
    return out


# --- themes, matching, metrics ------------------------------------------------------------------------------

def load_themes() -> tuple[list[dict], list[dict], str]:
    """(tuning themes in file order, themes already on the market, sha256 of header + tuning lines).
    Rows from the test window are dropped here and reach no other function."""
    lines = THEMES.read_bytes().decode("utf-8").splitlines()
    header, body = lines[0], [line for line in lines[1:] if line]
    tuning, before, tuning_lines = [], [], []
    for line, row in zip(body, csv.DictReader([header, *body])):
        if row["first_prospectus"] >= TEST_START:
            continue
        if row["first_prospectus"] >= TUNING_START:
            tuning.append(row)
            tuning_lines.append(line)
        else:
            before.append(row)
    sha = hashlib.sha256("\n".join([header, *tuning_lines]).encode("utf-8")).hexdigest()
    return tuning, before, sha


def load_terms() -> dict[str, list[str]]:
    terms = defaultdict(list)
    with (M2_DIR / "theme_terms.csv").open(newline="") as fh:
        for row in csv.DictReader(fh):
            terms[row["theme"]].append(row["term"])
    return dict(terms)


def matches(phrase: str, terms: dict[str, list[str]]) -> set[str]:
    return {theme for theme, ts in terms.items() if any(contains(t, phrase) for t in ts)}


def _hits(flags, themes, terms) -> dict[str, float]:
    """Tuning theme -> unrounded lead in months, for themes with a matching flag at least 91 days early."""
    leads = {}
    for t in themes:
        launch = date.fromisoformat(t["first_prospectus"])
        early = [date.fromisoformat(f["as_of"]) for f in flags if t["theme"] in matches(f["phrase"], terms)
                 and date.fromisoformat(f["as_of"]) <= launch - timedelta(days=EARLY_DAYS)]
        if early:
            leads[t["theme"]] = (launch - min(early)).days / DAYS_PER_MONTH
    return leads


def metrics(flags: list[dict], themes: list[dict], terms: dict, setting: str) -> dict:
    rank = SETTINGS[setting][3]
    leads = _hits(flags, themes, terms)
    launches = {t["theme"]: date.fromisoformat(t["first_prospectus"]) for t in themes}
    by_quarter = defaultdict(list)
    for f in flags:
        if PRECISION_FIRST <= f["as_of"] <= PRECISION_LAST:
            by_quarter[replay._quarter(date.fromisoformat(f["as_of"]))].append(f)
    taken = hits = 0
    for quarter_flags in by_quarter.values():
        top = sorted(quarter_flags, key=lambda f: rank_key(rank, f["phrase"], f["now"], f["prior"], f["sic2"]))[:10]
        for f in top:
            day = date.fromisoformat(f["as_of"])
            taken += 1
            hits += any(day < launches[m] <= day + timedelta(days=HORIZON_DAYS)
                        for m in matches(f["phrase"], terms) if m in launches)
    return {
        "recall_3m": len(leads) / len(themes),
        "themes_hit": len(leads),
        "median_lead_months": statistics.median(leads.values()) if leads else None,
        "precision_10": hits / taken if taken else None,
        "precision_hits": hits,
        "precision_taken": taken,
        "leads": {t: round(v, 1) for t, v in leads.items()},
        "_hit_set": set(leads),
    }


def choose(rows: list[dict]) -> str:
    """The setting with the highest recall_3m, then median lead, then precision, then grid order."""
    def num(v: str) -> float:
        return float(v) if v != "" else float("-inf")
    best = max(range(len(rows)), key=lambda i: (num(rows[i]["recall_3m"]), num(rows[i]["median_lead_months"]),
                                               num(rows[i]["precision_10"]), -i))
    return rows[best]["setting"]


def intervals(themes: list[dict], chosen_hits: set, b1_hits: set) -> tuple[list, list]:
    names = [t["theme"] for t in themes]
    n = len(names)
    rng = random.Random(0)
    recalls, lifts = [], []
    for _ in range(10_000):
        sample = rng.choices(names, k=n)
        rec = sum(t in chosen_hits for t in sample) / n
        recalls.append(rec)
        lifts.append((rec - sum(t in b1_hits for t in sample) / n) * 100)

    def bounds(values, digits):
        q = statistics.quantiles(values, n=20, method="inclusive")
        return [round(q[0], digits), round(q[18], digits)]
    return bounds(recalls, 3), bounds(lifts, 1)


def go_lines(protocol: dict) -> list[str]:
    lines = []
    for key, threshold in GO_THRESHOLD.items():
        value = protocol["tuning"][key]
        ok = value is not None and value >= threshold
        lines.append(f"go: {'yes' if ok else 'no'} {key} {'null' if value is None else value} >= {threshold}")
    return lines


# --- sweep --------------------------------------------------------------------------------------------------

def _fmt(value, digits: int) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def _write_run(run_id: str, setting: str, flags: list[dict]) -> None:
    """flags.jsonl in M1's line format, with M1's evidence rule, so replay.py check runs on it."""
    folder = corpus.DATA / "runs" / run_id
    folder.mkdir(parents=True)
    by_week = defaultdict(list)
    for f in flags:
        by_week[f["as_of"]].append(f)
    evidence = {}
    for as_of, week_flags in by_week.items():
        day = date.fromisoformat(as_of)
        wanted = {f["phrase"]: [] for f in week_flags}
        for d in corpus.read(day, day - timedelta(days=replay.NOW_DAYS)):
            open_phrases = [p for p, docs in wanted.items() if len(docs) < 3]
            if not open_phrases:
                break
            text = d.text
            low = text.lower()
            maybe = [p for p in open_phrases if all(tok in low for tok in p.split())]  # cheap pre-check
            if maybe:
                found = phrases(text)
                for p in maybe:
                    if p in found:
                        wanted[p].append(d)
        for p, docs in wanted.items():
            evidence[(as_of, p)] = [{"doc_id": d.doc_id, "published_at": d.published_at, "url": d.url,
                                     "sentence": sentence_with(d.text, p)} for d in docs]
    with (folder / "flags.jsonl").open("w") as fh:
        for f in flags:
            fh.write(json.dumps({"run_id": run_id, "week": f["week"], "as_of": f["as_of"], "phrase": f["phrase"],
                                 "now": f["now"], "prior": f["prior"], "burst": f["burst"],
                                 "evidence": evidence[(f["as_of"], f["phrase"])]}) + "\n")
    (folder / "run.json").write_text(json.dumps({"run_id": run_id, "setting": setting, "flags": len(flags)},
                                                indent=2) + "\n")


def sweep() -> str:
    protocol_path = M2_DIR / "protocol.json"
    if protocol_path.exists():
        replay._refuse("protocol.json exists")
    for run_id in ("m2-b1", "m2-chosen"):
        if (corpus.DATA / "runs" / run_id).exists():
            replay._refuse(f"run {run_id} exists")
    themes, _, themes_sha = load_themes()
    terms = load_terms()
    loaded = _load(CANDIDATES)
    flags = {s: flag(CANDIDATES, s, loaded) for s in GRID_IDS}
    results = {s: metrics(flags[s], themes, terms, s) for s in GRID_IDS}
    b1 = results[B1]
    rows = []
    for s in GRID_IDS:
        m = results[s]
        lift = round((m["recall_3m"] - b1["recall_3m"]) * 100, 1)
        rows.append({"setting": s, "flags": str(len(flags[s])), "recall_3m": _fmt(m["recall_3m"], 3),
                     "themes_hit": str(m["themes_hit"]), "median_lead_months": _fmt(m["median_lead_months"], 1),
                     "precision_10": _fmt(m["precision_10"], 3), "precision_hits": str(m["precision_hits"]),
                     "precision_taken": str(m["precision_taken"]), "lift_points": _fmt(lift, 1)})
    SWEEP.parent.mkdir(parents=True, exist_ok=True)
    with SWEEP.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    chosen = choose(rows)
    c = results[chosen]
    recall_iv, lift_iv = intervals(themes, c["_hit_set"], b1["_hit_set"])

    def r(v, digits):
        return None if v is None else round(v, digits)
    rising_at, min_sic2, max_now_share, rank = SETTINGS[chosen]
    protocol = {
        "chosen": chosen,
        "parameters": {"rising_at": rising_at, "min_sic2": min_sic2, "max_now_share": max_now_share, "rank": rank,
                       "min_companies": replay.MIN_COMPANIES, "boilerplate_share": replay.BOILERPLATE_SHARE,
                       "budget_per_quarter": replay.BUDGET_PER_QUARTER, "now_days": replay.NOW_DAYS + 1,
                       "prior_days": replay.NOW_DAYS + 1},
        "grid": GRID_IDS,
        "terms_sha256": hashlib.sha256((M2_DIR / "theme_terms.csv").read_bytes()).hexdigest(),
        "themes_sha256": themes_sha,
        "tuning": {"recall_3m": r(c["recall_3m"], 3), "recall_3m_interval": recall_iv,
                   "median_lead_months": r(c["median_lead_months"], 1), "precision_10": r(c["precision_10"], 3),
                   "lift_points": round((c["recall_3m"] - b1["recall_3m"]) * 100, 1), "lift_interval": lift_iv},
        "b1": {"recall_3m": r(b1["recall_3m"], 3), "median_lead_months": r(b1["median_lead_months"], 1),
               "precision_10": r(b1["precision_10"], 3)},
        "go_threshold": GO_THRESHOLD,
        "counted_test_runs_allowed": 3,
        "commit": replay._commit(),
    }
    _write_run("m2-b1", B1, flags[B1])
    _write_run("m2-chosen", chosen, flags[chosen])
    protocol_path.write_text(json.dumps(protocol, indent=2, sort_keys=True) + "\n")
    return chosen


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_subparsers(dest="command", required=True).add_parser("sweep")
    parser.parse_args(argv)
    print(f"chosen: {sweep()}")


if __name__ == "__main__":
    main()
