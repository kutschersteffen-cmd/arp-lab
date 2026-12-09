"""Weekly radar replay without a model (spec lab/early-warning/specs/m1-corpus-replay.md).

For each Sunday `as_of` it counts, per phrase, the distinct companies using it in the 52 weeks up to `as_of`
(now) and in the 52 weeks before (prior), and flags phrases that spread suddenly. It reads documents only
through corpus.read(as_of), one week at a time, so no document dated after the week is ever in memory.

    python3 replay.py run --from 2006-01-01 --to 2014-12-28 --run-id pilot-1
    python3 replay.py check --run-id pilot-1
"""

import argparse
import json
import resource
import subprocess
import sys
import time
import zlib
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import corpus
from phrases import contains, phrases, sentence_with

RISING_AT = 3.0  # copied from arp.emerging_themes.radar.RISING_AT; not imported so the replay loads no arp module
MIN_COMPANIES = 5
BOILERPLATE_SHARE = 0.20
BUDGET_PER_QUARTER = 20
TEST_WINDOW_START = date(2015, 1, 1)
NOW_DAYS, PRIOR_START_DAYS, PRIOR_END_DAYS = 363, 727, 364


class Window:
    """Documents of one date window and, per phrase, the number of distinct CIKs using it."""

    def __init__(self):
        self.by_cik: dict[str, list] = defaultdict(list)
        self.companies: dict[str, int] = defaultdict(int)

    def _others(self, doc) -> set:
        rest = [d.phrases for d in self.by_cik[doc.cik] if d is not doc]
        return set().union(*rest) if rest else set()

    def add(self, doc, touched: set) -> None:
        others = self._others(doc)
        self.by_cik[doc.cik].append(doc)
        for p in doc.phrases:
            if p not in others:
                self.companies[p] += 1
                touched.add(p)

    def remove(self, doc, touched: set) -> None:
        self.by_cik[doc.cik].remove(doc)
        others = self._others(doc)
        if not self.by_cik[doc.cik]:
            del self.by_cik[doc.cik]
        for p in doc.phrases:
            if p not in others:
                self.companies[p] -= 1
                if not self.companies[p]:
                    del self.companies[p]
                touched.add(p)


class Doc:
    __slots__ = ("blob", "cik", "doc_id", "phrases", "published_at", "url")

    def __init__(self, d: corpus.Document):
        self.doc_id, self.published_at, self.cik, self.url, self.blob = d.doc_id, d.published_at, d.cik, d.url, d.blob
        self.phrases = frozenset(sys.intern(p) for p in phrases(d.text))


def _ratio(now: int, prior: int) -> float:
    return (now + 1) / (prior + 1)


def _quarter(day: date) -> str:
    return f"{day.year}Q{(day.month - 1) // 3 + 1}"


def _evidence(window_docs, phrase: str) -> list[dict]:
    hits = [d for d in window_docs if phrase in d.phrases][:3]
    return [{"doc_id": d.doc_id, "published_at": d.published_at, "url": d.url,
             "sentence": sentence_with(zlib.decompress(d.blob).decode("utf-8"), phrase)} for d in hits]


def replay(first: date, last: date, run_id: str) -> dict:
    """Run the weekly replay and return the run summary; flags are written to flags.jsonl."""
    out = corpus.DATA / "runs" / run_id
    out.mkdir(parents=True)
    started, wall = datetime.now(timezone.utc), time.monotonic()
    now_w, prior_w = Window(), Window()
    in_now: deque = deque()    # docs in the now window, oldest first
    in_prior: deque = deque()  # docs in the prior window, oldest first
    candidates: set[str] = set()  # phrases whose rule status must be checked again every week
    flagged: list[str] = []
    folded: set[str] = set()
    per_quarter: dict[str, int] = defaultdict(int)
    docs_read = 0
    as_of, since = first, first - timedelta(days=PRIOR_START_DAYS)
    with (out / "flags.jsonl").open("w") as fh:
        while as_of <= last:
            touched: set[str] = set()
            for d in corpus.read(as_of, since):
                doc = Doc(d)
                docs_read += 1
                if doc.published_at >= (as_of - timedelta(days=NOW_DAYS)).isoformat():
                    in_now.append(doc)
                    now_w.add(doc, touched)
                else:
                    in_prior.append(doc)
                    prior_w.add(doc, touched)
            now_start = (as_of - timedelta(days=NOW_DAYS)).isoformat()
            while in_now and in_now[0].published_at < now_start:
                doc = in_now.popleft()
                now_w.remove(doc, touched)
                in_prior.append(doc)
                prior_w.add(doc, touched)
            prior_start = (as_of - timedelta(days=PRIOR_START_DAYS)).isoformat()
            while in_prior and in_prior[0].published_at < prior_start:
                prior_w.remove(in_prior.popleft(), touched)

            prior_total = len(prior_w.by_cik)
            candidates |= {p for p in touched if p in now_w.companies}
            meeting = []
            for p in list(candidates):
                now = now_w.companies.get(p, 0)
                prior = prior_w.companies.get(p, 0)
                if now < MIN_COMPANIES or _ratio(now, prior) < RISING_AT:
                    candidates.discard(p)  # only a count change (touched) can bring it back
                    continue
                if p in flagged or p in folded:
                    candidates.discard(p)  # decided for the rest of the run
                    continue
                if prior_total and prior / prior_total <= BOILERPLATE_SHARE:
                    meeting.append((p, now, prior))
            meeting.sort(key=lambda m: (-_ratio(m[1], m[2]), -m[1], m[0]))
            quarter = _quarter(as_of)
            for p, now, prior in meeting:
                if any(contains(p, f) or contains(f, p) for f in flagged):
                    folded.add(p)
                    continue
                if per_quarter[quarter] >= BUDGET_PER_QUARTER:
                    continue
                per_quarter[quarter] += 1
                flagged.append(p)
                iso = as_of.isocalendar()
                fh.write(json.dumps({
                    "run_id": run_id, "week": f"{iso.year}-W{iso.week:02d}", "as_of": as_of.isoformat(),
                    "phrase": p, "now": now, "prior": prior, "burst": round(_ratio(now, prior), 4),
                    "evidence": _evidence(in_now, p),
                }) + "\n")
            since, as_of = as_of + timedelta(days=1), as_of + timedelta(days=7)

    summary = {
        "run_id": run_id, "from": first.isoformat(), "to": last.isoformat(),
        "parameters": {"min_companies": MIN_COMPANIES, "rising_at": RISING_AT, "boilerplate_share": BOILERPLATE_SHARE,
                       "budget_per_quarter": BUDGET_PER_QUARTER, "now_days": NOW_DAYS + 1, "prior_days": NOW_DAYS + 1},
        "documents_read": docs_read, "flags": len(flagged), "folded": len(folded),
        "flags_per_quarter": dict(sorted(per_quarter.items())),
        "started": started.isoformat(timespec="seconds"),
        "ended": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "wall_seconds": round(time.monotonic() - wall, 1),
        "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
        "commit": _commit(),
    }
    (out / "run.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                              cwd=Path(__file__).parent, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def check(run_id: str) -> int:
    """Print leak and budget counts for a run; 0 when both are 0, else 1."""
    leak, per_quarter = 0, defaultdict(int)
    for line in (corpus.DATA / "runs" / run_id / "flags.jsonl").open():
        flag = json.loads(line)
        leak += any(e["published_at"] > flag["as_of"] for e in flag["evidence"])
        per_quarter[_quarter(date.fromisoformat(flag["as_of"]))] += 1
    budget = sum(n > BUDGET_PER_QUARTER for n in per_quarter.values())
    print(f"leak: {leak}")
    print(f"budget: {budget}")
    return 0 if leak == budget == 0 else 1


def _refuse(message: str) -> None:
    print(message, file=sys.stderr)
    sys.exit(2)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--from", dest="first", required=True)
    run.add_argument("--to", dest="last", required=True)
    run.add_argument("--run-id", required=True)
    chk = sub.add_parser("check")
    chk.add_argument("--run-id", required=True)
    args = parser.parse_args(argv)
    if args.command == "check":
        sys.exit(check(args.run_id))
    first, last = date.fromisoformat(args.first), date.fromisoformat(args.last)
    for day in (first, last):
        if day.weekday() != 6:
            _refuse(f"{day.isoformat()} is not a Sunday")
    if last >= TEST_WINDOW_START:
        _refuse("test window starts 2015-01-01: replay it in M3")
    if (corpus.DATA / "runs" / args.run_id).exists():
        _refuse(f"run {args.run_id} exists")
    summary = replay(first, last, args.run_id)
    print(json.dumps({k: summary[k] for k in ("run_id", "documents_read", "flags", "folded", "wall_seconds",
                                              "peak_rss_mb")}))


if __name__ == "__main__":
    main()
