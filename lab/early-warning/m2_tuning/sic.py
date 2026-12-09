"""SIC code per company, from SEC's submissions feed (spec lab/early-warning/specs/m2-tuning.md, Design §1).

    python3 sic.py fetch    # resumable; skips CIKs already in company_sic
"""

import argparse
import json
import os
import resource
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "m1_corpus_replay"))
import corpus

SEC_DATA_BASE = os.environ.get("FORESIGHT_SEC_DATA_BASE", "https://data.sec.gov")


def _get(path: str) -> bytes | None:
    """GET path under FORESIGHT_SEC_DATA_BASE with M1's fair-access limits; None when missing."""
    if SEC_DATA_BASE.startswith("/"):
        file = Path(SEC_DATA_BASE) / path
        return file.read_bytes() if file.exists() else None
    url = f"{SEC_DATA_BASE}/{path}"
    for attempt in range(4):
        corpus._SEC_RATE.wait()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": corpus.SEC_UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code != 429 and e.code < 500:
                corpus._fail(url, f"HTTP {e.code}")
        except OSError:
            pass
        time.sleep(0.15 + 2 * attempt)
    corpus._fail(url, "4 tries failed")


def sic_code(cik: str) -> str:
    """The company's 4-digit SIC code, or '' when SEC has none."""
    raw = _get(f"submissions/CIK{int(cik):010d}.json")
    sic = str(json.loads(raw).get("sic") or "").strip() if raw else ""
    return sic.zfill(4) if sic.isdigit() else ""


def fetch() -> None:
    started = time.monotonic()
    db = corpus.connect()
    db.execute("CREATE TABLE IF NOT EXISTS company_sic (cik TEXT PRIMARY KEY, sic TEXT)")
    todo = [r[0] for r in db.execute(
        "SELECT DISTINCT cik FROM documents WHERE source = '10k_item1' AND published_at < '2015-01-01'"
        " AND cik NOT IN (SELECT cik FROM company_sic) ORDER BY cik")]
    fetched = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for cik, sic in zip(todo, pool.map(sic_code, todo)):
            db.execute("INSERT INTO company_sic VALUES (?, ?)", (cik, sic))
            fetched += 1
            if fetched % 500 == 0:
                db.commit()
                print(f"{fetched}/{len(todo)}", file=sys.stderr, flush=True)
    db.commit()
    without = db.execute("SELECT COUNT(*) FROM company_sic WHERE sic = ''").fetchone()[0]
    db.close()
    print(json.dumps({"wall_seconds": round(time.monotonic() - started, 1),
                      "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)}))
    print(f"sic: {fetched} fetched, {without} without code")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_subparsers(dest="command", required=True).add_parser("fetch")
    parser.parse_args(argv)
    fetch()


if __name__ == "__main__":
    main()
