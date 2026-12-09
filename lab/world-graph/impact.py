"""Weltgraph prototype, WG-2/WG-3: who loses when a country drops out of a supply chain.

    python3 lab/world-graph/impact.py --chain lab/world-graph/chains/semiconductors.json \
        --scenario lab/world-graph/scenarios/taiwan.json \
        --segments <arp-demo-data>/world-graph/company_segments.csv --names <arp-demo-data>/company-data/strata-msci-world.json

Three steps, all explainable:
  1. node loss: share of a chain node supplied by the outage countries (production shares from the chain file,
     else BACI export shares of its HS codes, value-weighted, from WG-1's country_product_shares; for a node
     with `importer`, that country's imports from the outage countries x its import dependence x (1 - bypass);
     the scenario's `bypass` is keyed by the node's first HS code).
  2. propagation: a node keeps (1 - own loss) x the worst of its inputs, each input weighted by its dependence
     (no substitution in the short run: the Leontief bottleneck).
  3. company impact: 1 - (1 - supply hit) x (1 - revenue share sold into the outage countries), where the supply
     hit is the sum over the chain nodes the company works in of node loss x the company's (estimated) weight
     there (its share of revenue from that node), plus the share of its own output located in the outage countries
     (mines, plants: `direct`), capped at 100 %,
     and the revenue share comes from the XBRL geography segments (WG-1 segment export).
Every company line carries its evidence. Stdlib + psycopg.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import defaultdict
from pathlib import Path


def connect():
    import psycopg

    dsn = os.environ.get("ARP_POSTGRES_DSN", "").replace("postgresql+psycopg://", "postgresql://")
    if not dsn:
        sys.exit("ARP_POSTGRES_DSN is not set")
    return psycopg.connect(dsn)


def usgs_share(cur, usgs: dict, countries: list[str]) -> tuple[float, int]:
    """(world share of the outage countries, year) for a USGS commodity and measure, latest year."""
    cur.execute("select max(year) from material_production where commodity = %s and measure = %s",
                (usgs["commodity"], usgs["measure"]))
    year = cur.fetchone()[0]
    cur.execute("select sum(world_share) from material_production where commodity = %s and measure = %s"
                " and year = %s and country = any(%s)", (usgs["commodity"], usgs["measure"], year, countries))
    return (cur.fetchone()[0] or 0.0), year


def hs_shares(cur, codes: list[str], countries: list[str], year: int) -> tuple[float, float]:
    """(share of world export value from the countries, world export value kUSD) over the HS codes together."""
    cur.execute("select sum(export_kusd), sum(export_kusd) filter (where country_iso3 = any(%s))"
                " from country_product_shares where year = %s and hs6 = any(%s)", (countries, year, codes))
    world, lost = cur.fetchone()
    return ((lost or 0.0) / world if world else 0.0), (world or 0.0)


def import_share(cur, codes: list[str], importer: str, countries: list[str], year: int) -> tuple[float, float]:
    """(share of the importer's import value from the countries, its import value kUSD) over the HS codes."""
    cur.execute("select sum(value_kusd), sum(value_kusd) filter (where exporter_iso3 = any(%s))"
                " from country_product_flows where year = %s and hs6 = any(%s) and importer_iso3 = %s",
                (countries, year, codes, importer))
    total, lost = cur.fetchone()
    return ((lost or 0.0) / total if total else 0.0), (total or 0.0)


def node_losses(chain: dict, own: dict[str, float]) -> dict[str, float]:
    """Loss per node after propagation; `own` is each node's direct loss."""
    inputs = defaultdict(list)
    for e in chain["edges"]:
        inputs[e["to"]].append((e["from"], e.get("dependence", 1.0)))
    avail: dict[str, float] = {}

    def availability(node: str, seen: tuple = ()) -> float:
        if node in avail:
            return avail[node]
        if node in seen:
            raise ValueError(f"cycle at {node}")
        worst = min((1 - dep * (1 - availability(src, seen + (node,))) for src, dep in inputs[node]), default=1.0)
        avail[node] = (1 - own[node]) * worst
        return avail[node]

    return {n["id"]: round(1 - availability(n["id"]), 4) for n in chain["nodes"]}


def geo_shares(segments_csv: Path, labels: set[str]) -> dict[str, tuple[float, str]]:
    """ISIN -> (revenue share sold into the outage countries, summed over their labels, evidence)."""
    found = defaultdict(list)
    with open(segments_csv, newline="") as f:
        for r in csv.DictReader(f):
            if r["axis_kind"] == "geography" and r["segment"].strip() in labels and r["share_of_axis"]:
                share = float(r["share_of_axis"])
                found[r["company_id"]].append((share, f"{share:.1%} of FY{r['fiscal_year']} revenue in "
                                                      f"{r['segment'].strip()} (SEC XBRL {r['form']}, {r['accession']})"))
    return {k: (min(sum(s for s, _ in v), 1.0), "; ".join(n for _, n in v)) for k, v in found.items()}


def rank(chain: dict, scenario: dict, losses: dict[str, float], geo: dict, names: dict[str, str]) -> list[dict]:
    mapped = {c["isin"]: c for c in chain["companies"]}
    labels = {n["id"]: n["label"] for n in chain["nodes"]}
    rows = []
    for isin in set(mapped) | set(geo):
        c = mapped.get(isin, {"nodes": {}})
        supply, evidence = 0.0, []
        if "direct" in c:  # own output located in the outage countries (mines, plants)
            supply = c["direct"]["share"]
            evidence.append(f"{supply:.0%} of own output in the outage countries: {c['direct']['note']}")
        for node, weight in c.get("nodes", {}).items():  # weight = share of revenue from that node
            supply += weight * losses[node]
            evidence.append(f"{labels[node]}: {losses[node]:.0%} supply lost x weight {weight} (estimated)")
        supply = min(supply, 1.0)
        revenue, rev_note = geo.get(isin, (0.0, None))
        if rev_note:
            evidence.append(rev_note)
        impact = 1 - (1 - supply) * (1 - revenue)
        if impact > 0:
            rows.append({"isin": isin, "name": names.get(isin, c.get("name", isin)), "impact": round(impact, 4),
                         "supply_hit": round(supply, 4), "revenue_share": round(revenue, 4),
                         "control": isin in scenario.get("controls", []), "evidence": evidence})
    return sorted(rows, key=lambda r: (-r["impact"], r["name"]))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--chain", required=True)
    p.add_argument("--scenario", required=True)
    p.add_argument("--segments", required=True, help="company_segments.csv from export_segments.py")
    p.add_argument("--names", help="strata-msci-world.json, for company names")
    p.add_argument("--year", type=int, default=2024)
    p.add_argument("--top", type=int, default=25)
    p.add_argument("--json", dest="json_out", help="write the full result here")
    args = p.parse_args(argv)
    chain = json.loads(Path(args.chain).read_text())
    scenario = json.loads(Path(args.scenario).read_text())
    names = {}
    if args.names:
        names = {r["isin"]: r["name"] for r in json.loads(Path(args.names).read_text())["msci_world"]["constituents"]}

    own, node_notes = {}, {}
    with connect() as conn, conn.cursor() as cur:
        for n in chain["nodes"]:
            if "usgs" in n:
                own[n["id"]], year = usgs_share(cur, n["usgs"], scenario.get("usgs_countries", []))
                node_notes[n["id"]] = f"USGS MCS 2026, {n['usgs']['commodity']} {n['usgs']['measure']} {year}"
            elif "importer" in n:  # one country's supply: imports from the outage countries x import dependence
                share, total = import_share(cur, n["hs"], n["importer"], scenario.get("countries", []), args.year)
                dep, bypass = n.get("import_dependence", 1.0), scenario.get("bypass", {}).get(n["hs"][0], 0.0)
                own[n["id"]] = share * dep * (1 - bypass)
                node_notes[n["id"]] = (f"BACI {args.year}, {n['importer']} imports HS {', '.join(n['hs'])} "
                                       f"({total / 1e6:,.1f} bn USD): {share:.0%} from the outage countries"
                                       f" x import dependence {dep:.0%} ({n.get('source', 'estimate')})"
                                       + (f" x (1 - bypass {bypass:.0%})" if bypass else ""))
            elif "shares" in n:
                own[n["id"]] = sum(n["shares"].get(c, 0.0) for c in scenario.get("countries", []))
                node_notes[n["id"]] = n["source"]
            else:
                own[n["id"]], world = hs_shares(cur, n["hs"], scenario.get("countries", []), args.year)
                node_notes[n["id"]] = f"BACI {args.year}, HS {', '.join(n['hs'])}, world exports {world / 1e6:,.0f} bn USD"
    losses = node_losses(chain, own)
    rows = rank(chain, scenario, losses, geo_shares(Path(args.segments), set(scenario.get("geo_labels", []))), names)

    print(f"$ python3 lab/world-graph/impact.py --chain {args.chain} --scenario {args.scenario} --year {args.year}"
          f" --top {args.top} --segments company_segments.csv --names strata-msci-world.json")
    print(f"\nScenario: {scenario['label']}\nUpper bound: no stocks, no substitution, and a node's own loss"
          " counts again through its inputs.\n\nChain nodes (direct loss -> after propagation):")
    for n in chain["nodes"]:
        print(f"  {n['label']}: {own[n['id']]:.0%} -> {losses[n['id']]:.0%}   [{node_notes[n['id']]}]")
    print(f"\nTop {args.top} companies by revenue at risk:")
    for i, r in enumerate(rows[:args.top], 1):
        print(f"{i:>3}. {r['name']}{' *' if r['control'] else ''}  {r['impact']:.0%}")
        for e in r["evidence"]:
            print(f"       - {e}")
    controls = scenario.get("controls", [])
    if controls:
        top = {r["isin"] for r in rows[:args.top]}
        hit = [c for c in controls if c in top]
        missing = [names.get(c, c) for c in controls if c not in top]
        print(f"\nControls in top {args.top}: {len(hit)} of {len(controls)}" + (f"; missing: {', '.join(missing)}" if missing else ""))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps({"scenario": scenario["id"], "node_direct": own, "node_loss": losses,
                                                   "node_sources": node_notes, "companies": rows}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
