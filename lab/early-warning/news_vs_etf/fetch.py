"""Fetch the GDELT DOC 2.0 news volume (share of all monitored articles, per day,
2017 to Nov 2026) for each test theme, querying the OR of its terms in m3_test/test_terms.csv.

    python fetch.py            # skips themes already fetched
Writes ../.data/news/<theme>.json. GDELT allows one request per 5 s."""
import csv
import json
import subprocess
import sys
import time
import urllib.parse
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / ".data" / "news"
API = "https://api.gdeltproject.org/api/v2/doc/doc"
# GDELT rejects keywords shorter than 3 characters; widen those to a phrase.
TOO_SHORT = {"5g": ["5g network", "5g networks", "5g wireless"]}


def terms_by_theme():
    terms = defaultdict(list)
    with open(HERE.parent / "m3_test" / "test_terms.csv", newline="") as f:
        for row in csv.DictReader(f):
            terms[row["theme"]] += TOO_SHORT.get(row["term"], [row["term"]])
    return terms


def query(terms):
    quoted = [f'"{t}"' if " " in t or "-" in t else t for t in terms]
    return quoted[0] if len(quoted) == 1 else "(" + " OR ".join(quoted) + ")"


def fetch(q):
    url = API + "?" + urllib.parse.urlencode({
        "query": q, "mode": "timelinevol", "format": "json",
        "startdatetime": "20170101000000", "enddatetime": "20261130235959"})
    for attempt in range(80):
        r = subprocess.run(["curl", "-sS", "--max-time", "90", url], capture_output=True, text=True, check=False)
        if r.returncode == 0 and r.stdout.lstrip().startswith("{"):
            return json.loads(r.stdout)
        print(f"  retry {attempt + 1}: {(r.stdout or r.stderr)[:120]!r}", file=sys.stderr)
        time.sleep(8)
    raise SystemExit(f"GDELT did not answer for {q}")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for theme, terms in sorted(terms_by_theme().items()):
        path = OUT / f"{theme}.json"
        if path.exists():
            continue
        q = query(terms)
        print(theme, q, file=sys.stderr)
        data = fetch(q)
        path.write_text(json.dumps({"theme": theme, "query": q, **data}))
        time.sleep(6)


if __name__ == "__main__":
    main()
