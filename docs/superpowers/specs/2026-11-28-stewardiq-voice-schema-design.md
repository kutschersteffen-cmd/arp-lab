# StewardIQ slice 1: Alembic revision `0004_stewardiq_voice`

Date: 2026-11-28
Slug: stewardiq-voice-schema-design
Parent: [`2026-11-28-stewardiq-slicing-design.md`](2026-11-28-stewardiq-slicing-design.md) (slice 1 of 13)
Risk: this spec PR is `risk:low` (one docs file). The slice 1 PR it describes is `risk:high` (database schema,
`.github/scripts/ci_changes.py`).

Status: **approved by the owner on 2026-11-28** (button, on head `a8af3d8`). Revised the same night to revision
`0004_stewardiq_voice` on top of PR #94's `0003_semantic_layer_slice1`, so there is one Alembic head; approved by
the agent under the owner's overnight rule (spec-critic findings fixed, then self-approval).

This spec's revision id (`0004_stewardiq_voice`) supersedes the id named in the parent's slice table.

Order: the slice 1 builder starts once PR #94 has merged into `main`. If #94 is abandoned, this spec goes back to
`0003_stewardiq_voice` on `0002_signal_store_desk_uploads` before the builder starts.

## Summary

Slice 1 adds the StewardIQ database schema to ARP v2 as one Alembic revision, `0004_stewardiq_voice`, on top of
`0003_semantic_layer_slice1` (PR #94, Semantic Layer slice 1). It creates 12 `stw_*` tables, adds columns to 8 existing stewardship and
voting tables, installs the CHECK constraints and three triggers that enforce the FIR VOICE rules (role cap,
four eyes, no `model` actor, E6 advocacy gate), seeds 6 programmes and creates 3 read-only views. No route,
page, ORM class or store changes. Later slices (2 to 11) build on these tables.

The source is PR #63 (`backend/arp/db/stewardship_schema.py` and `backend/arp/db/stewardship_models.py` on
`d179f8d`), cut down to the "core without the removed features" scope the owner chose on 2026-11-28: no tiers,
no escalation ladder, no policy studio or GoRules, no ballot override, no worker heartbeat columns.

## Why

- Every later StewardIQ slice reads or writes these tables; nothing else can start before them.
- #63 changes schema with 15 idempotent `SchemaStep`s that run at `arp db init-postgres`. v2 changes schema only
  through `backend/migrations/versions/` (parent spec rule 4). One reviewed revision with a `downgrade()` replaces
  the 15 steps.
- The VOICE gate (influence levels 3 to 5 are reportable only after a second person validated them, and never
  above what the coalition role allows) is a compliance rule. Putting it in CHECKs and triggers means no code
  path, import or later slice can write a row that breaks it.

## Goals

- G1: `alembic upgrade head` on an empty database ends at `0004_stewardiq_voice`, and `downgrade -1` removes
  everything the revision added (AC-1, AC-27, AC-28, parent AC-6).
- G2: The app stack and CI databases get the revision without a manual step: `arp db init-postgres` upgrades to
  head (AC-2, AC-3, AC-4).
- G3: The 12 tables, the added columns, the 6 seed rows and the 3 views exist exactly as listed under Schema
  (AC-5 to AC-9, AC-30 to AC-32).
- G4: The database refuses rows that break the VOICE, four-eyes, `model`-actor and E6 rules (AC-10 to AC-25).
- G5: The views return the reporting gate and VOICE category the rules below define (AC-33 to AC-47).
- G6: Nothing that works on `main` changes: ORM models, `STEWARDSHIP_TABLES`, routes, the engagement API, rows
  already in the 8 extended tables (AC-7, AC-26, AC-28, AC-29, AC-48, AC-49, AC-53, parent AC-10, AC-11).
- G7: The parent spec's guard test exists and runs on every StewardIQ slice PR (AC-51, AC-52).

Anti-goals: any table, column, CHECK value or view column that belongs to tiers, the escalation ladder, policy
studio or GoRules, ballot override or worker heartbeats (AC-9, AC-14 to AC-16); ORM classes or store code for the
new tables (AC-29); DDL anywhere outside `backend/migrations/versions/` (parent AC-5).

## Decisions

**D1. No ORM classes, no ORM columns.** `0001_baseline` runs `ensure_schema_on_connection`, which calls
`Base.metadata.create_all` on today's models. If slice 1 declared the new tables or columns on `Base`, a fresh
database would get them from `0001` (as plain columns, without generated expressions or triggers) and `0004`
would then fail on "already exists". So `0004` defines everything with `op.create_table`, `op.add_column` and
`op.execute`, imports nothing from `arp`, and `backend/arp/db/postgres_models.py` and
`backend/arp/db/models.py` stay byte-identical. Rule for later slices: a table or column created by `0004` is
never declared on the shared `Base`. A slice that needs to map them uses a separate declarative base under
`backend/arp/domains/stewardiq/` whose metadata `ensure_schema` never sees, or SQL. Known side effect:
`schema_report` (and so `arp db check-postgres`) lists each of the 59 columns `0004` adds to the 8 existing tables
as `<table>.<column> exists in the database but not in the models`; drift does not change its verdict (`current`
ignores it), so it still exits 0.

**D2. `arp db init-postgres` upgrades to head.** After `ensure_schema` and `rekey_company_ids`, it calls
`arp.db.migrations.upgrade_head(settings.postgres_dsn)` and prints one more line, `  Alembic revision: <rev>`,
as its last line, after the existing lines (including `  Already current -- nothing to change.`). On an
unversioned database this runs `0001` (idempotent), `0002` (idempotent), `0003_semantic_layer_slice1` (idempotent) and `0004`; at head it does nothing.
`backend/scripts/e2e_stack.sh`, the Holdout job and the CI jobs that call `arp db init-postgres` therefore get
the new schema without a change to those files. The test fixture `_pg_schema` in `backend/tests/conftest.py`
keeps calling only `ensure_schema`. `0004` is **not** idempotent (plain `CREATE`, no `IF NOT EXISTS`). Tests in
`backend/tests/test_alembic_pg.py` that upgrade the shared `pg` database to head read `current_revision(pg)`
and, only when it is `0004_stewardiq_voice`, run `command.downgrade(cfg, "0003_semantic_layer_slice1")`, both
before they stamp an earlier revision (`0001_baseline`, or `0002_signal_store_desk_uploads` in
`test_0003_semantic_layer_seed_is_idempotent`, which also downgrades between its two passes) or drop
`alembic_version` (`test_alembic_upgrade_from_unversioned_and_fresh_database`), and in a `finally` before they end.
The three other tests that run `arp db init-postgres` against `pg`
(`backend/tests/db/test_runs.py::test_init_postgres_masks_the_password`,
`backend/tests/db/test_rekey.py::test_init_postgres_links_rows_whose_company_arrived_later` and the
`init-postgres` test in `backend/tests/test_embed_rerank_models.py`) do the same in a `finally`. So the shared
database is never left at `0004` for another test. Slice 1's own tests
(`test_stewardiq_voice_migration.py`) create their own databases, as `test_alembic_pg.py` already does for the
fresh-database case.

**D3. CHECKs on the 4 existing `stw_*` tables are added `NOT VALID`.** `stw_engagements`, `stw_objectives`,
`stw_activities` and `stw_commitments` may hold rows imported from Excel whose values are not in the new lists.
`NOT VALID` makes Postgres enforce the constraint on every insert and update from now on without checking old
rows, so the upgrade cannot fail on legacy data. CHECKs on the 12 new tables are normal (validated). Foreign keys
on new nullable columns are normal.

**D4. Existing columns stay as they are.** No existing column changes type, nullability or default; no existing
foreign key changes its `ON DELETE`. (#63 made `stw_objectives.description` `NOT NULL` and switched the
`engagement_id` / `objective_id` foreign keys of six child tables to `ON DELETE CASCADE`; both are left out.)

**D5. What is cut from #63 for the removed features.**

| #63 item | Cut because |
|---|---|
| tables `stw_case_programmes`, `stw_notes`, `stw_triggers`, `stw_tier_assignments`, `stw_escalation_changes`, `stw_policy_versions` | parent spec, Slice 1 tables |
| `stw_engagements.coverage_tier` and its CHECK | coverage tier is the Tiers feature (`bilateral`, `letter`, `monitor`, ...) |
| `stw_engagements.current_escalation_step` and its CHECK | escalation ladder |
| `stw_selection_reviews.gorules_recommendation`, `.proposed_tier` | GoRules, Tiers |
| `stw_client_exceptions.house_step`, `.client_step`, `.evaluation_id`, `.house_evaluation_id` | escalation steps, policy evaluations |
| `stw_report_runs.policy_versions` | policy studio versions |
| `stw_report_runs.as_of_date` | duplicate of `as_of` |
| `vote_decisions.override_flag` | ballot override |
| `vote_decisions.portfolio_id`, `.vote_series`, `.policy_recommendation`, `.shares_on_loan`, `.engagement_conflict_flag`, `.extension_metadata`; `vote_meetings.source_type`, `.extension_metadata`; `vote_items.extension_metadata` | no view, CHECK or kept feature reads them; voting is read-only provenance in v2 |
| CHECK value `escalation_lever` in `stw_objective_vote_links.link_type` | escalation ladder |
| CHECK values `escalation_override`, `voting_override` in `stw_client_exceptions.exception_type`; default `escalation_override` | escalation, ballot override; the column gets no default |
| CHECK values `tier_higher`, `tier_lower`, `escalation_higher` in `stw_client_exceptions.kind` | Tiers, escalation |
| view columns `coverage_tier`, `current_escalation_step` (all 3 views); `'Escalated'` in the hotspots view's active-engagement filter | Tiers, escalation |
| step `stewardiq_worker_turn_heartbeats_v10` (`refine_turns`, `desk_turns` columns) | F32 dropped (parent spec) |
| step `stewardiq_triggers_defaults_v9` | `stw_triggers` not created |

**D6. Hotspots view without tiers and escalation.** #63's `active_engagement` CTE picked one engagement per
company by coverage tier, then escalation step. In `0004` it orders by `updated_at DESC NULLS LAST,
engagement_id DESC` only, keeps engagements whose `case_status` is `Active` or `Stalled`, or whose `case_status`
is NULL and whose lower-cased `status` is `open` or `stalled`, and the view outputs that engagement's id as
`active_engagement_id` in place of the two dropped columns.

**D7. The guard test runs on every StewardIQ slice PR.** Parent rule 9 asks the backend CI job to run
`backend/tests/test_stewardiq_slicing_guards.py` on every slice PR. A frontend-only PR skips that job, so slice 1
adds the rule `("frontend/src/features/stewardiq/*", BF)` to `RULES` in `.github/scripts/ci_changes.py`, before
`("frontend/*", F)`, plus a `CASES` entry `("stewardiq frontend", ["frontend/src/features/stewardiq/x.tsx"],
"backend frontend app")`. Parent rule 2 puts all StewardIQ frontend code under that folder.

**D8. Blank and `model`.** "Blank" means empty after `btrim(<col>, E' \t\n\r\f\x0b\u00a0')`, written with the `\u00a0` escape (not a typed no-break space), exactly as #63's `_WS_CHARS`. Actor comparisons
(`<> 'model'`, four eyes) compare `lower(btrim(...))`, so `' Model '` counts as `model` and `'Ana'` equals
`' ana '`. This is #63's `_btrim` helper, written out in the revision.

## Schema

All `text` unless a type is given. "NN" is `NOT NULL`. `{}` is `'{}'::text[]` for arrays and `'{}'::jsonb` for
`jsonb`; `[]` is `'[]'::jsonb`. Column order below is the table's column order. Names of constraints, indexes,
triggers and functions are #63's.

### New tables (12)

1. **`stw_programmes`**: `programme_id` PK; `label` NN; `description`; `fir_theme`; `built_in boolean` NN
   default `false`; `active boolean` NN default `true`; `created_by`; `created_at timestamptz` NN default `now()`;
   `extension_metadata jsonb` NN default `{}`. CHECK `ck_stw_programmes_nonblank_actor` (`created_by` NULL or not
   blank).
2. **`stw_objective_library`**: `library_code` PK; `esg_pillar` NN; `esg_theme` NN; `default_ambition` NN;
   `default_expectation` NN; `linked_field_ids text[]` NN default `{}`; `active boolean` NN default `true`;
   `extension_metadata jsonb` NN default `{}`. CHECKs `ck_stw_obj_lib_esg_pillar` (`Environmental`, `Social`,
   `Governance`, `Cross-Cutting / Strategy`), `ck_stw_obj_lib_ambition` (`Transparency`, `Operational`,
   `Strategic`).
3. **`stw_programme_expectations`**: `expectation_id` PK; `programme_id` NN FK `stw_programmes`; `library_code`
   FK `stw_objective_library`; `title` NN; `expectation_rule` NN; `ambition_level` NN default `'Operational'`;
   `extraction_schema_id`; `extraction_schema_version integer`; `linked_field_id` FK `fields(field_id)`;
   `display_order smallint` NN default `1`; `active boolean` NN default `true`; `extension_metadata jsonb` NN
   default `{}`. CHECK `ck_stw_prog_exp_ambition` (same 3 values). Indexes on `programme_id`, `linked_field_id`.
4. **`stw_programme_assessments`**: `assessment_id` PK; `company_uuid uuid` NN FK `companies(id)`;
   `expectation_id` NN FK `stw_programme_expectations`; `status` NN; `source_kind` NN default `'EXTRACTION'`;
   `observed_value`; `assessment_summary`; `extraction_run_id` FK `runs(run_id)`; `source_document_id` FK
   `documents(doc_id)`; `citation_ids text[]` NN default `{}`; `assessed_at timestamptz` NN default `now()`;
   `assessed_by` NN; `extension_metadata jsonb` NN default `{}`. CHECKs: status in `Met`, `Partial`, `Gap`,
   `Broken`, `No Data`; source_kind in `EXTRACTION`, `XBRL`, `PROVIDER`, `MANUAL`; `assessed_by` not `model`, not
   blank.
5. **`stw_sector_material_risks`**: `sector_risk_id` PK; `sector_code` NN; `risk_pillar` NN; `risk_title` NN;
   `materiality_level` NN; `rationale` NN; `linked_barrier_sector`; `policy_version` NN default `'v1'`;
   `extension_metadata jsonb` NN default `{}`. CHECKs: risk_pillar in `Transition`, `Physical / Nature`,
   `Supply Chain`, `Governance`, `AI / Cyber`, `Norms / Social`; materiality_level in `Critical`, `High`, `Medium`.
6. **`stw_evidence_assessments`**: `assessment_id` PK; `objective_id` NN FK `stw_objectives` `ON DELETE CASCADE`;
   `engagement_id` NN FK `stw_engagements` `ON DELETE CASCADE`; `assessment_date date` NN; `assessed_by` NN;
   `investor_described_outputs` NN; `company_acknowledgment`; `verifiable_outcomes` NN; `external_confounders` NN
   default `''`; `supporting_artifact_ref` NN; `grounded_document_id` FK `documents(doc_id)`;
   `influence_level smallint` NN; `influence_rationale` NN; `validation_required boolean` NN
   `GENERATED ALWAYS AS (influence_level >= 3) STORED`; `validation_status` NN default `'Pending Review'`;
   `validator_name`; `validation_date timestamptz`; `validator_comment`; `extension_metadata jsonb` NN default
   `{}`; `created_at timestamptz` NN default `now()`. CHECKs: `ck_stw_evidence_influence_level` (1 to 5);
   `ck_stw_evidence_validation_status` (`Not Required`, `Pending Review`, `Approved`, `Revision Requested`);
   `ck_stw_evidence_l3_validation_req` (level < 3 or status not `Not Required`); `ck_stw_evidence_l3_confounders`
   (level < 3 or `external_confounders` not blank); `ck_stw_evidence_l3_approved_validator` (level < 3 or status
   not `Approved` or `validator_name` not blank); `ck_stw_evidence_four_eyes` (`validator_name` NULL, or not blank
   and not equal to `assessed_by`); `ck_stw_evidence_no_model`; `ck_stw_evidence_nonblank_actors`.
7. **`stw_validation_events`**: `event_id` PK; `assessment_id` NN FK `stw_evidence_assessments` `ON DELETE
   CASCADE`; `from_status` NN; `to_status` NN; `actor` NN; `comment`; `occurred_at timestamptz` NN default `now()`.
   CHECKs: `actor` not `model`, not blank.
8. **`stw_objective_vote_links`**: `objective_id` FK `stw_objectives` `ON DELETE CASCADE`; `vote_item_id` FK
   `vote_items(item_id)` `ON DELETE CASCADE`; PK (`objective_id`, `vote_item_id`); `link_type` NN; `link_note`;
   `created_at timestamptz` NN default `now()`. CHECK `ck_stw_obj_vote_link_type`: `alignment_check`,
   `conditional_warning`, `historical_context`.
9. **`stw_selection_reviews`**: `review_id` PK; `source` NN default `'app'`; `external_id`; `company_uuid uuid` FK
   `companies(id)`; `legacy_issuer_id`; `cycle`; `scope` NN default `'house'`; `review_type` NN default
   `'initial_inclusion'`; `exposure_eur_snapshot numeric(18,2)` NN default `0.00`; `policy_version` NN default
   `'v0'`; `weights_version integer`; `interaction_class` NN default `'Engagement'`; `coalition_role` NN default
   `'N/A (Individual)'`; `capacity_impact_json jsonb` NN default `{}`; `overlay_conflict_flags jsonb` NN default
   `[]`; `rationale_memo` NN default `''`; `analyst_id` NN; `four_eyes_required boolean` NN default `false`;
   `ratified_by`; `ratified_at timestamptz`; `review_status` NN default `'Draft'`; `created_at timestamptz` NN
   default `now()`; `extension_metadata jsonb` NN default `{}`. UNIQUE (`source`, `external_id`). CHECKs:
   `company_uuid` or `legacy_issuer_id` not NULL; review_type in `initial_inclusion`, `periodic_continuation`,
   `ad_hoc_trigger`, `termination_review`; interaction_class in `Engagement`, `Dialogue`; coalition_role in the 5
   values of `stw_engagements`; review_status in `Draft`, `Staged`, `Pending_Four_Eyes`, `Ratified`, `Rejected`;
   `ck_stw_selection_reviews_four_eyes` (not `four_eyes_required`, or `ratified_by` NULL, or not blank and not
   equal to `analyst_id`); no `model`; non-blank actors.
10. **`stw_programme_lifecycle_events`**: `lifecycle_event_id` PK; `source` NN default `'app'`; `external_id`;
    `review_id` FK `stw_selection_reviews` `ON DELETE RESTRICT`; `company_uuid uuid` FK `companies(id)`;
    `legacy_issuer_id`; `company_name`; `programme_id` NN FK `stw_programmes`; `action` NN; `exit_reason_code`;
    `non_selection_rationale`; `promoted_expectation_ids text[]` NN default `{}`; `citation_ids text[]` NN default
    `{}`; `actor_id` NN; `validator_id`; `effective_at timestamptz` NN default `now()`; `extension_metadata jsonb`
    NN default `{}`. UNIQUE (`source`, `external_id`). CHECKs: company ref as above; action in `INCLUDE`, `CONTINUE`, `TERMINATE`,
    `DECLINE_MONITOR`, `PROPOSE`, `REMOVE`; exit_reason_code NULL or in `objectives_met`,
    `below_threshold_divested`, `unresponsive_exhausted`, `exclusion_referral`, `consolidated`;
    `ck_stw_lifecycle_terminate_exit_code` (action not `TERMINATE` or exit_reason_code not NULL); four eyes
    (`validator_id` vs `actor_id`); no `model`; non-blank actors.
11. **`stw_client_exceptions`**: `exception_id` PK; `source` NN default `'app'`; `external_id`; `client_id` NN;
    `client_name`; `portfolio_id`; `company_uuid uuid` FK `companies(id)`; `legacy_company_id`; `engagement_id` FK
    `stw_engagements` `ON DELETE SET NULL`; `domain`; `subject_id`; `kind`; `detail jsonb` NN default `{}`;
    `status` NN default `'open'`; `exception_type` NN (no default); `theme`; `decision` NN default `'pending'`;
    `rule_payload jsonb` NN default `{}`; `note` NN default `''`; `decided_by`; `decided_at timestamptz`;
    `created_at timestamptz` NN default `now()`; `extension_metadata jsonb` NN default `{}`. UNIQUE (`source`,
    `external_id`). CHECKs: exception_type in `exclusion_list`, `programme_override`, `threshold_override`, `reporting_overlay`; kind NULL
    or in `vote_expectation_differs`, `vote_inconsistent`; status in `open`, `acknowledged`, `resolved`,
    `dismissed`, `pending`, `active`, `expired`; decision in `pending`, `adopt`, `decline`, `active`, `expired`;
    `decided_by` NULL or not `model` and not blank.
12. **`stw_report_runs`**: `report_run_id` PK default `'rep_' || substr(md5(random()::text ||
    clock_timestamp()::text), 1, 12)`; `report_id`; `client_id`; `portfolio_ids text[]` NN default `{}`;
    `period_start date`; `period_end date`; `as_of date`; `status` NN default `'draft'`; `report_layer` NN default
    `'layer_a_external'`; `framework`; `audience` NN default `'external'`; `anonymised boolean` NN default `false`;
    `toggles_json jsonb` NN default `{}`; `row_count integer` NN default `0`; `masked_l3_count integer` NN default
    `0`; `e8_style_status` NN default `'not_applicable'`; `e8_style_flags jsonb` NN default `[]`; `e8_cleared_by`;
    `e8_cleared_at timestamptz`; `e8_clearance_note`; `export_format` NN default `'json'`; `artifact_uri`;
    `content_sha256`; `generated_by` NN default `'system'`; `approved_by`; `ratified_by`; `ratified_at
    timestamptz`; `created_at timestamptz` NN default `now()`; `extension_metadata jsonb` NN default `{}`. CHECKs:
    report_layer in `layer_a_external`, `layer_a_internal_audit`, `layer_b_narrative`, `client_packet`,
    `regulatory_packet`; audience in `external`, `internal_audit`; e8_style_status in `not_applicable`, `clean`,
    `flagged`, `cleared`; export_format in `json`, `csv`, `md`, `pdf`, `pptx`; `ck_stw_report_runs_e8_gate`
    (`ratified_by` NULL or status not `flagged`); no `model` and non-blank for `generated_by`, `ratified_by`,
    `approved_by`, `e8_cleared_by`.

The other indexes of #63's `__table_args__` for these 12 tables come along unchanged. Every UNIQUE constraint is
named `uq_<table>_source_external_id`; tables not marked UNIQUE above have none.

### Columns added to existing tables

Appended after the table's current last column, in this order. All CHECKs here are `NOT VALID` (D3).

- **`stw_companies`**: `company_uuid uuid` FK `companies(id)` (`fk_stw_companies_company_uuid`), index.
- **`stw_engagements`**: `company_uuid uuid` FK `companies(id)`; `interaction_class` NN default `'Engagement'`;
  `voice_eligible boolean` NN `GENERATED ALWAYS AS (interaction_class = 'Engagement') STORED`; `selection_date
  date`; `selection_rule_ref`; `materiality_tier`; `collaboration_mode` NN default `'Individual'`;
  `coalition_name`; `coalition_role` NN default `'N/A (Individual)'`; `max_allowed_influence smallint` NN
  `GENERATED ALWAYS AS (CASE WHEN coalition_role = 'Passive Signatory' THEN 2 WHEN coalition_role = 'Active
  Participant' THEN 4 ELSE 5 END) STORED`; `lead_engager`; `pm_owner`; `case_open_date date`; `case_close_date
  date`; `case_status`; `schema_version` NN default `'1.0'`; `extension_metadata jsonb` NN default `{}`;
  `created_at timestamptz` default `now()`; `updated_at timestamptz` default `now()`. Indexes on `company_uuid`,
  `voice_eligible`. CHECKs: interaction_class in `Engagement`, `Dialogue`; materiality_tier NULL or in
  `Critical`, `High`, `Medium`; collaboration_mode in `Individual`, `Collaborative`; coalition_role in
  `N/A (Individual)`, `Lead Engager`, `Co-Lead`, `Active Participant`, `Passive Signatory`;
  `ck_stw_engagements_collab_role` (`Individual` goes with `N/A (Individual)` only, `Collaborative` with any other).
- **`stw_objectives`**: `programme_id` FK `stw_programmes`; `library_code` FK `stw_objective_library`;
  `esg_pillar`; `esg_theme`; `ambition_level`; `house_expectation` NN default `''`; `current_milestone`;
  `current_performance`; `milestone_progress_pct numeric(5,2)` NN default `0.00`; `objective_status`;
  `extension_metadata jsonb` NN default `{}`; `created_at timestamptz` default `now()`. Indexes on `programme_id`,
  `library_code`. CHECKs: esg_pillar NULL or one of the 4 pillars; ambition_level NULL or one of the 3 levels;
  objective_status and status: #63's lists (`ck_stw_objectives_objective_status`, `ck_stw_objectives_status`)
  unchanged; `milestone_progress_pct` between 0.00 and 100.00.
- **`stw_activities`**: `activity_date date`; `channel`; `company_counterparty_level`; `participants`;
  `company_receptiveness`; `e6_interaction_type` NN default `'informational'`; `workflow_status` NN default
  `'draft'`; `approved_by`; `approved_at timestamptz`; `document_id` FK `documents(doc_id)`; `citation_ids
  text[]` NN default `{}`; `provenance jsonb` NN default `{}`; `extension_metadata jsonb` NN default `{}`;
  `created_at timestamptz` default `now()`. Index on (`e6_interaction_type`, `workflow_status`). CHECKs: channel,
  counterparty and receptiveness lists as in #63; e6_interaction_type in `informational`, `advocacy_pressure`,
  `other`; workflow_status in `draft`, `approved`, `sent`, `logged`; `ck_stw_activities_e6_advocacy_gate`
  (an `advocacy_pressure` row that is not `draft` needs a non-blank `approved_by`);
  `ck_stw_activities_e6_four_eyes` (for `advocacy_pressure`, `approved_by` differs from `logged_by`);
  `ck_stw_activities_no_model_approver`; `ck_stw_activities_nonblank_actors`.
- **`stw_commitments`**: `source_activity_id` FK `stw_activities` `ON DELETE SET NULL`; `watchdog_verdict`;
  `verified_doc_id` FK `documents(doc_id)`; `verified_xbrl_tag`; `verified_by`; `verified_at timestamptz`;
  `extension_metadata jsonb` NN default `{}`. CHECK status in `open`, `verified`, `missed`, `Monitoring`,
  `Fulfilled`, `Partial`, `Broken`, `Withdrawn`.
- **`vote_meetings`**: `company_uuid uuid` FK `companies(id)`, index; `source_accession`.
- **`vote_items`**: `company_uuid uuid` FK `companies(id)`, index.
- **`vote_decisions`**: `company_uuid uuid` FK `companies(id)`; `for_against_management`; `source_accession`,
  index.

### Triggers (3 functions, 3 triggers)

#63's SQL, unchanged:

- `enforce_stw_evidence_role_cap()` / `trg_stw_evidence_role_cap`, `BEFORE INSERT OR UPDATE` on
  `stw_evidence_assessments`: the objective must belong to the row's engagement (else `Objective <o> belongs to
  engagement <e>, not <row engagement>`, `<missing>` when the objective does not exist), and `influence_level`
  must not exceed the engagement's `max_allowed_influence` (else `Influence level <n> exceeds
  max_allowed_influence <m> for coalition_role <role> (engagement_id=<e>)`).
- `enforce_stw_engagement_role_cap_downgrade()` / `trg_stw_engagement_role_cap_downgrade`, `BEFORE UPDATE OF
  coalition_role, collaboration_mode` on `stw_engagements`: refuses a role whose cap is below the engagement's
  highest evidence level (`Cannot downgrade coalition_role to <role> (max_allowed_influence=<m>) while engagement
  <e> has evidence assessment at influence_level <n>`).
- `enforce_stw_objective_engagement_reparent()` / `trg_stw_objective_engagement_reparent`, `BEFORE UPDATE OF
  engagement_id` on `stw_objectives`: refuses a move while evidence exists (`Cannot reparent objective <o> from
  engagement <a> to <b> while evidence assessments exist`).

All three raise with `ERRCODE = '23514'` (`check_violation`).

### Seed rows (6)

Inserted by `upgrade()` into `stw_programmes` with `built_in = true`, `active = true`:

| programme_id | label | fir_theme |
|---|---|---|
| `climate` | Climate | `climate_mitigation` |
| `nature` | Nature | `natural_capital` |
| `governance` | Governance | `governance_board_pay` |
| `ai` | AI | `digital_responsibility` |
| `supply_chain` | Supply Chain | `human_rights` |
| `norm_violations` | Norm Violations | `business_ethics` |

`description` is #63's `BUILTIN_PROGRAMMES` text for each.

### Views (3)

`v_voice_layer_a_external` (50 columns), `v_voice_layer_a_internal_audit` (51), `v_portfolio_issuer_risk_hotspots`
(16). Both VOICE views are #63's SQL with `coverage_tier` and `current_escalation_step` removed; the hotspots
view is #63's SQL changed as D6 says.

VOICE column order: `case_id`, `company_id`, `issuer_name`, `lei`, `isin`, `sector`, `domicile`,
`selection_date`, `selection_rule_ref`, `interaction_class`, `voice_eligible`, `collaboration_mode`,
`coalition_name`, `coalition_role`, `max_allowed_influence_cap`, `role_cap_check_pass`, `case_status`,
`objective_id`, `library_code`, `esg_pillar`, `esg_theme`, `ambition_level`, `objective_description`,
`house_expectation`, `current_performance`, `milestone_progress_pct`, `objective_status`, `total_activities`,
`advocacy_activities`, `last_activity_date`, `linked_votes_count`, `votes_against_mgmt`, `sec_npx_accessions`,
`assessment_id`, `assessment_date`, `assessed_by`, `triad_investor_outputs`, `triad_company_acknowledgment`,
`triad_verifiable_outcomes`, `external_confounders`, `supporting_artifact_ref`, `influence_rationale`,
`validation_required_l3_plus`, `validation_status`, `validator_name`, `validation_date`,
`reportable_influence_level`, `reporting_gate_status`, `derived_voice_category`, `voice_derivation_formula`;
the internal audit view adds `proposed_influence_level` as column 51.

Rows: one per (engagement, objective) where the engagement's `company_uuid` matches a `companies` row; the
external view keeps only `voice_eligible = true`. The evidence used is the latest per (objective, engagement) by
`assessment_date DESC, created_at DESC, assessment_id DESC`. With that evidence `e` and the engagement's cap `m`,
"held" means `e.influence_level > m`, or `e.influence_level >= 3` and not (status `Approved` and `assessed_by`
and `validator_name` both non-blank and different):

| Case | `reporting_gate_status` | `reportable_influence_level` | `derived_voice_category` |
|---|---|---|---|
| engagement is `Dialogue` | (as below) | (as below) | `N/A (Dialogue)` |
| no evidence | `IN PROGRESS - UNSCORED` | NULL | `Pending Assessment` |
| level > cap | `HELD - ROLE CAP EXCEEDED` | NULL | `Pending Assessment` |
| level ≥ 3, status `Revision Requested` | `REVISION REQUESTED` | NULL | `Pending Assessment` |
| level ≥ 3, other held | `HELD - PENDING VALIDATION` | NULL | `Pending Assessment` |
| not held, level ≥ 4, ambition `Strategic` or `Operational` | `REPORTABLE` | level | `Transformation` |
| not held, level ≥ 3 | `REPORTABLE` | level | `Contributory` |
| not held, level 1 or 2 | `REPORTABLE` | level | `Signal` |

`ambition_level` is `COALESCE(o.ambition_level, INITCAP(o.objective_type))`. In the external view a held row's
`influence_rationale` reads `Held pending four-eyes validation`; the internal audit view shows the stored
rationale and `proposed_influence_level` = the stored level. `lei` and `isin` come from `company_identifiers`
rows with `valid_to IS NULL` (lowest value per scheme). `linked_votes_count` counts distinct `vote_decisions`
of the objective's linked `vote_items`; `sec_npx_accessions` joins their distinct accessions (decision's
`source_accession`, else meeting's, else the `NNNNNNNNNN-NN-NNNNNN` prefix of `vote_meetings.external_id`) with
`'; '`, sorted.

Hotspots column order: `as_of`, `company_id`, `issuer_name`, `sector`, `region`, `aggregated_eur`, `equity_eur`,
`fixed_income_eur`, `portfolios_holding`, `portfolio_ids`, `waci_tco2e_per_eur_m`, `financed_emissions_ktco2e`,
`walk_talk_gap`, `composite_risk_score`, `active_engagement_id`, `is_critical_hotspot`. One row per company held
in the latest `as_of_date` of each `portfolio_id`, counting only `holdings` rows with `holdings.kind =
'portfolio'` (`portfolios` is not read); `as_of` is `text`, as `holdings.as_of_date` is; `aggregated_eur` is the rounded (2 places) sum
of `market_value_eur` over those latest holdings; `financed_emissions_ktco2e = round(aggregated_eur / 1e6 *
financed_emissions_factor, 2)`; `walk_talk_gap = max(0, talk_score - walk_score)`; `is_critical_hotspot` is
`composite_risk_score >= 72 AND aggregated_eur >= 105000000`. Climate values are the latest `found` or `zero`
`field_observations` of `climate_carbon_intensity`, `financed_emissions_factor`, `walk_score`, `talk_score`,
`composite_risk_score`.

### `downgrade()`

Drops, in order, without `CASCADE`: the 3 views; the 3 triggers and their functions; the FKs that existing tables
have to new tables (`fk_stw_objectives_programme_id`, `fk_stw_objectives_library_code`); the 12 tables, children
first; then, on the 8 existing tables, the added indexes and constraints, and the added columns in reverse order of
adding (generated columns before the columns they read). It leaves every row of the 8 existing tables in place.

## Files the slice 1 PR touches

- `backend/migrations/versions/0004_stewardiq_voice.py` (new; `revision = "0004_stewardiq_voice"`,
  `down_revision = "0003_semantic_layer_slice1"`; works in offline `--sql` mode, so no inspector calls).
- `backend/arp/cli/db.py`: `init-postgres` per D2.
- `.github/scripts/ci_changes.py`: one rule, one case (D7).
- `backend/tests/test_stewardiq_voice_migration.py` (new): this spec's `unit` rows.
- `backend/tests/test_stewardiq_slicing_guards.py` (new): parent AC-1 to AC-10, one test each, named
  `test_ac_<n>_<short_name>`; AC-6, AC-8, AC-9 skip without `ARP_TEST_POSTGRES_DSN`.
- `backend/tests/test_alembic_pg.py` (each change listed in the PR): `HEAD_REV` becomes `"0004_stewardiq_voice"`;
  a new module constant `SEM_REV = "0003_semantic_layer_slice1"`; PR #94's
  `assert head_script.down_revision == M2_REV` becomes `assert head_script.down_revision == SEM_REV` (the one
  rewritten assertion, listed as such in the PR), plus a new `assert script.get_revision(SEM_REV).down_revision ==
  M2_REV`; `script.get_revision(M2_REV).down_revision == BASELINE_REV` and every other use of `M2_REV` (such as
  `command.stamp(..., M2_REV)`) stay; each `report["drift"] == []` taken at head becomes
  `== EXPECTED_0004_DRIFT`, a module constant listing the 59 notes of D1 (taken at `0001`, `0002` or `0003_semantic_layer_slice1` it stays `[]`);
  the downgrade steps of D2; the offline-SQL marker list gains `v_voice_layer_a_external`. No assertion is
  removed.
- `backend/tests/db/test_runs.py`, `backend/tests/db/test_rekey.py`, `backend/tests/test_embed_rerank_models.py`: the `finally` downgrade of D2
  (listed in the PR).

## Acceptance

"Head DB": an empty Postgres database (pgvector installed) at `ARP_TEST_POSTGRES_DSN`'s server after
`cd backend && alembic upgrade head` with `ARP_POSTGRES_DSN` pointing at it. "Stack DB": the database at
`ARP_POSTGRES_DSN` after `bash backend/scripts/e2e_stack.sh up`. "A 23514 error naming X" means the statement
fails with SQLSTATE `23514` and the error's constraint name (or, for triggers, message) is X. Holdout rows that
insert rows create their own `companies`, `stw_companies`, `stw_engagements` and `stw_objectives` rows with ids
no other test uses, and delete them afterwards. Every column a row does not name gets a value that satisfies
all other constraints. The `fields` / `field_definitions` row `composite_risk_score` version 1 (AC-45 to AC-47) is
inserted `ON CONFLICT DO NOTHING` and never deleted; only companies, holdings, securities and observations are per
test. Unless a row says otherwise, an evidence row has `assessment_date = 2026-01-15`,
`assessed_by = 'Ana'`, `investor_described_outputs = 'o'`, `verifiable_outcomes = 'v'`,
`supporting_artifact_ref = 'ref'`, `influence_rationale = 'r'`, `external_confounders = 'none known'`;
"`Approved`" means `validation_status = 'Approved'` and `validator_name = 'Bo'`. "Fixture engagement" is an `stw_engagements` row with
`company_uuid` set to a fresh `companies` row and only the columns that existed on `main` given, plus the columns
the row names.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Head DB | `arp db current` | Prints `0004_stewardiq_voice`, exit 0 | unit |
| AC-2 | Stack DB | `SELECT version_num FROM alembic_version` | One row, `0004_stewardiq_voice` | holdout |
| AC-3 | An empty database | `arp db init-postgres` | Exit 0; last output line is `  Alembic revision: 0004_stewardiq_voice` | unit |
| AC-4 | The database of AC-3 | `arp db init-postgres` again | Exit 0; output contains `  Already current -- nothing to change.` and ends with `  Alembic revision: 0004_stewardiq_voice` | unit |
| AC-5 | Stack DB | `SELECT count(*) FROM pg_tables WHERE schemaname = current_schema() AND tablename IN (<the 12 new table names>)` | `12` | holdout |
| AC-6 | Head DB | for each of the 12 new tables, `SELECT column_name, data_type, is_nullable, column_default, is_generated FROM information_schema.columns WHERE table_name = <t> ORDER BY ordinal_position` | Exactly the columns, order, types, nullability, defaults and generated flags of "New tables" | unit |
| AC-7 | Head DB and a database at `0003_semantic_layer_slice1` | the AC-6 query for each of the 8 extended tables | The Head DB lists the `0003_semantic_layer_slice1` database's columns unchanged (same name, type, nullability, default) and in the same order, followed by exactly the columns of "Columns added to existing tables" | unit |
| AC-8 | Stack DB | `SELECT programme_id, label, fir_theme, built_in, active FROM stw_programmes WHERE built_in ORDER BY programme_id` | Exactly 6 rows: `ai, AI, digital_responsibility`; `climate, Climate, climate_mitigation`; `governance, Governance, governance_board_pay`; `nature, Nature, natural_capital`; `norm_violations, Norm Violations, business_ethics`; `supply_chain, Supply Chain, human_rights`; each `true, true` | holdout |
| AC-9 | Stack DB | `SELECT table_name, column_name FROM information_schema.columns WHERE (table_name LIKE 'stw\_%' OR table_name LIKE 'vote\_%') AND column_name IN ('coverage_tier','current_escalation_step','gorules_recommendation','proposed_tier','policy_versions','house_step','client_step','evaluation_id','house_evaluation_id','override_flag','as_of_date')` | 0 rows | holdout |
| AC-10 | Stack DB, fixture engagement with no coalition columns given | `SELECT interaction_class, voice_eligible, collaboration_mode, coalition_role, max_allowed_influence` for it | `Engagement, true, Individual, N/A (Individual), 5` | holdout |
| AC-11 | Stack DB | fixture engagements with `collaboration_mode = 'Collaborative'` and `coalition_role` `Passive Signatory`, `Active Participant`, `Co-Lead`; read `max_allowed_influence` | `2`, `4`, `5` | holdout |
| AC-12 | Stack DB | fixture engagement with `interaction_class = 'Dialogue'` | `voice_eligible` is `false` | holdout |
| AC-13 | Stack DB | insert a fixture engagement with `collaboration_mode = 'Individual'`, `coalition_role = 'Lead Engager'` | A 23514 error naming `ck_stw_engagements_collab_role`; no row written | holdout |
| AC-14 | Stack DB, a fixture objective and a `vote_items` row | insert into `stw_objective_vote_links` with `link_type = 'escalation_lever'` | A 23514 error naming `ck_stw_obj_vote_link_type` | holdout |
| AC-15 | Stack DB | insert into `stw_client_exceptions` (`exception_id`, `client_id`, `exception_type`) with `exception_type` `escalation_override`, then `voting_override` | Both: a 23514 error naming `ck_stw_client_exceptions_type`. Without `exception_type`: SQLSTATE `23502` (not-null) | holdout |
| AC-16 | Stack DB | insert into `stw_client_exceptions` with `exception_type = 'reporting_overlay'` and `kind` `tier_higher`, `tier_lower`, `escalation_higher` | Each: a 23514 error naming `ck_stw_client_exceptions_kind`. With `kind = 'vote_inconsistent'` the insert succeeds | holdout |
| AC-17 | Stack DB, fixture engagement with `collaboration_mode = 'Collaborative'`, `coalition_role = 'Passive Signatory'`, and its objective | insert an evidence assessment with `influence_level = 3`, `validation_status = 'Pending Review'`, `external_confounders = 'none known'` | A 23514 error whose message starts `Influence level 3 exceeds max_allowed_influence 2 for coalition_role Passive Signatory (engagement_id=` | holdout |
| AC-18 | Stack DB, fixture engagements A and B, objective O of A | insert an evidence assessment with `objective_id = O`, `engagement_id = B`, `influence_level = 1` | A 23514 error whose message is `Objective <O> belongs to engagement <A>, not <B>` | holdout |
| AC-19 | Stack DB, fixture engagement (`Collaborative`, `Lead Engager`) with an evidence assessment at level 4 (`Approved`, validator differs) | `UPDATE stw_engagements SET coalition_role = 'Passive Signatory'` | A 23514 error whose message is `Cannot downgrade coalition_role to Passive Signatory (max_allowed_influence=2) while engagement <e> has evidence assessment at influence_level 4`; the role stays `Lead Engager` | holdout |
| AC-20 | Stack DB, objective O of engagement A with one evidence assessment, engagement B | `UPDATE stw_objectives SET engagement_id = B WHERE objective_id = O` | A 23514 error whose message is `Cannot reparent objective <O> from engagement <A> to <B> while evidence assessments exist` | holdout |
| AC-21 | Stack DB, fixture engagement and objective | insert evidence at level 3 with `validation_status = 'Not Required'`; separately at level 3 with `validation_status = 'Pending Review'` and `external_confounders = '  '` | First: a 23514 error naming `ck_stw_evidence_l3_validation_req`. Second: naming `ck_stw_evidence_l3_confounders` | holdout |
| AC-22 | Stack DB, fixture engagement and objective | insert evidence at `influence_level = 1` with `assessed_by = 'Ana'`, `validator_name = ' ana '`; separately at level 1 with `assessed_by = ' Model '` | First: a 23514 error naming `ck_stw_evidence_four_eyes`. Second: naming `ck_stw_evidence_no_model` | holdout |
| AC-23 | Stack DB, fixture engagement and objective | insert evidence at level 2, read it; insert evidence at level 3 without `validation_status`, read it | `validation_required` is `false`, then `true`; the level-3 row's `validation_status` is `Pending Review` | holdout |
| AC-24 | Stack DB, fixture engagement | insert `stw_activities` rows with `e6_interaction_type = 'advocacy_pressure'`: (a) `workflow_status = 'approved'`, `approved_by` NULL; (b) `approved_by = 'Bo'`, `logged_by = 'bo'`; (c) `logged_by = 'model'`, `workflow_status = 'draft'` | (a) a 23514 error naming `ck_stw_activities_e6_advocacy_gate`; (b) naming `ck_stw_activities_e6_four_eyes`; (c) naming `ck_stw_activities_no_model_approver` | holdout |
| AC-25 | Stack DB | insert `stw_selection_reviews` rows: (a) `analyst_id = 'Ana'`, `company_uuid` and `legacy_issuer_id` NULL; (b) a fresh `company_uuid`, `four_eyes_required = true`, `analyst_id = 'Ana'`, `ratified_by = 'ANA'`; insert `stw_programme_lifecycle_events` (c) a fresh `company_uuid`, `programme_id = 'climate'`, `actor_id = 'Ana'`, `action = 'TERMINATE'`, no `exit_reason_code`; insert `stw_report_runs` (d) `e8_style_status = 'flagged'`, `ratified_by = 'Bo'` | (a) a 23514 error naming `ck_stw_selection_reviews_company_ref`; (b) `ck_stw_selection_reviews_four_eyes`; (c) `ck_stw_lifecycle_terminate_exit_code`; (d) `ck_stw_report_runs_e8_gate` | holdout |
| AC-26 | A database at `0003_semantic_layer_slice1` with one `stw_commitments` row `status = 'legacy'` and one `stw_objectives` row `status = 'legacy'` | `alembic upgrade head` | Exit 0; both rows still there with `status = 'legacy'`; inserting a new `stw_commitments` row with `status = 'legacy'` fails with a 23514 error naming `ck_stw_commitments_status` | unit |
| AC-27 | Head DB | `alembic downgrade -1` | Exit 0; `arp db current` prints `0003_semantic_layer_slice1`; none of the 12 tables, 3 views, 3 functions or 3 triggers exists | unit |
| AC-28 | Head DB after AC-27 | AC-7's query, `SELECT conname FROM pg_constraint` and `SELECT indexname FROM pg_indexes` for the 8 extended tables | Each equals the result on a database at `0003_semantic_layer_slice1` | unit |
| AC-29 | Slice 1 PR head | `git diff origin/main -- backend/arp/db/postgres_models.py backend/arp/db/models.py backend/arp/storage` and `python -c "import arp.db.models; from arp.db.postgres_models import Base; print(sorted(set(Base.metadata.tables) & {<the 12 names>}))"` | Empty diff; prints `[]` | unit |
| AC-30 | Stack DB | `SELECT column_name FROM information_schema.columns WHERE table_name = 'v_voice_layer_a_external' ORDER BY ordinal_position` | Exactly the 50 VOICE columns in the order under Views | holdout |
| AC-31 | Stack DB | same for `v_voice_layer_a_internal_audit` | The 50 VOICE columns, then `proposed_influence_level` (51) | holdout |
| AC-32 | Stack DB | same for `v_portfolio_issuer_risk_hotspots` | Exactly the 16 hotspots columns in the order under Views | holdout |
| AC-33 | Stack DB, fixture engagement (default coalition) with objective O, no evidence | `SELECT reporting_gate_status, reportable_influence_level, derived_voice_category FROM v_voice_layer_a_external WHERE objective_id = O` | One row: `IN PROGRESS - UNSCORED`, NULL, `Pending Assessment` | holdout |
| AC-34 | As AC-33 plus evidence at level 3, `Pending Review`, `influence_rationale = 'R1'` | query `v_voice_layer_a_external` for O | `HELD - PENDING VALIDATION`, NULL, `Pending Assessment`; `influence_rationale` = `Held pending four-eyes validation` | holdout |
| AC-35 | Same data as AC-34 | query `v_voice_layer_a_internal_audit` for O | `HELD - PENDING VALIDATION`; `influence_rationale` = `R1`; `proposed_influence_level` = 3 | holdout |
| AC-36 | As AC-33 plus evidence at level 3, `Approved`, `assessed_by = 'Ana'`, `validator_name = 'Bo'` | query `v_voice_layer_a_external` for O | `REPORTABLE`, 3, `Contributory` | holdout |
| AC-37 | As AC-36 but level 4 and the objective's `ambition_level = 'Strategic'` | same | `REPORTABLE`, 4, `Transformation` | holdout |
| AC-38 | As AC-36 but level 4 and `ambition_level = 'Transparency'` | same | `REPORTABLE`, 4, `Contributory` | holdout |
| AC-39 | As AC-33 plus evidence at level 2, `Pending Review` | same | `REPORTABLE`, 2, `Signal` | holdout |
| AC-40 | As AC-33 plus evidence at level 3, `Revision Requested` | same | `REVISION REQUESTED`, NULL, `Pending Assessment` | holdout |
| AC-41 | As AC-33 plus two evidence rows for O: level 2 dated 2026-01-01, level 3 `Approved` (validator differs) dated 2026-02-01 | same | One row: `assessment_date` 2026-02-01, `reportable_influence_level` 3 | holdout |
| AC-42 | Fixture engagement with `interaction_class = 'Dialogue'` and objective O | query both VOICE views for O | External: 0 rows. Internal audit: 1 row, `derived_voice_category` = `N/A (Dialogue)` | holdout |
| AC-43 | Fixture engagement with `company_uuid` NULL and objective O | query both VOICE views for O | 0 rows in each | holdout |
| AC-44 | As AC-33; the company has `company_identifiers` LEI `L1` (valid_to NULL) and LEI `L0` (valid_to set); O is linked to one `vote_items` row with two `vote_decisions`, `source_accession` `0000000001-26-000001` and `0000000002-26-000002`, one `against_management = true` | query `v_voice_layer_a_external` for O | `lei` = `L1`; `linked_votes_count` = 2; `votes_against_mgmt` = 1; `sec_npx_accessions` = `0000000001-26-000001; 0000000002-26-000002` | holdout |
| AC-45 | Stack DB; a fresh company held (`holdings.kind = 'portfolio'`) by one fresh `portfolio_id` at `as_of_date` 2026-01-31 (market_value_eur 10) and 2026-02-28 (two securities: 60,000,000.00 with `asset_class = 'equity'` and 45,000,000.00 with `asset_class = 'corporate_bond'`); a test-created `fields` and `field_definitions` row `composite_risk_score` version 1, and one `field_observations` row for the company with that field, `value_state = 'found'`, `canonical_value = 72`, `period_end = 2026-02-28` | `SELECT as_of, aggregated_eur, equity_eur, is_critical_hotspot FROM v_portfolio_issuer_risk_hotspots WHERE company_id = <it>` | `2026-02-28`, `105000000.00`, `60000000.00`, `true` | holdout |
| AC-46 | As AC-45 but the `corporate_bond` holding at 2026-02-28 is 44,999,999.99 | same | `aggregated_eur` = `104999999.99`, `is_critical_hotspot` = `false` | holdout |
| AC-47 | As AC-45, plus engagements E1, E2, E3 whose `company_uuid` is the AC-45 company (only the columns that existed on `main` given, plus those named): E1 (`case_status = 'Active'`, `updated_at` 2026-01-01), E2 (`case_status` NULL, `status = 'open'`, `updated_at` 2026-03-01), E3 (`case_status = 'Closed - Achieved'`, `updated_at` 2026-04-01) | read `active_engagement_id` | `E2`; with E2 deleted, `E1`; with E1 also deleted, NULL | holdout |
| AC-48 | Stack DB | `POST /api/engagement/records` `{"company_id":"ac48co","name":"AC48"}`, then `POST /api/engagement/records/ac48co/issues?name=AC48` `{"theme":"climate_mitigation"}` | Both 200; the first body has `company_id` = `ac48co`; the second has keys `record` and `issue_id`; the `stw_engagements` row with `engagement_id` = that `issue_id` has `interaction_class = 'Engagement'`, `voice_eligible = true`, `max_allowed_influence = 5` | holdout |
| AC-49 | Head DB | `arp db check-postgres` | Exit 0; last line starts `Current --` | unit |
| AC-50 | Any | `cd backend && ARP_POSTGRES_DSN=postgresql+psycopg://u:p@127.0.0.1:1/none alembic upgrade head --sql` | Exit 0; output contains `CREATE OR REPLACE VIEW v_voice_layer_a_external`, `CREATE TRIGGER trg_stw_evidence_role_cap` and `INSERT INTO stw_programmes` | unit |
| AC-51 | Slice 1 PR head, `ARP_TEST_POSTGRES_DSN` set | `cd backend && python3 -m pytest tests/test_stewardiq_slicing_guards.py -q` | 10 passed, 0 skipped | unit |
| AC-52 | Slice 1 PR head | `python3 .github/scripts/ci_changes.py --selftest`; and `jobs(["frontend/src/features/stewardiq/x.tsx"])` | Self-test exits 0; `jobs(...)` returns backend `True`, frontend `True` | unit |
| AC-53 | The issue of AC-48 | `POST /api/engagement/records/ac48co/issues/{issue_id}/log-outreach-sent` `{"summary":"s"}`; `POST .../log-meeting-summary-validated` `{"summary":"m","commitments":["c1"]}`; then `POST .../verify-commitment` `{"commitment_id": <the new commitment's id>}` | Each returns 200; every `stw_activities` row written for the issue has `e6_interaction_type = 'informational'` and `workflow_status = 'draft'` | holdout |

Must not change: existing columns and rows of the 8 extended tables (AC-7, AC-26, AC-28); the ORM models and
`STEWARDSHIP_TABLES` (AC-29, parent AC-10); the engagement API (AC-48, AC-53); `arp db check-postgres`'s verdict
(AC-49); routes and responses (parent AC-11, `openapi.json` byte-identical); layer rules (parent AC-1). The
parent spec's AC-1 to AC-14 apply to this PR as well.

## Non-goals

- Any route, page, store, ORM class or CLI command that reads or writes the new tables (slices 2 to 11).
- Four-eyes in the application layer (slice 2); these CHECKs are the database's last line, not the API's 403.
- Programme membership (`ProgrammeLog` stays on `app_documents`), notes, triggers, tiers, escalation, policy
  versions, ballot override.
- Making `0001_baseline` independent of today's ORM, or making `ensure_schema` aware of Alembic.
- Importing data into the new tables, or backfilling `company_uuid` on existing rows.
- `arp db companies merge` repointing the `company_uuid` columns `0004` adds (they are not on `Base`, so it does
  not see them); a later slice that writes them does that.
- Changing, rebasing or closing PR #63.
