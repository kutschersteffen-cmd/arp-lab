"""Weltgraph prototype, WG-4 demand shock: revenue at risk when demand for product categories drops.

    python3 lab/world-graph/demand.py --scenario lab/world-graph/scenarios/glp1.json \
        --segments <arp-demo-data>/world-graph/company_segments.csv [--variant basis|delusional]

Revenue at risk = sum over the company's mapped segments of (segment share of revenue x category demand drop).
A variant's drops are US numbers; a segment sold partly outside the US (`us_share`, estimated) gets the drop x
(us_share + (1 - us_share) x the variant's `non_us_scale`).
Segment shares come from the XBRL segment export; each line names the segment row it used. Stdlib only.
First-round effect only: suppliers of these companies (packaging, sugar, cocoa) come with the sector layer later.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path


def segment_rows(segments_csv: Path) -> dict[tuple[str, str], dict]:
    """(company, segment name) -> row; a segment-axis row wins over a product row of the same name."""
    out = {}
    with open(segments_csv, newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["axis_kind"] in ("segment", "product") and r["share_of_axis"]]
    for r in sorted(rows, key=lambda r: r["axis_kind"] != "segment"):
        out.setdefault((r["company_id"], r["segment"].strip()), r)
    return out


def at_risk(scenario: dict, variant: str, rows: dict) -> tuple[list[dict], list[str]]:
    drops = scenario["variants"][variant]["drops"]
    non_us = scenario["variants"][variant].get("non_us_scale", 1.0)
    by, missing = defaultdict(lambda: {"risk": 0.0, "evidence": []}), []
    for e in scenario["exposures"]:
        r = rows.get((e["isin"], e["segment"]))
        if r is None:
            missing.append(f"{e['name']}: {e['segment']}")
            continue
        us = e.get("us_share", 1.0)
        share, drop = float(r["share_of_axis"]), drops[e["category"]] * (us + (1 - us) * non_us)
        c = by[e["isin"]]
        c["name"] = e["name"]
        c["risk"] += share * drop
        c["evidence"].append(f"{e['segment']} = {share:.0%} of FY{r['fiscal_year']} revenue (SEC XBRL {r['form']},"
                             f" {r['accession']}) x {e['category']} -{drop:.2%}"
                             + (f" ({us:.0%} US, estimate)" if us < 1 else ""))
    out = [{"isin": k, "name": v["name"], "revenue_at_risk": round(v["risk"], 4), "evidence": v["evidence"]} for k, v in by.items()]
    return sorted(out, key=lambda r: (-r["revenue_at_risk"], r["name"])), missing


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--scenario", required=True)
    p.add_argument("--segments", required=True)
    p.add_argument("--variant", default="basis")
    args = p.parse_args(argv)
    scenario = json.loads(Path(args.scenario).read_text())
    if args.variant not in scenario["variants"]:
        print(f"unknown variant {args.variant}; known: {', '.join(scenario['variants'])}")
        return 2
    v = scenario["variants"][args.variant]
    rows, missing = at_risk(scenario, args.variant, segment_rows(Path(args.segments)))
    print(f"$ python3 lab/world-graph/demand.py --scenario {args.scenario} --variant {args.variant}\n")
    print(f"Scenario: {scenario['label']} ({args.variant})\n{v['note']}")
    if v.get("non_us_scale", 1.0) != 1.0:
        print(f"  outside the US: x {v['non_us_scale']} ({v['non_us_note']})")
    for cat, drop in v["drops"].items():
        print(f"  {cat}: -{drop:.1%}" + (f"   [{v['sources'][cat]}]" if "sources" in v else ""))
    print("\nRevenue at risk:")
    for i, r in enumerate(rows, 1):
        print(f"{i:>3}. {r['name']}  {r['revenue_at_risk']:.1%}")
        for e in r["evidence"]:
            print(f"       - {e}")
    if missing:
        print("\nMapped segments not found in the segment data: " + "; ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
