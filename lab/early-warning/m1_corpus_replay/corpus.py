"""Point-in-time corpus for the early-warning backtest (spec lab/early-warning/specs/m1-corpus-replay.md).

Every document carries the date it became public (the EDGAR "Date Filed"). `read(as_of)` is the only way the
replay reads documents, and it never returns one dated after `as_of`.

    python3 corpus.py ingest-10k --from 2002 --to 2019   # fiscal years, dated from the next year's index
    python3 corpus.py ingest-8k --quarter 2015Q1
    python3 corpus.py stats
"""

import argparse
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

DATA = Path(os.environ.get("FORESIGHT_DATA", Path(__file__).resolve().parent.parent / ".data"))
HF_BASE = os.environ.get("FORESIGHT_HF_BASE", "https://huggingface.co/datasets/eloukas/edgar-corpus/resolve/main")
EDGAR_BASE = os.environ.get("FORESIGHT_EDGAR_BASE", "https://www.sec.gov/Archives")
SEC_UA = os.environ.get("FORESIGHT_SEC_UA", "arp-lab research contact@example.com")
ARCHIVE_URL = "https://www.sec.gov/Archives/"
TEN_K_FORMS = {"10-K", "10-K405", "10-KSB", "10-KT"}
SPLITS = ("train", "validate", "test")
LICENCE_10K = "SEC public data; EDGAR-CORPUS Apache-2.0"
LICENCE_SEC = "SEC public data"

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (doc_id TEXT PRIMARY KEY, source TEXT, published_at TEXT, cik TEXT,
    company TEXT, url TEXT, licence TEXT, text BLOB);
CREATE INDEX IF NOT EXISTS documents_published ON documents (published_at, doc_id);
CREATE TABLE IF NOT EXISTS ingest_skips (source TEXT, year INTEGER, skipped_no_filing_date INTEGER,
    skipped_empty INTEGER, PRIMARY KEY (source, year));
CREATE TABLE IF NOT EXISTS fetched_filings (accession TEXT PRIMARY KEY);
"""


@dataclass(frozen=True)
class Document:
    doc_id: str
    source: str
    published_at: str
    cik: str
    company: str
    url: str
    blob: bytes  # zlib-compressed text

    @property
    def text(self) -> str:
        return zlib.decompress(self.blob).decode("utf-8")


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATA / "corpus.db", timeout=60)
    db.execute("PRAGMA journal_mode=WAL")  # the replay reads while an ingest writes
    db.executescript(SCHEMA)
    return db


def read(as_of: date, since: date | None = None):
    """Documents with since <= published_at <= as_of, ordered by published_at, doc_id."""
    db = connect()
    rows = db.execute(
        "SELECT doc_id, source, published_at, cik, company, url, text FROM documents"
        " WHERE published_at <= ? AND published_at >= ? ORDER BY published_at, doc_id",
        (as_of.isoformat(), since.isoformat() if since else ""),
    )
    for row in rows:
        yield Document(*row)
    db.close()


# --- fetching -----------------------------------------------------------------------------------------------

class _RateLimit:
    """At most `per_second` request starts per second across threads."""

    def __init__(self, per_second: float):
        self.gap = 1.0 / per_second
        self.lock = threading.Lock()
        self.next_at = 0.0

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            start = max(now, self.next_at)
            self.next_at = start + self.gap
        time.sleep(max(0.0, start - now))


_SEC_RATE = _RateLimit(8)


def _fail(url: str, why: str) -> None:
    print(f"error: {url}: {why}", file=sys.stderr)
    sys.exit(1)


def edgar_get(path: str) -> bytes | None:
    """GET path under FORESIGHT_EDGAR_BASE; None on 404 or a missing local file."""
    if EDGAR_BASE.startswith("/"):
        file = Path(EDGAR_BASE) / path
        return file.read_bytes() if file.exists() else None
    url = f"{EDGAR_BASE}/{path}"
    for attempt in range(4):
        _SEC_RATE.wait()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": SEC_UA}), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code != 429 and e.code < 500:
                _fail(url, f"HTTP {e.code}")
        except OSError:
            pass
        time.sleep(0.15 + 2 * attempt)
    _fail(url, "4 tries failed")


def hf_lines(year: int, split: str):
    """Lines of one EDGAR-CORPUS split file, streamed; nothing when the file is missing."""
    path = f"{year}/{split}.jsonl"
    if HF_BASE.startswith("/"):
        file = Path(HF_BASE) / path
        if file.exists():
            with file.open("rb") as fh:
                yield from fh
        return
    try:
        with urllib.request.urlopen(f"{HF_BASE}/{path}", timeout=120) as r:
            yield from r
    except urllib.error.HTTPError as e:
        if e.code != 404:
            _fail(f"{HF_BASE}/{path}", f"HTTP {e.code}")


def form_index(year: int, quarter: int) -> list[dict]:
    """Rows of one quarter's form.idx: form, company, cik, date, file. SEC's quarterly files for 2012 Q2-Q4 are
    empty, so a quarter without rows is read from its daily indexes instead."""
    rows = _index_rows(edgar_get(f"edgar/full-index/{year}/QTR{quarter}/form.idx"))
    if rows:
        return rows
    folder = f"edgar/daily-index/{year}/QTR{quarter}"
    listing = edgar_get(f"{folder}/index.json")
    names = [i["name"] for i in json.loads(listing)["directory"]["item"]] if listing else []
    for name in sorted(n for n in names if re.fullmatch(r"form\.\d{8}\.idx", n)):
        rows += _index_rows(edgar_get(f"{folder}/{name}"))
    return rows


def _index_rows(raw: bytes | None) -> list[dict]:
    if raw is None:
        return []
    lines = raw.decode("latin-1").splitlines()
    header = next(i for i, line in enumerate(lines) if line.startswith("Form Type"))
    company_at = lines[header].index("Company Name")
    rows = []
    for line in lines[header + 2:]:
        parts = line[company_at:].rsplit(None, 3)
        if len(parts) == 4:
            company, cik, filed, file = parts
            if len(filed) == 8 and filed.isdigit():  # daily indexes write 20120402
                filed = f"{filed[:4]}-{filed[4:6]}-{filed[6:]}"
            rows.append({"form": line[:company_at].strip(), "company": company.strip(), "cik": cik,
                         "date": filed, "file": file})
    return rows


# --- 10-K Item 1 ----------------------------------------------------------------------------------------------

def _filing_dates(fiscal_year: int) -> tuple[dict[str, dict], int]:
    """Per CIK the latest 10-K-family row filed in fiscal_year + 1, and how many CIKs had more than one."""
    rows: dict[str, list[dict]] = defaultdict(list)
    for q in range(1, 5):
        for row in form_index(fiscal_year + 1, q):
            if row["form"] in TEN_K_FORMS:
                rows[row["cik"]].append(row)
    latest = {cik: max(found, key=lambda r: r["date"]) for cik, found in rows.items()}
    return latest, sum(len(found) > 1 for found in rows.values())


def ingest_10k(first: int, last: int) -> None:
    db = connect()
    new = 0
    for year in range(first, last + 1):
        started = time.monotonic()
        dated, multi = _filing_dates(year)
        empty = no_date = year_new = records = 0
        for split in SPLITS:
            for line in hf_lines(year, split):
                record = json.loads(line)
                records += 1
                cik, text = str(record["cik"]).lstrip("0"), (record.get("section_1") or "").strip()
                if not text:
                    empty += 1
                    continue
                filing = dated.get(cik)
                if filing is None:
                    no_date += 1
                    continue
                cur = db.execute(
                    "INSERT OR IGNORE INTO documents VALUES (?, '10k_item1', ?, ?, ?, ?, ?, ?)",
                    (f"10k:{cik}:{year}", filing["date"], cik, filing["company"], ARCHIVE_URL + filing["file"],
                     LICENCE_10K, zlib.compress(text.encode("utf-8"))),
                )
                year_new += cur.rowcount
        db.execute("INSERT OR REPLACE INTO ingest_skips VALUES ('10k_item1', ?, ?, ?)", (year, no_date, empty))
        db.commit()
        new += year_new
        print(f"fiscal {year}: {records} records, {year_new} new, {no_date} no filing date, {empty} empty,"
              f" {multi} CIKs with >1 10-K in {year + 1}, {time.monotonic() - started:.0f} s", file=sys.stderr)
    db.close()
    print(f"10k_item1: {new} new")


# --- 8-K Exhibit 99 -------------------------------------------------------------------------------------------

class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.parts.append(" ")

    def handle_endtag(self, tag):
        self.parts.append(" ")

    def handle_startendtag(self, tag, attrs):
        self.parts.append(" ")

    def handle_data(self, data):
        self.parts.append(data)


def clean(text: str) -> str:
    """HTML (text containing <html) to text, tags to spaces; whitespace collapsed and stripped."""
    if "<html" in text.lower():
        parser = _Text()
        parser.feed(text)
        parser.close()
        text = "".join(parser.parts)
    return " ".join(text.split())


_DOCUMENT = re.compile(r"<DOCUMENT>(.*?)</DOCUMENT>", re.DOTALL)
_TAG = {name: re.compile(rf"<{name}>([^\n<]*)") for name in ("TYPE", "SEQUENCE")}
_TEXT = re.compile(r"<TEXT>(.*?)</TEXT>", re.DOTALL)


def exhibits_99(submission: str) -> tuple[list[tuple[str, str]], int]:
    """(sequence, cleaned text) of each EX-99 document, and how many EX-99s were empty after cleanup."""
    found, empty = [], 0
    for doc in _DOCUMENT.findall(submission):
        kind, seq, body = _TAG["TYPE"].search(doc), _TAG["SEQUENCE"].search(doc), _TEXT.search(doc)
        if not (kind and kind.group(1).strip().startswith("EX-99") and seq and body):
            continue
        text = clean(body.group(1))
        if text:
            found.append((seq.group(1).strip(), text))
        else:
            empty += 1
    return found, empty


def ingest_8k(quarter: str) -> None:
    year, q = int(quarter[:4]), int(quarter[5])
    groups: dict[str, dict] = {}
    for row in form_index(year, q):
        if row["form"] == "8-K":
            groups.setdefault(Path(row["file"]).stem, row)
    db = connect()
    done = {a for (a,) in db.execute("SELECT accession FROM fetched_filings")}
    todo = [(acc, row) for acc, row in groups.items() if acc not in done]
    new = empty = 0
    started = time.monotonic()
    with ThreadPoolExecutor(4) as pool:
        fetched = pool.map(lambda item: edgar_get(item[1]["file"]), todo)
        for i, ((acc, row), raw) in enumerate(zip(todo, fetched), 1):
            if raw is not None:
                docs, skipped = exhibits_99(raw.decode("utf-8", errors="replace"))
                empty += skipped
                for seq, text in docs:
                    cur = db.execute(
                        "INSERT OR IGNORE INTO documents VALUES (?, '8k_ex99', ?, ?, ?, ?, ?, ?)",
                        (f"8k:{acc}:{seq}", row["date"], row["cik"], row["company"], ARCHIVE_URL + row["file"],
                         LICENCE_SEC, zlib.compress(text.encode("utf-8"))),
                    )
                    new += cur.rowcount
            db.execute("INSERT OR IGNORE INTO fetched_filings VALUES (?)", (acc,))
            if i % 500 == 0:
                db.commit()
                print(f"{i}/{len(todo)} filings, {new} new, {time.monotonic() - started:.0f} s", file=sys.stderr)
    key = year * 10 + q
    old = db.execute("SELECT skipped_empty FROM ingest_skips WHERE source = '8k_ex99' AND year = ?", (key,)).fetchone()
    db.execute("INSERT OR REPLACE INTO ingest_skips VALUES ('8k_ex99', ?, 0, ?)", (key, (old[0] if old else 0) + empty))
    db.commit()
    db.close()
    print(f"{len(todo)} filings fetched in {time.monotonic() - started:.0f} s", file=sys.stderr)
    print(f"8k_ex99: {new} new")


# --- stats ----------------------------------------------------------------------------------------------------

def stats() -> list[str]:
    db = connect()
    lines = [f"{s} {y} {n}" for s, y, n in db.execute(
        "SELECT source, substr(published_at, 1, 4), count(*) FROM documents GROUP BY 1, 2 ORDER BY 1, 2")]
    no_date, empty = db.execute(
        "SELECT coalesce(sum(skipped_no_filing_date), 0), coalesce(sum(skipped_empty), 0) FROM ingest_skips").fetchone()
    db.close()
    return lines + [f"skipped_no_filing_date {no_date}", f"skipped_empty {empty}"]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    tenk = sub.add_parser("ingest-10k")
    tenk.add_argument("--from", dest="first", type=int, required=True)
    tenk.add_argument("--to", dest="last", type=int, required=True)
    eightk = sub.add_parser("ingest-8k")
    eightk.add_argument("--quarter", required=True, help="e.g. 2015Q1")
    sub.add_parser("stats")
    args = parser.parse_args(argv)
    if args.command == "ingest-10k":
        ingest_10k(args.first, args.last)
    elif args.command == "ingest-8k":
        ingest_8k(args.quarter)
    else:
        print("\n".join(stats()))


if __name__ == "__main__":
    main()
