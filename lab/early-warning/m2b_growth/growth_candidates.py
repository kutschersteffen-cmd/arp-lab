"""Weekly growth candidates for the M2b sweep (spec lab/early-warning/specs/m2b-growth.md, Design §1-§3).

M1's replay loop with four yearly windows w0..w3 instead of two. Co-filed texts (same day, same bytes) count
as one company, the "filer". Every phrase used by at least 5 filers that grew steadily by 1.5x or more over
1, 2 or 3 years is written per week, so the 48 settings of the sweep are flagged from this table. Each week
also records which phrases cross 1 % of filers (adoption), the precision check of the plan.

    python3 growth_candidates.py run --from 2006-01-01 --to 2014-12-28
"""

import argparse
import hashlib
import json
import resource
import sqlite3
import sys
import time
from collections import deque
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[1:1] = [str(HERE.parent / "m1_corpus_replay"), str(HERE.parent / "m2_tuning")]
import corpus
import replay
from candidates import _sic2
from phrases import phrases

YEARS = 4                 # w0..w3
WINDOW_DAYS = 364
MIN_GROWTH = (3, 2)       # 1.5 as a fraction: the lowest growth_at in the grid
ADOPTION_PER = 100        # adopted when c0 / T0 >= 1 / 100
OUT = corpus.DATA / "m2b" / "candidates.db"


class Doc:
    """A 10-K reduced to what the counting needs; `cik` is the filer."""
    __slots__ = ("cik", "phrases", "published_at")

    def __init__(self, d: corpus.Document, filer: str):
        self.cik, self.published_at = filer, d.published_at
        self.phrases = frozenset(sys.intern(p) for p in phrases(d.text))


def filers(db: sqlite3.Connection, last: date) -> tuple[dict[str, str], set[str]]:
    """(doc_id -> filer, doc_ids that repeat an earlier document of their group).

    A group is the 10-Ks with the same published_at and the same sha256 of the stored text blob; its filer is
    the group's smallest CIK. A repeat adds nothing to any count, so the pass skips it."""
    groups: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for doc_id, published_at, cik, blob in db.execute(
            "SELECT doc_id, published_at, cik, text FROM documents WHERE source = '10k_item1' AND published_at <= ?"
            " ORDER BY doc_id", (last.isoformat(),)):
        groups.setdefault((published_at, hashlib.sha256(blob).hexdigest()), []).append((doc_id, cik))
    filer_of, repeats = {}, set()
    for members in groups.values():
        filer = min((cik for _, cik in members), key=int)
        for i, (doc_id, _) in enumerate(members):
            filer_of[doc_id] = filer
            if i:
                repeats.add(doc_id)
    return filer_of, repeats


def sic_groups(db: sqlite3.Connection) -> dict[str, str]:
    has_table = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'company_sic'").fetchone()
    if not has_table:
        return {}
    return {cik: sic[:2] for cik, sic in db.execute("SELECT cik, sic FROM company_sic") if sic}


def is_candidate(c: list[int], t: list[int]) -> bool:
    """c0 >= 5, c1 / T1 <= 0.20 and steady growth over some n with g_n >= 1.5 (integer arithmetic)."""
    if c[0] < replay.MIN_COMPANIES or not t[1] or c[1] > replay.BOILERPLATE_SHARE * t[1]:
        return False
    for n in range(1, YEARS):
        # s_{n-1} > s_n  <=>  (c_{n-1} + 1) * T_n > (c_n + 1) * T_{n-1}
        if not t[n] or (c[n - 1] + 1) * t[n] <= (c[n] + 1) * t[n - 1]:
            return False
        # g_n >= 3/2  <=>  2 (c0 + 1) T_n >= 3 (c_n + 1) T0
        if MIN_GROWTH[1] * (c[0] + 1) * t[n] >= MIN_GROWTH[0] * (c[n] + 1) * t[0]:
            return True
    return False


def run(first: date, last: date, out_path: Path) -> dict:
    """Replay the Sundays first..last and write candidates.db at out_path; returns row, week, crossing counts."""
    db = corpus.connect()
    filer_of, repeats = filers(db, last)
    group = sic_groups(db)
    db.close()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out = sqlite3.connect(out_path)
    out.executescript("""
        CREATE TABLE weeks (as_of TEXT PRIMARY KEY, t0 INTEGER, t1 INTEGER, t2 INTEGER, t3 INTEGER);
        CREATE TABLE candidates (as_of TEXT, phrase TEXT, c0 INTEGER, c1 INTEGER, c2 INTEGER, c3 INTEGER,
            sic2 INTEGER, PRIMARY KEY (as_of, phrase));
        CREATE TABLE crossings (phrase TEXT, as_of TEXT, up INTEGER, PRIMARY KEY (phrase, as_of));
    """)
    windows = [replay.Window() for _ in range(YEARS)]
    docs: list[deque] = [deque() for _ in range(YEARS)]  # per window, oldest first
    active: set[str] = set()   # phrases with c0 >= 5
    adopted: set[str] = set()  # adopted in the week before
    rows = weeks = crossings = 0
    ignored: set[str] = set()  # touched set for w1..w3, whose changes need no bookkeeping
    as_of, since = first, first - timedelta(days=YEARS * WINDOW_DAYS - 1)
    while as_of <= last:
        starts = [(as_of - timedelta(days=WINDOW_DAYS - 1 + WINDOW_DAYS * k)).isoformat() for k in range(YEARS)]
        touched: set[str] = set()
        for d in corpus.read(as_of, since):
            if d.source != "10k_item1" or d.doc_id in repeats:
                continue
            k = next(k for k in range(YEARS) if d.published_at >= starts[k])
            doc = Doc(d, filer_of[d.doc_id])
            docs[k].append(doc)
            windows[k].add(doc, touched if k == 0 else ignored)
        for k in range(YEARS):
            while docs[k] and docs[k][0].published_at < starts[k]:
                doc = docs[k].popleft()
                windows[k].remove(doc, touched if k == 0 else ignored)
                if k + 1 < YEARS:
                    docs[k + 1].append(doc)
                    windows[k + 1].add(doc, ignored)
        ignored.clear()
        c0 = windows[0].companies
        for p in touched:
            if c0.get(p, 0) >= replay.MIN_COMPANIES:
                active.add(p)
            else:
                active.discard(p)

        t = [len(w.by_cik) for w in windows]
        meeting = {}
        for p in active:
            c = [w.companies.get(p, 0) for w in windows]
            if is_candidate(c, t):
                meeting[p] = c
        sic2 = _sic2(docs[0], set(meeting), group)
        pool = active if t[0] >= ADOPTION_PER * replay.MIN_COMPANIES else c0
        now_adopted = {p for p in pool if c0[p] * ADOPTION_PER >= t[0]} if t[0] else set()
        day = as_of.isoformat()
        out.execute("INSERT INTO weeks VALUES (?, ?, ?, ?, ?)", (day, *t))
        out.executemany("INSERT INTO candidates VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [(day, p, *c, sic2[p]) for p, c in sorted(meeting.items())])
        changes = [(p, day, 1) for p in now_adopted - adopted] + [(p, day, 0) for p in adopted - now_adopted]
        out.executemany("INSERT INTO crossings VALUES (?, ?, ?)", sorted(changes))
        out.commit()
        adopted = now_adopted
        rows += len(meeting)
        crossings += len(changes)
        weeks += 1
        since, as_of = as_of + timedelta(days=1), as_of + timedelta(days=7)
    out.close()
    return {"rows": rows, "weeks": weeks, "crossings": crossings}


def _missing_sic(last: date) -> bool:
    db = corpus.connect()
    try:
        known = {cik for (cik,) in db.execute("SELECT cik FROM company_sic")}
    except sqlite3.OperationalError:
        known = set()
    filer_of, _ = filers(db, last)
    db.close()
    return any(f not in known for f in set(filer_of.values()))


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
    if _missing_sic(last):
        replay._refuse("company_sic incomplete: run ../m2_tuning/sic.py fetch")
    started = time.monotonic()
    counts = run(first, last, OUT)
    print(json.dumps({"wall_seconds": round(time.monotonic() - started, 1),
                      "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)}))
    print(f"candidates: {counts['rows']} rows, {counts['weeks']} weeks, {counts['crossings']} crossings")


if __name__ == "__main__":
    main()
