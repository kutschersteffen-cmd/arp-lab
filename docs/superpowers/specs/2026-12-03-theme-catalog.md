# Theme catalog: many themes, shallow first

Status: Approved by the thread on 2026-12-03 after three spec-critic passes (all findings resolved), under the
owner's standing rule that threads approve specs themselves after spec-critic (2026-11-28 23:37 Berlin, re-confirmed
2026-11-29 12:40 Berlin).
Slug: `theme-catalog`
Risk: `risk:normal` for every slice (no new table: the catalog lives in `app_documents`).
Size: M as a feature, delivered as six slices of size S (see `## Slices`).
Basis: the owner's question of 2026-12-03 06:28 Berlin ("wie schaffen wir es eine möglichst breite anzahl an themen zu
definieren") and his "ja" at 06:31 to the plan: collect candidates from existing theme lists, give each a cheap
skeleton automatically, go deep only where a theme is needed, and find the gaps.

## Decisions for the owner

1. **How a candidate becomes a theme.** Default taken: the existing `industry_anchored` derivation (EXIOBASE sector
   list of the configured value chain, else the bundled sample). It fills `core_sectors`, which the gap report needs.
   `llm_draft` stays available as `--method llm_draft`.
2. **What a drafted theme gets.** Default taken: a draft taxonomy v1 and its theme graph as `init_graph` makes it
   today (the Theme node `approved` by the theme description, one `proposed` BusinessActivity node per activity). No
   materials, components or evidence: that depth stays per theme, by hand or in a later spec.

## Why

ARP has about a dozen taxonomies, each made one at a time with `arp taxonomy create`. The owner wants as many themes
as possible defined. Breadth is cheap if the skeleton is generated in batch; depth costs review time (every graph item
needs a source quote and an approver), so depth stays on demand.

## What the user can do afterwards

1. Import theme candidates from a CSV file (name, description, source, source URL, Wikidata id). Duplicates by
   Wikidata id or normalised name become one candidate with all its sources.
2. Import ARP's existing taxonomies and the emerging-themes radar into the same catalog.
3. Start from a bundled seed file of at least 150 candidates from four public theme lists.
4. Ask a model which candidates look like the same theme, and merge two candidates.
5. Draft up to 50 candidates per command: each becomes a draft taxonomy plus its theme graph.
6. See which EXIOBASE sectors no taxonomy covers yet.
7. Browse the catalog and the gaps in the R&D Lab under Taxonomy Library.

## What exists today (`origin/main` `199e4de`)

- `arp taxonomy create <name> --method industry_anchored|llm_draft|...` drafts one taxonomy
  (`arp/cli/taxonomy.py`, `arp/research/activity_generator.py`). `industry_anchored` fills each activity's
  `core_sectors` from the sector list of `resolve_indirect_exposure_model(settings, use_sample=...)`; its model output
  is `_AnchoredActivityDraftList`, `llm_draft`'s is `_ActivityDraftList`.
- `TaxonomyStore` (`arp/storage/taxonomy_store.py`) with `create`, `list_all`, `list_versions`.
- `init_graph(taxonomy, created_by)` (`arp/domains/rd_lab/theme_graph.py`) starts a theme graph; the graph is read with
  `GET /api/theme-graph/{taxonomy_id}/{version}`.
- `build_radar(topic_store, run_store)` (`arp/emerging_themes/radar.py`) computes the radar from the topic store's
  periods; its `themes` entries carry a `label`.
- `exiobase_nace.csv` (`arp/research/indirect_exposure/reference/`) maps each EXIOBASE sector to NACE codes.
- `JsonDocumentRepo(dsn, namespace)` (`arp/db/json_document_repo.py`) stores JSON documents in `app_documents`.
- `ARP_STANDINS_DIR` (`arp/standins.py`) answers model calls from `model/<OutputModel>.json`; a list file answers call
  i with entry i, and an entry `{"error": "..."}` raises `RuntimeError` with that text.
- The Taxonomy Library (`#/taxonomy`, `TaxonomyLibrary.tsx`) expands a row through local state; there is no URL per
  taxonomy yet.

## Goals

- G1: one catalog of theme candidates with their sources, without duplicates.
- G2: a seed list of at least 150 candidates from four named public theme lists.
- G3: model-suggested merges and a manual merge.
- G4: batch drafting of candidates into draft taxonomies with theme graphs, resumable, at most 50 per command.
- G5: a gap report of EXIOBASE sectors no taxonomy covers.
- G6: the catalog and gaps readable in the R&D Lab, each drafted theme one click from its taxonomy.

## Non-goals

- No deep content (materials, components, applications, evidence) for drafted themes.
- No automatic ratification or approval beyond what `init_graph` does today.
- No ETF-holdings gap report (needs holdings data per ETF; later).
- No editing of candidates in the UI: the page is read-only; changes go through the CLI.
- No new table or Alembic revision.

## Anti-goals (must stay true)

- `arp taxonomy create`, `arp taxonomy list` and the Taxonomy Library list behave as today.
- A failed draft of one candidate never stops the batch, and a taxonomy created before a failure is never lost from
  the catalog.

## Design

Code: `arp/domains/rd_lab/theme_catalog.py` (records, matching, import, merge, draft, gaps), re-exported from
`arp/domains/rd_lab/public.py`; CLI `arp/cli/theme_catalog.py` registered as `arp theme-catalog`; router
`arp/api/routers/theme_catalog.py`; seed `backend/arp/domains/rd_lab/data/catalog_seed.csv` (package data).

### Catalog record (slice 1)

Stored with `JsonDocumentRepo(dsn, "theme_catalog")`, one document per candidate, key = `candidate_id`.

| Field | Type | Meaning |
|-------|------|---------|
| `candidate_id` | `tc_` + 12 hex | stable id |
| `name` | str | as first imported |
| `description` | str | may be empty |
| `wikidata_id` | str or null | `^Q[1-9][0-9]*$` |
| `sources` | list of `{source, url}` | url may be empty; no two equal pairs |
| `status` | `candidate`, `drafted`, `failed`, `merged` | |
| `taxonomy_id` | str or null | set when `drafted`; also on `failed` when a taxonomy was created before the error |
| `merged_into` | str or null | set when `merged` |
| `error` | str or null | set when `failed`: `str(exc)[:300]` |
| `created_at` | ISO time | |

Normalised name: casefold, `&` replaced by ` and `, every run of characters that are not letters or digits replaced by
one space, stripped.

Matching a row to an existing candidate, in this order (candidates with status `merged` never match; a row that would
match one goes to the candidate in its `merged_into`):

1. The row has a Wikidata id and a candidate has the same id: that candidate.
2. A candidate has the same normalised name, and not both the row and that candidate have Wikidata ids that differ:
   that candidate.
3. Otherwise a new candidate with status `candidate`.

A matched row adds its `{source, url}` pair if not already there and sets `wikidata_id` if the candidate has none.
It counts as "added to existing" whether or not the pair was new.

### Commands (`arp theme-catalog`)

- `import <file.csv>`: UTF-8, a BOM is allowed. The header must be exactly `name,description,source,source_url,wikidata_id`,
  else exit 1 `bad header`. `name` and `source` are required per row; an empty `wikidata_id` means none. Atomic: one bad
  row writes nothing, exits 1 and prints `row <k>: <reason>` for the first bad row (`k` counts data rows from 1;
  reasons `missing name`, `missing source`, `bad wikidata id`). Otherwise exit 0 and
  `imported <n> rows: <a> new, <m> added to existing` (n = a + m; a header-only file prints
  `imported 0 rows: 0 new, 0 added to existing`).
- `import --seed`: imports the bundled seed file the same way.
- `import --from-taxonomies`: one row per taxonomy of `TaxonomyStore.list_all()` (latest version each, in that order):
  name = taxonomy name, description = its theme description, source `arp-taxonomy`, url empty. A new candidate gets
  status `drafted` and that `taxonomy_id`. A matched `candidate` or `failed` candidate becomes `drafted` with that
  `taxonomy_id`. A matched `drafted` candidate keeps its `taxonomy_id`. Same summary line.
- `import --from-radar`: no periods in the topic store prints `no radar` and exits 1. Otherwise one row per entry of
  `build_radar(...)["themes"]`, name = its `label`, source `arp-radar`, url empty. Same summary line.
- `list [--status <s>]`: one line per candidate sorted by normalised name, then `candidate_id`:
  `<candidate_id>  <status>  <name>  (<k> sources)`, followed by `  -> <taxonomy_id>` when the record has one; last line
  `<n> candidates`.
- `suggest-merges`: takes the `candidate` and `failed` candidates in `list` order, in batches of 300, one model call
  per batch with `build_llm_client(settings)` and output model `CatalogMergeSuggestions`
  (`{"pairs": [{"a": "<candidate_id>", "b": "<candidate_id>", "reason": "<text>"}]}`). Pairs across batches are not
  suggested. Drops pairs naming an id outside the batch or with `a == b`; pairs are deduplicated after sorting the ids within each
  pair, keeping the first pair's `reason`. Prints one line per pair,
  ids sorted within the pair, lines sorted: `merge? <id_a> "<name_a>" + <id_b> "<name_b>": <reason>`; last line
  `<p> suggestions`. Writes nothing.
- `merge <keep_id> <drop_id>`: errors (exit 1, nothing written), checked in this order: `unknown candidate <id>`,
  `same candidate`, `cannot merge into a merged candidate` (keep is `merged`), `cannot merge a drafted candidate`
  (drop is `drafted`), `already merged` (drop is `merged`). Otherwise `drop` gets status `merged` and
  `merged_into = keep`, keeps its own `taxonomy_id` if any, and its source pairs are added to `keep`. Prints
  `merged <drop_id> into <keep_id>`.
- `draft [--limit N] [--method industry_anchored|llm_draft] [--retry-failed]`: `N` defaults to 10 and must be 1..50,
  else exit 1 `limit must be 1..50`. Takes candidates with status `candidate` (plus `failed` with `--retry-failed`) in
  `list` order, up to `N`. A `failed` candidate that already has a `taxonomy_id` is not drafted again: only
  `init_graph` runs on that taxonomy's latest version, with the same success and failure handling; if a graph already
  exists for that version (`init_graph` raises `Conflict`), that counts as success. For each other: build the theme from the candidate's name and description with the chosen method
  (default `industry_anchored`, the configured value chain, else the bundled sample), save it with
  `TaxonomyStore.create(name, theme, method, notes)` where notes = `From theme catalog <candidate_id>; sources: ` + the
  source names joined by `, `, then `init_graph(taxonomy, "theme-catalog")`. Success: status `drafted`, `taxonomy_id`
  set, `error` cleared, prints `drafted <candidate_id> -> <taxonomy_id> (<k> activities)`. Any exception: status
  `failed`, `error` = `str(exc)[:300]`, `taxonomy_id` = the created taxonomy's id if one was created, prints
  `failed <candidate_id>: <error>` with the same text. Last line `drafted <d>, failed <f>, left <r>` (`r` = candidates
  with status `candidate` afterwards). Exit 0 even when some fail.
- `gaps`: `t` = the distinct `exiobase_sector` values of `exiobase_nace.csv`. Covered = those equal, after removing a trailing ` (NN)` suffix from both sides as `sector_name` does, to a
  `core_sectors` entry of an activity in the latest version of any taxonomy in the store; other `core_sectors` names are
  ignored. One line per uncovered sector, sorted: `<sector>  NACE <nace2 codes, comma-separated, sorted, distinct>`;
  last line `covered <c> of <t> sectors` with `c = t − uncovered lines`. Exit 0.

### Seed list (slice 2)

`catalog_seed.csv` in the import format, at least 150 candidates after matching, with these four `source` values,
each on at least 10 rows: `UN SDGs` (the 17 goals), `EU Taxonomy` (activities and objectives), `IEA Clean Energy
Technology Guide` (technology families), `Thematic indices` (theme names of thematic ETFs and indices). Every row has a
`source_url` starting `https://` that a person can open. Names only; descriptions at most one sentence, never copied
text longer than that.

### API and page (slice 6)

- `GET /api/theme-catalog` → `{"candidates": [...records, in list order]}`; `?status=` filters; a status outside the
  four values gives 422.
- `GET /api/theme-catalog/gaps` → `{"uncovered": [{"sector", "nace2_codes"}], "covered": c, "total": t}`.
- Both need an authenticated user.
- `#/taxonomy/open/<taxonomy_id>` shows the Taxonomy Library with that taxonomy's row expanded.
- Taxonomy Library gets a "Theme catalog" view at `#/taxonomy/catalog`: a table (name, status, source count, and for
  drafted rows a link to `#/taxonomy/open/<taxonomy_id>`), a status filter, and below it one entry per uncovered sector
  (sector and NACE codes) and the line `<c> of <t> sectors covered`.

## Slices

| Slice | Content | Rows | Risk |
|-------|---------|------|------|
| 1 | Record, matching, `import` (CSV, `--from-taxonomies`, `--from-radar`), `list` | AC-1..AC-12, AC-38, AC-40..AC-44 | normal |
| 2 | Seed file and `import --seed` | AC-13..AC-15 | normal |
| 3 | `suggest-merges`, `merge` | AC-16..AC-21, AC-45, AC-55 | normal |
| 4 | `draft` | AC-22..AC-29, AC-46..AC-48, AC-52..AC-54, AC-56 | normal |
| 5 | `gaps` | AC-30..AC-32 | normal |
| 6 | API and page | AC-33..AC-37, AC-39, AC-49..AC-51 | normal |

## Acceptance

"Empty catalog" means no document in namespace `theme_catalog`. Rows that call a model set `ARP_STANDINS_DIR` to a
folder whose `model/<OutputModel>.json` is named in the row. A stand-in entry is `{"output": <model JSON>}` or
`{"error": "..."}`; "gives 2 activities" means `{"output": {"activities": [<2 activity drafts>]}}` in that model's
schema. Every CSV row below has a `source` unless the row says otherwise.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | empty catalog; CSV rows `Hydrogen`, `Clean Energy`, `Water` | `import f.csv` | exit 0, prints `imported 3 rows: 3 new, 0 added to existing`; `list` last line `3 candidates` | holdout |
| AC-2 | catalog from AC-1 | import row `clean  energy!`, source `S2`, url `https://u2` | prints `imported 1 rows: 0 new, 1 added to existing`; `list` last line `3 candidates`; the `Clean Energy` line shows `(2 sources)` | holdout |
| AC-3 | empty catalog | import rows `Robotics & AI` and `robotics and ai` | prints `imported 2 rows: 1 new, 1 added to existing` | holdout |
| AC-4 | candidate `Hydrogen` with Wikidata `Q11410` | import row `H2 economy`, Wikidata `Q11410` | prints `imported 1 rows: 0 new, 1 added to existing`; `list` last line unchanged | holdout |
| AC-5 | candidate `Hydrogen` without Wikidata id | import row `hydrogen`, Wikidata `Q11410`; then import row `H2 economy`, Wikidata `Q11410` | second import prints `imported 1 rows: 0 new, 1 added to existing` | holdout |
| AC-6 | empty catalog; CSV row 1 valid, row 2 with empty `source` | `import` | exit 1, prints `row 2: missing source`; `list` last line `0 candidates` | holdout |
| AC-7 | empty catalog; CSV row with Wikidata `X12` | `import` | exit 1, prints `row 1: bad wikidata id` | holdout |
| AC-8 | same row imported once | `import` of it again | prints `imported 1 rows: 0 new, 1 added to existing`; its line shows `(1 sources)` | holdout |
| AC-9 | taxonomies `Alpha` and `Beta` in the store, empty catalog | `import --from-taxonomies` | prints `imported 2 rows: 2 new, 0 added to existing`; `list --status drafted` last line `2 candidates` | holdout |
| AC-10 | candidate `Water` status `candidate`; a taxonomy named `water` | `import --from-taxonomies` | `list --status drafted` shows the `Water` candidate's line ending `-> <id of the water taxonomy>` | holdout |
| AC-11 | no periods in the topic store | `import --from-radar` | exit 1, prints `no radar` | holdout |
| AC-12 | candidates `b` (candidate), `A` (drafted), `c` (candidate) | `list --status candidate` | 3 lines: `b`'s, `c`'s, then `2 candidates` | holdout |
| AC-13 | empty catalog | `import --seed` | `list` last line `<n> candidates` with n >= 150 | holdout |
| AC-14 | the seed file | read it | each of `UN SDGs`, `EU Taxonomy`, `IEA Clean Energy Technology Guide`, `Thematic indices` is the `source` of at least 10 rows; every `source_url` starts `https://` | holdout |
| AC-15 | seed imported | `import --seed` again | prints `imported <r> rows: 0 new, <r> added to existing`, r = data rows of the file | holdout |
| AC-16 | candidates A, B, C; `model/CatalogMergeSuggestions.json` = `{"output": {"pairs": [{"a": B, "b": A, "reason": "same"}, {"a": A, "b": "tc_000000000000", "reason": "x"}]}}` | `suggest-merges` | prints exactly `merge? <A> "<name A>" + <B> "<name B>": same` (A's id sorts first) then `1 suggestions`; `list` output unchanged | holdout |
| AC-17 | candidate A (2 sources), candidate B (1 other source) | `merge A B` | prints `merged B into A`; `list` shows A with `(3 sources)` and B with status `merged` | holdout |
| AC-18 | B merged into A | import a row named like B with a new source | prints `imported 1 rows: 0 new, 1 added to existing`; A's line shows one more source than before; B's line is unchanged | holdout |
| AC-19 | candidate A | `merge A A` | exit 1, prints `same candidate` | holdout |
| AC-20 | candidate A, drafted D | `merge A D` | exit 1, prints `cannot merge a drafted candidate` | holdout |
| AC-21 | candidate A | `merge A tc_000000000000` | exit 1, prints `unknown candidate tc_000000000000` | holdout |
| AC-22 | 3 candidates; `model/_AnchoredActivityDraftList.json` gives 2 activities | `draft --limit 2` | lines `drafted <id> -> <tax_id> (2 activities)` for the first two in list order, then `drafted 2, failed 0, left 1` | holdout |
| AC-23 | after AC-22 | `arp taxonomy show <tax_id>` | status `draft`, derivation method `industry_anchored`, source notes start `From theme catalog <candidate_id>` | holdout |
| AC-24 | after AC-22 | `draft` again | prints one `drafted` line for the third candidate, then `drafted 1, failed 0, left 0` | holdout |
| AC-25 | 3 candidates; the stand-in list is [2 activities, `{"error": "boom"}`, 2 activities] | `draft --limit 3` | exit 0; lines `drafted <id1> …`, `failed <id2>: boom`, `drafted <id3> …`, `drafted 2, failed 1, left 0`; `list --status failed` shows id2 | holdout |
| AC-26 | after AC-25, stand-in gives 2 activities | `draft` | prints only `drafted 0, failed 0, left 0` | holdout |
| AC-27 | `init_graph` patched to raise after the taxonomy was created | `draft --limit 1` | record status `failed`, `taxonomy_id` = the created taxonomy's id | unit |
| AC-28 | no value chain configured, `industry_anchored` | `draft --limit 1` | every activity's `core_sectors` entry is a `sector` value of `arp/research/indirect_exposure/sample_data/nodes.csv` | unit |
| AC-29 | `model/_ActivityDraftList.json` gives 2 activities | `draft --limit 1 --method llm_draft`, then `taxonomy show` | derivation method `llm_draft` | holdout |
| AC-30 | one taxonomy whose activities' `core_sectors` are two sectors S1, S2 of the CSV | `gaps` | no line starts with S1 or S2; last line `covered 2 of <t> sectors`, t = distinct sectors in `exiobase_nace.csv` | holdout |
| AC-31 | empty taxonomy store | `gaps` | t + 1 lines; last `covered 0 of <t> sectors`; first is the alphabetically first sector followed by `  NACE ` and its sorted NACE 2 codes | holdout |
| AC-32 | taxonomy v1 covering S1, v2 of it covering only S2 | `gaps` | a line starts with S1; none with S2 | holdout |
| AC-33 | catalog from AC-12 | `GET /api/theme-catalog?status=candidate` as any logged-in user | 200; `candidates` names are `b`, `c` in that order | holdout |
| AC-34 | not logged in | `GET /api/theme-catalog` | 401 | holdout |
| AC-35 | store as AC-30 | `GET /api/theme-catalog/gaps` | 200; `covered` 2; `total` t; no `uncovered` entry has sector S1 or S2 | holdout |
| AC-36 | demo data plus `import --seed` | open `#/taxonomy/catalog` | the table has one row per candidate of `list`, each with name, status and source count | evaluator |
| AC-37 | same plus 2 drafted candidates | choose status filter `drafted` | 2 rows remain | evaluator |
| AC-38 | any catalog state, no `draft` run | `arp taxonomy list` | same output as before the imports | holdout |
| AC-39 | demo data | open `#/taxonomy` | the library list renders as before; the catalog is not on it | evaluator |
| AC-40 | candidate `Hydrogen` Wikidata `Q11410`; candidate `H2` Wikidata `Q1` | import row `Hydrogen`, Wikidata `Q1` | prints `imported 1 rows: 0 new, 1 added to existing`; `H2`'s line shows `(2 sources)` (Wikidata match wins) | holdout |
| AC-41 | candidate `Water` Wikidata `Q283` | import row `water`, Wikidata `Q999` | prints `imported 1 rows: 1 new, 0 added to existing` | holdout |
| AC-42 | taxonomies `Water` then `water` in `list_all()` order, empty catalog | `import --from-taxonomies` | prints `imported 2 rows: 1 new, 1 added to existing`; the candidate's `list` line ends `-> <id of the first taxonomy>` | holdout |
| AC-43 | empty catalog; CSV header `name,source` | `import` | exit 1, prints `bad header` | holdout |
| AC-44 | header-only CSV | `import` | exit 0, prints `imported 0 rows: 0 new, 0 added to existing` | holdout |
| AC-45 | B merged into A | `merge C B` / `merge B C` | first: exit 1 `already merged`; second: exit 1 `cannot merge into a merged candidate` | holdout |
| AC-46 | any catalog | `draft --limit 51` | exit 1, prints `limit must be 1..50` | holdout |
| AC-47 | failed candidate from AC-25, stand-in gives 2 activities | `draft --retry-failed` | prints `drafted <id2> -> <tax_id> (2 activities)` then `drafted 1, failed 0, left 0` | holdout |
| AC-48 | stand-in list [`{"error": "<400 x characters>"}`] | `draft --limit 1` | the failed line's text after `: ` is exactly 300 characters | holdout |
| AC-49 | any catalog | `GET /api/theme-catalog?status=bogus` | 422 | holdout |
| AC-50 | 2 drafted candidates | click the link of a drafted row in `#/taxonomy/catalog` | the URL is `#/taxonomy/open/<taxonomy_id>` and that taxonomy's row is expanded in the library | evaluator |
| AC-51 | store as AC-30 | open `#/taxonomy/catalog`, scroll below the table | `total − covered` entries, each a sector with its NACE codes, then the line `<c> of <t> sectors covered` with the API's numbers | evaluator |
| AC-52 | after AC-22 | `GET /api/theme-graph/<tax_id>/1` | 200; 1 node of kind `Theme` with status `approved`; 2 nodes of kind `BusinessActivity` with status `proposed` | holdout |
| AC-53 | stand-in gives 2 activities, kind keep | `arp taxonomy create X --method industry_anchored --use-sample-io` | prints `Created taxonomy <id> v1 (industry_anchored) with 2 activities.` then a line starting `Anchored against `, as on `main` | holdout |
| AC-54 | failed record with `taxonomy_id` T (AC-27 state), `init_graph` no longer raising | `draft --retry-failed` | no new taxonomy is created; record status `drafted`, `taxonomy_id` still T; T's graph exists | unit |
| AC-56 | failed record with `taxonomy_id` T whose graph already exists | `draft --retry-failed` | prints `drafted <id> -> T (<k> activities)`; record status `drafted`, `error` empty | unit |
| AC-55 | candidates A, B; stand-in pairs `(A, B, "x")` and `(B, A, "y")` | `suggest-merges` | prints one `merge?` line ending `: x`, then `1 suggestions` | holdout |

Must not change: `arp taxonomy create` (AC-53), `arp taxonomy list` (AC-38) and the Taxonomy Library list (AC-39).
