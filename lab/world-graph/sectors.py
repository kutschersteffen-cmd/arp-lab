"""Weltgraph prototype, sector layer: who loses when a region's sectors lose supply (EXIOBASE, Ghosh).

    python3 lab/world-graph/sectors.py --value-chain <dir from `arp io build-full`> \
        --scenario lab/world-graph/scenarios/hormuz-sector.json --names <arp-demo-data>/company-data/strata-msci-world.json

Three steps, all explainable:
  1. shock: each scenario line cuts the primary inputs of some EXIOBASE sectors in one region by a percentage.
  2. propagation: Ghosh supply model of v2's Value Chain Explorer (dx' = dv'·G), summed over the lines;
     relative loss of a node = -dx / x.
  3. company impact: the loss of the company's home-region node(s) for its NACE code (longest prefix match in
     v2's exiobase_nace.csv, output-weighted when one code maps to several sectors), or the share of own output
     in the shocked region (`direct`, estimated) when that is larger.
Every company line carries its evidence. Needs the v2 backend (numpy).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from arp.research.value_chain.model import load_value_chain

MAPPING = Path(__file__).resolve().parents[2] / "backend/arp/research/indirect_exposure/reference/exiobase_nace.csv"
OVERRIDES = Path(__file__).resolve().parent / "chains/nace-overrides.json"

# MSCI World countries -> EXIOBASE region (the 44 countries keep their code; the rest go to a rest-of-world region)
REGION = {
    "United States": "US", "Japan": "JP", "Canada": "CA", "United Kingdom": "GB", "France": "FR", "Germany": "DE",
    "Australia": "AU", "Sweden": "SE", "Switzerland": "CH", "Netherlands": "NL", "Hong Kong": "WA", "Italy": "IT",
    "Spain": "ES", "Israel": "WM", "Denmark": "DK", "Singapore": "WA", "Finland": "FI", "Belgium": "BE",
    "Norway": "NO", "Austria": "AT", "Ireland": "IE", "Portugal": "PT", "New Zealand": "WA",
}


def read_nodes(vc_dir: Path) -> list[dict]:
    with open(vc_dir / "nodes.csv", newline="") as f:
        return [{"id": r["node_id"], "region": r["region"], "sector": r["sector"], "x": float(r["output_meur"])}
                for r in csv.DictReader(f)]


def nace_sectors(mapping: Path) -> dict[str, set[str]]:
    out = defaultdict(set)
    with open(mapping, newline="") as f:
        for r in csv.DictReader(f):
            out[r["nace21_code"]].add(r["exiobase_sector"])
    return out


def sectors_for(nace: str, table: dict[str, set[str]]) -> tuple[str, set[str]]:
    """Longest NACE prefix with a mapping, e.g. 20.14 -> 20.1 -> 20."""
    code = nace
    while code:
        if code in table:
            return code, table[code]
        code = code[:-1].rstrip(".")
    return "", set()


def node_losses(vc, nodes: list[dict], scenario: dict) -> np.ndarray:
    """Relative output loss per node (0..1), summed over the scenario's shock lines."""
    dx = np.zeros(len(nodes))
    for line in scenario["shocks"]:
        ids = [n["id"] for n in nodes if n["region"] == line["region"] and n["sector"] in line["sectors"]]
        if not ids:
            raise ValueError(f"no node for {line['region']} {line['sectors']}")
        dx += vc.shock_quantity("supply", line["pct"], nodes=ids).dx
    x = np.array([n["x"] for n in nodes])
    return np.divide(-dx, x, out=np.zeros(len(nodes)), where=x > 0)


def rank(nodes: list[dict], loss: np.ndarray, companies: list[dict], scenario: dict, table, overrides) -> list[dict]:
    at = {(n["region"], n["sector"]): i for i, n in enumerate(nodes)}
    direct = {d["isin"]: d for d in scenario.get("direct", [])}
    rows = []
    for c in companies:
        region = REGION.get(c["country"])
        nace = overrides.get(c["isin"], c.get("nace21") or "")
        code, sectors = sectors_for(nace, table)
        idx = [at[(region, s)] for s in sorted(sectors) if (region, s) in at and nodes[at[(region, s)]]["x"] > 0]
        impact, evidence = 0.0, []
        if idx:
            w = np.array([nodes[i]["x"] for i in idx])
            impact = float(loss[idx] @ w / w.sum())
            names = "; ".join(nodes[i]["sector"] for i in idx)
            evidence.append(f"{impact:.2%} output loss of {region} {names} (NACE {code}"
                            f"{', overridden' if c['isin'] in overrides else ''}; EXIOBASE Ghosh)")
        if c["isin"] in direct and direct[c["isin"]]["share"] > impact:
            impact = direct[c["isin"]]["share"]
            evidence.append(f"{impact:.0%} of own output in the shocked region: {direct[c['isin']]['note']}")
        if impact > 0:
            rows.append({"isin": c["isin"], "name": c["name"], "impact": round(impact, 5), "evidence": evidence,
                         "control": c["isin"] in scenario.get("controls", [])})
    return sorted(rows, key=lambda r: (-r["impact"], r["name"]))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--value-chain", required=True, help="directory written by `arp io build-full`")
    p.add_argument("--scenario", required=True)
    p.add_argument("--names", required=True, help="strata-msci-world.json (name, country, nace21 per ISIN)")
    p.add_argument("--top", type=int, default=25)
    p.add_argument("--json", dest="json_out")
    args = p.parse_args(argv)
    vc_dir = Path(args.value_chain)
    scenario = json.loads(Path(args.scenario).read_text())
    companies = json.loads(Path(args.names).read_text())["msci_world"]["constituents"]
    overrides = {k: v["nace21"] for k, v in json.loads(OVERRIDES.read_text()).items()} if OVERRIDES.is_file() else {}
    nodes = read_nodes(vc_dir)
    loss = node_losses(load_value_chain(vc_dir), nodes, scenario)
    rows = rank(nodes, loss, companies, scenario, nace_sectors(MAPPING), overrides)

    print(f"$ python3 lab/world-graph/sectors.py --scenario {args.scenario} --top {args.top}\n")
    print(f"Scenario: {scenario['label']}\n\nShocks:")
    for line in scenario["shocks"]:
        print(f"  {line['region']} {'; '.join(line['sectors'])}: {line['pct']} %   [{line['source']}]")
    print("\nMost hit nodes outside the shocked ones (output loss):")
    shocked = {(s["region"], sec) for s in scenario["shocks"] for sec in s["sectors"]}
    hit = [i for i in np.argsort(-loss) if (nodes[i]["region"], nodes[i]["sector"]) not in shocked][:15]
    for i in hit:
        print(f"  {nodes[i]['region']} {nodes[i]['sector']}: {loss[i]:.1%}")
    print(f"\nTop {args.top} companies by output at risk:")
    for i, r in enumerate(rows[:args.top], 1):
        print(f"{i:>3}. {r['name']}{' *' if r['control'] else ''}  {r['impact']:.2%}")
        for e in r["evidence"]:
            print(f"       - {e}")
    controls = scenario.get("controls", [])
    if controls:
        top = {r["isin"] for r in rows[:args.top]}
        missing = [c for c in controls if c not in top]
        print(f"\nControls in top {args.top}: {len(controls) - len(missing)} of {len(controls)}"
              + (f"; missing: {', '.join(missing)}" if missing else ""))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps({"scenario": scenario["id"], "companies": rows}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
