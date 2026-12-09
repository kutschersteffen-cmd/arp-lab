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
8 of 10 in the top 25 (Lam Research 26th, Applied Materials 32nd: only their Taiwan revenue counts so far); 10 of 10 in the top 40.
Tests: `backend/tests/test_lab_world_impact.py`.

## WG-4 light: copper and GLP-1

- Copper (Chile and Peru out): `impact.py --chain chains/copper.json --scenario scenarios/copper.json ...`. Mine and
  refinery nodes read USGS shares; miners carry a `direct` share of own output in Chile/Peru (estimates). Result:
  `results/copper-2026-12-09.txt`. Miners elsewhere would gain from the price; not modelled yet.
- GLP-1 (demand shock): `demand.py --scenario scenarios/glp1.json --segments ... --variant basis|dilusional`. Revenue
  at risk = mapped XBRL segment share x category drop. Basis = Gallup adoption 12.4 % x Cornell household cuts;
  dilusional = the plan's halving. Results: `results/glp1-*-2026-12-09.txt`. First-round effect only.
- China export stop (rare earths, magnets, gallium): `impact.py --chain chains/rare-earths-gallium.json --scenario
  scenarios/china-re-gallium.json ...`. Refining 91 % and magnets 94 % from the IEA, gallium from USGS; end products
  have no direct loss and are hit only through their inputs. Result: `results/china-re-gallium-2026-12-09.txt`
  (carmakers 70-83 %, Skyworks 90 %, Vestas 44 %, Apple 36 %). Dependences and weights are estimates; no stocks.
