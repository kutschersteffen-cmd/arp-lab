"""Weltgraph: export the segment, product and geography revenue rows that `arp xbrl fetch` stored, as one CSV.

    arp xbrl fetch --universe <universe.csv> --market sec      # v2 pipeline, deterministic, no LLM
    python3 lab/world-graph/export_segments.py --out <arp-demo-data>/world-graph/company_segments.csv

Revenue rows only, latest fiscal year per company and axis. share_of_axis = value / the company's reported total
(the non-dimensional fact of the same concept and period; else the members' sum where the pipeline found it
equal to the total), blank otherwise or when a member exceeds the total: geography members
overlap (countries, regions, "Outside North America"), so the sum of the members is not the total.
Also prints coverage counts.
Run from backend/ with the backend installed (it reads v2's XbrlStore).
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter

from arp.config import get_settings
from arp.storage.xbrl_store import XbrlStore

COLUMNS = ["company_id", "cik", "form", "fiscal_year", "axis_kind", "level", "segment", "member", "value",
           "unit", "share_of_axis", "sum_matches_total", "concept", "accession"]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", required=True)
    args = p.parse_args(argv)
    store = XbrlStore(get_settings().xbrl_dir)
    covered, rows_out = Counter(), 0
    keys = store.ciks()
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for key in keys:
            rows = [r for r in store.read_segments(key) if r.metric == "revenue"]
            totals = {(t.concept, t.period_start, t.period_end): t.value for t in store.read_facts(key)} if rows else {}
            for kind in ("segment", "product", "geography"):
                of_kind = [r for r in rows if r.axis_kind == kind]
                if not of_kind:
                    continue
                year = max(r.fiscal_year for r in of_kind)
                latest = [r for r in of_kind if r.fiscal_year == year]
                covered[kind] += 1
                for r in latest:
                    total = totals.get((r.concept.rpartition(":")[2], r.period_start, r.period_end))
                    if total and r.value > 1.005 * total:  # gross before eliminations, or a mismatched total
                        total = None
                    if not total and r.sum_matches_total:  # the pipeline checked: members add up to the total
                        total = sum(g.value for g in latest if g.level == r.level and g.concept == r.concept)
                    w.writerow([r.company_id, key, r.form or "", r.fiscal_year, kind, r.level or "", r.segment,
                                r.member, r.value, r.unit or "", round(r.value / total, 6) if total else "",
                                str(r.sum_matches_total).lower(), r.concept, r.accession or ""])
                    rows_out += 1
            covered["any"] += bool(rows)
    print(f"companies {len(keys)}  with revenue rows {covered['any']}  segment {covered['segment']}  "
          f"product {covered['product']}  geography {covered['geography']}  rows {rows_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
