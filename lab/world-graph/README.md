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
