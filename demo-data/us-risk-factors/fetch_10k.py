"""Download the latest 10-K of each company in companies.csv through ARPv2's own EDGAR source.

Writes <out>/filings/<TICKER>_<FY>.htm and <out>/manifest.csv (company_id,year,path) for `arp risk-view batch`.
Usage (from backend/): python <this file> --companies companies.csv --out <dir>
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
from pathlib import Path

import httpx

from arp.config import get_settings
from arp.ingestion.edgar import EdgarDocumentSource


async def main(companies: Path, out: Path) -> None:
    settings = get_settings()
    # Generic User-Agent from settings (no personal data); 0.15 s between requests stays far below SEC's 10/s limit.
    src = EdgarDocumentSource(settings.edgar_user_agent, settings.cache_dir)
    (out / "filings").mkdir(parents=True, exist_ok=True)
    rows, meta = [], []
    async with httpx.AsyncClient(headers=src.headers, timeout=60.0) as client:
        for c in csv.DictReader(companies.open(newline="")):
            cik = c.get("cik") or await src.resolve_cik(c["ticker"])  # optional cik column overrides the ticker map
            if not cik:
                print(f"{c['ticker']}: no CIK"); continue
            doc = await src.fetch_latest_annual_original(cik, client=client)
            if doc is None or doc.form != "10-K":
                print(f"{c['ticker']}: no 10-K ({doc.form if doc else None})"); continue
            fy = int(doc.filing_date[:4]) - (1 if doc.filing_date[5:7] <= "06" else 0)  # filed H1 -> prior fiscal year
            path = out / "filings" / f"{c['ticker']}_{fy}.htm"
            path.write_bytes(doc.content)
            rows.append({"company_id": c["ticker"], "year": fy, "path": str(path.resolve())})
            meta.append({**c, "cik": cik, "accession": doc.accession, "filing_date": doc.filing_date,
                         "fiscal_year": fy, "source_url": doc.source_url, "file": path.name, "bytes": len(doc.content)})
            print(f"{c['ticker']}: {doc.form} filed {doc.filing_date}, {len(doc.content) // 1024} KB")
    with (out / "manifest.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["company_id", "year", "path"]); w.writeheader(); w.writerows(rows)
    (out / "filings.json").write_text(json.dumps(meta, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--companies", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    asyncio.run(main(a.companies, a.out))
