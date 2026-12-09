# WG-1 Weltgraph: country and trade layer (lab prototype)

Status: Built in arp-lab, 2026-12-08. Plan: https://claude.ai/artifact/7kn4tGbdq7D94x2Pm23mXM (Paket A, step 1).

## Goal

Answer "which countries make this product or mine this raw material, and with what share?" for every
HS-6 product and every USGS commodity, with the source on each number. This is the country layer that
the shocks (WG-2 impact, WG-4 scenarios: Taiwan, copper Chile/Peru, GLP-1) read from.

## Design

One stdlib + psycopg script, `lab/world-graph/wg.py`, three sub-commands:

- `extract --baci <folder with BACI_HS22_V202601.zip> --usgs <MCS2026_Commodities_Data.csv> --out <dir>`
  writes four extracts: `countries.csv`, `country_product_shares.csv.gz` (every HS-6 product x exporter,
  2022-2024, export value kUSD, tonnes, share of world export value), `country_product_flows.csv.gz`
  (bilateral flows, pilot products only: copper, semiconductors, helium, HF, rare earths, magnets,
  gallium, oil and gas), `material_production.csv` (USGS world production sections, share of "World total").
- `import --from <dir>` creates and fills tables `world_countries`, `country_product_shares`,
  `country_product_flows`, `material_production` in `ARP_POSTGRES_DSN` (truncate + COPY, idempotent).
- `show HS2022 <NNNN.NN>` and `show USGS <commodity> [--measure]` print the top countries with share and source.

Decisions:

1. Taiwan: BACI follows UN Comtrade and books Taiwan's trade as code 490 "Other Asia, nes" (iso3 S19).
   We map 490 to `TWN` "Taiwan". This is the standard reading; it is noted here because it is not obvious.
2. Historical BACI codes ("(...1990)", "(...1998)", "(...2011)") are dropped; they carry no trade after 2022.
3. Shares are shares of world export value. Tonnes are kept, blank when any flow of that exporter lacks a quantity.
4. Bilateral flows only for pilot products (keeps the extract at 4.6 MB); shares for all products (20.6 MB).
5. No Alembic revision: lab tables are created by the script. Porting to v2 adds a revision (risk:high).
6. Extracts live in arp-demo-data `world-graph/` (licences: BACI Etalab 2.0 with attribution to CEPII;
   USGS public domain).

## Acceptance

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | BACI country list with code 490 and historical "(...1990)" codes | `extract` | `countries.csv` maps 490 to `TWN`, drops the historical codes | unit |
| AC-2 | three flows of one product, one without quantity | `extract` | `world_share` = value / world value; `export_t` blank for the exporter with the missing quantity | unit |
| AC-3 | a product outside the pilot prefixes | `extract` | it has share rows but no flow rows | unit |
| AC-4 | USGS rows in a "World" section and in "Salient Statistics" | `extract` | only World rows kept; share = value / "World total" of the same commodity, measure, year; ": rounded" stripped from the measure | unit |
| AC-5 | an empty folder | `import --from` | prints `missing file: countries.csv`, exit 2 | unit |
| AC-6 | imported extracts | `show HS2022 8542.31 --year 2024` | lines `  TWN Taiwan 60.0% 60 kUSD` then `  CHN China 30.0% 30 kUSD` on the fixture | unit (Postgres) |
| AC-7 | an unknown HS code | `show HS2022 9999.99` | exit 1 | unit (Postgres) |
| AC-8 | real BACI V202601 + USGS MCS 2026 | `show HS2022 8542.31 --year 2024` | Taiwan first with 21.2 %, China 15.0 % second | eval (manual run, PR body) |
| AC-9 | real data | `show USGS Copper --year 2024` | Chile 24.0 %, Peru 11.9 % (together 35.9 %, the copper shock input) | eval (manual run, PR body) |

Must not change: no v2 code or table is touched.
