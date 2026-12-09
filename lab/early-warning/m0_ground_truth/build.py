"""M0 ground truth: the first thematic US ETF per theme, dated by its first SEC prospectus.

Steps (each cached in .cache/, so a rerun only fetches what is missing):
1. Union of the SEC's yearly "Investment Company Series and Class" files (2010-2026): every fund series
   seen in any year, so funds that closed after 2010 are kept.
2. ETFs: series or trust name says ETF / exchange-traded, or the trust is a known ETF-only trust.
3. Theme per fund from themes.py; leveraged, inverse and income wrappers are dropped.
4. First prospectus = earliest 485-type or N-1A filing linked to the series on EDGAR.
5. Writes candidates.csv, one row per fund and theme (a fund named for two themes counts for both).

Run: python3 build.py   (SEC fair access: generic User-Agent, < 10 requests per second)
"""

import csv
import json
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from themes import themes_of

HERE = Path(__file__).parent
CACHE = HERE / ".cache"
UA = {"User-Agent": "arp-lab research contact@example.com"}
SEC = "https://www.sec.gov/files/investment/data/other/"
SERIES_FILES = {  # year -> path under SEC; file names vary by year
    2010: "investment-company-series-and-class-information/investmentcompanyseriesclass2010.csv",
    2011: "investment-company-series-and-class-information/investment_company_series_class_2011.csv",
    2012: "investment-company-series-and-class-information/investment_company_series_class_2012.csv",
    2013: "investment-company-series-and-class-information/investment_company_series_class_2013.csv",
    2014: "investment-company-series-and-class-information/investment_company_series_class_2014.csv",
    2015: "investment-company-series-and-class-information/investment_company_series_class_2015.csv",
    2016: "investment-company-series-and-class-information/investment_company_series_class.csv",
    2017: "investment-company-series-and-class-information/investment_company_series_class_2017.csv",
    2018: "investment-company-series-and-class-information/investment_company_series_class_2018.csv",
    2019: "investment-company-series-and-class-information/investment_company_series_class_2019.csv",
    2020: "investment-company-series-and-class-information/investment_company_series_class_2020.csv",
    2021: "investment-company-series-and-class-information/investment_company_series_class_2021.csv",
    2022: "investment-company-series-and-class-information/investment_company_series_class_2022.csv",
    2023: "investment-company-series-class-information/investment_company_series_class_2023.csv",
    2024: "investment-company-series-and-class-information/investment-company-series-class-2024.csv",
    2025: "investment-company-series-class-information/investment-company-series-class-2025.csv",
    2026: "investment-company-series-class-information/investment-company-series-class-2026.csv",
}
SERIES_ID = re.compile(r"^S\d{9}$")
ETF_NAME = re.compile(r"\bETFs?\b|exchange[- ]traded|ishares|\bspdr\b|powershares|proshares|wisdomtree|global x|market vectors", re.I)
EDGAR = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={sid}&type={form}&dateb=&owner=include&count=100&output=atom"


def _get(url: str, tries: int = 4) -> bytes:
    for attempt in range(tries):
        time.sleep(0.15 + 2 * attempt)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as resp:
                return resp.read()
        except OSError:  # EDGAR answers 429/5xx under load; back off and retry
            if attempt == tries - 1:
                raise
    raise AssertionError("unreachable")


def load_series() -> dict[str, dict]:
    """Every fund series in any yearly file: name, trust, tickers and the years it was listed."""
    series: dict[str, dict] = {}
    for year, path in SERIES_FILES.items():
        local = CACHE / f"series_{year}.csv"
        if not local.exists():
            local.write_bytes(_get(SEC + path))
        with local.open(encoding="utf-8-sig", errors="replace") as fh:
            for row in csv.reader(fh):
                if len(row) < 9 or not SERIES_ID.match(row[4].strip()):
                    continue
                s = series.setdefault(row[4].strip(), {"trust": row[2].strip(), "tickers": set(), "names": {}})
                s["names"][year] = row[5].strip()
                ticker = row[8].strip()
                if ticker and ticker.upper() not in ("NULL", "[NULL]"):
                    s["tickers"].add(ticker)
    for s in series.values():
        s["name"] = s["names"][max(s["names"])]  # current name
    return series


def first_prospectus(series_id: str, dates: dict) -> str:
    """Earliest 485-type or N-1A filing date on EDGAR for the series ('' when EDGAR lists none)."""
    if series_id not in dates:
        found = []
        for form in ("485", "N-1A"):
            feed = _get(EDGAR.format(sid=series_id, form=form)).decode("latin-1")
            found += re.findall(r"<filing-date>([\d-]+)</filing-date>", feed)
        dates[series_id] = min(found, default="")
    return dates[series_id]


def main() -> None:
    CACHE.mkdir(exist_ok=True)
    series = load_series()
    dates_file = CACHE / "first_prospectus.json"
    dates = json.loads(dates_file.read_text()) if dates_file.exists() else {}
    latest = max(SERIES_FILES)

    themed = {sid: themes_of(s["name"]) for sid, s in series.items() if ETF_NAME.search(f"{s['name']} {s['trust']}")}
    themed = {sid: themes for sid, themes in themed.items() if themes}
    try:
        with ThreadPoolExecutor(4) as pool:  # 4 workers stay under SEC's 10 requests per second
            list(pool.map(lambda sid: first_prospectus(sid, dates), sorted(themed)))
    finally:
        dates_file.write_text(json.dumps(dates))

    rows = []
    for sid, theme in sorted((sid, t) for sid, themes in themed.items() for t in themes):
        s = series[sid]
        years = sorted(s["names"])
        # a fund renamed into a theme keeps its old prospectus date; date it by the first yearly file that shows the theme name
        theme_since = next(y for y in years if theme in themes_of(s["names"][y]))
        renamed = theme_since > years[0]
        rows.append({
            "series_id": sid, "fund": s["name"], "trust": s["trust"], "tickers": " ".join(sorted(s["tickers"])),
            "theme": theme, "first_prospectus": f"{theme_since}-01-01" if renamed else first_prospectus(sid, dates),
            "date_basis": f"renamed, theme name since {theme_since} file" if renamed else "first 485/N-1A filing",
            "listed_from": years[0], "listed_to": years[-1],
            "status": "active" if latest in years else "closed",
        })

    with (HERE / "candidates.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: (r["theme"], r["first_prospectus"] or "9999")))
    print(f"{len(series)} series, {len(themed)} thematic ETFs, {len(rows)} fund-theme rows -> candidates.csv")


if __name__ == "__main__":
    main()
