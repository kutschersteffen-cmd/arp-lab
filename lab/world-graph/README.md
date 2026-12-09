# Weltgraph prototype (lab)

Plan: https://claude.ai/artifact/7kn4tGbdq7D94x2Pm23mXM · Spec of the current step: [SPEC.md](SPEC.md)

## WG-1: country and trade layer

```bash
# 1. extracts (about 100 s); ready-made copies are in arp-demo-data/world-graph/
python3 -I lab/world-graph/wg.py extract --baci <folder with BACI_HS22_V202601.zip> \
  --usgs <arp-demo-data>/phase2-sources/23-usgs/usgs/MCS2026_Commodities_Data.csv --out <arp-demo-data>/world-graph
# 2. tables (about 15 s)
export ARP_POSTGRES_DSN=postgresql+psycopg://arp:arp@localhost:5432/arp
python3 -I lab/world-graph/wg.py import --from <arp-demo-data>/world-graph
# 3. ask
python3 -I lab/world-graph/wg.py show HS2022 8542.31 --year 2024   # who exports integrated circuits (processors)
python3 -I lab/world-graph/wg.py show USGS Copper --year 2024      # who mines copper
```

Tests: `backend/tests/test_lab_world_graph.py` (the Postgres test needs `ARP_TEST_POSTGRES_DSN`).

Sources: BACI HS22 V202601 (CEPII, Etalab Open Licence 2.0), USGS Mineral Commodity Summaries 2026 (public domain).

## WG-2/WG-3: Taiwan shock on the semiconductor chain

```bash
python3 -I lab/world-graph/impact.py --chain lab/world-graph/chains/semiconductors.json \
  --scenario lab/world-graph/scenarios/taiwan.json \
  --segments <arp-demo-data>/world-graph/company_segments.csv --names <arp-demo-data>/company-data/strata-msci-world.json
```

Chain: 15 nodes (wafers, gases, resist, equipment, leading-edge foundry, OSAT, logic, memory, other ICs, discretes,
servers, PCs, phones, network, EVs), 24 edges, 27 mapped companies. Node loss = production share from a cited source
(foundry, OSAT) or BACI export share of the node's HS codes; propagation = Leontief bottleneck (no substitution, no
inventories: the short-run worst case). Company impact combines the supply hit (estimated weights) with the revenue
share sold into Taiwan (XBRL geography). Result of 2026-12-09: `results/taiwan-2026-12-09.txt`. Pre-registered controls:
8 of 10 in the top 25 (Applied Materials 26th, Lam Research 28th: only their Taiwan revenue counts so far); 10 of 10 in the top 40.
All rankings are upper bounds: no stocks, no substitution, and a node's own loss counts again through its inputs.
A company's supply hit adds node loss x weight (its share of revenue from that node) over its nodes, capped at 100 %.
Revenue shares divide by the reported total (export_segments.py), not by the sum of overlapping geography members.
Tests: `backend/tests/test_lab_world_impact.py`.

## WG-4 light: copper and GLP-1

- Copper (Chile and Peru out): `impact.py --chain chains/copper.json --scenario scenarios/copper.json ...`. Mine and
  refinery nodes read USGS shares; miners carry a `direct` share of own output in Chile/Peru (estimates). Result:
  `results/copper-2026-12-09.txt`. Miners elsewhere would gain from the price; not modelled yet.
- GLP-1 (demand shock): `demand.py --scenario scenarios/glp1.json --segments ... --variant basis|delusional`. Revenue
  at risk = mapped XBRL segment share x category drop. Basis = Gallup adoption 12.4 % x Cornell household cuts;
  outside the US the basis drop is scaled by 0.25 (assumption) per segment's US share; delusional = the plan's halving. Results: `results/glp1-*-2026-12-09.txt`. First-round effect only.
- China export stop (rare earths, magnets, gallium): `impact.py --chain chains/rare-earths-gallium.json --scenario
  scenarios/china-re-gallium.json ...`. Refining 91 % and magnets 94 % from the IEA, gallium from USGS; end products
  have no direct loss and are hit only through their inputs. Result: `results/china-re-gallium-2026-12-09.txt`
  (carmakers 70-83 %, Skyworks 90 %, Vestas 44 %, Apple 36 %). Dependences and weights are estimates; no stocks.
- Hormuz closed (crude and LNG from the Gulf): `impact.py --chain chains/hormuz-energy.json --scenario
  scenarios/hormuz.json ...`. New node kind `importer`: one country's supply loss = its BACI imports from the Gulf x
  import dependence x (1 - bypass); crude bypass 18 % (EIA: 2.6 of 14.5 mb/d). Japan: 93 % of crude imports from the
  Gulf, only 6 % of LNG. Result: `results/hormuz-2026-12-09.txt` (ENEOS, Idemitsu 53 %, Inpex 35 %, TotalEnergies 20 %).

## Sector layer (EXIOBASE, Ghosh)

`sectors.py` runs a supply shock on EXIOBASE 3.11.2 (2022, built with v2's `arp io build-full IOT_2022_ixi.zip --out DIR`,
from zenodo.org/records/23039074, CC BY-SA: download, don't commit) and maps MSCI World companies to their home-region
node by NACE (`chains/nace-overrides.json` fixes ENEOS and Idemitsu, which STRATA lists as 06.10).

```
python3 lab/world-graph/sectors.py --value-chain DIR --scenario lab/world-graph/scenarios/hormuz-sector.json \
    --names <arp-demo-data>/company-data/strata-msci-world.json
```

Finding: the sector layer does not carry either route scenario yet. Hormuz: the 2022 table books almost no crude
input for Japanese refineries (JP refinery output 98 bn EUR, crude purchases ~1 bn), so the Gulf loss stays inside the
Middle East aggregate and hits Israeli companies (Israel sits in that aggregate). Rhine: transport is a small share of
input value, so a 30 % cut of German inland shipping moves no company by more than 0.13 %; 2018 showed real plant
cuts (BASF Ludwigshafen). Results kept as evidence: `results/hormuz-sector-*.txt`, `results/rhine-sector-*.txt`.

