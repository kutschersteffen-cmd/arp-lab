"""Test corpus for M3: 10-K Item 1 filed 2022-2023 from EDGAR (spec lab/early-warning/specs/m3-test.md).

    python3 edgar10k.py ingest --fiscal 2021 --to 2022   # each CIK's latest 10-K filed in fiscal + 1
    python3 edgar10k.py parity --fiscal 2020 --sample 300
    python3 edgar10k.py sic
    python3 edgar10k.py drop-8k
"""

import argparse
import json
import re
import statistics
import sys
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "m1_corpus_replay"))
import corpus
from phrases import phrases

MIN_CHARS = 500
_SEP = r"\s*[.:\-–—]?\s*"
_START = re.compile(rf"item\s*1{_SEP}business", re.IGNORECASE)
_END = re.compile(rf"item\s*1a{_SEP}risk\s+factors|item\s*2{_SEP}properties", re.IGNORECASE)


def submissions() -> zipfile.ZipFile:
    return zipfile.ZipFile(corpus.DATA / "sec-bulk" / "submissions.zip")


def _json(zf: zipfile.ZipFile, name: str) -> dict | None:
    try:
        return json.loads(zf.read(name))
    except KeyError:
        return None


def primary_document(zf: zipfile.ZipFile, cik: str, accession: str) -> str | None:
    """File name of the filing's primary document, from filings.recent or the overflow files."""
    main = _json(zf, f"CIK{int(cik):010d}.json")
    if main is None:
        return None
    tables = [main.get("filings", {}).get("recent", {})]
    tables += [_json(zf, f["name"]) or {} for f in main.get("filings", {}).get("files", [])]
    for t in tables:
        accs = t.get("accessionNumber", [])
        if accession in accs:
            return t["primaryDocument"][accs.index(accession)] or None
    return None


def item1(text: str) -> str:
    """Longest span from an 'Item 1. Business' heading to the next Item 1A / Item 2 heading (see spec §1)."""
    starts = [m.start() for m in _START.finditer(text)]
    ended, open_ended = [], []
    for s in starts:
        end = _END.search(text, s + 1)
        (ended if end else open_ended).append(text[s:end.start()] if end else text[s:])
    spans = ended or open_ended
    return max(spans, key=len).strip() if spans else ""


def _fetch(cik: str, accession: str, zf: zipfile.ZipFile) -> tuple[str, str | None, str]:
    """(status, url, item 1 text); status is new, no_primary, missing or empty."""
    doc = primary_document(zf, cik, accession)
    if doc is None:
        return "no_primary", None, ""
    path = f"edgar/data/{cik}/{accession.replace('-', '')}/{doc}"
    raw = corpus.edgar_get(path)
    if raw is None:
        return "missing", None, ""
    text = item1(corpus.clean(raw.decode("utf-8", errors="replace")))
    return ("new" if len(text) >= MIN_CHARS else "empty"), corpus.ARCHIVE_URL + path, text


def ingest(first: int, last: int) -> None:
    db = corpus.connect()
    zf = submissions()
    total = 0
    for fiscal in range(first, last + 1):
        dated, _ = corpus._filing_dates(fiscal)
        have = {d for (d,) in db.execute("SELECT doc_id FROM documents WHERE doc_id LIKE ?", (f"10k:%:{fiscal}",))}
        todo = [(cik, row) for cik, row in sorted(dated.items()) if f"10k:{cik}:{fiscal}" not in have]
        counts = {"new": 0, "no_primary": 0, "missing": 0, "empty": 0}
        with ThreadPoolExecutor(4) as pool:
            results = pool.map(lambda item: _fetch(item[0], Path(item[1]["file"]).stem, zf), todo)
            for i, ((cik, row), (status, url, text)) in enumerate(zip(todo, results), 1):
                counts[status] += 1
                if status == "new":
                    db.execute("INSERT OR IGNORE INTO documents VALUES (?, '10k_item1', ?, ?, ?, ?, ?, ?)",
                               (f"10k:{cik}:{fiscal}", row["date"], cik, row["company"], url, corpus.LICENCE_SEC,
                                zlib.compress(text.encode("utf-8"))))
                if i % 500 == 0:
                    db.commit()
                    print(f"fiscal {fiscal}: {i}/{len(todo)}", file=sys.stderr, flush=True)
        db.commit()
        total += counts["new"]
        print(f"fiscal {fiscal}: {len(dated)} filings, {counts['new']} new, {counts['no_primary']} no primary,"
              f" {counts['missing']} missing, {counts['empty']} empty", flush=True)
    db.close()
    print(f"10k_item1: {total} new")


def parity(fiscal: int, sample: int) -> str:
    db = corpus.connect()
    ciks = sorted((c for (c,) in db.execute("SELECT cik FROM documents WHERE doc_id LIKE ? AND source = '10k_item1'",
                                            (f"10k:%:{fiscal}",))), key=int)[:sample]
    dated, _ = corpus._filing_dates(fiscal)
    zf = submissions()
    scores, failed = [], 0
    for cik in ciks:
        row = dated.get(cik)
        status, _, text = _fetch(cik, Path(row["file"]).stem, zf) if row else ("no_primary", None, "")
        if status != "new":
            failed += 1
            continue
        (blob,) = db.execute("SELECT text FROM documents WHERE doc_id = ?", (f"10k:{cik}:{fiscal}",)).fetchone()
        a, b = phrases(zlib.decompress(blob).decode("utf-8")), phrases(text)
        scores.append(len(a & b) / len(a | b) if a | b else 1.0)
    db.close()
    median = statistics.median(scores) if scores else 0.0
    return f"parity: median {median:.3f}, below 0.5: {sum(s < 0.5 for s in scores)}, not extracted: {failed}"


def sic() -> str:
    db = corpus.connect()
    db.execute("CREATE TABLE IF NOT EXISTS company_sic (cik TEXT PRIMARY KEY, sic TEXT)")
    missing = [c for (c,) in db.execute(
        "SELECT DISTINCT cik FROM documents WHERE source = '10k_item1'"
        " AND cik NOT IN (SELECT cik FROM company_sic)")]
    zf = submissions()
    for cik in missing:
        data = _json(zf, f"CIK{int(cik):010d}.json") or {}
        code = str(data.get("sic") or "")
        db.execute("INSERT INTO company_sic VALUES (?, ?)", (cik, code.zfill(4) if code.isdigit() else ""))
    db.commit()
    (empty,) = db.execute("SELECT count(*) FROM company_sic WHERE sic = ''").fetchone()
    db.close()
    return f"sic: {len(missing)} added, {empty} without code"


def drop_8k() -> str:
    db = corpus.connect()
    n = db.execute("DELETE FROM documents WHERE source = '8k_ex99'").rowcount
    db.commit()
    db.close()
    return f"8k_ex99: {n} deleted"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("ingest")
    p.add_argument("--fiscal", type=int, required=True)
    p.add_argument("--to", type=int, required=True)
    p = sub.add_parser("parity")
    p.add_argument("--fiscal", type=int, required=True)
    p.add_argument("--sample", type=int, default=300)
    sub.add_parser("sic")
    sub.add_parser("drop-8k")
    args = parser.parse_args(argv)
    if args.command == "ingest":
        ingest(args.fiscal, args.to)
    elif args.command == "parity":
        print(parity(args.fiscal, args.sample))
    elif args.command == "sic":
        print(sic())
    else:
        print(drop_8k())


if __name__ == "__main__":
    main()
