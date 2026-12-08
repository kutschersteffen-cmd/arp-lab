# Schema Workbench: one place to create, check and release extraction schemas

Status: Approved, 2026-12-06 (owner tap 12:09 UTC on head 0ee578b; spec-critic rounds 1–3 resolved).
Slug: `schema-workbench`
Risk: every slice `risk:normal` (no table, no Alembic revision; slice 2 writes registry rows through a CLI, not a migration).
Size: L as a feature, six slices of size S or M. Slices 1 and 2 are specified in full below; slices 3 to 6 are sketches
whose rows come in amendments before each is built, as in spec `company-data-model`.
Basis: the owner's decisions of 2026-12-06 in the thread "Entwirf zentrale Schema Workbench": proposal doc
https://claude.ai/artifact/NfBxtjgrEnsT9XJF7EAce5, mockup https://claude.ai/artifact/G5pFtHhPUL48QNP3kq5Rx8.
Builds on spec `central-evidence-pipeline` (stored document index, `find_evidence`), whose slice 4 waits for slice 1 here.

## In two sentences

Every extraction schema that Argus and R&D Lab use, the six bundled presets and a mirror of the Transition rule book
included, lives in the one versioned register (`data_schemas`, `field_definitions`) and is released there. A new page
"Definitions" (sidebar group DATA, tab Extraction) lets an analyst start a version, edit its fields, run a trial on a
proposed sample of 10 companies and read a per-field check report, and lets an approver release it.

## Decisions (owner, 2026-12-06)

1. **Scope.** The workbench creates and verifies extraction schemas for Argus and R&D Lab; the Transition presets and
   the rule book count as extraction (09:24 Berlin). Provider imports, auto-created fields, agent semantics and ratings
   are not in this spec.
2. **All presets in a schema.** "Grundsätzlich müssen alle Presets in ein schema, inklusive transition etc." (09:17):
   the six bundled presets and the rule book are registered and released (slice 2).
3. **Area.** One sidebar entry "Definitions" in group DATA with tabs Extraction, Semantics, Vendor fields, Ratings,
   Skills (09:49). This spec builds the Extraction tab only; the other tabs get their own specs.
4. **The six open questions**, all adopted as recommended ("Alle übernehmen", 11:47 UTC):
   - the Codex branch `codex/schema-workbench` (commit `7301904`) is merged now as slice 1, after rebase, review and
     holdouts;
   - ARP proposes the trial sample of 10 companies, mixed by sector and document type; the analyst can change it;
   - release needs a check report, then the approver decides; a threshold only warns, it never blocks;
   - only role `approver` releases (as today); analysts save drafts and start trial runs;
   - a value confirmed by a second reviewer in a regular run becomes a reference case of its field version on its own;
   - the page is the entry "Definitions" in sidebar group DATA, reachable from Argus and R&D Lab.

Defaults taken in this spec (the owner may change them at approval):

5. **The rule book stays the source of truth.** `rule_book.json` keeps its own signing (`sign_rule_book`). The register
   holds a read-only mirror, schema `sch_transition_rulebook`, refreshed by slice 2's command. `field_for` is not
   changed and does not read the register. Editing rule-book facts in the workbench is out of scope; a later spec may
   make the register the source.
6. **Mirror grain.** One mirror field per measured fact occurrence (a fact with a `type`, per criterion): 96 at rule
   book v3. Computed facts (with `formula`) are left out. Field id `tb_<criterion code, lower case, "-" as "_">_<fact
   id>`, for example `tb_pwr_t1_re_lcoe`, in rule-book criterion order, then fact order within each criterion. A
   mirror field is first registered at the rule book's `version`. Later it keeps its version while its content is
   unchanged; when its content changes (a signed fact, an edit of `fact_keywords.json`, a `field_for` code change), it
   gets `max(rule book version, its last version + 1)`. So keyword edits need no new signature.
7. **Who releases built-ins.** The command releases with `released_by = "system:builtin"`; no approver tap is needed for
   code-shipped schemas.
8. **Built-ins and analyst drafts.** The command compares what the code builds with the latest *released* version.
   Equal: the schema is `unchanged`, and a newer analyst draft stays as it is. Different (or never released): the code
   build is saved as a new version and released; an analyst draft stays in the register as an older version. A preset
   code change that alters a released field without a higher field version stops the command (see AC-31).
9. **Theme runs with the funnel off keep today's evidence keywords.** The Codex branch passes the schema's funnel
   query to every activity; with the funnel off, `match_graph` would then pick evidence by the funnel keywords instead
   of the activity's seed keywords. Slice 1 uses the schema's query only where the funnel is on.

## Why

On `origin/main` `5cfa769`:

- `SchemaRegistry.release` checks nothing: an approver can release a version no run has ever tried. There is no per-field
  report, no comparison with the previous version and no reference case per field version.
- The six presets build their fields as `draft` and `install_preset` saves them unreleased, so a non-trial run of a
  preset is refused until someone releases it by hand. The rule book's 96 measured fact occurrences are not in the
  register at all; their fields are built at run time by `field_for`.
- Two editors exist (Argus schema step, taxonomy schema line) and neither can save safely when someone else saved in
  between: the last save silently wins.
- The Codex branch `codex/schema-workbench` fixes the last point and adds pinned schema versions for Argus and theme
  runs, but it is 110 commits behind `main` and has no PR.

## Goals

- G1: a schema editor that opened version n cannot overwrite a newer version m by accident (slice 1).
- G2: an Argus run and a theme run can name an exact released schema version, even when a newer draft exists (slice 1).
- G3: every bundled preset and the rule book are released schemas in the register after one command (slice 2).
- G4: one page lists every extraction schema by workspace, starts a version from four routes and edits fields (slice 3).
- G5: a trial run on a proposed sample produces a per-field check report, and the approver releases from it (slices 4, 5).
- G6: R&D Lab analysts see how many indexed chunks a field's search terms hit before a run (slice 6).

## Non-goals

- Semantics, vendor fields, ratings and agent skills tabs (own specs; mockup page 2 shows Semantics).
- Making the register the source of the rule book (decision 5).
- New tables or Alembic revisions. If slice 4 or 5 needs one, its amendment takes the next free revision number from the
  architecture thread.

## Slice 1: merge the Codex branch (risk:normal)

Rebase `codex/schema-workbench` (`7301904`) onto `main`, resolve conflicts, keep its behaviour, regenerate the API
contract. What it brings:

- `POST /api/extraction/schemas?base_version=n` (n ≥ 1): saves only when the latest version is still n. Otherwise
  409 (`SchemaVersionConflict`), unless the body's content equals the latest version, which is then returned unchanged
  (200). Without `base_version` the save works as today.
- `SchemaRef {schema_id, version}`: `POST /api/extraction/start` (profile `custom`) and `POST /api/extraction/runs`
  accept `schema_ref` instead of `datapoint_schema`; the run uses that stored version as its snapshot and registers no
  new version.
- Argus flows: `schema_choice.pinned = true` starts the chosen version by reference, even when a newer version exists.
- `SchemaRegistry.latest_released(schema_id)`; `GET /api/taxonomies/{id}/versions/{v}/schema?released=true`.
- Theme runs accept `schema_version` (exact released revision); with the funnel on, the funnel takes its search terms
  and field names from that version's activity fields (`schema_fields_for_activity`); with the funnel off, nothing
  changes (decision 9).
- `route_documents`: a routing with sections but no document types keeps every document for the section filter.
- Frontend: the taxonomy schema line gets a "Schema Workbench" toggle that opens a small workbench (field picker,
  "Edit fields", "Save new draft version", "Try in Argus" / "Use in Argus", "Release schema" for approvers); "Use in
  Argus" opens a new Argus extraction at step 1 with that schema version pinned.

Slice 1 changes `arp/extraction`, so CI runs the golden set.

## Slice 2: built-in schemas in the register (risk:normal)

- New command `arp extract presets install-builtins`, in `arp/cli/extraction.py` (an entrypoint, so it may import
  both domains). For each bundled preset in `PRESETS` order, then the rule-book mirror: compare the code build with the
  schema's latest *released* version (content as `_content` in `arp/db/fields.py` defines it). Equal: print
  `<schema_id> v<n> unchanged` (n = that released version). Different or never released: `save`, then
  `release(..., released_by="system:builtin")` the saved version, and print `<schema_id> v<n> released`.
- The mirror `sch_transition_rulebook` (name `Transition rule book`, description `Read-only mirror of rule_book.json
  v<version>`) is built by a new pure function in `arp/transition_barrier/register_mirror.py` from `rule_book.json`,
  `fact_keywords.json` and the latest released mirror (or none), passed in as an argument (decision 6); it and the constant `RULEBOOK_SCHEMA_ID = "sch_transition_rulebook"` are
  re-exported from `arp.domains.transition.public`, which the CLI and the API routers import. Each field:
  `name` = fact label, `description` = `<label> (<criterion code>)`, `data_type` and `unit` and `allowed_values` from the
  fact, `seed_keywords` = `seed_keywords(fact, code)`, `extraction_instructions` = what `field_for` builds for that
  occurrence without the sentence that starts `The current year is`. `version`: a field not in the released mirror
  gets the rule book version; a field whose content (everything but `status`, `version`, `effective_from`) equals its
  released version keeps that version; any other field gets `max(rule book version, released field version + 1)`.
- The command processes the schemas in order and stops at the first error: the error goes to stderr, the exit code is
  1, the schemas before it keep their result.
- The mirror is read-only for users: `POST /api/extraction/schemas`, and `POST /api/extraction/start` or
  `POST /api/extraction/runs` with a `datapoint_schema` whose `schema_id` is `sch_transition_rulebook`, changed or
  not, answer 409 `The rule book schema is read-only; change rule_book.json and sign it.` Starting it by `schema_ref`
  is allowed. An Argus flow that chooses the mirror always starts it by `schema_ref`, pinned or not: the Argus router
  decides by-reference (pinned, or `schema_id == RULEBOOK_SCHEMA_ID`) and passes that to `start_request`; `arp.argus`
  does not import the transition facade.
- `scripts/demo_pack.py import` runs the command after its table-count checks, so a fresh demo database has the
  built-ins released. It prints `ok builtins: 7 schemas` or `FAIL builtins: <last stderr line>`, and a failure makes
  the import exit 1.

## Slice 3 (sketch): page "Definitions", tab Extraction

Sidebar entry "Definitions" in group DATA for every workspace; route `#/definitions/extraction`. Left: schemas grouped by
workspace (Argus, R&D Lab, Transition) with version and state (released, draft, report pending). Middle: the selected
version with the five-step chain (start version, edit, verify, release, in use) and its fields; a field opens an editor
(meaning, type and unit, instruction, search terms, where to look, checks, meaning for agents read-only). Start routes:
from text (`draft_schema` + `suggest_rules`), from a ratified taxonomy (`build_taxonomy_schema`), from a preset, copy a
version. Saves send `base_version`. A diff view shows field changes against the previous version. The Argus schema step
and the taxonomy schema line link here instead of editing on their own (one editor). Layout per the mockup.

## Slice 4 (sketch): trial run and check report

"Run trial" on a draft version: ARP proposes 10 companies (mixed by sector and document type, from companies with
stored documents), the analyst may change the list, the run starts as `trial` by `schema_ref`. When it ends, a check
report per field: found, cited (with page), rule broken, uncertain, each out of the sample, plus the same numbers for the
previous released version when it ran on the same documents. Threshold warning (never blocking): a field with fewer than
5 values found or under 80 % of found values cited.

## Slice 5 (sketch): reference cases, comparison, release from the report

A value confirmed by a second reviewer in a regular run becomes a reference case of its field version on its own;
analysts may add more. The report shows, per field, how many reference cases the draft and the released version match,
with the differences listed. "Release" sits under the report and is offered to approvers only; it lists the warnings
first. Release keeps working without a report through the API (as today) but the page always shows the report state.

## Slice 6 (sketch): search-term preview for R&D Lab

In the field editor, "Preview hits" counts the indexed chunks (`document_chunks`) that a field's search terms match in
the stored document index, for the theme's universe or a chosen company list, with three sample passages. Needs evidence
slices 2 and 3 on `main`.

## Order

1 → 2 → 3 → 4 → 5; 6 after 3 and after evidence slice 3. Slice 1 also unblocks evidence slice 4.

## Acceptance

Rows for slices 1 and 2. Slices 3 to 6 add rows in amendments. "Given" assumes the app as
`backend/scripts/e2e_stack.sh up` starts it (Postgres with `arp db upgrade` applied, model stand-ins via
`ARP_STANDINS_DIR`, no model key) and an empty register unless stated. "One company" is a company with one stored
document; requests that start runs send it in `companies`. Run parameters are read with `GET /api/runs/{run_id}`
(`params`).

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | Schema `S` saved once (latest v1) | an analyst posts `S` with a changed name to `POST /api/extraction/schemas?base_version=1` | 200, body `version` = 2; the register has versions 1 and 2 of `S` | holdout |
| AC-2 | AC-1 done (latest v2) | the analyst posts the same body again with `?base_version=1` | 200, body `version` = 2; no version 3 exists | holdout |
| AC-3 | AC-1 done (latest v2, name `N2`) | the analyst posts `S` with another changed name with `?base_version=1` | 409, `detail` = `N2 now has version 2. Reload before saving.`; no version 3 exists | holdout |
| AC-4 | No schema with id `X` | an analyst posts a schema with id `X` and `?base_version=1` | 409, `detail` = `This schema was removed. Reload the workbench.`; no row for `X` | holdout |
| AC-5 | Schema `S` latest v1 | an analyst posts `S` with `?base_version=0` | 422; latest is still v1 | holdout |
| AC-6 | Schema `S` latest v1 | an analyst posts `S` with a changed name and no `base_version` | 200, `version` = 2 (save works as before slice 1) | holdout |
| AC-7 | `S` v1 released, v2 a newer draft | `POST /api/extraction/start` with `profile` `custom`, `schema_ref` `{S, 1}`, one company, `trial` false | 200; the run's `params.schema_version` = `S:v1` and `params.trial` = false; the register's latest `S` is still v2 | holdout |
| AC-8 | `S` v1 released | `POST /api/extraction/start` with `profile` `custom`, one company, both `datapoint_schema` and `schema_ref` | 400, `detail` = `Provide one of datapoint_schema or schema_ref.`; no run created | holdout |
| AC-9 | — | `POST /api/extraction/start` with `profile` `custom`, one company, neither `datapoint_schema` nor `schema_ref` | 400, `detail` = ``The custom profile needs `datapoint_schema`.`` | holdout |
| AC-10 | `S` has versions 1 and 2 only | `POST /api/extraction/start` with `profile` `custom`, one company, `schema_ref` `{S, 7}` | 404, `detail` = `Schema version not found.` | holdout |
| AC-11 | `S` v1 saved, never released | `POST /api/extraction/start` with `profile` `custom`, one company, `schema_ref` `{S, 1}`, `trial` false | 400, `detail` starts with `Schema S v1 is not released` and ends with `. Release it, or start a trial run.`; no run created | holdout |
| AC-12 | `S` v1 saved, never released | same as AC-11 with `trial` true | 200; the run's manifest params have `trial` true and `schema_version` = `S:v1` | holdout |
| AC-13 | — | `POST /api/extraction/start` with `profile` `transition_plan`, one company and a `schema_ref` | 400, `detail` = `schema_ref is for the custom profile.` | holdout |
| AC-14 | An Argus flow whose `schema_choice` is `{kind: schema, schema_id: S, pinned: true}` without `version` | `POST /api/argus/flows/{id}/start` | 400, `detail` = `A pinned selection needs a schema ID and version.` | holdout |
| AC-15 | `S` v1 released, v2 a newer draft; an Argus flow with one company and one kept file in step 2, `schema_choice` `{kind: schema, schema_id: S, version: 1, pinned: true}` | `POST /api/argus/flows/{id}/start` | 200; the started run's `params.schema_version` = `S:v1` and `params.trial` = false; the register's latest `S` is still v2 | holdout |
| AC-16 | as AC-15 but `pinned` false | `POST /api/argus/flows/{id}/start` | 400, `detail` = `Pick the newest version of <name of S v1>.` (unchanged) | holdout |
| AC-17 | Ratified taxonomy `T` v1 with schema `sch_T_v1` versions 1 (released) and 2 (draft) | `GET /api/taxonomies/T/versions/1/schema?released=true`, then the same without `released` | first body `version` = 1, second body `version` = 2 | holdout |
| AC-18 | Ratified taxonomy `T` v1 whose schema has no released version | `GET /api/taxonomies/T/versions/1/schema?released=true` | 404, `detail` = `No schema for T v1` | holdout |
| AC-19 | As AC-17 | `POST /api/themes/runs` with `taxonomy_id` T, `taxonomy_version` 1, `schema_version` 2, one company | 409, `detail` = `Schema sch_T_v1 v2 is not released; release it first.` | holdout |
| AC-20 | As AC-17 | `POST /api/themes/runs` with `taxonomy_id` T, `taxonomy_version` 1, `schema_version` 1, one company | 200; the run's `params.extraction_schema_version` = 1 | holdout |
| AC-21 | `sch_T_v1` v1's first activity field has seed keyword `line-current sales`, v2's has `new draft keyword` instead | `funnel_query(theme, activity, <sch_T_v1 v1>)` | its `keywords` contain `line-current sales` and not `new draft keyword` | unit |
| AC-22 | A field whose `document_routing` has `sections` `["business"]`, empty `doc_types`, `fallback` false; documents of types 10-K and sustainability report | `route_documents(field, docs)` | returns both documents, in input order | unit |
| AC-23 | A field whose routing has `doc_types` `[annual_report_10k]`, `fallback` false; one document of another type | `route_documents(field, docs)` | returns `[]` (unchanged) | unit |
| AC-24 | Role `analyst` | `POST /api/extraction/schemas/S/versions/1/release` | 403; `S` v1 stays unreleased (unchanged: only approvers release) | holdout |
| AC-25 | A ratified taxonomy with a generated schema (v1), user role `approver`, app running | in the taxonomy library open the version, click "Schema Workbench", then "Edit fields", change one field's search terms, click "Save new draft version" | the workbench header reads `<schema name> · schema v2 · draft` | evaluator |
| AC-26 | AC-25's draft released by the approver | click "Use in Argus" | a new Argus extraction opens at step 1 with schema `<id>` v2 chosen; after adding one company with a kept file and pressing Start, the run's `params.schema_version` = `<id>:v2` and `params.trial` = false | evaluator |
| AC-27 | Empty register | `arp extract presets install-builtins` | exit 0; stdout is exactly 7 lines, `<id> v1 released` for `sch_green_lowcarbon`, `sch_eu_taxonomy`, `transition_plan_indicators`, `sch_transition_capex`, `sch_transition_plan_actions`, `sch_transition_delivery_kpis`, `sch_transition_rulebook`, in that order | holdout |
| AC-28 | AC-27 done | each of the 7 schemas is read with `GET /api/extraction/schemas/{id}` | `version` 1, `release_flag` true, `released_by` `system:builtin`, every field `status` `released` | holdout |
| AC-29 | AC-27 done | `arp extract presets install-builtins` again | exit 0; stdout is 7 lines `<id> v1 unchanged` in the same order; no version 2 of any of them | holdout |
| AC-30 | `sch_green_lowcarbon` v1 saved unreleased (old `arp extract presets install`) | `arp extract presets install-builtins` | its line is `sch_green_lowcarbon v1 released`; no version 2 | holdout |
| AC-31 | AC-27 done; then an SQL update of `data_schemas.body` of `sch_eu_taxonomy` v1 changes one field's `description` (`field_definitions` untouched) | `arp extract presets install-builtins` | exit 1; stdout is exactly 1 line, `sch_green_lowcarbon v1 unchanged`; stderr contains `is released at v2; changing it needs version > 2.`; no version 2 of `sch_eu_taxonomy` | holdout |
| AC-32 | AC-27 done, `rule_book.json` v3 | read `sch_transition_rulebook` v1 | 96 fields, in rule-book criterion order then fact order; ids `tb_<code lower, "-"→"_">_<fact id>`; no field for a fact with a `formula`; field `tb_pwr_t1_re_lcoe` has name `Renewable LCOE`, description `Renewable LCOE (PWR-T1)`, `data_type` `number`, unit `USD/MWh`, `version` 3 | holdout |
| AC-33 | AC-27 done | read field `tb_pwr_t1_re_lcoe` of `sch_transition_rulebook` v1 | `extraction_instructions` = `field_for`'s instructions for that occurrence without the sentence starting `The current year is` (for v3: the fact definition, then `Give unit_text in the source's own unit, written like USD/MWh; code converts CNY, EUR (for example CNY/MWh, EUR/MWh).`, then `Give the as-of date of the value in period_text when the source states one.`); `seed_keywords` = `seed_keywords(fact, "PWR-T1")` | holdout |
| AC-34 | AC-27 done; then a copy of `arp/transition_barrier/data` with the definition of `re_lcoe` changed, signed with `sign_rule_book` to v4, and `ARP_TRANSITION_BARRIER_DATA_DIR` pointing at it | `arp extract presets install-builtins` | the rule-book line is `sch_transition_rulebook v2 released`; in v2 `tb_pwr_t1_re_lcoe` has `version` 4 and every unchanged field keeps `version` 3; description `Read-only mirror of rule_book.json v4` | holdout |
| AC-35 | AC-27 done | an analyst posts the stored `sch_transition_rulebook` v1 body with a changed name to `POST /api/extraction/schemas` | 409, `detail` = `The rule book schema is read-only; change rule_book.json and sign it.`; no version 2 | holdout |
| AC-36 | AC-27 done | `POST /api/extraction/start` with `profile` `transition_plan`, one company, `trial` false | 200 (the installed preset is released, so the run is not refused) | holdout |
| AC-37 | Any `rule_book.json` fact occurrence and cell | `field_for(fact, cell, conversions)` | returns the same `FieldDefinition` as on `main` `5cfa769` (unchanged) | unit |
| AC-38 | A demo pack exported from a database without built-ins | `python scripts/demo_pack.py import <pack>` into a new empty database | exit 0; its output contains the line `ok builtins: 7 schemas` after the table-count lines | unit |
| AC-39 | `S` v1 released, v2 a newer draft | `POST /api/extraction/runs` with `schema_ref` `{S, 1}` and one company | 200; the run's `params.schema_version` = `S:v1`; the register's latest `S` is still v2 | holdout |
| AC-40 | As AC-17 | `POST /api/themes/runs` with `taxonomy_id` T, `taxonomy_version` 1, no `schema_version`, one company | 409, `detail` = `Schema sch_T_v1 is not released; release it first.` (unchanged) | holdout |
| AC-41 | A theme run with the funnel off on a released schema version | an activity is matched | the evidence search uses `activity.seed_keywords`, as on `main` `5cfa769` (unchanged) | unit |
| AC-42 | As AC-25 | after "Save new draft version" | the button "Release schema" is shown | evaluator |
| AC-43 | As AC-25 with user role `analyst` | after "Save new draft version" | no "Release schema" button is shown | evaluator |
| AC-44 | AC-27 done; `sch_green_lowcarbon` v2 saved by an analyst with one field name changed (field version raised) | `arp extract presets install-builtins` | the green line is `sch_green_lowcarbon v1 unchanged`; the latest `sch_green_lowcarbon` is still v2, unreleased | holdout |
| AC-45 | AC-27 done | `POST /api/extraction/start` with `profile` `custom`, one company and a `datapoint_schema` equal to the stored `sch_transition_rulebook` v1 body | 409, `detail` = `The rule book schema is read-only; change rule_book.json and sign it.`; no run created | holdout |
| AC-46 | AC-27 done; a data-dir copy as in AC-34, but rule book still v3 and `fact_keywords.json` gains one keyword for `re_lcoe` under `PWR-T1` | `arp extract presets install-builtins` | rule-book line `sch_transition_rulebook v2 released`; `tb_pwr_t1_re_lcoe` has `version` 4 and the new keyword; every other field keeps `version` 3 | holdout |
| AC-47 | AC-27 done; an Argus flow with one company and one kept file, `schema_choice` `{kind: schema, schema_id: sch_transition_rulebook, version: 1, pinned: false}` | `POST /api/argus/flows/{id}/start` | 200; the started run's `params.schema_version` = `sch_transition_rulebook:v1` and `params.trial` = false | holdout |

Must not change: save without `base_version` (AC-6), the not-released refusal (AC-11), the Argus newest-version rule for
unpinned choices (AC-16), routing with document types (AC-23), approver-only release (AC-24), `field_for` (AC-37), the
theme-run gate without `schema_version` (AC-40), evidence keywords with the funnel off (AC-41).

Earlier rows superseded: none. The Holdout rows of specs that start Argus or theme runs with `datapoint_schema` stay
valid: `datapoint_schema` still works.
