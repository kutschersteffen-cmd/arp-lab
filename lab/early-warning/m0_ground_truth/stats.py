"""M0 stats: one row per theme (its first launched ETF) and the count per year, from candidates.csv.

A theme's date is the earliest first prospectus among its funds that got a ticker (launched).
Funds marked "drop" in review.csv (hand-checked false matches) are left out.
Gate G0: at least 30 themes dated 2015-2024 (the test window); lowered from 40 by the owner on 2026-12-08.
Run: python3 stats.py   (after build.py; prints the report and writes themes.csv)
"""

import csv
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
TEST_WINDOW = ("2015-01-01", "2024-12-31")
TUNING_WINDOW = ("2007-01-01", "2014-12-31")
G0_MIN = 30


def main() -> None:
    with (HERE / "review.csv").open() as fh:
        dropped = {r["series_id"] for r in csv.DictReader(fh) if r["decision"] == "drop"}
    with (HERE / "candidates.csv").open() as fh:
        funds = [r for r in csv.DictReader(fh)
                 if r["tickers"] and r["first_prospectus"] and r["series_id"] not in dropped]

    themes: dict[str, dict] = {}
    for f in sorted(funds, key=lambda r: r["first_prospectus"]):
        t = themes.setdefault(f["theme"], {"theme": f["theme"], "first_prospectus": f["first_prospectus"],
                                           "first_fund": f["fund"], "first_tickers": f["tickers"], "funds": 0})
        t["funds"] += 1

    rows = sorted(themes.values(), key=lambda t: t["first_prospectus"])
    with (HERE / "themes.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    in_window = lambda d, w: w[0] <= d <= w[1]  # noqa: E731
    test = [t for t in rows if in_window(t["first_prospectus"], TEST_WINDOW)]
    tuning = [t for t in rows if in_window(t["first_prospectus"], TUNING_WINDOW)]
    print(f"{len(funds)} launched thematic ETFs, {len(rows)} themes")
    print(f"tuning 2007-2014: {len(tuning)} themes, test 2015-2024: {len(test)} themes, gate G0 (>= {G0_MIN}): {'pass' if len(test) >= G0_MIN else 'FAIL'}")
    for year, n in sorted(Counter(t["first_prospectus"][:4] for t in rows).items()):
        print(year, n)


if __name__ == "__main__":
    main()
