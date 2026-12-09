"""Weekly candidate phrases for the M2 sweep (spec lab/early-warning/specs/m2-tuning.md, Design §2).

The M1 replay loop, but instead of flagging it writes every phrase that meets the loose candidate rule
(now >= 5, burst >= 2.0, prior share <= 20 %) with its counts and the number of industries (SIC groups)
using it, so the 36 settings of the sweep can be flagged from this table without replaying again.

    python3 candidates.py run --from 2006-01-01 --to 2014-12-28
"""

import argparse
import json
import resource
import sqlite3
import sys
import time
from collections import deque
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "m1_corpus_replay"))
import corpus
import replay

CANDIDATE_RISING_AT = 2.0  # the lowest rising_at in the grid
OUT = corpus.DATA / "m2" / "candidates.db"


def _sic_groups(db: sqlite3.Connection) -> dict[str, str]:
    """cik -> SIC group (first two digits); refuses when some pre-2015 10-K filer has no company_sic row."""
    has_table = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'company_sic'").fetchone()
    missing = not has_table or db.execute(
        "SELECT 1 FROM documents WHERE source = '10k_item1' AND published_at < '2015-01-01'"
        " AND cik NOT IN (SELECT cik FROM company_sic) LIMIT 1").fetchone()
    if missing:
        replay._refuse("company_sic incomplete: run sic.py fetch")
    return {cik: sic[:2] for cik, sic in db.execute("SELECT cik, sic FROM company_sic") if sic}


def _sic2(window_docs, phrases: set[str], group: dict[str, str]) -> dict[str, int]:
    """Number of distinct SIC groups among the companies whose window documents hold each phrase."""
    groups: dict[str, set] = {p: set() for p in phrases}
    for doc in window_docs:
        g = group.get(doc.cik)
        if g is None:
            continue
        for p in phrases.intersection(doc.phrases):
            groups[p].add(g)
    return {p: len(gs) for p, gs in groups.items()}


def run(first: date, last: date) -> dict:
    """Replay the weeks and write candidates.db; returns row and week counts."""
    db = corpus.connect()
    group = _sic_groups(db)
    db.close()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out = sqlite3.connect(OUT)
    out.executescript("""
        CREATE TABLE weeks (as_of TEXT PRIMARY KEY, now_total INTEGER, prior_total INTEGER);
        CREATE TABLE candidates (as_of TEXT, phrase TEXT, now INTEGER, prior INTEGER, sic2 INTEGER,
            PRIMARY KEY (as_of, phrase));
    """)
    now_w, prior_w = replay.Window(), replay.Window()
    in_now: deque = deque()
    in_prior: deque = deque()
    candidates: set[str] = set()
    rows = weeks = 0
    as_of, since = first, first - timedelta(days=replay.PRIOR_START_DAYS)
    while as_of <= last:
        touched: set[str] = set()
        now_start = (as_of - timedelta(days=replay.NOW_DAYS)).isoformat()
        for d in corpus.read(as_of, since):
            doc = replay.Doc(d)
            if doc.published_at >= now_start:
                in_now.append(doc)
                now_w.add(doc, touched)
            else:
                in_prior.append(doc)
                prior_w.add(doc, touched)
        while in_now and in_now[0].published_at < now_start:
            doc = in_now.popleft()
            now_w.remove(doc, touched)
            in_prior.append(doc)
            prior_w.add(doc, touched)
        prior_start = (as_of - timedelta(days=replay.PRIOR_START_DAYS)).isoformat()
        while in_prior and in_prior[0].published_at < prior_start:
            prior_w.remove(in_prior.popleft(), touched)

        prior_total = len(prior_w.by_cik)
        candidates |= {p for p in touched if p in now_w.companies}
        meeting = {}
        for p in list(candidates):
            now, prior = now_w.companies.get(p, 0), prior_w.companies.get(p, 0)
            if now < replay.MIN_COMPANIES or replay._ratio(now, prior) < CANDIDATE_RISING_AT:
                candidates.discard(p)  # only a count change (touched) can bring it back
            elif prior_total and prior / prior_total <= replay.BOILERPLATE_SHARE:
                meeting[p] = (now, prior)
        sic2 = _sic2(in_now, set(meeting), group)
        out.execute("INSERT INTO weeks VALUES (?, ?, ?)", (as_of.isoformat(), len(now_w.by_cik), prior_total))
        out.executemany("INSERT INTO candidates VALUES (?, ?, ?, ?, ?)",
                        [(as_of.isoformat(), p, now, prior, sic2[p]) for p, (now, prior) in sorted(meeting.items())])
        out.commit()
        rows += len(meeting)
        weeks += 1
        since, as_of = as_of + timedelta(days=1), as_of + timedelta(days=7)
    out.close()
    return {"rows": rows, "weeks": weeks}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cmd = parser.add_subparsers(dest="command", required=True).add_parser("run")
    cmd.add_argument("--from", dest="first", required=True)
    cmd.add_argument("--to", dest="last", required=True)
    args = parser.parse_args(argv)
    first, last = date.fromisoformat(args.first), date.fromisoformat(args.last)
    for day in (first, last):
        if day.weekday() != 6:
            replay._refuse(f"{day.isoformat()} is not a Sunday")
    if last >= replay.TEST_WINDOW_START:
        replay._refuse("test window starts 2015-01-01: replay it in M3")
    if OUT.exists():
        replay._refuse("candidates.db exists")
    started = time.monotonic()
    counts = run(first, last)
    print(json.dumps({"wall_seconds": round(time.monotonic() - started, 1),
                      "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)}))
    print(f"candidates: {counts['rows']} rows, {counts['weeks']} weeks")


if __name__ == "__main__":
    main()
