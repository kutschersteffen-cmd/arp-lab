# StewardIQ: split PR #63 into small v2 PRs

Date: 2026-11-28
Slug: stewardiq-slicing-design
Risk: this spec PR is `risk:low` (one docs file). Each slice PR carries the risk label its row in the Slices
table below gives.

Status: **approved by the owner on 2026-11-28** (button, on head `947a2fe`). Scope "core without the removed features" chosen by the owner
on 2026-11-28 (button).

## Summary

ARP v2 is the modular-monolith refactor of ARP (layer rules in `.github/scripts/arch_guard.py`, schema through
Alembic, five bounded contexts under `backend/arp/domains/`). PR #63 brings StewardIQ, the stewardship product,
into v2 in one 67k-line commit. This spec replaces that PR with 13 smaller PRs (slices), each with its own spec,
so the owner can review and merge StewardIQ in steps, and so v2's rules and removals hold in every step.

## Why

PR #63 (`feat/stewardiq-consolidated`, head `d179f8d`) puts the whole "StewardIQ Consolidated Master Plan"
(M0 to M5, features F01 to F36) into one commit: 155 files, +67,092 / -11,308 lines. It cannot merge as it is:

- **CI is red** (backend, frontend diff-cover 76 %, E2E, image builds). Only `arch_guard` is green.
- **No spec and no `risk:` label**, although it touches auth (OIDC, RBAC) and schema (18 new `stw_*` tables):
  by the steward table that is `risk:high`, and the holdout gate has no rows to run.
- **Schema outside Alembic.** `backend/arp/db/stewardship_schema.py` (1,441 lines) adds tables, generated
  columns, CHECKs, three triggers and three views as "idempotent SchemaSteps". v2 changes schema through
  `backend/migrations/versions/` (`0001_baseline`, `0002_signal_store_desk_uploads` so far).
- **Code in legacy packages, plus new shims.** About 40 new modules land in `arp/stewardship/**`,
  `arp/portfolio/**` and `arp/api/routers/stewardship_*`, none in `arp/domains/stewardiq/`. The six
  `arp/engagement/*.py` files become 5-line re-export shims, and `arp/storage/stewardship_{schema,models}.py`
  two more.
- **It brings back what v2 removed** in PRs #37 and #40: Tiers (`tiers.py`, `tiers_store.py`,
  `stw_tier_assignments`), the Escalation ladder (`escalation.py`, `stw_escalation_changes`), Policy Studio as
  "Policy Simulator" (`policies*.py`, `policy_graph.py`, `stw_policy_versions`, `gorules_recommendation`
  fields), `zen-engine` (Python and WASM) and `frontend/.npmrc`.
- **Some of it is already on `main`.** F32 (schedulers in `arp worker run`, advisory-lock leader) shipped
  before #63. The F34 hot-path targets (`waiting.py:15`, `argus/documents.py:132`, `review/decide.py:178`)
  carry no `# shortcut:` comment on `main`. F04 imports JSONL logs that v2 already moved to `app_documents`.
- **Its own test suite is not v2's gate.** `backend/tests/e2e_stewardiq/**` and `frontend/tests/e2e_stewardiq/**`
  (about 19,000 lines, "448 opaque-box tests") were written by the same run that wrote the code, which is what
  the holdout repo exists to avoid. `PROJECT.md`, `TEST_INFRA.md` and `TEST_READY.md` are that run's state files.

## Goals

- G1: StewardIQ lands as small PRs, each with its own approved spec and risk label (AC-12, Slices table).
- G2: Every slice keeps v2's layer rules and adds no shims (AC-1, AC-7, AC-13, AC-14).
- G3: Schema changes go only through Alembic (AC-5, AC-6).
- G4: The features v2 removed stay removed (AC-2, AC-3, AC-4, AC-8, AC-9).
- G5: Moving code changes no route or response (AC-11).

Anti-goals: rebuilding #63's own test suite; re-adding Tiers, Escalation, Policy Studio or voting execution;
merging #63's branch.

## Decision: what stays, what goes

| #63 feature | Verdict | Reason |
|---|---|---|
| F01 environment bootstrap | **drop** | Session setup, not product code. `ensure-deps.sh` already covers it. |
| F02 four-eyes RBAC, `'model'` actor guard | **keep**, slice 2 | Maps onto `arp.core.auth` roles; v2 has no stewardship four-eyes yet. |
| F03 `company_uuid` on `stw_*` / `vote_*` | **keep**, slice 1 | Needed by every view and by the War-Room. |
| F04 JSONL → Postgres import | **drop** | v2 stores those logs in `app_documents` (`JsonDocumentRepo`); there is no JSONL left to import. |
| F05 schema, constraints, triggers, views | **keep**, slice 1 | As one Alembic revision, only for tables of kept features. |
| F06 built-in programmes | **keep** as a 6-row lookup `stw_programmes`; **drop** `stw_case_programmes` | Membership stays in `ProgrammeLog`. |
| F07, F08 objective library, expectations, assessments | **keep**, slice 1 (tables) and slice 6 (API) | |
| F09 sector material risks ↔ `barrier_facts` | **keep**, slice 1 (table) and slice 7 (War-Room) | |
| F10, F11 VOICE gate, role caps, evidence triad, validation | **keep**, slice 1 | Core of FIR VOICE reporting. |
| F12 E6 activity gate, watchdog commitments | **keep**, slice 1 | |
| F12 escalation ladder (`stw_escalation_changes`, `escalation.py`) | **drop** | Removed in v2 PR #40. |
| F13 objective ↔ vote links | **keep**, slice 1 | Read-only N-PX provenance; no voting execution. |
| F14 selection reviews, lifecycle events, client exceptions, report runs | **keep**, slice 1 | |
| F14 `stw_tier_assignments`, `stw_policy_versions` | **drop** | Tiers and Policy Studio removed in v2 PR #40. |
| F14 `stw_notes`, `stw_triggers` | **drop** | `NoteLog` and `TriggerStore` stay on `app_documents`. |
| F15 views `v_voice_layer_a_external`, `v_voice_layer_a_internal_audit`, `v_portfolio_issuer_risk_hotspots` | **keep**, slice 1 | |
| F16 router split, fold `arp/engagement` | **keep**, slice 3 | Into `arp/domains/stewardiq/`, with no shims. |
| F17, F18 `ChartSpec`, `arp portfolio chart` | **keep**, slice 4 | |
| F19, F20 `POST /api/portfolio/ask`, `GET /api/portfolio/monitor` | **keep**, slice 5a | |
| F21 Portfolio Monitor page | **keep**, slice 5b | |
| F22, F23 Selection Workbench (lifecycle API and page) | **keep** without the GoRules recommendation diff, slice 6 | No policy engine in v2. |
| F24, F25 Issuer War-Room | **keep** without the Escalation ladder and without Ballot Override, slice 7 | Escalation and voting execution were removed in v2. |
| F26 Triage Inbox | **keep**, slice 8 | |
| F27 Policy Simulator, `zen-engine`, `.npmrc` | **drop** | Policy Studio and `zen-engine` were removed in v2 PR #40. |
| F28 navigation consolidation | **keep**, last slice (11) | Only once the pages it links exist. |
| F29 Client Overlay, `MandateContext` | **keep**, slice 9 | |
| F30, F31 Reporting Layer A and Layer B | **keep**, slices 10a and 10b | |
| F32 worker extraction | **drop** | Already on `main`. Heartbeat-based turn reaping, if still wanted, gets its own spec. |
| F33 OIDC (`ARP_AUTH_MODE=oidc`) | **later**, own spec | Platform auth, not StewardIQ; `risk:high` on its own. |
| F34 hot-path fixes, `legacy_companies` retirement | **later**, own spec | The cited shortcuts are not on `main`; re-check before any work. |
| F35, F36 `e2e_stewardiq` suites, `PROJECT.md`, `TEST_*.md` | **drop** | Hidden rows in `holdout` plus each slice's own tests replace them. |

## Rules for every slice

1. **One slice, one PR**, off `main`, with a `Spec:` line naming that slice's own spec (rule 7).
2. **Placement.** New backend code goes under `backend/arp/domains/stewardiq/` (for example `rbac.py`,
   `voice/`, `agents/`, `lifecycle/`); HTTP routes stay in `arp/api/routers/`, wiring in `arp/api/deps.py`
   and `arp/runtime/`. Other domains reach it only through `arp.domains.stewardiq.public`. Frontend code goes
   under `frontend/src/features/stewardiq/`. `arch_guard.py --strict` stays green with an empty allowlist.
3. **No shims.** A moved module's importers (in `backend/arp`, `backend/tests` and `backend/scripts`) are
   updated in the same PR; no file is left behind that only re-exports.
4. **Schema only through Alembic.** Every DDL change is one new revision in `backend/migrations/versions/` with
   a working `downgrade()`. No new `SchemaStep`, no DDL at app start.
5. **Removed stays removed.** No slice adds `zen-engine`, `@gorules/*`, GoRules fields, `frontend/.npmrc`,
   tiers, escalation, policy publishing or voting execution. Routes still on `main` (for example
   `POST /api/stewardship/policies/{id}/versions` or `POST /api/engagement/records/{id}/issues/{id}/escalate`)
   stay as they are: this rule forbids additions, not moving existing code.
6. **Code may come from #63's branch** (`feat/stewardiq-consolidated`), copied onto today's `main`, never by
   merging that branch.
7. **Every slice gets its own spec first** (`docs/superpowers/specs/<date>-stewardiq-<slice>-design.md`, with its
   own `## Acceptance` table, spec-critic pass and owner approval). #63 has no spec, so nothing in it has an
   agreed definition of done. This spec fixes only scope, order and the rules every slice keeps.
8. **API contract.** A slice that changes a request or response model regenerates `openapi.json` and
   `schema.gen.ts` in the same PR.
9. **Guard test.** Slice 1 adds `backend/tests/test_stewardiq_slicing_guards.py`, one test per row AC-1 to AC-10
   below (AC-6, AC-8 and AC-9 skip without `ARP_TEST_POSTGRES_DSN`). From then on the backend CI job runs it on
   every slice PR.

## Slices

| Slice | PR contents | Risk | Own spec must answer |
|---|---|---|---|
| 1 | Alembic revision `0003_stewardiq_voice`: `company_uuid` FKs to `companies(id)` on `stw_companies`, `stw_engagements`, `vote_meetings`, `vote_items`, `vote_decisions`; new columns on `stw_engagements`, `stw_objectives`, `stw_activities`, `stw_commitments`; the 12 new tables below; generated columns, CHECKs, role-cap, downgrade and reparent triggers, the 3 views; 6 seed rows in `stw_programmes`; the guard test (rule 9) | `risk:high` | How the new ORM classes stay out of `0001_baseline`'s `create_all`; whether `arp db init-postgres` and `e2e_stack.sh` run `upgrade_head`; the column list per table; which CHECK values go with the dropped features (`escalation_lever`, `*_override`, `tier_*`, `policy_versions`); the hotspots view's ORDER BY without `coverage_tier` and escalation step |
| 2 | Four-eyes RBAC for stewardship approvals (`arp/domains/stewardiq/rbac.py`), `'model'` actor guard | `risk:high` | The approval routes, author and approver fields, 403 messages, order of the `model` and four-eyes checks |
| 3 | Split `api/routers/stewardship.py`; move `arp/engagement/*` into `arp/domains/stewardiq/agents/` and update every importer | `risk:normal` | Target router files and the module map |
| 4 | `ChartSpec` schema, Vega-Lite renderer, `arp portfolio chart` | `risk:high` | |
| 5a | `GET /api/portfolio/monitor`, `POST /api/portfolio/ask` | `risk:high` | |
| 5b | Portfolio Monitor page | `risk:normal` | |
| 6 | Selection Workbench: lifecycle and expectations API, page | `risk:high` | |
| 7 | Issuer War-Room | `risk:normal` | |
| 8 | Triage Inbox | `risk:normal` | |
| 9 | Client Overlay, mandate switcher | `risk:normal` | |
| 10a | Reporting Layer A (ledger, CSV, PDF) | `risk:normal` | |
| 10b | Reporting Layer B with E8 style gate | `risk:normal` | |
| 11 | Navigation and hash redirects for the new workspaces | `risk:normal` | |

`risk:high` reasons: schema (1), permissions (2, 6), portfolio maths (4, 5a). A later push that touches a
`risk:high` path relabels the PR, as the steward skill says.

Order: 1, then 2 and 3 (one after the other, either order; both touch `arp/domains/stewardiq/`), then 4, 5a, 5b,
6, 7, 8, 9, 10a, 10b, 11. Slices 6 to 10b need slice 1's tables and slice 2's guard; slice 11 needs every page
it links.

### Slice 1 tables

New (12): `stw_programmes`, `stw_objective_library`, `stw_programme_expectations`, `stw_programme_assessments`,
`stw_sector_material_risks`, `stw_evidence_assessments`, `stw_validation_events`, `stw_objective_vote_links`,
`stw_selection_reviews`, `stw_programme_lifecycle_events`, `stw_client_exceptions`, `stw_report_runs`.

Not created: `stw_case_programmes`, `stw_notes`, `stw_triggers`, `stw_tier_assignments`, `stw_escalation_changes`,
`stw_policy_versions`. `STEWARDSHIP_TABLES` keeps its 11 entries. The starting point for definitions is
`backend/arp/db/stewardship_schema.py` on `d179f8d`; slice 1's own spec lists what it keeps.

## Acceptance

These rows hold for every slice PR built under this plan; each slice's own spec adds the rows for its behaviour.
"`main`" is `main` at the PR's merge base. "Head DB" is an empty database at `ARP_TEST_POSTGRES_DSN` after
`cd backend && alembic upgrade head`. AC-1 to AC-10 run in the guard test (rule 9); AC-11 to AC-14 are checked
by the slice's `Code review (factory)` and listed in its PR.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Any slice PR | `python3 .github/scripts/arch_guard.py --strict` | Exit 0 | unit |
| AC-2 | Any slice PR | `grep -n zen-engine backend/pyproject.toml` | Exit 1 | unit |
| AC-3 | Any slice PR | `git grep -n -i gorules -- 'backend/arp/*.py' 'frontend/src/*.ts' 'frontend/src/*.tsx' frontend/package.json frontend/package-lock.json` (a CSS comment on `main` mentions `@gorules/jdm-editor` and is out of scope) | Exit 1 | unit |
| AC-4 | Any slice PR | `test -e frontend/.npmrc` | Exit 1 | unit |
| AC-5 | Any slice PR | count the `SchemaStep(` entries in `PRE_CREATE_STEPS` and `SCHEMA_STEPS` of `backend/arp/db/postgres_schema.py` | Same count as on `main` | unit |
| AC-6 | Head DB | `alembic downgrade -1`, then `alembic upgrade head`, then `arp db current` | All exit 0; `current` prints the newest revision id in `backend/migrations/versions/` | unit |
| AC-7 | Any slice PR | list the `.py` files it adds under `backend/arp`, except `__init__.py` files that are empty or hold only a docstring | None of them consists only of a docstring, `import` / `from ... import` lines and `__all__` | unit |
| AC-8 | Head DB | `SELECT tablename FROM pg_tables WHERE tablename IN ('stw_case_programmes','stw_notes','stw_triggers','stw_tier_assignments','stw_escalation_changes','stw_policy_versions')` | 0 rows | unit |
| AC-9 | Head DB | `SELECT table_name, column_name FROM information_schema.columns WHERE table_name LIKE 'stw\_%' AND (column_name IN ('current_escalation_step','gorules_recommendation') OR column_name LIKE 'tier\_%')` | 0 rows | unit |
| AC-10 | Any slice PR | `cd backend && python -c "from arp.db.postgres_models import STEWARDSHIP_TABLES; print(len(STEWARDSHIP_TABLES))"` | Prints `11` | unit |
| AC-11 | Slice 1 or slice 3 PR head | `cd backend && python scripts/export_openapi.py`, compare with `frontend/src/api/openapi.json` on `main` | Byte-identical | unit |
| AC-12 | Any slice PR | read its description and labels | Exactly one `Spec: <slug>` line, `<slug>` is not `stewardiq-slicing-design` and names a spec on `main`; its `risk:` label is at least the one in its Slices row (low < normal < high) | unit |
| AC-13 | Slice 3 PR head | `test -d backend/arp/engagement` | Exit 1 | unit |
| AC-14 | Slice 3 PR head | `git grep -n -e 'arp\.engagement' -e 'from arp import engagement' -- backend` | Exit 1 | unit |

Must not change: layer rules (AC-1); routes and responses in slices 1 and 3 (AC-11); the 11 `STEWARDSHIP_TABLES`
(AC-10); the removed features stay removed (AC-2, AC-3, AC-4, AC-8, AC-9). Slice 2 may change only the
`responses` of the routes its own spec lists.

All rows are `unit` on purpose: they are repo and CI facts, not product behaviour. Product rows, with their
`holdout` tests, come with each slice's own spec.

## Non-goals

- Changing, rebasing or closing PR #63. The owner decides its fate once slice 1 merges.
- OIDC, worker changes, `legacy_companies` retirement (later, own specs).
- Any Tier, Escalation, Policy Studio or voting execution feature.
- The exact behaviour of any slice: that belongs to each slice's own spec.
