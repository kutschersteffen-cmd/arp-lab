# StewardIQ slices 10a + 10b: FIR VOICE Reporting, Layer A ledger and Layer B narrative

Date: 2026-11-29
Slug: stewardiq-reporting-design
Parent: [`2026-11-28-stewardiq-slicing-design.md`](2026-11-28-stewardiq-slicing-design.md) (slices 10a and 10b of 13)
Risk: this spec PR is `risk:low` (one docs file). The build PR it describes is `risk:normal`, as the parent's
Slices table gives for 10a and 10b.

Status: **approved by the owner on 2026-11-29** (button, on head `9b8dc3f`). spec-critic: two rounds, all findings fixed.

## Summary

Stewardship analysts report engagement outcomes in two layers. **Layer A** is the ledger: one row per
(engagement, objective), read straight from slice 1's views `v_voice_layer_a_external` (50 columns, held
level-3+ scores masked) and `v_voice_layer_a_internal_audit` (51 columns, nothing masked). This slice serves it as
JSON, CSV and PDF. **Layer B** is the narrative built from the external ledger: an analyst generates a Markdown
draft for one of four frameworks, edits it, saves it as a report run, and an approver who is not its author
ratifies it once the E8 style check finds no flagged phrase. Only ratified runs export (Markdown, PDF, PPTX).
A new "Reporting" tab in the StewardIQ workspace shows both layers, and a CLI command seeds six demo engagements
so the ledger is not empty in a demo.

The parent spec lists 10a and 10b as two PRs. They ship as **one build PR** because 10b reads only 10a's code and
the page shows both; the PR carries `Spec: stewardiq-reporting-design`.

Source: PR #63 (`feat/stewardiq-consolidated`, `d179f8d`): `api/routers/stewardship_reporting.py` (Layer A and B
routes), `stewardship/voice_reporting.py` (narrative, E8 rules, PDF/PPTX), `pages/steward/StewardshipReporting.tsx`.
Copied and cut down as the Decisions say; #63's 52/53-column counts are 50/51 on `main` because slice 1 dropped
`coverage_tier` and `current_escalation_step`.

## Why

- Slice 1 (`0004_stewardiq_voice`) created the views and `stw_report_runs`, but nothing on `main` reads them.
  FIR VOICE reporting is the reason those tables exist.
- The demo on 2026-12-01 shows StewardIQ; the reporting screen with masking and four-eyes ratification is the
  part that explains the data model.

## Goals

- G1: Layer A as JSON, CSV and PDF for both audiences, internal audit only for analyst and above (AC-1 to AC-12,
  AC-58).
- G2: Layer B narrative: generate for four frameworks with toggles, from the external view only, with
  anonymisation (AC-13 to AC-21, AC-57, AC-59).
- G3: Layer B report runs: save a draft, ratify with four-eyes and the E8 gate, export only ratified runs
  (AC-22 to AC-35, AC-53, AC-56).
- G4: A Reporting tab in the StewardIQ workspace for both layers (AC-36 to AC-43, AC-54, AC-55).
- G5: Demo data for the ledger through one idempotent CLI command (AC-44 to AC-46).
- G6: Everything else stays as it is: parent guard rows, existing stewardship routes, no new migration
  (AC-47 to AC-52).

Anti-goals: client or mandate filters (an unknown query parameter is ignored) (Client Overlay is slice 9); the escalation section, `coverage_tier` or any
tier field (removed in v2); a peer-benchmark section; editing a saved run in place; ORM classes for the `0004`
tables; a new Alembic revision; an LLM anywhere in this slice; inline four-eyes validation of evidence rows from
the ledger (Selection Workbench, slice 6).

## Decisions

**D1. Placement.** Logic goes in `backend/arp/domains/stewardiq/reporting/` (`layer_a.py`, `layer_b.py`,
`runs.py`, `render.py`, `voice_demo.py`); what the router needs is re-exported from
`arp/domains/stewardiq/public.py`. Routes go into the existing `backend/arp/api/routers/stewardship_reporting.py`
(mounted under `/api/stewardship` with the router-level `authorize` dependency: viewer may `GET`, analyst may
`POST`). The CLI command goes into `backend/arp/cli/stewardship.py`. Frontend code goes under
`frontend/src/features/stewardiq/reporting/`. All SQL against the `0004` tables and views is `sqlalchemy.text()`
(slice 1 rule: no ORM classes for them).

**D2. Layer A rows.** `SELECT * FROM <view> ORDER BY case_id, objective_id`. Cells are serialised as: `date` and
`datetime` to ISO 8601 strings, `Decimal` to `float`, arrays to lists of strings, everything else unchanged,
`NULL` to `null`. The column list is the view's own, in its order. "Held" rows are those whose
`reporting_gate_status` is one of `HELD - PENDING VALIDATION`, `HELD - ROLE CAP EXCEEDED`, `REVISION REQUESTED`. `masked_l3_count` counts held rows in either audience (for `internal_audit` it is the
number of rows the external view masks).

**D3. Layer A PDF.** A self-made PDF 1.4 (no new dependency), Helvetica, uncompressed content streams with each line written as a PDF literal string
`(...) Tj` (only `\`, `(` and `)` escaped, so every line appears verbatim in the file), 50 rows per
page. Line 1 `FIR VOICE Layer A ledger (<audience>)`, line 2 `Rows: <n> | Columns: <c> | Held: <h>`, then one line
per row: `<issuer_name> | <objective_id> | level <L> | <derived_voice_category> | <reporting_gate_status>`, where
`<L>` is `MASKED` for a held row (D2), else `reportable_influence_level`, or `n/a` when that is null. Text outside Latin-1 is replaced by `?`. CSV and PDF downloads are
attachments named `voice_layer_a_<audience>.csv` and `voice_layer_a_<audience>.pdf`.

**D4. Layer B frameworks and titles.** `fir_voice` "FIR VOICE Stewardship Outcome Brief", `uksc` "UK Stewardship
Code Reporting Narrative", `srd2` "SRD II Engagement Disclosure", `sfdr` "SFDR Principal Adverse Impact
Stewardship Brief". Any other value is a 422 from request validation.

**D5. Layer B toggles** (all optional booleans): `engagement` (default true), `voting` (true), `evidence_triad`
(true), `anonymise` (false). Unknown toggle names are a 422.

**D6. Layer B Markdown**, built only from `v_voice_layer_a_external` rows (D2 order), parts joined by one blank line:

1. `# <title>` (D4).
2. `Records: <n> · Held pending validation: <h>` (`n` rows, `h` held rows per D2).
3. If `engagement`: `## Engagement objectives`, then per row
   `- <issuer_name>: <objective_description or "Engagement objective"> (<derived_voice_category>, level <reportable_influence_level or "withheld">, gate: <reporting_gate_status>).`
4. If `voting`: `## Proxy voting (SEC Form N-PX)`, then
   `Linked resolutions: <sum linked_votes_count> (<sum votes_against_mgmt> against management). Accessions: <A>.`, where `<A>` is every non-null `sec_npx_accessions` value split on `'; '`, distinct, sorted,
   joined with `, `, or `none linked` when there is none.
5. If `evidence_triad`: `## Evidence triad`, then per row
   `- <issuer_name>: outputs: <triad_investor_outputs>; outcomes: <triad_verifiable_outcomes>; confounders: <external_confounders>; rationale: <influence_rationale>.`
   For a held row all four values are `Held pending four-eyes validation`; for a row without assessment
   (`assessment_id` null) all four are `Not yet assessed`.

With no rows, part 2 reads `Records: 0 · Held pending validation: 0` and the enabled sections have their heading
and, for 3 and 5, the single line `- No reportable engagements.`

**D7. Anonymisation.** With `anonymise` true, each distinct issuer (by `company_id`, in D2 row order) gets a label
`Issuer A`, `Issuer B`, … (`Issuer 27`, `Issuer 28`, … after Z), and every case-insensitive occurrence of its
`issuer_name`, `lei` and `isin` (non-empty ones, longest first) in the Markdown is replaced by the label.

**D8. E8 style check** is the existing house check: `arp.stewardship.style.check(text, blocklist)` with the active
`phrase_blocklist` policy (the same one `POST /api/stewardship/style/check` uses). #63's extra built-in regex
rules are not ported. A text is `clean` with 0 flags, `flagged` otherwise.

**D9. Report runs** are rows in `stw_report_runs` with `report_layer = 'layer_b_narrative'`, `audience =
'external'`, `export_format = 'md'`. A draft: `status = 'draft'`, `framework`, `toggles_json` (the D5 toggles after
defaults), `anonymised`, `row_count`, `masked_l3_count` (held rows), `e8_style_status` and `e8_style_flags` from
D8, `content_sha256` (hex SHA-256 of the UTF-8 Markdown), `generated_by` (the signed-in user id, normalised by
`arp.domains.stewardiq.rbac.normalize_actor_id`), and the Markdown in `extension_metadata->>'markdown'`.
Ratifying sets `status = 'ratified'`, `ratified_by` and `approved_by` (approver id), `ratified_at` (now). `row_count`
and `masked_l3_count` are recomputed from `v_voice_layer_a_external` at save time, never taken from the request.
A saved run's Markdown never changes; a changed text is a new draft.

**D10. Ratify order of checks:** unknown id 404; already ratified 409; then
`arp.domains.stewardiq.rbac.check_approval(authors=[generated_by], approver_id=<user id>, approver_role=<role>,
action="ratifying a Layer B report")`, `ApprovalRefused` → 403 with its message; then the E8 check (D8) re-run on
the stored Markdown with today's blocklist, any flag → 422 and the row stays unchanged.

**D11. Exports** of a ratified run: `md` (`text/markdown; charset=utf-8`), `pdf` (D3's writer, title = the
Markdown's first heading, one line per Markdown line), `pptx` (python-pptx from the `reporting` extra, imported
lazily: one title slide plus one slide per `##` section). Filename `voice_layer_b_<framework>_<report_run_id>.<ext>`.

**D12. Demo seed.** `arp stewardship voice-demo-seed` takes the first 6 rows of `companies` ordered by `name, id`
(company `#` 1 to 6 below) and writes, with `source = 'voice_demo'`, per company: one `stw_companies` row
(`company_id = 'voice_demo_<#>'`, `name` = the company's name), one `stw_engagements` row (`engagement_id =
'voice_demo_<#>'`, `company_id = 'voice_demo_<#>'`, `company_uuid` = the company's `id`, `status = 'open'`), one
`stw_objectives` row (`objective_id = 'voice_demo_<#>_o1'`, `status = 'in_progress'`) and the evidence below. It
first deletes the old demo rows in FK order: `stw_evidence_assessments` and `stw_objectives` of `voice_demo`
engagements, then `stw_engagements`, then `stw_companies` with `source = 'voice_demo'`; all in one transaction, so a
second run leaves the same rows. With fewer than 6 companies it exits 1 with
`voice-demo-seed needs 6 companies in the companies table, found <n>` and writes nothing.

| # | `interaction_class` | objective `ambition_level` | objective `description` | evidence (`influence_level`, `validation_status`) | Expected gate / category (external view) |
|---|---|---|---|---|---|
| 1 | Engagement | Strategic | Set interim 2030 emissions targets covering scope 1 and 2. | 4, `Approved` | `REPORTABLE` / `Transformation` |
| 2 | Engagement | Operational | Link executive pay to the published decarbonisation milestones. | 3, `Approved` | `REPORTABLE` / `Contributory` |
| 3 | Engagement | Transparency | Disclose a board skills matrix in the annual report. | 2, `Not Required` | `REPORTABLE` / `Signal` |
| 4 | Engagement | Strategic | Publish a transition capex plan with yearly figures. | 3, `Pending Review` | `HELD - PENDING VALIDATION` / `Pending Assessment` |
| 5 | Engagement | Operational | Report water withdrawal by site for high-stress regions. | none | `IN PROGRESS - UNSCORED` / `Pending Assessment` |
| 6 | Dialogue | Transparency | Explain the approach to supply-chain human rights audits. | 1, `Not Required` | not in the external view |

All engagements keep the defaults `collaboration_mode = 'Individual'`, `coalition_role = 'N/A (Individual)'` (cap 5).
Every evidence row has `assessment_id = 'voice_demo_<#>_ev'`, `assessment_date = 2026-06-30`, `assessed_by =
'analyst.demo'`, `investor_described_outputs = 'Letters and meetings with the company (voice_demo_<#>).'`,
`verifiable_outcomes = 'Company disclosure dated 2026-03-31 (voice_demo_<#>).'`, `external_confounders = 'Sector
regulation tightened in 2025.'`, `supporting_artifact_ref = 'voice_demo_<#>_evidence'`, `influence_rationale = 'Demo
rationale for voice_demo_<#>.'`; rows 1 and 2 also `validator_name = 'approver.demo'`, `validation_date =
2026-07-15`. None of these strings contains a `style_blocklist.json` phrase. It prints
`voice demo: 6 engagements, 5 assessments`.

**D13. Page.** `STAGE_TABS` in `frontend/src/pages/steward/common.tsx` gets a third entry `{ id: "reporting", label:
"Reporting" }` (so the command palette also lists it) and `StewardWorkflow` renders the page for
`initialTab === "reporting"`, so `#/stewardship/reporting` opens it. The page has two sub-tabs, "Layer A ledger" and "Layer B narrative", styled with
the existing classes (`nav-tab`, `toolbar`, `data-table`, `muted`, `error-text`); no new colours. API calls go
through the typed client and TanStack Query; downloads use `fetch` with the bearer token and a Blob link. The E8 line re-checks the edited text through
`POST /api/stewardship/style/check`, debounced 500 ms.

**D14. Viewer test user.** `config/users.e2e.json` gains `{"token": "t_viewer1", "user_id": "viewer1", "name":
"viewer1", "role": "viewer"}`, so the e2e stack has a viewer.

## API

All under `/api/stewardship/reporting`.

| Method, path | Body / query | Response |
|---|---|---|
| `GET /layer-a` | `audience=external\|internal_audit` (default `external`) | `{audience, view, columns, column_count, row_count, masked_l3_count, excluded_dialogues_count, rows}` |
| `GET /layer-a.csv` | same | CSV, header = view columns |
| `GET /layer-a.pdf` | same | PDF (D3) |
| `POST /layer-b` | `{framework, toggles}`; `framework` defaults to `fir_voice`, `toggles` per D5 | `{framework, toggles, markdown, row_count, masked_l3_count, e8_status, e8_flags}`, writes nothing |
| `GET /layer-b/runs` | | `{runs: [...]}`: newest `created_at` first, at most 50, each `{report_run_id, framework, status, generated_by, created_at, ratified_by, ratified_at, e8_style_status, flag_count, anonymised, content_sha256}` |
| `POST /layer-b/runs` | `{framework, toggles, markdown}`; `framework` defaults to `fir_voice`, `toggles` per D5 | the run as in the list plus `markdown` and `e8_flags`; status 201 |
| `GET /layer-b/runs/{id}` | | the run plus `markdown` and `e8_flags` |
| `POST /layer-b/runs/{id}/ratify` | none | the ratified run |
| `GET /layer-b/runs/{id}/export` | `format=md\|pdf\|pptx` (default `md`) | the file (D11) |

`excluded_dialogues_count` is `SELECT count(*) FROM stw_engagements WHERE NOT voice_eligible`. `e8_flags` are the
D8 flag objects as `style.check` returns them. All JSON responses have response models, so `openapi.json` and
`schema.gen.ts` are regenerated.

## Acceptance

"Seeded DB" is the database of the stack started by `backend/scripts/e2e_stack.sh up`; that stack's `companies`
table is empty, so the test first inserts 6 rows (`INSERT INTO companies (name) VALUES ...`, distinct ASCII names
that are not substrings of each other), then runs `arp stewardship voice-demo-seed`; no other `stw_engagements`
rows exist. "Viewer", "analyst", "approver", "approver2" are the bearer tokens `t_viewer1`,
`t_analyst1`, `t_approver1`, `t_approver2` of `config/users.e2e.json` (D14). `<run>` is a
`report_run_id` returned by `POST /layer-b/runs`. Paths are relative to `/api/stewardship/reporting`.

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | Seeded DB, viewer | `GET /layer-a` | 200; `audience` `"external"`, `view` `"v_voice_layer_a_external"`, `column_count` 50, `columns` equal the view's 50 column names in order, `row_count` 5 | holdout |
| AC-2 | Seeded DB, viewer | `GET /layer-a` | `rows` ordered by `case_id`: `voice_demo_1` … `voice_demo_5`; their `reporting_gate_status` in that order `REPORTABLE`, `REPORTABLE`, `REPORTABLE`, `HELD - PENDING VALIDATION`, `IN PROGRESS - UNSCORED` | holdout |
| AC-3 | Seeded DB, viewer | `GET /layer-a` | `derived_voice_category` of rows 1–5: `Transformation`, `Contributory`, `Signal`, `Pending Assessment`, `Pending Assessment` | holdout |
| AC-4 | Seeded DB, viewer | `GET /layer-a` | row `voice_demo_4`: `reportable_influence_level` `null`, `influence_rationale` `"Held pending four-eyes validation"`; `masked_l3_count` 1; `excluded_dialogues_count` 1 | holdout |
| AC-5 | Seeded DB, analyst | `GET /layer-a?audience=internal_audit` | 200; `view` `"v_voice_layer_a_internal_audit"`, `column_count` 51, last column `proposed_influence_level`, `row_count` 6, `masked_l3_count` 1 | holdout |
| AC-6 | Seeded DB, analyst | `GET /layer-a?audience=internal_audit` | row `voice_demo_4` has `proposed_influence_level` 3 and `influence_rationale` `"Demo rationale for voice_demo_4."` | holdout |
| AC-7 | Seeded DB, viewer | `GET /layer-a?audience=internal_audit`, `GET /layer-a.csv?audience=internal_audit`, `GET /layer-a.pdf?audience=internal_audit` | each 403 with detail `"Requires role 'analyst' or higher"` | holdout |
| AC-8 | Seeded DB, viewer | `GET /layer-a?audience=other` | 422 | holdout |
| AC-9 | Seeded DB, viewer | `GET /layer-a.csv` | 200; `content-type` starts with `text/csv`; `content-disposition` contains `filename="voice_layer_a_external.csv"`; parsed as RFC 4180: header = the 50 columns, 5 data rows | holdout |
| AC-10 | Seeded DB, viewer | `GET /layer-a.csv` | the `voice_demo_4` row's `reportable_influence_level` cell is empty and its `influence_rationale` cell is `Held pending four-eyes validation` | holdout |
| AC-11 | Seeded DB, viewer | `GET /layer-a.pdf` | 200; `content-type` `application/pdf`; body starts with `%PDF-1.4` and ends with `%%EOF` (trailing newline allowed); body contains `level MASKED` once and `Rows: 5 \| Columns: 50 \| Held: 1` | holdout |
| AC-12 | No `stw_engagements` rows | `GET /layer-a` as viewer | 200; `row_count` 0, `rows` `[]`, `column_count` 50 | holdout |
| AC-13 | Seeded DB, analyst | `POST /layer-b` `{"framework": "fir_voice"}` | 200; `markdown` starts with `# FIR VOICE Stewardship Outcome Brief\n\nRecords: 5 · Held pending validation: 1`; `toggles` `{"engagement": true, "voting": true, "evidence_triad": true, "anonymise": false}` | holdout |
| AC-14 | Seeded DB, analyst | `POST /layer-b` for `uksc`, `srd2`, `sfdr` | first line of `markdown` is `# ` + the D4 title of that framework | holdout |
| AC-15 | Seeded DB, analyst | `POST /layer-b` `{"framework": "fir_voice"}` | `markdown` contains the headings `## Engagement objectives`, `## Proxy voting (SEC Form N-PX)`, `## Evidence triad` in that order, and does not contain `escalation` (any case) | holdout |
| AC-16 | Seeded DB, analyst | `POST /layer-b` with `toggles` `{"voting": false, "evidence_triad": false}` | `markdown` contains `## Engagement objectives` and neither of the other two headings | holdout |
| AC-17 | Seeded DB, analyst | `POST /layer-b` `{"framework": "fir_voice"}` | the engagement line of the `voice_demo_4` issuer ends with `(Pending Assessment, level withheld, gate: HELD - PENDING VALIDATION).`; its evidence-triad line contains `rationale: Held pending four-eyes validation` and not `Demo rationale for voice_demo_4.` | holdout |
| AC-18 | Seeded DB, analyst | `POST /layer-b` `{"framework": "fir_voice"}` | `markdown` contains no `issuer_name` of the `voice_demo_6` (Dialogue) company | holdout |
| AC-19 | Seeded DB, analyst | `POST /layer-b` with `toggles` `{"anonymise": true}` | `markdown` contains `Issuer A` to `Issuer E`, and none of the 5 external rows' `issuer_name` values (case-insensitive) | holdout |
| AC-20 | Seeded DB, analyst | `POST /layer-b` with framework `escalation_brief`, or with toggle `escalation: true` | 422 | holdout |
| AC-21 | Seeded DB, viewer | `POST /layer-b` `{"framework": "fir_voice"}` | 403; `GET /layer-b/runs` count unchanged | holdout |
| AC-22 | Seeded DB, analyst | `POST /layer-b/runs` with framework `fir_voice` and markdown `"# Brief\n\nThe company published a transition plan."` | 201; `status` `"draft"`, `generated_by` = analyst's user id (lower case), `e8_style_status` `"clean"`, `flag_count` 0, `content_sha256` = SHA-256 hex of that markdown | holdout |
| AC-23 | AC-22 done | `SELECT report_layer, audience, export_format, status FROM stw_report_runs WHERE report_run_id = '<run>'` | `layer_b_narrative`, `external`, `md`, `draft` | holdout |
| AC-24 | Seeded DB, analyst | `POST /layer-b/runs` with framework `fir_voice` and markdown `"We secured a guarantee of results."` | 201; `e8_style_status` `"flagged"`, `flag_count` 2, `e8_flags[*].phrase` = `["we secured", "guarantee"]` | holdout |
| AC-25 | Seeded DB, analyst | `POST /layer-b/runs` with framework `fir_voice` and markdown `"   "` | 422; no row added | holdout |
| AC-26 | AC-22 run, approver | `POST /layer-b/runs/<run>/ratify` | 200; `status` `"ratified"`, `ratified_by` = approver's user id, `ratified_at` not null | holdout |
| AC-27 | AC-26 done | `SELECT approved_by, ratified_by FROM stw_report_runs WHERE report_run_id = '<run>'` | both the approver's user id | holdout |
| AC-28 | Run saved by approver | `POST /layer-b/runs/<run>/ratify` as the same approver | 403, detail `"Four-eyes rule: ratifying a Layer B report needs an approver who is not an author"`; `status` stays `draft` | holdout |
| AC-29 | AC-22 run, analyst | `POST /layer-b/runs/<run>/ratify` | 403, detail `"Requires role 'approver' for ratifying a Layer B report"` | holdout |
| AC-30 | AC-24 run, approver | `POST /layer-b/runs/<run>/ratify` | 422; detail starts with `E8 style gate:` and contains `2 flagged phrase(s)`; `status` stays `draft`, `ratified_by` null | holdout |
| AC-31 | AC-26 done, approver2 | `POST /layer-b/runs/<run>/ratify` | 409 | holdout |
| AC-32 | Seeded DB, approver | `POST /layer-b/runs/rep_missing/ratify` and `GET /layer-b/runs/rep_missing` | each 404 | holdout |
| AC-33 | AC-22 run (draft), viewer | `GET /layer-b/runs/<run>/export?format=md` | 409, detail `"Only a ratified report can be exported"` | holdout |
| AC-34 | AC-26 done, viewer | `GET /layer-b/runs/<run>/export?format=md` | 200; `content-type` starts with `text/markdown`; body equals the saved markdown byte for byte; `content-disposition` contains `voice_layer_b_fir_voice_<run>.md` | holdout |
| AC-35 | AC-26 done, viewer | `GET /layer-b/runs/<run>/export?format=pdf` | 200, body starts with `%PDF-1.4` | holdout |
| AC-36 | Running app, approver | open `#/stewardship` | the tab bar shows `Workbench`, `Drafting`, `Reporting`; clicking `Reporting` changes the address to `#/stewardship/reporting` | evaluator |
| AC-37 | Seeded DB, analyst | open `#/stewardship/reporting` | "Layer A ledger" is selected; a table lists 5 rows with issuer, objective, category and gate; counts read `50 columns`, `5 rows`, `1 held` | evaluator |
| AC-38 | Seeded DB, analyst | switch the audience to internal audit | the table lists 6 rows and the counts read `51 columns` | evaluator |
| AC-39 | Seeded DB, viewer | click "Download CSV", then "Download PDF" | the browser saves `voice_layer_a_external.csv` and `voice_layer_a_external.pdf` | evaluator |
| AC-40 | Seeded DB, analyst | "Layer B narrative": pick a framework, click Generate | the Markdown appears in an editable text area; an E8 line reads `E8 style check: clean (0 flags)` | evaluator |
| AC-41 | AC-40 | type `we secured` into the text | within 2 s the E8 line reads `flagged (1 flag)` and lists the phrase with its suggestion | evaluator |
| AC-42 | AC-40, clean text | click "Save draft" | the run list shows a new first entry with status `draft` and the analyst's name; as the analyst its "Ratify" button is disabled | evaluator |
| AC-43 | AC-42, signed in as a different approver | click "Ratify" on that run | the entry's status changes to `ratified` with the approver's name | evaluator |
| AC-44 | DB with at least 6 companies | `arp stewardship voice-demo-seed` | exit 0; prints `voice demo: 6 engagements, 5 assessments` | holdout |
| AC-45 | AC-44 done | run it a second time, then `SELECT count(*) FROM stw_engagements WHERE source = 'voice_demo'` and the same for `stw_evidence_assessments` joined to those engagements | exit 0; counts 6 and 5 | holdout |
| AC-46 | A test database with exactly 3 `companies` rows | `arp stewardship voice-demo-seed` | exit 1; output contains `voice-demo-seed needs 6 companies in the companies table, found 3`; `stw_engagements` has no `voice_demo` row | unit |
| AC-47 | Build PR head | the parent spec's AC-1 to AC-10 (`backend/tests/test_stewardiq_slicing_guards.py`) | all pass | unit |
| AC-48 | Build PR head | `ls backend/migrations/versions/` compared with `main` at the merge base | no file added | unit |
| AC-49 | Build PR head | `git grep -n -E "class \w+\(Base\)" -- backend/arp` lines whose `__tablename__` is one of slice 1's 12 tables | none | unit |
| AC-50 | Running app, viewer | `GET /api/stewardship/report` | 200 (unchanged route) | holdout |
| AC-51 | Build PR | read its description and labels | one `Spec: stewardiq-reporting-design` line; label `risk:normal` or higher | unit |
| AC-52 | Running app, analyst | `POST /api/stewardship/style/check` `{"text": "we secured"}` | 200; `flags` has length 1, `flags[0].phrase` `"we secured"` | holdout |
| AC-53 | AC-26 done, viewer, python-pptx installed | `GET /layer-b/runs/<run>/export?format=pptx` | 200; body starts with `PK` | holdout |
| AC-54 | Seeded DB, viewer | open `#/stewardship/reporting` | no internal-audit audience choice is shown | evaluator |
| AC-55 | AC-43 done | click "Export PDF" on that run | the browser saves `voice_layer_b_<framework>_<run>.pdf` | evaluator |
| AC-56 | AC-22 run, analyst | `PUT /layer-b/runs/<run>` and `PATCH /layer-b/runs/<run>` with a new markdown | each 405; `GET /layer-b/runs/<run>` returns the original markdown | holdout |
| AC-57 | Seeded DB, analyst | `POST /layer-b` `{"framework": "fir_voice"}` | `markdown` does not contain `benchmark` (any case) | holdout |
| AC-58 | Seeded DB, viewer | `GET /layer-a?client_id=x` | same `rows` as `GET /layer-a` | holdout |
| AC-59 | Build PR head | `git grep -n -E "arp\.(platform\.)?llm" -- backend/arp/domains/stewardiq/reporting` | exit 1 | unit |

Must not change: the parent's guard rows (AC-47); no new migration (AC-48) or ORM class for slice 1 tables
(AC-49); `GET /report` (AC-50) and `POST /style/check` (AC-52).

## Non-goals

- Client or mandate scoping of either layer, regulatory packets (UKSC/SRD II/SFDR packet export): slice 9.
- Editing or deleting saved runs; Layer A runs in `stw_report_runs`; scheduled reports.
- Validating evidence rows (four-eyes on `stw_evidence_assessments`) from the ledger: slice 6.
- E8 clearance (`e8_cleared_by`): a flagged draft is fixed by saving a new one.
- Navigation consolidation (slice 11).
