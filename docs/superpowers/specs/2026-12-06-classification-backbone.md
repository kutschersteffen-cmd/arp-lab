# Classification backbone: NACE, CPA, HS/CN and EXIOBASE under every theme

Status: Approved (self-approved per standing rule after 3 spec-critic rounds), 2026-12-06. Basis: the owner's decision in the thread "Vergleiche STRATA-Graph mit unserem
Themengraph" (2026-12-06 11:59 Berlin, "klingt gut. machen wir so") on the comparison
https://claude.ai/artifact/1ba5guJj96s4XvWSu2sogu: take STRATA's basic structure (NACE, HS, EXIOBASE) as one shared
layer under the theme graphs, add material master data and bills of materials, and map company segments to codes with
rules, then embedding candidates, then an LLM that picks only from the candidates, then human approval.
Slug: `classification-backbone`
Risk: `risk:high` for slice 1 (new tables, Alembic revision); the other slices `risk:normal` unless they add DDL.
Size: L as a feature. This version specifies slice 1 in full; slices 2 to 7 are sketches that get acceptance rows in
amendments before they are built (same pattern as `2026-12-05-company-data-model.md`).

## Summary

ARP gets one theme-independent code layer: the official NACE Rev. 2.1 hierarchy (who produces), CPA 2.1 (which
product class), HS 2022 and CN 2026 (which traded good) and the 163 EXIOBASE 3 sectors (input-output), linked by the
official correspondences. Theme graph nodes, bills of materials and company classifications all point into this layer
by code, so a theme, a product, a material and a company can be connected without hand-typed codes.

This version builds slice 1: two tables, `arp backbone import` from four official files in
`arp-demo-data/phase2-sources` plus two reference CSVs already shipped in the repo, `arp backbone show`, and `GET /api/backbone/{scheme}/{code}`.

## Decisions for the owner

1. **Structure.** Taken by the owner (2026-12-06 11:59 Berlin): layer 0 backbone, layer 1 theme graph (exists), layer 2
   material master data and bills of materials, layer 3 risks; companies attach through `company_classifications`.
2. **Segment-to-code method.** Taken by the owner (same message, card option "Hybrid"): rules, then the 5 nearest codes
   by embedding similarity, then an LLM that picks only among them and quotes the filing, then approval. (Slice 6.)
3. **Interlinkages between industries** come from ARP's own EXIOBASE model (`arp io build-full`), not from STRATA's
   hand-set macro edges. Taken (recommendation in the comparison, not contested).
4. **STRATA edge weights** are not imported. Taken (same).
5. **Where risks live** (theme graph node kind or the existing risk and barrier stores). Open; slice 7 is not built
   until the owner decides.
6. **Numbers in the data model.** The theme graph spec says "no numbers on edges". Default taken: that stays; numbers
   live in the bill-of-materials and material tables of slice 4, never on graph edges.
7. **CPA version.** CPA 2.1 is built on NACE Rev. 2, not Rev. 2.1. Default taken: CPA 2.1 classes link to NACE Rev. 2.1
   through Eurostat's NACE 2 to 2.1 correspondence (one CPA class can link to several NACE 2.1 classes). When Eurostat
   publishes the CPA version built on NACE 2.1, it replaces CPA 2.1 in a later amendment.

## Why

Today every theme graph stands alone and carries codes only as a free attribute (`industry_codes`), the theme graph is
empty on `main`, and nothing links a NACE class to a traded good or to an EXIOBASE sector except two lookup CSVs in
`arp/research`. STRATA (`kutschersteffen-cmd/global-filings-intelligence`, commit `49242cb`) has exactly this backbone
(1,047 NACE nodes, 163 EXIOBASE sectors, HS codes on technologies and materials) and shows its value: every technology
is anchored to a NACE class, so value chains, materials and companies meet on shared codes. Its weak points (hand-set
weights cited as EXIOBASE, 4-digit HS on company activities, NACE 2 codes labelled 2.1, 6 of 10 sampled segment
mappings wrong) are why ARP imports the official tables instead of STRATA's derived values.

## What exists today (`origin/main` `8c419cc`)

- Alembic head `0011_document_index` (on `0009_company_class_relations`). `0010` and `0012` are reserved for the
  company-data-model spec (slices 2a, 2b), `0013` for the architecture run-trace tables. Slice 1 takes
  `0014_classification_backbone` and chains onto main's head at merge time (one head).
- `backend/arp/db/models.py::CLASSIFICATION_SCHEMES`: `NACE2`, `NACE2.1`, `ISIC4`, `ISIC5`, `NAICS2022`, `SIC`, `GICS`,
  `HS2022`, `CPA2.1` (table `company_classifications`, columns `scheme`, `code`, `share_pct`, `basis` in
  `reported|mapped|inferred`, `source`, `valid_from`, `valid_to`).
- `backend/arp/domains/rd_lab/theme_graph_models.py::IndustryCode.scheme`: `ISIC`, `NACE`, `NAICS`, `SIC`, `GICS`,
  `CPC`, `CPA`, `HS`; HS written as `7110.41` (AC-72 of `2026-12-02-theme-knowledge-graph.md`).
  `ExternalId.scheme` still allows `eclass` (no licence; slice 2 removes it).
- `backend/arp/research/standards_mapping/reference/eurostat_nace2_nace21.csv` (columns `NACE_Rev_2_Code`, `LEVEL`,
  `NACE_Rev_21_Code`, …) and `backend/arp/research/indirect_exposure/reference/exiobase_nace.csv` (columns
  `exiobase_sector`, `nace2_code`, `nace21_code`; 451 rows, 163 sectors). Both are byte-identical to STRATA's copies.
- `arp-demo-data` `main`, folder `phase2-sources/`: `01-nace-2.1/nace2.1.ttl` (SKOS; 1,047 concepts: 22 sections, 87
  divisions, 287 groups, 651 classes; English `skos:prefLabel`, `skos:broader`, `skos:notation`),
  `02-cpa-2.1/cpa2_1_sdmx.xml` (SDMX-ML codelist; ids `CPA_<section letter><0 to 6 digits>` plus 58 aggregate ids such
  as `CPA_TOTAL`, `CPA_B-D`), `07-hs-cn/cn2026_en.csv` (columns `s,notation,label,broader`; 15,071 rows, notation
  with spaces such as `8543 30 70`, label starting with the notation and dashes), `07-hs-cn/product_codes_HS22_V202601.csv`
  (columns `code,description`; 5,609 HS 2022 subheadings, 6 digits without dot).
- `backend/arp/domains/data_hub/public.py`: the Data Hub facade other domains import from.
- No `arp backbone` command group exists (`backend/arp/cli/__init__.py`).

## Goals

This approval covers goals 1 to 3 (slice 1). Goals 4 to 6 get acceptance rows in their slice amendments.

1. One store of official codes with labels and hierarchy for NACE 2.1, CPA 2.1, HS 2022, CN 2026 and EXIOBASE 3.
   (Slice 1.)
2. The official links between them: CPA class to NACE 2.1 class, CN 8-digit to HS 6-digit, EXIOBASE sector to NACE 2.1.
   (Slice 1; CN to CPA in slice 3.)
3. Look up any code with its parent, children and links from the CLI and the API. (Slice 1.)
4. Theme graph codes are checked against the backbone, activities carry a NACE class, products and materials an HS
   subheading. (Slice 2, sketch.)
5. Material master data and bills of materials with low, central and high values, unit, quoted source and approval.
   (Slice 4, sketch.)
6. Company segments mapped to backbone codes by the hybrid method into `company_classifications`. (Slice 6, sketch.)

## Non-goals

- ISIC, NAICS, SIC and GICS in the backbone tables (the company-data-model spec, slice 5, maps those for companies).
- The EXIOBASE matrices: `arp io build-full` keeps them; slice 5 links its sectors to the backbone codes.
- Any STRATA edge weight, valuation, price or commodity future.
- Wikidata, EuroVoc, ConceptNet, BONSAI content (ids stay on theme graph nodes as today).
- A UI page for the backbone in this version.

## Anti-goals (must stay true)

- No FTSE, ECLASS, EPO (PATSTAT) or ISO data enters any table.
- The theme graph's rule "no numbers on edges" (`2026-12-02-theme-knowledge-graph.md`) is unchanged.
- `arp backbone import` reads only local files; it never calls a network service.
- Existing `company_classifications` rows and theme graph rows are not changed by slice 1.

## Design

### Slice 1: tables, import, show, API (Alembic `0014_classification_backbone`)

**Tables** (ORM in `backend/arp/db/models.py`, migration idempotent with existence guards):

- `backbone_codes`: `scheme` text, `code` text, `label` text not null, `level` smallint not null, `parent_code` text
  null, `source` text not null; primary key (`scheme`, `code`); check `scheme in ('NACE2.1','CPA2.1','HS2022','CN2026',
  'EXIOBASE3')`.
- `backbone_links`: `from_scheme`, `from_code`, `to_scheme`, `to_code` text, `kind` text not null (`corresponds` or
  `refines`), `source` text not null; primary key on the four code columns; foreign keys to `backbone_codes` on both
  ends.

**Code formats** (as stored and as typed by users):

| Scheme | Levels and examples |
|---|---|
| `NACE2.1` | 1 section `C`; 2 division `26`; 3 group `26.3`; 4 class `26.30` |
| `CPA2.1` | 1 section `C`; 2 `26`; 3 `26.3`; 4 `26.30`; 5 `26.30.1`; 6 `26.30.11` |
| `HS2022` | 1 chapter `85`; 2 heading `8543`; 3 subheading `8543.30` |
| `CN2026` | 1 CN subheading `8543 30 70` (8 digits, spaces after digits 4 and 6) |
| `EXIOBASE3` | 1 the sector name exactly as in `exiobase_nace.csv`, e.g. `Manufacture of machinery and equipment n.e.c. (29)` |

**Import rules** (`backend/arp/domains/data_hub/backbone.py`, exported through `arp.domains.data_hub.public`):

- NACE 2.1: every `skos:Concept` in `nace2.1.ttl` with a `skos:notation`; label = the `@en` `skos:prefLabel` with a
  leading copy of the code and one space removed and Turtle string escapes (`\uXXXX`, `\n`, `\"`) decoded; parent = the notation of `skos:broader`; sections have no parent.
  Parsed without rdflib (the `rdf` extra stays optional).
- CPA 2.1: every code whose id matches `CPA_[A-Z](\d{2}|\d{3}|\d{4}|\d{5}|\d{6})?` (5,522 codes); the 58 aggregate ids
  are skipped. Code = the digits formatted as in the table above (section = the letter); label = the `en` `c:Name`;
  parent = the code one level up (division's parent = its section, taken from the id's letter).
- HS 2022: subheadings = the distinct first 6 digits of every CN 2026 notation with 6 or 8 digits (5,612), written
  `NNNN.NN`; headings = their distinct first 4 digits (1,228); chapters = their distinct first 2 digits (96). Label of
  a subheading = `description` from the BACI file, else the CN row with the same 6 digits, else the CN row
  `NNNN NN 00`; of a heading = the CN row with those 4 digits, else the label of its subheading with the smallest code; of a chapter =
  the CN row with those 2 digits. A CN label is the `label` with the leading match of
  `^(CHAPTER\s+)?<notation>\s*(-+\s*)*` removed, where `<notation>` is the row's notation, or for a chapter
  row also the notation without its leading zero (`CHAPTER 1 - LIVE ANIMALS` for `01` becomes `LIVE ANIMALS`); the rest is unchanged (case kept).
- CN 2026: every row whose notation has 8 digits (9,791); label as above; no parent (its HS subheading is a link).
- EXIOBASE 3: the 163 distinct `exiobase_sector` values, level 1, label = the code.
- The two CSVs `eurostat_nace2_nace21.csv` and `exiobase_nace.csv` are read from their repo paths (see "What exists
  today"), never from `--from`.
- A duplicate code within one scheme is an error: the import prints `duplicate code <scheme> <code>`, exits 1 and rolls
  back (the source files have none; a builder must not de-duplicate silently).
- The six count lines are printed only after every scheme is parsed and the transaction commits; on any error the error
  line is the only output.
- Links: `CPA2.1` class (level 4) `corresponds` to every `NACE_Rev_21_Code` that `eurostat_nace2_nace21.csv` maps from
  the NACE 2 class with the same code (`LEVEL` 4): 791 links, 5 CPA classes without a link. `CN2026` `refines` its
  `HS2022` subheading: 9,791 links. `EXIOBASE3` `corresponds` to each distinct `nace21_code` of its rows in
  `exiobase_nace.csv`: 415 links.
- `source` values, exactly these six:

  | Rows | `source` |
  |---|---|
  | `NACE2.1` codes | `eurostat_nace21_ttl` |
  | `CPA2.1` codes | `eurostat_cpa21_sdmx` |
  | `HS2022` subheadings labelled from BACI | `baci_hs22` |
  | all other `HS2022` codes, all `CN2026` codes, `CN2026`→`HS2022` links | `eu_cn2026_sparql` |
  | `EXIOBASE3` codes, `EXIOBASE3`→`NACE2.1` links | `exiobase_nace_csv` |
  | `CPA2.1`→`NACE2.1` links | `eurostat_nace2_nace21_csv` |
- One transaction: all rows of the five schemes and all links are deleted and re-inserted; a failure rolls back and
  leaves the earlier import in place.

**CLI** (`backend/arp/cli/backbone.py`, group `backbone` in `backend/arp/cli/__init__.py`):

- `arp backbone import --from <dir>`: `<dir>` is the `phase2-sources` folder. Prints exactly these six lines and exits
  0:
  ```
  NACE2.1 1047 codes
  CPA2.1 5522 codes
  HS2022 6936 codes
  CN2026 9791 codes
  EXIOBASE3 163 codes
  links 10997
  ```
  If one of the four input files is missing it prints `missing file: <path relative to --from>` for the first missing
  one in the order NACE, CPA, CN, BACI, exits 2 and changes nothing.
- `arp backbone show <scheme> <code>`: prints `<scheme> <code> <label>`, then `parent: <code> <label>` (or
  `parent: -`), then `children: <n>`, then one line `link: <kind> <scheme> <code> <label>` per link in either
  direction, sorted by scheme then code. Unknown scheme or code: `unknown code <scheme> <code>`, exit 1.

**API** (`backend/arp/api/routers/backbone.py`, prefix `/api/backbone`, role `viewer`):

- `GET /api/backbone/{scheme}/{code}` (route `/{scheme}/{code:path}`, because two EXIOBASE codes contain `/`;
  clients URL-encode the code) → 200 `{"scheme","code","label","level","parent":{"code","label"}|null,
  "children":[{"code","label"}],"links":[{"kind","scheme","code","label"}]}`; children sorted by code; links as in
  `show`. Unknown scheme or code → 404 `{"detail":"unknown code"}`. Response models in the OpenAPI snapshot; a
  `contract.ts` line if the frontend calls it (it does not in slice 1).

### Slices 2 to 7 (sketch)

- **2. Theme graph uses the backbone.** `IndustryCode` codes with scheme `NACE`, `CPA` or `HS` must exist in
  `backbone_codes` (`NACE2.1`, `CPA2.1`, `HS2022`), else 422 `unknown <scheme> code <code>`. `arp theme-graph check`
  reports approved `BusinessActivity` nodes without a `NACE` code at level 4 and approved `ProductTechnology` /
  `InputMaterial` nodes without an `HS` subheading. `ExternalId.scheme` drops `eclass` (no licence); no existing
  acceptance row uses it.
- **3. CN to CPA.** Add Eurostat's CN 2026 ↔ CPA 2.1 correspondence to `arp-demo-data/phase2-sources/07-hs-cn/` and
  import it as `corresponds` links, so an HS subheading reaches a NACE class (HS → CN → CPA → NACE).
- **4. Material master data and bills of materials** (new tables, own Alembic revision). `materials`: one row per HS
  subheading used as an `InputMaterial`, with world supply t/year, top producing country and share, EU critical raw
  material flag, source, reference year. `boms`: one per `ProductTechnology` node and reference year, capex low,
  central, high and unit; `bom_lines`: component or material node, cost share % or quantity low, central, high and
  unit, source with quote and page, status `proposed|approved|rejected` through the theme graph review queue. A line
  can point to a node that has its own BoM (several levels). Cost shares of one BoM sum to 100 ± 0.05.
- **5. EXIOBASE link.** `arp io build-full` output nodes (`region × sector`) are matched to `EXIOBASE3` codes; the
  Value Chain Explorer and `FLOWS_TO` in the ontology resolve sectors to NACE classes through the backbone.
- **6. Segment to code (hybrid).** For each reported segment (XBRL `segments.jsonl`, segment note text): rules first;
  then the 5 nearest backbone codes (NACE 2.1 class, CPA subcategory or HS subheading) by embedding similarity of
  segment name plus note against code labels and the NACE explanatory notes in `nace2.1.ttl`; then an LLM picks one
  or more of the 5, may split the segment's revenue, and must quote the filing passage; then approval. Result rows in
  `company_classifications` with `basis='mapped'` and the segment's revenue share. Coordinated with the
  company-data-model spec slice 5, which owns `arp db companies enrich`. Ten worked examples from STRATA (Apple,
  Nvidia, ASML, ExxonMobil, Microsoft, Amazon, Shell, Toyota, Amphenol, NextEra) become its golden set.
- **7. Risks.** Waits for decision 5.
- **Pilot content (after 2 and 4).** The STRATA electrolyser pack mapped edge by edge into the theme graph as
  `proposed` items, every number re-sourced from a free source (JRC, DOE, IEA) with a quote; commercial BoM sources stay
  out until their licence is cleared.

## Slices

| Slice | Content | Rows | Risk |
|---|---|---|---|
| 1 | Migration `0014_classification_backbone`, ORM, import, show, API | AC-1 to AC-39 | high |
| 2–7 | Sketches above | rows in amendments | – |

## Acceptance

Given for every row unless it says otherwise: a database upgraded to head including slice 1's migration with no
backbone rows, and `<src>` = folder `phase2-sources` of `kutschersteffen-cmd/arp-demo-data` at commit
`4182bbd2e157310dda725dd213ce3c363adb45dd`, holding only `01-nace-2.1/nace2.1.ttl`, `02-cpa-2.1/cpa2_1_sdmx.xml`,
`07-hs-cn/cn2026_en.csv` and `07-hs-cn/product_codes_HS22_V202601.csv` (21 MB). The holdout tests carry their own copy
of these four files in their spec folder, so the Holdout acceptance job needs no access to `arp-demo-data` and no
workflow change. API rows run against the app
started by `backend/scripts/e2e_stack.sh up` (users from `config/users.e2e.json`).

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | a fresh database created by the test and upgraded to `0011_document_index` (or main's head before slice 1) | `arp db upgrade` twice | both exit 0; `arp db current` prints `0014_classification_backbone`; tables `backbone_codes` and `backbone_links` exist | unit |
| AC-2 | – | `arp backbone import --from <src>` | exit 0; stdout is exactly the six lines `NACE2.1 1047 codes`, `CPA2.1 5522 codes`, `HS2022 6936 codes`, `CN2026 9791 codes`, `EXIOBASE3 163 codes`, `links 10997` | holdout |
| AC-3 | AC-2 done | the same command again | exit 0; stdout is the same six lines | holdout |
| AC-4 | AC-2 done twice | `select count(*)` on both tables | `backbone_codes` 23,459; `backbone_links` 10,997 | holdout |
| AC-5 | AC-2 done | count `NACE2.1` rows per `level` | level 1: 22, 2: 87, 3: 287, 4: 651 | holdout |
| AC-6 | AC-2 done | `arp backbone show NACE2.1 26.30` | first line `NACE2.1 26.30 Manufacture of communication equipment`; second line starts `parent: 26.3 `; third line `children: 0` | holdout |
| AC-7 | AC-2 done | `arp backbone show NACE2.1 22.24` | first line `NACE2.1 22.24 Manufacture of builders’ ware of plastic` (with the character U+2019, not `\u2019`) | holdout |
| AC-8 | AC-2 done | count `CPA2.1` rows per `level` | 1: 21, 2: 88, 3: 262, 4: 576, 5: 1357, 6: 3218 | holdout |
| AC-9 | AC-2 done | `arp backbone show CPA2.1 20.11.11` | first line `CPA2.1 20.11.11 Hydrogen, argon, rare gases, nitrogen and oxygen`; second line starts `parent: 20.11.1 ` | holdout |
| AC-10 | AC-2 done | `arp backbone show CPA2.1 20.11` | the `link:` lines are exactly, in this order: `link: corresponds NACE2.1 20.11 …`, `link: corresponds NACE2.1 20.14 …` | holdout |
| AC-11 | AC-2 done | count `HS2022` rows per `level` | 1: 96, 2: 1228, 3: 5612 | holdout |
| AC-12 | AC-2 done | `select count(*) from backbone_codes where scheme='HS2022' and label=''` | 0 | holdout |
| AC-13 | AC-2 done | `arp backbone show HS2022 8543.30` | first line `HS2022 8543.30 Electrical machines and apparatus: for electroplating, electrolysis or electrophoresis`; second line starts `parent: 8543 ` | holdout |
| AC-14 | AC-2 done | `arp backbone show HS2022 2804.10` | first line `HS2022 2804.10 Hydrogen` | holdout |
| AC-15 | AC-2 done | `select source from backbone_codes where scheme='HS2022' and code='2804.10'` | `baci_hs22` | holdout |
| AC-16 | AC-2 done | `arp backbone show CN2026 '8543 30 70'` | first line `CN2026 8543 30 70 Other`; second line `parent: -`; exactly one `link:` line, `link: refines HS2022 8543.30 …` | holdout |
| AC-17 | AC-2 done | `arp backbone show EXIOBASE3 'Manufacture of radio, television and communication equipment and apparatus (32)'` | the `link:` lines include `link: corresponds NACE2.1 26.30 Manufacture of communication equipment` | holdout |
| AC-18 | AC-2 done | count links per (`from_scheme`, `to_scheme`, `kind`) | (`CPA2.1`,`NACE2.1`,`corresponds`) 791; (`CN2026`,`HS2022`,`refines`) 9791; (`EXIOBASE3`,`NACE2.1`,`corresponds`) 415 | holdout |
| AC-19 | AC-2 done | `select distinct source` over `backbone_codes` union `backbone_links` | exactly `baci_hs22`, `eu_cn2026_sparql`, `eurostat_cpa21_sdmx`, `eurostat_nace2_nace21_csv`, `eurostat_nace21_ttl`, `exiobase_nace_csv` (no FTSE, ECLASS, EPO or ISO source) | holdout |
| AC-20 | AC-2 done | `arp backbone show NACE2.1 99.99` | stdout `unknown code NACE2.1 99.99`; exit 1 | holdout |
| AC-21 | AC-2 done | `arp backbone show ISIC4 2630` | stdout `unknown code ISIC4 2630`; exit 1 | holdout |
| AC-22 | a copy of `<src>` without `07-hs-cn/cn2026_en.csv`, AC-2 done before | `arp backbone import --from <copy>` | stdout `missing file: 07-hs-cn/cn2026_en.csv`; exit 2 | holdout |
| AC-23 | a TCP listener on `127.0.0.1:<p>` set as `HTTPS_PROXY` and `HTTP_PROXY` | `arp backbone import --from <src>` | exit 0; stdout the six lines of AC-2; the listener recorded 0 connections (an import calling a network service through the standard proxy settings would show at least 1) | holdout |
| AC-24 | AC-2 done; app running | `GET /api/backbone/HS2022/8543.30` with `Authorization: Bearer t_viewer1` | 200; `label` `Electrical machines and apparatus: for electroplating, electrolysis or electrophoresis`; `level` 3 | holdout |
| AC-25 | as AC-24 | `GET /api/backbone/NACE2.1/26.3` with the same header | 200; `children` is exactly `[{"code":"26.30","label":"Manufacture of communication equipment"}]` | holdout |
| AC-26 | as AC-24 | `GET /api/backbone/EXIOBASE3/Landfill%20of%20waste%3A%20Inert%2Fmetal%2Fhazardous` with the same header | 200; `code` is `Landfill of waste: Inert/metal/hazardous` | holdout |
| AC-27 | as AC-24 | `GET /api/backbone/NACE2.1/99.99` with the same header | 404 `{"detail":"unknown code"}` | holdout |
| AC-28 | AC-2 done; test client with `auth_mode="local"`; no `Authorization` header | `GET /api/backbone/NACE2.1/26.30` | 401 | unit |
| AC-29 | 3 `company_classifications` rows (company A `NACE2.1` `26.30` 60 % `reported`; company A `HS2022` `8517.13` 40 % `mapped`; company B `CPA2.1` `20.11.11` 100 % `inferred`) and one theme graph with 2 nodes and 1 approved edge inserted first | AC-2's import | a dump of `company_classifications`, `theme_graphs`, `theme_graph_nodes` and `theme_graph_edges`, ordered by primary key, is identical before and after (must not change) | holdout |
| AC-30 | this PR | the holdout acceptance rows of `theme-knowledge-graph` (in `regression/`) | every row that passed on `main` still passes, including the rows that refuse numbers on edges (must not change) | holdout |
| AC-31 | AC-2 done; a copy of `<src>` whose `cn2026_en.csv` has the row of `8543 30 70` duplicated | `arp backbone import --from <copy>` | stdout is exactly the one line `duplicate code CN2026 8543 30 70`; exit 1 | holdout |
| AC-32 | as AC-31 | after that command | counts as in AC-4; `arp backbone show NACE2.1 26.30` first line unchanged (rollback) | holdout |
| AC-33 | as AC-22 | after that command | counts as in AC-4 (nothing changed) | holdout |
| AC-34 | AC-2 done | `arp backbone show HS2022 8543.30` | the `link:` lines include `link: refines CN2026 8543 30 40 …` and `link: refines CN2026 8543 30 70 …` | holdout |
| AC-35 | as AC-24 | same request | `parent` is `{"code":"8543", …}`; `children` is `[]` | holdout |
| AC-36 | as AC-24 | same request | `links` contains `{"kind":"refines","scheme":"CN2026","code":"8543 30 70","label":"Other"}` | holdout |
| AC-37 | AC-2 done | `arp backbone show NACE2.1 26.30` | the `link:` lines are exactly, in this order: `link: corresponds CPA2.1 26.30 …`, `link: corresponds EXIOBASE3 Manufacture of radio, television and communication equipment and apparatus (32) …` | holdout |
| AC-38 | AC-2 done | `arp backbone show NACE2.1 26.3` | third line `children: 1` | holdout |
| AC-39 | AC-2 done | `arp backbone show HS2022 01` | first line `HS2022 01 LIVE ANIMALS` | holdout |

Must not change: `company_classifications` and the theme graph tables (AC-29); the theme graph's acceptance rows of
`2026-12-02-theme-knowledge-graph.md` (AC-30).
