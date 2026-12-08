# STRATA electrolyser pilot: sourced drafts in the theme graph and a bill-of-materials store

Status: Approved (self-approved per standing rule after 3 spec-critic rounds), 2026-12-06. Basis: the owner's card "Beides starten" (2026-12-06 11:47 UTC) in the thread "Importiere
Elektrolyseure aus STRATA als Pilot", after the comparison https://claude.ai/artifact/1ba5guJj96s4XvWSu2sogu and the
classification-backbone spec (`2026-12-06-classification-backbone.md`, merged in #308).
Slug: `strata-electrolyser-pilot`
Risk: slice 1 `risk:normal` (a script, no schema change); slice 2 `risk:high` (new tables, Alembic revision).
Size: M.

## Summary

ARPv2 stays the model and the store; STRATA (`kutschersteffen-cmd/global-filings-intelligence`, commit `49242cb`) is only
a content source. This spec takes STRATA's pack `02_green_hydrogen_electrolysers` and turns it into **drafts**:

1. **Slice 1, exporter.** A script reads the STRATA pack plus a hand-curated file that says, edge by edge, which ARPv2
   relation it becomes and which free source (IRENA, JRC, DOE) backs it with a verbatim quote. It writes an
   `arp-theme-graph/1` file that the existing `arp theme-graph import` loads as `proposed` items, a bill-of-materials
   file, and a report of everything it left out. Every number and every edge in the output carries a real quote that the
   script checks against the cited page.
2. **Slice 2, bill-of-materials store.** Two tables (`boms`, `bom_lines`), `arp bom import|show`, and two API endpoints
   (list, review). Each line has low, central, high, a unit, a year, a source with page and quote, and a review status,
   so a reviewer approves each number on its own, as with graph edges.

The curated file and the quotes are part of this spec (`docs/superpowers/specs/assets/strata-pilot/`), so the owner
approves the content, not only the code.

## Decisions for the owner

1. **Content source.** Taken (card 2026-12-06 11:47 UTC): STRATA is a source, ARPv2 is the store and the approval model.
2. **No STRATA weights, no macro edges, no ECLASS, EPO, Yahoo, FTSE, ISO.** Taken (same card and the licence rule of
   2026-12-03). The pack has none of the excluded sources except its hand-set edge weights, which are not imported.
3. **BoM numbers go into the data model with a quoted source, re-sourced from free documents.** Taken (same card).
   STRATA's own BoM numbers (iridium 0.25 / 0.40 / 0.65 kg/MW, cost shares) are **not** imported: the free sources give
   different figures (IRENA 2020: iridium "about 1-2.5 g/kW", i.e. 1 to 2.5 kg/MW), and the owner asked for sourced numbers.
4. **Own tables, not the review queue of the graph.** Default taken: BoM lines have their own list and review endpoints and
   do not appear in `GET /api/theme-graph/.../queue`, so that endpoint's response model and its 72 existing acceptance
   rows stay unchanged. Folding BoM lines into the queue is a later amendment.
5. **BoM store belongs to this spec, material master data does not.** The backbone spec sketched `materials`, `boms`,
   `bom_lines` as its slice 4. This spec builds `boms` and `bom_lines` now (the owner asked for them in the pilot); the
   `materials` table (world supply, top producer, critical-raw-material flag) stays with the backbone spec's slice 4.
   The backbone spec's slice 4 text for `boms` and `bom_lines` is superseded by this spec's slice 2.
6. **Edges that are not imported.** Default taken: an edge is imported only when a free source quote supports it. Of
   the pack's 20 edges, 9 are imported, 11 are listed in the report with a reason (6 have no home in the theme graph,
   3 have no supporting quote, 2 point to a node of another pack). Reviewers can add more edges later by extending the
   curated file.
7. **Alembic number.** `0015_bom_store`. Slice 1 of the backbone spec reserved `0014`; slice 2 chains onto whatever head
   `main` has at merge time (one head only). If the backbone slice has not merged by then, `0015_bom_store` still keeps
   its name and chains onto `0011_document_index`; whichever merges second rechains, and the backbone spec's AC-1 (`arp db current` prints `0014_classification_backbone`) is amended in that case.

## Why

The theme graph and its review queue exist and are empty. STRATA has one reviewed-by-nobody pack of content for
electrolysers: 20 edges with hand-set weights and free-text citations, 6 sub-activities with NACE and HS codes, and two
BoMs with ranges for 7 materials. Importing it as-is would put unverifiable claims into a model whose point is that every item is
approved against a quote. Importing it through a curated mapping gives the reviewer a short, sourced list to approve, and
shows the owner how the full STRATA content would be taken over (pack by pack).

## What exists today (`origin/main` `5cfa769`)

- `arp theme-graph import <taxonomy_id> <version> <file>` reads `arp-theme-graph/1` files, validates every item like the
  API and writes them as `proposed` in one transaction (`arp/domains/rd_lab/theme_graph_io.py`). It prints
  `imported <n> nodes, <m> edges, <k> entries`.
- Node kinds and the 14 V1 relations with their allowed kind pairs are in `arp/platform/semantic/ontology.py`:
  `INPUT_TO` Material to Product, `COMPONENT_OF` Product to Product (part to whole), `USES_TECHNOLOGY` Activity to Product,
  `PRODUCES` Activity to Material.
- A source needs a non-blank `quote` to be approved; an edge needs both end nodes approved; the review endpoint needs role
  `approver`; every write on a ratified taxonomy version is refused with 409.
- Alembic heads on `main`: `0011_document_index`. Reserved: `0013` (architecture run-trace), `0014`
  (`0014_classification_backbone`), `0010` and `0012` (company-data-model).
- `backend/arp/research/standards_mapping/reference/eurostat_nace2_nace21.csv` is Eurostat's NACE Rev. 2 to 2.1
  correspondence (a NACE 2 class can map to several 2.1 classes, e.g. `28.99` to `28.97` and `28.99`).

## Goals

1. One command turns a STRATA pack and a curation file into three files: `theme-graph.json`, `bom.json`, `report.txt`.
   (Slice 1.)
2. Nothing is exported without a non-blank quote, and with `--texts` (always used for the pilot run) not without a quote that exists on the cited page. (Slice 1.)
3. Everything left out is listed with its reason. (Slice 1.)
4. The drafts load through the existing import and show up as `proposed`. (Slice 1.)
5. BoM lines are stored with low, central, high, unit, year, source and quote, and are approved or rejected one by one.
   (Slice 2.)

## Non-goals

- No other STRATA pack, no risk nodes, no EU Taxonomy codes, no reference players, no edge weights, no macro layer.
- No UI for BoM lines (API and CLI only); no change to the theme graph queue, tables or API.
- No `materials` master table (backbone slice 4), no backbone codes check on imported NACE and HS codes (backbone slice 2).
- No fetching of the source documents by the script: the page texts used to check quotes are committed next to the curation.
- No commercial BoM sources (SemiAnalysis, TrendForce, Turner & Townsend, BNEF, Bernstein), no Yahoo data.

## Anti-goals (must stay true)

- No STRATA weight, `evidence_tier` or free-text citation reaches the output.
- No `eclass` external id, no EPO, FTSE or ISO data in any output.
- A quote that cannot be found on its page stops the export: nothing is written.

## Design

### Inputs (all in this spec's assets folder `docs/superpowers/specs/assets/strata-pilot/`)

- `strata-pack-02_green_hydrogen_electrolysers.json`: byte copy of STRATA `data/layer1/themes/02_green_hydrogen_electrolysers.json`
  at `49242cb` (20 edges, 6 sub-activities, 12 reference players, 5 risk ids, 2 BoM templates).
- `electrolyser-curation.json`, format `arp-strata-curation/1`: `sources` (id to title and url), `nodes` (STRATA id to kind,
  name, optional `nace21`, optional `hs` list), `edges` (one entry for every pack edge: either `relation`, `from`, `to`,
  `sources` (source id, PDF page, quote), or `relation: null` with `skip` one of `no_home`, `no_quote`, `other_pack` and a
  `reason`), `boms` (product STRATA id, label, lines with kind, component, low, central, high, unit, year, note, source).
  The file shipped with this spec holds 9 imported edges, 11 skipped edges, 11 nodes and 2 boms with 7 lines. All 19 quotes
  were found verbatim (whitespace-normalised) on the cited PDF pages when the file was written.
- `texts/irena2020.json`, `texts/jrc2023.json`, `texts/doe24005.json`: for each cited PDF page, its text with whitespace
  collapsed, as `{"<page>": "<text>"}`. Sources: IRENA (2020) Green hydrogen cost reduction; JRC (2023) EUR 31437 EN,
  Supply chain analysis and material demand forecast; US DOE Hydrogen Program Record 24005 (all freely downloadable).
- NACE crosswalk: `backend/arp/research/standards_mapping/reference/eurostat_nace2_nace21.csv`.

### Slice 1: `backend/scripts/strata_theme_export.py`

```
python backend/scripts/strata_theme_export.py --pack <pack.json> --curation <curation.json> \
    --crosswalk <csv> --out-dir <dir> [--texts <dir>]
```

Reads the three inputs, writes `<dir>/theme-graph.json`, `<dir>/bom.json` and `<dir>/report.txt` (the report is also
printed to stdout). Exit 0 on success; on any error exit 1, print one line to stderr and write no file.

**Checks before writing.**

- Every pack edge `(source, target, predicate)` has exactly one curation edge with the same `strata` triple, and every
  curation edge is in the pack: else `edge not curated: <source> <target> <predicate>` or
  `edge not in pack: <source> <target> <predicate>`.
- Every source of an imported edge and every BoM line has a non-blank quote: else `blank quote: <source> <target> <predicate>`
  for an edge, `blank quote: <product> line <n>` for a BoM line (`<product>` is the STRATA id, n from 1).
- With `--texts`: the whitespace-normalised quote is a substring of the text of the cited page in
  `<texts>/<source id>.json`, else `quote not found: <source id> p<page>: <first 60 characters of the quote>`.

Any other problem (a source id missing in `sources` or in the texts directory, a cited page missing from a texts file, an edge or BoM naming a node that is not in the curation's `nodes`, a pack `parent_nace_code` that is not in the crosswalk, an unreadable input) is one stderr line (wording is free) with exit 1 and no file. A `nace21` given for a node whose NACE 2 code has only one target is ignored. The exporter does not check relation kind pairs; `arp theme-graph import` does. `--out-dir` is created when missing.

**Graph file.** `{"format": "arp-theme-graph/1", "nodes": [...], "edges": [...], "entries": []}`.

- Nodes: only those touched by an imported edge, sorted by STRATA id (plain string order), `node_id` = STRATA id,
  `kind`, `name` from the curation, `definition` `""`, `industry_codes`, `sources`, `proposer`
  `{"kind": "user", "id": "strata-pilot"}`, `methodology_version` `"strata-pilot-1"`.
- `industry_codes`: first a `NACE` entry when the node has one, then one `HS` entry per code. NACE code: the pack's
  `parent_nace_code` mapped through the crosswalk; when it maps to one NACE 2.1 class that class is used; when it maps to
  several, the curation's `nace21` must be one of them (else exit 1 `nace21 <code> is not a NACE 2.1 target of <nace2 code> (<STRATA id>)`)
  and is used; with several targets and no `nace21` the node gets no NACE code and the report gets a line
  `nace ambiguous <STRATA id> <nace2 code> -> <target>, <target>` (targets in crosswalk order). Only nodes in the pack have a
  NACE code. HS codes: for `ProductTechnology` the pack's `hs_codes`, for `InputMaterial` the curation's `hs`, for
  `BusinessActivity` none.
- `sources` of a node: the distinct sources (same source id, page and quote) of all imported edges that touch it, in order of
  first appearance over the curation's edge order; each is `{"title", "url", "page", "quote"}` with title and url from the
  curation's `sources`.
- Edges, in curation order: `relation`, `from_node_id`, `to_node_id` (STRATA ids), `sources` as above, the same `proposer`
  and `methodology_version`. No `specificity`, `dependency`, `substitutability`, `geography`, no weight.

**BoM file.** `{"format": "arp-bom/1", "boms": [{"product": <node name>, "label": ..., "lines": [...]}]}` in curation
order; a line is `{"kind", "component", "low", "central", "high", "unit", "year", "note", "source": {"title", "url", "page", "quote"}}`;
`product` is the node's `name`; `component` is the node name for `material` lines, the curation line's `component` text for `cost_share` lines and `null` for `capex` lines. `year` is the price year when the cited page states one (`$2022`), else the publication year of the cited document. A BoM line's
numbers are copied as they are in the curation (`null` stays `null`).

**Report** (stdout and `report.txt`), in this order:

1. one line per skipped edge, curation order: `skip <skip> <source> <target> <predicate>: <reason>`;
2. the `nace ambiguous` lines, if any;
3. `nodes <n>`, `edges <n>`;
4. `skipped <n>: <skip> <count>, ...` with the skip names in alphabetical order;
5. `bom lines <l> in <b> boms`;
6. `quotes verified <q>` only when `--texts` is given (q counts every edge source plus every BoM line);
7. `dropped <w> weights, <e> EU Taxonomy codes, <p> reference players, <r> risks, <t> STRATA BoMs`: the pack's edge count,
   the number of sub-activities with an `eu_taxonomy` value, the length of `reference_players`, of `risk_ids` and of
   `bom_templates`.

### Slice 2: BoM store (Alembic `0015_bom_store`)

Tables, ORM in `arp/db/postgres_models.py`, code in `arp/domains/rd_lab/bom.py` (re-exported by `public.py`):

- `boms`: `bom_id` text primary key (`bom_` + hex), `taxonomy_id`, `taxonomy_version`, `node_id` (composite foreign key to
  `theme_graph_nodes`), `label` text not null, `created_at` timestamptz default now, `created_by` text; unique
  (`taxonomy_id`, `taxonomy_version`, `node_id`).
- `bom_lines`: `line_id` text primary key (`bml_` + hex), `bom_id` foreign key, `position` integer (order in the file,
  from 1), `kind` text check in (`capex`, `material`, `cost_share`), `component` text null, `component_node_id` text null
  (set for `material` lines: the `InputMaterial` node), `low`, `central`, `high` numeric null, `unit` text not null, `year`
  integer not null, `note` text not null default `''`, `source` jsonb not null (`title`, `url`, `page`, `quote`), `status` text
  check in (`proposed`, `approved`, `rejected`) default `proposed`, `proposed_by`, `proposed_at`, `reviewed_by`, `reviewed_at`,
  `review_reason`. `proposed_at` is `timestamptz` not null default now; `proposed_by`, `component`, `component_node_id`, `reviewed_by`, `reviewed_at` and `review_reason` are nullable; `boms.created_at` defaults to now and `created_by` is nullable; (`bom_id`, `position`) is unique. Check constraints: at least one of `low`, `central`, `high` is not null; `low <= central`, `central <= high`
  and `low <= high` for the ones present.
- The migration is idempotent (`if_not_exists`, existence guards) and a new linear revision.

CLI (`arp bom`, registered in `arp/cli/__init__.py`):

- `arp bom import <taxonomy_id> <version> <file>`: reads an `arp-bom/1` file; resolves each `product` to the one non-rejected
  `ProductTechnology` node of that name in the graph and each `material` component to the one non-rejected `InputMaterial`
  node of that name; writes every BoM and line as `proposed` (`proposed_by` `cli`) in one transaction; prints
  `imported <b> boms, <l> lines`. Checks run in this order and the first failure stops the command (exit 1, message to stderr, nothing written): file format (`unsupported format`); taxonomy and graph (`unknown taxonomy version`, `no graph`, as in the theme graph CLI); ratified (`taxonomy <id> v<n> is ratified; its graph is read-only`); then BoM by BoM in file order: `unknown product <name>` (or `ambiguous product <name>` when two non-rejected nodes of the graph have that name), `bom exists for <product>`, then that BoM's lines in order: `<product>: line <n>: blank quote`, `<product>: line <n>: no number`, `<product>: line <n>: low, central and high are not in order` and, for a `material` line, `unknown material <name>` or `ambiguous material <name>` (these two have no prefix).
- `arp bom show <taxonomy_id> <version> <product name>`: first line `<label> (<product name>)`, then for every line, in
  position order, three lines:
  `<kind>\t<component or ->\t<low>/<central>/<high>\t<unit>\t<year>\t<status>`, `  source: <url> p<page>` and
  `  quote: <quote>`. A missing number prints `-`; numbers print without trailing zeros (`2.5`, `1500`). `show` resolves the name as `import` does (the one non-rejected `ProductTechnology` node of that name; two matches: stderr `ambiguous product <name>`, exit 1). A name that is not such a node: stderr `unknown product <name>`, exit 1; a product without a BoM: stderr `no bom for <name>`, exit 1.

API (router `arp/api/routers/bom.py`, same auth as the theme graph router: viewer reads, analyst writes, review needs role
`approver`; errors are the theme graph's `ThemeGraphError`s):

- `GET /api/boms/{taxonomy_id}/{version}` with optional `?status=proposed|approved|rejected`: BoMs sorted by `label`, each
  `{bom_id, node_id, product, label, lines: [...]}`, lines in position order with every column above (`source` as an
  object). With `status`, only lines of that status, and BoMs without such lines are left out. Errors as in the theme graph router: 404 `unknown taxonomy version`, 404 `no graph`; a `status` other than the three values is 422; a graph with no BoMs gives `[]`.
- `POST /api/boms/{taxonomy_id}/{version}/review` with the theme graph's `ReviewIn` (`item_id` = a `line_id`, `decision`,
  `reason`): returns the line. Checks run in this order and the first failure answers: ratified taxonomy version; `no graph`; unknown id; `already <status>`; (approve only) approved nodes; (reject only) non-blank reason. Rules as for graph items: reject needs a non-blank
  reason (422 `reject needs a reason`); proposed to approved or rejected and approved to rejected only (409 `already <status>`
  otherwise, also for a repeated approve); unknown id 404 `unknown item`; ratified taxonomy version 409
  `taxonomy <id> v<n> is ratified; its graph is read-only`; approving a line needs its product node and, for `material`
  lines, its component node approved: 409 `line needs approved nodes: <ids>` with the not-approved node ids sorted and joined
  by `, `.
- `init` on a later taxonomy version does not copy BoMs (import them again); rejecting a graph node that has approved BoM lines is not blocked by this spec.
- The OpenAPI snapshot and `frontend/src/api/contract.ts` are regenerated as the repo's API contract check says.

### Pilot run (after slice 1; data, no code)

Run the exporter on the shipped inputs with `--texts` (its `report.txt` must contain `quotes verified 19`), commit `theme-graph.json`, `bom.json` and `report.txt` to
`arp-demo-data/strata-pilot/electrolysers/` (data PR, the owner decides the merge, as for the earlier data PRs), and
document the three commands (`strata_theme_export.py`, `arp theme-graph import`, `arp bom import`) in that folder's
README. Importing into the demo database and reviewing the 20 drafts is the owner's step.

## Slices

| Slice | Content | Rows | Risk |
|---|---|---|---|
| 1 | `backend/scripts/strata_theme_export.py`, assets, report | AC-1 to AC-19, AC-41, AC-42, AC-58, AC-59, AC-62, AC-63 | normal |
| 2 | Migration `0015_bom_store`, ORM, `arp bom import` and `arp bom show`, API list and review | AC-20 to AC-40, AC-43 to AC-57, AC-60, AC-61, AC-64 | high |

## Acceptance

Given for every row unless it says otherwise (`tax_elec 1` is `tax_elec 1`, URLs use `tax_elec/1`): `<assets>` = `docs/superpowers/specs/assets/strata-pilot/` of this spec
(the holdout tests carry their own copies of the pack, the curation file and the three `texts` files), `<xw>` =
`backend/arp/research/standards_mapping/reference/eurostat_nace2_nace21.csv`, `<cmd>` =
`python backend/scripts/strata_theme_export.py --pack <assets>/strata-pack-02_green_hydrogen_electrolysers.json --curation <assets>/electrolyser-curation.json --crosswalk <xw> --out-dir <out> --texts <assets>/texts`
with `<out>` an empty directory. Rows with "curation variant" run `<cmd>` on a copy of the curation file with the named
change. Rows of slice 2 run against a database upgraded to head including `0015_bom_store` and a draft taxonomy version
whose graph holds the nodes and edges of AC-14 as `proposed` items; API rows run against the app started by
`backend/scripts/e2e_stack.sh up` (users from `config/users.e2e.json`).

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | – | `<cmd>` | exit 0; stdout starts with exactly 11 lines beginning `skip `, one per skipped edge in curation order, each `skip <skip> <source> <target> <predicate>: <reason>` with the values of that curation edge (the first is `skip other_pack TECH_PEM_ELECTROLYSER TECH_GRID_SWITCHGEAR_UPS REQUIRES_INPUT: the switchgear node belongs to the electrification pack, not imported in this pilot`) | holdout |
| AC-2 | AC-1 done | read the last 6 stdout lines | exactly `nodes 11`, `edges 9`, `skipped 11: no_home 6, no_quote 3, other_pack 2`, `bom lines 7 in 2 boms`, `quotes verified 19`, `dropped 20 weights, 6 EU Taxonomy codes, 12 reference players, 5 risks, 2 STRATA BoMs` | holdout |
| AC-3 | AC-1 done | list `<out>` | exactly the files `bom.json`, `report.txt`, `theme-graph.json`; `report.txt` equals the stdout of AC-1 byte for byte | holdout |
| AC-4 | AC-1 done | read `theme-graph.json` | `format` is `arp-theme-graph/1`; `entries` is `[]`; the `node_id`s are, in order, `MAT_GREEN_H2`, `MAT_IRIDIUM`, `MAT_NICKEL`, `MAT_PLATINUM`, `MAT_TITANIUM`, `MAT_YTTRIUM`, `TECH_AWE_ELECTROLYSER`, `TECH_GREEN_H2_PRODUCTION`, `TECH_H2_MEMBRANES_CATALYSTS`, `TECH_PEM_ELECTROLYSER`, `TECH_SOEC_ELECTROLYSER` | holdout |
| AC-5 | AC-1 done | list (`relation`, `from_node_id`, `to_node_id`) of the edges | in order: (`INPUT_TO`, `MAT_IRIDIUM`, `TECH_PEM_ELECTROLYSER`), (`INPUT_TO`, `MAT_PLATINUM`, `TECH_PEM_ELECTROLYSER`), (`INPUT_TO`, `MAT_TITANIUM`, `TECH_PEM_ELECTROLYSER`), (`COMPONENT_OF`, `TECH_H2_MEMBRANES_CATALYSTS`, `TECH_PEM_ELECTROLYSER`), (`INPUT_TO`, `MAT_NICKEL`, `TECH_AWE_ELECTROLYSER`), (`INPUT_TO`, `MAT_YTTRIUM`, `TECH_SOEC_ELECTROLYSER`), (`USES_TECHNOLOGY`, `TECH_GREEN_H2_PRODUCTION`, `TECH_PEM_ELECTROLYSER`), (`USES_TECHNOLOGY`, `TECH_GREEN_H2_PRODUCTION`, `TECH_AWE_ELECTROLYSER`), (`PRODUCES`, `TECH_GREEN_H2_PRODUCTION`, `MAT_GREEN_H2`) | holdout |
| AC-6 | AC-1 done | read `kind` and `name` of the nodes `TECH_PEM_ELECTROLYSER`, `TECH_GREEN_H2_PRODUCTION`, `MAT_IRIDIUM` | (`ProductTechnology`, `PEM water electrolyser`), (`BusinessActivity`, `Green hydrogen production`), (`InputMaterial`, `Iridium`) | holdout |
| AC-7 | AC-1 done | read `industry_codes` of `TECH_PEM_ELECTROLYSER`, `TECH_H2_MEMBRANES_CATALYSTS`, `TECH_GREEN_H2_PRODUCTION`, `MAT_TITANIUM` | `[{NACE 28.99}, {HS 8543.30}]`; `[{NACE 20.16}, {HS 3920.99}, {HS 3815.12}]`; `[{NACE 20.11}]`; `[{HS 8108}]` (each entry `{"scheme", "code"}`) | holdout |
| AC-8 | AC-1 done | read `sources` of `TECH_PEM_ELECTROLYSER` | 5 sources, in order: the JRC page 38 quote starting `there are key materials for a particular technology`, the IRENA page 68 quote `Iridium use is currently about 1-2.5 g/kW.`, the IRENA page 68 quote `Platinum use is currently about 1 g/kW (FCH JU, 2019).`, the IRENA page 51 quote starting `This is the core of the electrolyser`, the IRENA page 31 quote starting `Alkaline and polymer electrolyte membrane (PEM) are already commercial`; each has `title` and `url` of its curation source and an integer `page` | holdout |
| AC-9 | AC-1 done | read `theme-graph.json` | every node and edge has `proposer` `{"kind": "user", "id": "strata-pilot"}` and `methodology_version` `strata-pilot-1`; none has a key `weight`, `status`, `evidence_tier` or `source_citation` | holdout |
| AC-10 | – | curation variant: `nace21` removed from `TECH_PEM_ELECTROLYSER`; `<cmd>` | exit 0; stdout contains the line `nace ambiguous TECH_PEM_ELECTROLYSER 28.99 -> 28.97, 28.99`; the node `TECH_PEM_ELECTROLYSER` in `theme-graph.json` has `industry_codes` `[{HS 8543.30}]` | holdout |
| AC-11 | – | curation variant: `nace21` of `TECH_PEM_ELECTROLYSER` set to `99.99`; `<cmd>` | exit 1; stderr is exactly `nace21 99.99 is not a NACE 2.1 target of 28.99 (TECH_PEM_ELECTROLYSER)`; `<out>` stays empty | holdout |
| AC-12 | – | curation variant: the quote `Iridium use is currently about 1-2.5 g/kW.` changed to `Iridium use is currently about 1-3.5 g/kW.`; `<cmd>` | exit 1; stderr is exactly `quote not found: irena2020 p68: Iridium use is currently about 1-3.5 g/kW.`; `<out>` stays empty | holdout |
| AC-13 | – | `<cmd>` without `--texts` | exit 0; stdout has no line starting `quotes verified`; the five other summary lines of AC-2 are unchanged | holdout |
| AC-14 | fixture ELEC of `2026-12-02-theme-knowledge-graph.md` (`tax_elec` v1, draft, no graph) in the e2e stack | `<cmd>`, then `arp theme-graph import tax_elec 1 <out>/theme-graph.json` | `<cmd>` exits 0; the import exits 0 and its stdout is exactly `imported 11 nodes, 9 edges, 0 entries`; `GET /api/theme-graph/tax_elec/1/queue` returns 20 items, all `proposed` (11 `node`, 9 `edge`) | holdout |
| AC-15 | – | curation variant: the edge `TECH_AWE_ELECTROLYSER MAT_NICKEL REQUIRES_INPUT` removed; `<cmd>` | exit 1; stderr is exactly `edge not curated: TECH_AWE_ELECTROLYSER MAT_NICKEL REQUIRES_INPUT`; `<out>` stays empty | holdout |
| AC-16 | – | `<cmd>` twice into two empty directories | the three files of both runs are byte for byte equal | holdout |
| AC-17 | AC-1 done | read `bom.json` | `format` `arp-bom/1`; 2 BoMs in order: product `PEM water electrolyser` label `PEM water electrolyser system` with 6 lines, product `Alkaline water electrolyser` label `Alkaline water electrolyser system` with 1 line | holdout |
| AC-18 | AC-1 done | read the 6 lines of the first BoM as (`kind`, `component`, `low`, `central`, `high`, `unit`, `year`) | (`capex`, null, 1500, 2000, 2500, `USD2022/kW`, 2022), (`capex`, null, 700, null, 1400, `USD/kW`, 2020), (`material`, `Iridium`, 1, null, 2.5, `kg/MW`, 2020), (`material`, `Platinum`, null, 1, null, `kg/MW`, 2020), (`cost_share`, `stack`, 40, null, 50, `% of system cost`, 2020), (`cost_share`, `balance of plant`, 50, null, 60, `% of system cost`, 2020) | holdout |
| AC-19 | AC-1 done | read `source` of the first line of the first BoM | `title` starts `US DOE Hydrogen Program Record 24005`, `page` 3, `quote` is `an installed electrolyzer capital cost of $2,000/kW, while the ranges reflect a cost spread relative to installed capital costs of $1,500/kW (low) and $2,500/kW (high)` | holdout |
| AC-20 | – | `arp db upgrade` twice on a fresh database | both exit 0; tables `boms` and `bom_lines` exist; read with Alembic's `ScriptDirectory`, the revision directory has exactly one head and `0015_bom_store` is in the chain from base to that head; `arp db current` prints that head | holdout |
| AC-21 | AC-14 done | `arp bom import tax_elec 1 <out>/bom.json` | exit 0; stdout is exactly `imported 2 boms, 7 lines`; `select count(*) from bom_lines where status = 'proposed'` is 7 | holdout |
| AC-22 | AC-21 done | the same command again | exit 1; stderr is `bom exists for PEM water electrolyser`; `boms` has 2 rows and `bom_lines` 7 | holdout |
| AC-23 | AC-14 done | import a file whose first BoM is valid and whose second has `product` `Foo` | exit 1; stderr is exactly `unknown product Foo`; `boms` and `bom_lines` are empty | holdout |
| AC-24 | AC-14 done | import a file with a `material` line whose `component` is `Foo` | exit 1; stderr is exactly `unknown material Foo`; no rows written | holdout |
| AC-25 | AC-14 done | import a file whose second line of the PEM BoM has a blank `quote` | exit 1; stderr is exactly `PEM water electrolyser: line 2: blank quote`; no rows written | holdout |
| AC-26 | AC-14 done | import a file whose first line has `low`, `central`, `high` all null | exit 1; stderr is exactly `PEM water electrolyser: line 1: no number`; no rows written | holdout |
| AC-27 | AC-14 done, then `tax_elec` v1 set to `status="ratified"` in the taxonomy store (as `ratify()` does) | `arp bom import tax_elec 1 <out>/bom.json` | exit 1; stderr is exactly `taxonomy tax_elec v1 is ratified; its graph is read-only`; no rows written | holdout |
| AC-28 | AC-21 done | `arp bom show tax_elec 1 "PEM water electrolyser"` | exit 0; 19 lines; line 1 `PEM water electrolyser system (PEM water electrolyser)`; line 2 `capex\t-\t1500/2000/2500\tUSD2022/kW\t2022\tproposed`; line 3 `  source: https://www.hydrogen.energy.gov/docs/hydrogenprogramlibraries/pdfs/24005-clean-hydrogen-production-cost-pem-electrolyzer.pdf p3`; line 4 starts `  quote: an installed electrolyzer capital cost` | holdout |
| AC-29 | AC-21 done | the same command; read lines 5, 8 and 11 | `capex\t-\t700/-/1400\tUSD/kW\t2020\tproposed`, `material\tIridium\t1/-/2.5\tkg/MW\t2020\tproposed` and `material\tPlatinum\t-/1/-\tkg/MW\t2020\tproposed` (every line is followed by its `  source:` and `  quote:` lines) | holdout |
| AC-30 | AC-21 done | `arp bom show tax_elec 1 Foo` | exit 1; stderr is exactly `unknown product Foo` | holdout |
| AC-31 | AC-21 done | `GET /api/boms/tax_elec/1` as a viewer | 200; 2 BoMs, first with `label` `Alkaline water electrolyser system` and 1 line, second `PEM water electrolyser system` and 6 lines; the PEM lines are in the order of AC-18; every line has at least the keys `line_id`, `kind`, `component`, `component_node_id`, `low`, `central`, `high`, `unit`, `year`, `note`, `source`, `status`, `proposed_by`, `reviewed_by`, `review_reason`, with `low`, `central`, `high` as JSON numbers or null and `year` as an integer; the Iridium line has `low` 1, `central` null, `high` 2.5, `unit` `kg/MW`, `year` 2020 and `component_node_id` equal to the id of the `Iridium` node | holdout |
| AC-32 | AC-21 done | `GET /api/boms/tax_elec/1?status=approved` | 200; `[]` | holdout |
| AC-33 | AC-21 done | `POST .../review` as approver on the Iridium line with `approve` while the nodes `PEM water electrolyser` and `Iridium` are `proposed` | 409; detail is `line needs approved nodes: ` followed by the two node ids sorted and joined by `, ` | holdout |
| AC-34 | AC-21 done | both nodes approved through the theme graph review (each has a quote), then `POST .../review` as approver on the Iridium line with `approve` and reason `checked against IRENA p68` | 200; the line has `status` `approved`, `reviewed_by` the approver's user id, `review_reason` `checked against IRENA p68` | holdout |
| AC-35 | AC-34 done | the same review request again | 409; detail is exactly `already approved` | holdout |
| AC-36 | AC-21 done | `POST .../review` as approver with `reject` and a blank reason on a `proposed` line | 422; detail is exactly `reject needs a reason` | holdout |
| AC-37 | AC-21 done | `POST .../review` with `item_id` `bml_nope` | 404; detail is exactly `unknown item` | holdout |
| AC-38 | AC-21 done | `POST .../review` as analyst and as viewer | 403 for both | holdout |
| AC-39 | AC-21 done, then `tax_elec` v1 set to `status="ratified"` in the taxonomy store | `POST .../review` as approver on any line | 409; detail is exactly `taxonomy tax_elec v1 is ratified; its graph is read-only` | holdout |
| AC-40 | AC-21 done | `arp theme-graph export tax_elec 1 --out f.json` | exit 0; `f.json` has 11 nodes whose (`kind`, `name`) are, as a set, the `nodes` entries of the curation file that are touched by an imported edge, and 9 edges whose (`relation`, from name, to name) are the `edges` entries of the curation file with a `relation`, all `proposed`; no key `bom` or `lines` anywhere in it | holdout |
| AC-41 | – | curation variant: an extra edge `TECH_AWE_ELECTROLYSER MAT_COPPER REQUIRES_INPUT` with `relation` null, `skip` `no_quote` and a reason; `<cmd>` | exit 1; stderr is exactly `edge not in pack: TECH_AWE_ELECTROLYSER MAT_COPPER REQUIRES_INPUT`; `<out>` stays empty | holdout |
| AC-42 | – | curation variant: the quote of the first source of the first edge set to `` (blank); `<cmd>` | exit 1; stderr is exactly `blank quote: TECH_PEM_ELECTROLYSER MAT_IRIDIUM REQUIRES_INPUT`; `<out>` stays empty | holdout |
| AC-43 | AC-14 done | import a file whose first line has `low` 5, `central` null and `high` 1 | exit 1; stderr is exactly `PEM water electrolyser: line 1: low, central and high are not in order`; no rows written | holdout |
| AC-44 | AC-21 done | `GET /api/theme-graph/tax_elec/1/queue` | 200; the same 20 items as in AC-14 (11 `node`, 9 `edge`, all `proposed`); no item of another type | holdout |
| AC-45 | AC-14 done, `rdf` extra installed | `arp theme-graph check tax_elec 1`, then AC-21, then the check again | both runs exit 0 and print exactly `checked 0 nodes, 0 edges; violations: 0; warnings: 0` | holdout |
| AC-46 | a second database upgraded only to `0011_document_index` | read, by SQLAlchemy inspection, the columns, constraints and indexes of `theme_graphs`, `theme_graph_nodes`, `theme_graph_edges`, `theme_knowledge_entries` in it and in a database upgraded to head | identical | holdout |
| AC-47 | AC-21 done | direct SQL inserts, each differing from a valid row only in the named column(s) and supplying `line_id`, `bom_id`, `position`, `kind`, `unit`, `year`, `source`: into `bom_lines` a row with `low` 5 and `high` 1; a row with `low`, `central`, `high` all null; a row with `kind` `foo`; a row repeating an existing (`bom_id`, `position`); into `boms` a second row for the PEM node of AC-21 | each fails with an integrity error; counts stay 2 `boms`, 7 `bom_lines` | holdout |
| AC-48 | AC-34 done | `GET /api/boms/tax_elec/1?status=approved` | 200; one BoM, the PEM one, with exactly the Iridium line | holdout |
| AC-49 | AC-21 done | `POST .../review` as approver with `reject` and reason `figure differs from JRC` on a `proposed` line | 200; `status` `rejected`, `review_reason` `figure differs from JRC` | holdout |
| AC-50 | AC-49 done | `POST .../review` as approver with `approve` on the rejected line | 409; detail is exactly `already rejected` | holdout |
| AC-51 | AC-21 done | `arp bom show tax_elec 1 "Solid oxide electrolyser"` | exit 1; stderr is exactly `no bom for Solid oxide electrolyser` | holdout |
| AC-52 | AC-21 done | `GET /api/boms/tax_elec/1?status=foo` | 422 | holdout |
| AC-53 | – | `GET /api/boms/tax_elec/9` | 404; detail is exactly `unknown taxonomy version` | holdout |
| AC-54 | fixture ELEC with no graph | `GET /api/boms/tax_elec/1` | 404; detail is exactly `no graph` | holdout |
| AC-55 | AC-14 done, no `arp bom import` yet | `GET /api/boms/tax_elec/1` | 200; `[]` | holdout |
| AC-56 | AC-14 done | `arp bom import tax_elec 1 f.json` with `f.json` `{"format": "x"}` | exit 1; stderr is exactly `unsupported format`; no rows written | holdout |
| AC-57 | AC-14 done, then a second `ProductTechnology` node named `PEM water electrolyser` (non-rejected) proposed through the API | `arp bom import tax_elec 1 <out>/bom.json` | exit 1; stderr is exactly `ambiguous product PEM water electrolyser`; no rows written | holdout |
| AC-58 | AC-1 done | read the three output files | case-sensitive, none of the strings `eclass`, `EPO`, `FTSE`, `Yahoo` occurs in `theme-graph.json`, `bom.json` or `report.txt` | holdout |
| AC-59 | AC-1 done | read `bom.json` and `report.txt` | none of the strings `0.25`, `0.4`, `0.65`, `1350`, `ESMAP`, `Fraunhofer`, `measured_bom` occurs in `bom.json`; none of `0.25`, `0.65`, `1350`, `ESMAP`, `Fraunhofer`, `measured_bom` occurs in `report.txt` | holdout |
| AC-60 | AC-1 done | `arp bom import tax_elec 9 <out>/bom.json` | exit 1; stderr is exactly `unknown taxonomy version` | holdout |
| AC-61 | AC-1 done, fixture ELEC with no graph | `arp bom import tax_elec 1 <out>/bom.json` | exit 1; stderr is exactly `no graph` | holdout |
| AC-62 | – | curation variant: the `quote` of the first line of the first BoM set to blank; `<cmd>` | exit 1; stderr is exactly `blank quote: TECH_PEM_ELECTROLYSER line 1`; `<out>` stays empty | holdout |
| AC-63 | – | curation variant: in the first line of the first BoM `$1,500/kW (low)` changed to `$1,600/kW (low)`; `<cmd>` | exit 1; stderr is exactly `quote not found: doe24005 p3: an installed electrolyzer capital cost of $2,000/kW, while t`; `<out>` stays empty | holdout |
| AC-64 | AC-14 done, then a second `ProductTechnology` node named `PEM water electrolyser` (non-rejected) proposed through the API, and the first `arp bom import` skipped | `arp bom show tax_elec 1 "PEM water electrolyser"` | exit 1; stderr is exactly `ambiguous product PEM water electrolyser` | holdout |

Must not change: `arp theme-graph import|export|check` behaviour and the theme graph API and queue (rows AC-1 to AC-72 of
`theme-knowledge-graph` stay green; AC-14 and AC-40 above also pin that the import and export read the new file as before);
the theme graph tables are not altered by `0015_bom_store`.
