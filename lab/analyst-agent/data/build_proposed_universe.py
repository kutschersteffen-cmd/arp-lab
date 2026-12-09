"""Builds proposed_universe.csv from proposals.json: the companies the analyst's own off-ledger proposal step names for the
eight dev themes, minus those in MSCI World. Needs network for the SEC ticker list (CIK for US tickers).

    cd backend && python ../lab/analyst-agent/data/build_proposed_universe.py
"""

import csv
import json
import re
from pathlib import Path

import httpx

from arp.analyst.steps import EM_HOLDINGS, index_of, norm
from arp.retrieval.annual_index import read_universe_file

HERE = Path(__file__).parent
US = {"US", "United States", "Canada"}


def main() -> None:
    themes = json.loads((HERE / "proposals.json").read_text())["themes"]
    tickers = httpx.get("https://www.sec.gov/files/company_tickers.json", headers={"User-Agent": "arp-lab research arp-annual-index/1.0 contact@example.org"}).json()
    cik = {row["ticker"].upper(): str(row["cik_str"]) for row in tickers.values()}
    em_isin: dict[str, str] = {}  # a proposal that is an EM holding gets its holdings ISIN: one ledger company, not two
    for ref in read_universe_file(EM_HOLDINGS):
        em_isin.setdefault(norm(ref.name), ref.isin or "")
    rows: dict[str, dict] = {}
    for theme, companies in themes.items():
        for c in companies:
            key = norm(c["name"])
            index = index_of(c["name"], c["isin"])
            if index == "world" or key in rows:
                continue
            ticker = (c["ticker"] or "").split(" / ")[0]
            rows[key] = {
                "company_id": re.sub(r"[^a-z0-9]+", "-", c["name"].lower()).strip("-"), "name": c["name"], "ticker": ticker,
                "cik": cik.get(ticker.upper(), "") if c["country"] in US else "", "country": c["country"], "isin": c["isin"] or (em_isin.get(key, "") if index == "em" else ""),
                "index": index, "first_theme": theme}
    with (HERE / "proposed_universe.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(next(iter(rows.values()))))
        writer.writeheader()
        writer.writerows(rows.values())
    print(f"{len(rows)} companies, {sum(1 for r in rows.values() if r['cik'])} with a CIK")


if __name__ == "__main__":
    main()
