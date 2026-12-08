# StewardIQ slice 6: Selection Workbench (lifecycle and expectations API, page)

Date: 2026-11-29
Slug: stewardiq-selection-workbench-design
Parent: [`2026-11-28-stewardiq-slicing-design.md`](2026-11-28-stewardiq-slicing-design.md) (slice 6 of 13)
Risk: this spec PR is `risk:low` (one docs file). The slice 6 PR it describes is `risk:high` (permissions).

Status: **approved** (Owner-Regel 2026-11-29, Selbstfreigabe nach spec-critic: Steffen chose "Ja, selbst freigeben" on
2026-11-29 11:40 UTC). spec-critic: round 1 14 findings, round 2 4 findings, all fixed.

## Summary

The Selection Workbench is where an analyst decides, per company and per engagement programme (climate, nature,
governance, ai, supply_chain, norm_violations), whether the house starts, continues, ends or declines engagement.
The analyst stages the decisions as one review; a second person ratifies it when it starts or ends engagement
(four-eyes, slice 2's `check_approval`). Ratifying writes one row per decision into
`stw_programme_lifecycle_events`, which is from then on the record of which programmes are active for which company.
Next to the decisions the page shows the programme's house expectations and the latest assessment of each for that
company, and lets the analyst record an assessment by hand.

Slice 1 (`0004_stewardiq_voice`) already created every table this slice uses and seeded the six programmes; this
slice adds no migration and no ORM class.

Source: PR #63's `backend/arp/api/routers/stewardship_lifecycle.py`, `stores/selection_store.py`,
`frontend/src/pages/steward/SelectionWorkbench.tsx` and `lib/selectionWorkbench.ts` (`d179f8d`), without what v2
removed or what belongs to other slices: coverage tiers and the tier recommendation, GoRules/ZEN and
`stw_policy_versions`, escalation steps, `stw_case_programmes`, the capacity budget (needs tiers), the batch ratify,
client-overlay flags (slice 9), the Portfolio Monitor's risk scores (slice 5a) and creating engagements or objectives
on ratification.

## Why

- StewardIQ has the lifecycle tables since slice 1 but nothing reads or writes them; which programmes a company is
  in lives nowhere in v2's Postgres model.
- Starting or ending engagement is a house decision that FIR VOICE reporting must be able to show was taken by two
  people. The tables' CHECKs enforce four-eyes at the database; the API must refuse it earlier with a clear `403`.
- `TERMINATE` without a structured exit reason makes later reporting impossible (rule R7); the table CHECK exists,
  the API must answer `422` with the allowed codes before the database refuses.

## Goals

- G1: An API lists candidates per queue, returns one company's dossier, and stages, withdraws and ratifies a review
  (AC-1 to AC-25).
- G2: Ratification follows four-eyes for `INCLUDE` and `TERMINATE` with slice 2's messages (AC-17 to AC-22).
- G3: Programme expectations can be listed, added and seeded, and assessed per company (AC-26 to AC-34).
- G4: A Selection Workbench page drives the whole flow (AC-35 to AC-41).
- G5: Nothing outside the new routes changes (AC-42 to AC-47).

Anti-goals: tiers, escalation, GoRules, policy versions, capacity, batch ratify, client overlays, risk scores,
creating `stw_engagements` or `stw_objectives` rows, any Alembic revision or ORM class, navigation consolidation
(slice 11).

## Decisions

**D1. Placement.** SQL lives in `backend/arp/domains/stewardiq/lifecycle.py` (functions taking a SQLAlchemy
`Session`, using `sqlalchemy.text()`; no ORM classes for 0004 tables) and is imported
directly by the router and the CLI (entrypoints); `public.py` does not re-export it, because `public` importing the
`arp.domains.stewardiq` package is a package cycle for `arch_guard`. Routes live in a new area router `backend/arp/api/routers/stewardship_lifecycle.py`
(prefix `/api/stewardship`), included by `backend/arp/api/routers/stewardship.py`. The default expectations file is
`backend/arp/domains/stewardiq/data/default_expectations.json`. The page is
`frontend/src/features/stewardiq/SelectionWorkbench.tsx`, exported lazily from `features/stewardiq/index.ts`.

**D2. Active programmes.** For a company and programme, take the lifecycle event with the latest `effective_at`
(ties: greatest `lifecycle_event_id`). The programme is *active* if that event's `action` is `INCLUDE` or `CONTINUE`;
with no event, or a latest `TERMINATE`, `DECLINE_MONITOR`, `PROPOSE` or `REMOVE`, it is not. `active_programmes` is
the sorted list of active programme ids.

**D3. Exposure.** `exposure_eur` of a company is the sum of `holdings.market_value_eur` over rows with
`kind = 'portfolio'`, `company_id` = the company, and `as_of_date` equal to the greatest `as_of_date` over all `kind = 'portfolio'` rows of the same
`portfolio_id` (any company; a company missing from a portfolio's latest snapshot gets nothing from it); `NULL` values count as 0. Rounded to 2 decimals; `0.0` without holdings.

**D4. Open review.** A company's *open review* is its `stw_selection_reviews` row with `review_status` in
(`Staged`, `Pending_Four_Eyes`). At most one exists per company (D7 replaces it).

**D5. Actions and validation.** An action is `{programme_id, action, exit_reason_code, non_selection_rationale,
promoted_expectation_ids}` (`exit_reason_code` is kept only for `TERMINATE` and `non_selection_rationale` only for
`DECLINE_MONITOR`; for other actions both are stored as `null`) with `action` one of `INCLUDE`, `CONTINUE`, `TERMINATE`, `DECLINE_MONITOR`
(pydantic `Literal`, so other values answer FastAPI's own `422`). Staging checks, in this order, and answers `422`
with the first failing `detail`:

| # | Check | `detail` |
|---|---|---|
| 1 | `actions` is empty | `At least one lifecycle action is required` |
| 2 | a `programme_id` appears twice | `Programme <id> appears twice` |
| 3 | `programme_id` is not an active row of `stw_programmes` | `Unknown programme <id>` |
| 4 | `TERMINATE` with `exit_reason_code` missing or not one of the five | `TERMINATE needs exit_reason_code, one of: below_threshold_divested, consolidated, exclusion_referral, objectives_met, unresponsive_exhausted` |
| 5 | `DECLINE_MONITOR` with `non_selection_rationale` missing or blank after `strip()` | `DECLINE_MONITOR needs a non_selection_rationale` |
| 6 | `INCLUDE` or `DECLINE_MONITOR` on an active programme | `Programme <id> is already active for this company` |
| 7 | `CONTINUE` or `TERMINATE` on a programme that is not active | `Programme <id> is not active for this company` |
| 8 | a `promoted_expectation_ids` entry is not an active expectation of that programme | `Expectation <eid> does not belong to programme <id>` |

Checks run action by action in request order (all of check 1–2 first, then 3–8 per action). `coalition_role` must be
one of the five slice-1 values and `interaction_class` one of `Engagement`, `Dialogue`, `review_type` one of the four
slice-1 values (pydantic `Literal`s).

**D6. Four-eyes.** A review needs four-eyes (`four_eyes_required = true`, `review_status = 'Pending_Four_Eyes'`) when
any action is `INCLUDE` or `TERMINATE`; otherwise `four_eyes_required = false`, `review_status = 'Staged'`. Ratifying
a four-eyes review calls `check_approval(authors=[analyst_id], approver_id=principal.user_id,
approver_role=principal.role, action="selection ratification")` and maps `ApprovalRefused` to `403` with its message.
Ratifying a review without four-eyes calls `normalize_actor_id(principal.user_id)` (blank or `model` → `403` with its
message); the analyst may ratify it themselves.

**D7. Staging.** `PUT /lifecycle/{company_uuid}/stage` deletes the company's open review, if any, and inserts a new one
in the same transaction: `review_id` = `rev_` + 12 lowercase hex, `source 'app'`, `scope 'house'`, `analyst_id` =
`normalize_actor_id(principal.user_id)`, `exposure_eur_snapshot` = D3, `policy_version 'v0'`, the body's
`review_type`, `interaction_class`, `coalition_role`, `rationale_memo`, and the actions (after validation, in request
order, with defaults filled) in `extension_metadata.actions`.

**D8. Ratification.** In one transaction: re-run checks 3, 6 and 7 of D5 against the current active state (a failure
answers `409` with the same `detail`); insert one `stw_programme_lifecycle_events` row per action in stored order
(`lifecycle_event_id` = `lce_` + 12 lowercase hex, `source 'app'`, `review_id`, `company_uuid`, `company_name` =
`companies.name`, the action's fields, `actor_id` = the review's `analyst_id`, `validator_id` = the ratifier's
normalized id if it differs from `analyst_id`, else `NULL`, `effective_at` = the transaction's `now()` plus *n* microseconds for the *n*-th action, counting from 0, so the
history keeps stored order); set the review's `review_status
'Ratified'`, `ratified_by` = ratifier, `ratified_at = now()`. Nothing else is written.

**D9. Errors common to the `{company_uuid}` routes.** `company_uuid` is a `str` path parameter, parsed in the handler. Order of checks: role (`403`), then the body (FastAPI `422`), then the UUID (`422`), then the company (`404`), then D5 or the open-review `409`, then the four-eyes `403` (D6), then D8's `409`. A path value that is not a UUID answers `422`
`company_uuid must be a UUID`; a UUID with no `companies` row answers `404` `Unknown company <uuid>` (lowercase,
hyphenated). The role gates use the existing `require_role`, whose `403` is `Requires role '<role>' or higher`.

**D10. Default expectations.** `default_expectations.json` holds these 12 rows (field `expectation_rule` is one
sentence each, free text):

| `expectation_id` | `programme_id` | `title` | `ambition_level` | `display_order` |
|---|---|---|---|---|
| `exp_climate_targets` | climate | Science-based emission reduction targets | Strategic | 1 |
| `exp_climate_capex` | climate | Capex aligned with the transition plan | Operational | 2 |
| `exp_nature_deforestation` | nature | No-deforestation commitment across operations | Operational | 1 |
| `exp_nature_tnfd` | nature | TNFD-aligned nature disclosure | Transparency | 2 |
| `exp_gov_independence` | governance | Majority independent board | Operational | 1 |
| `exp_gov_pay` | governance | Executive pay linked to sustainability KPIs | Strategic | 2 |
| `exp_ai_policy` | ai | Published responsible AI policy | Transparency | 1 |
| `exp_ai_oversight` | ai | Board oversight of AI risks | Operational | 2 |
| `exp_sc_hrdd` | supply_chain | Human rights due diligence across tier-1 suppliers | Operational | 1 |
| `exp_sc_grievance` | supply_chain | Effective grievance mechanism | Operational | 2 |
| `exp_norm_remediation` | norm_violations | Remediation plan for the flagged violation | Strategic | 1 |
| `exp_norm_disclosure` | norm_violations | Public disclosure of remediation progress | Transparency | 2 |

`arp stewardship seed-expectations` inserts them with `ON CONFLICT (expectation_id) DO NOTHING` and prints
`Seeded <n> expectations (<m> already present)` with `n + m = 12`.

## API

All under `/api/stewardship`. `/api/stewardship/programmes` already belongs to the worklist (`stewardship_worklist.py`, `ProgrammeLog`), so the `stw_programmes` routes live under `/lifecycle/programmes`. Response models are pydantic classes, so `openapi.json` and `schema.gen.ts` are
regenerated (parent rule 8). Field order below is the JSON key order.

| Route | Role | Body | Response |
|---|---|---|---|
| `GET /lifecycle/programmes` | viewer | – | `{"programmes": [Programme]}` |
| `POST /lifecycle/programmes/{programme_id}/expectations` | approver | `{"title", "expectation_rule", "ambition_level": "Operational"}` | `Expectation` |
| `GET /lifecycle/candidates?queue=all&search=&limit=200` | viewer | – | `{"queue", "count", "candidates": [Candidate]}` |
| `GET /lifecycle/{company_uuid}/dossier` | viewer | – | `Dossier` |
| `POST /lifecycle/{company_uuid}/assessments` | analyst | `{"expectation_id", "status", "observed_value": null, "assessment_summary": null}` | `Assessment` |
| `PUT /lifecycle/{company_uuid}/stage` | analyst | `{"actions": [Action], "review_type": "initial_inclusion", "interaction_class": "Engagement", "coalition_role": "N/A (Individual)", "rationale_memo": ""}` | `Review` |
| `DELETE /lifecycle/{company_uuid}/stage` | analyst | – | `{"company_uuid", "withdrawn"}` |
| `POST /lifecycle/{company_uuid}/ratify` | analyst | – | `{"review_id", "review_status", "ratified_by", "events": [Event]}` |

Shapes (the names are labels, not class names: every new pydantic class is prefixed `Sel`, e.g. `SelCandidate`,
`SelProgramme`, `SelReview`, so no name already in `main`'s `components.schemas` is reused):

- `Programme` = `{programme_id, label, description, expectations: [Expectation]}`; active programmes only, ordered by
  `programme_id`; expectations active only, ordered by `display_order`, then `expectation_id`.
- `Expectation` = `{expectation_id, programme_id, title, expectation_rule, ambition_level, display_order}`. A new one
  gets `expectation_id` = `exp_` + 12 lowercase hex and `display_order` = the programme's greatest + 1 (1 if none).
  `title` or `expectation_rule` blank after `strip()` → `422` `title and expectation_rule must not be blank`; unknown
  or inactive programme → `404` `Unknown programme <id>`; `ambition_level` outside the three slice-1 values →
  FastAPI `422`.
- `Candidate` = `{company_uuid, name, sector, country, exposure_eur, active_programmes, open_review}`;
  `open_review` is `null` or `{review_id, review_status, analyst_id, four_eyes_required, action_count}`.
  The universe is every `companies` row, ordered by `exposure_eur` descending, then `name`, then `company_uuid`.
  `queue`: `all` (everything), `inclusion` (`active_programmes` empty), `continuation` (not empty), `staged`
  (`open_review` not `null`); any other value → `422`
  `queue must be one of: all, inclusion, continuation, staged`. `search` keeps rows whose `name` contains it,
  case-insensitive, after `strip()`; empty keeps all. `limit` (1 to 1000, else FastAPI `422`) cuts after filtering;
  `count` is the number returned.
- `Dossier` = `{company: Candidate, programmes: [DossierProgramme], history: [Event], open_review: Review | null}`.
  `DossierProgramme` = `{programme_id, label, active, expectations: [DossierExpectation]}` in `GET /lifecycle/programmes`
  order; `DossierExpectation` = `Expectation` fields plus `{status, observed_value, assessment_summary, assessed_by,
  assessed_at}` from the company's latest assessment of it (latest `assessed_at`, ties greatest `assessment_id`), or
  `status "No Data"` and the other four `null`. `history` is every lifecycle event of the company, newest first
  (`effective_at` desc, then `lifecycle_event_id` desc).
- `Assessment` = `{assessment_id, expectation_id, status, source_kind, observed_value, assessment_summary,
  assessed_by, assessed_at}`; `assessment_id` = `pas_` + 12 lowercase hex, `source_kind "MANUAL"`, `assessed_by` =
  `normalize_actor_id(principal.user_id)` (blank or `model` → `403` with its message). `status` one of `Met`,
  `Partial`, `Gap`, `Broken`, `No Data` (else FastAPI `422`); unknown or inactive `expectation_id` → `404`
  `Unknown expectation <id>`.
- `Action` = `{programme_id, action, exit_reason_code: null, non_selection_rationale: null,
  promoted_expectation_ids: []}`.
- `Review` = `{review_id, company_uuid, review_type, review_status, analyst_id, four_eyes_required,
  interaction_class, coalition_role, rationale_memo, exposure_eur_snapshot, actions: [Action], created_at}`.
- `Event` = `{lifecycle_event_id, programme_id, action, exit_reason_code, actor_id, validator_id, review_id,
  effective_at}`. Timestamps are ISO 8601 with offset.
- `DELETE …/stage` deletes the open review if there is one: `withdrawn` is `1` or `0`.
- `POST …/ratify` with no open review → `409` `No open review for company <uuid>`.

## Page

Route `#/selection`. `TABS` in `frontend/src/App.tsx` gets `{ id: "selection", label: "Selection Workbench" }` right
after `stewardship` (page title and command palette), and `WORKSPACES` `stewardiq.screens` in
`frontend/src/lib/processes.ts` gets `["#/selection", "Selection Workbench"]` right after
`["#/stewardship/workbench", "Workbench"]` (the StewardIQ workspace row). Data through the typed client and TanStack
Query.

- **Left:** heading `Selection Workbench`; four queue buttons `All`, `Inclusion`, `Continuation`, `Staged` (the
  pressed one has `aria-pressed="true"`); a search box labelled `Search companies`; a list of candidates, each showing
  the name, exposure as `EUR <n> m` (one decimal, `exposure_eur / 1e6`), its active programmes, and the badge
  `Awaiting four-eyes` or `Staged` when it has an open review.
- **Right, after choosing a company:** the company name as heading; one card per programme with its label, `Active`
  or `Not active`, its expectations each with title and status, a `Record assessment` control (status select and
  `Save`), and a decision select whose options are `No change` plus `Continue` and `Terminate` for an active
  programme, or `Include` and `Decline (monitor only)` for one that is not. `Terminate` shows a required
  `Exit reason` select with the five codes; `Decline (monitor only)` shows a required `Rationale` text box. Below:
  a `Decision memo` text box and the button `Stage review` (disabled while every select is `No change`).
- **Open review panel** (when the company has one): status, analyst, the decisions, and the buttons `Ratify` and
  `Withdraw`. A `four_eyes_required` review shows `Needs a second person to ratify`.
- **History:** the lifecycle events, newest first, as `<YYYY-MM-DD of effective_at, UTC> · <programme label> · <action code, e.g. DECLINE_MONITOR> · <actor_id>` plus
  ` · validated by <validator_id>` when set.
- Any API error shows the response's `detail` verbatim in an element with `role="alert"`; success refreshes the list
  and the dossier.

## Acceptance

"Head DB" is an empty database at `ARP_TEST_POSTGRES_DSN` after `cd backend && alembic upgrade head`, plus three
`companies` rows: `A` = `Alpha AG` (id `00000000-0000-0000-0000-00000000000a`), `B` = `Beta plc`
(`…0b`), `C` = `Gamma SA` (`…0c`); holdings with `kind 'portfolio'`: for `P1` on `2026-10-31` A 50,000,000.00 and
B 10,000,000.00, on `2026-09-30` A 999.00; for `P2` on `2026-10-31` A 5,000,000.00 and one row of A with
`market_value_eur NULL`; for `P1` on `2026-09-30` also C 1,000.00 (each holding with its own `securities` row). "Seeded" means `cd backend && ARP_POSTGRES_DSN=$ARP_TEST_POSTGRES_DSN arp stewardship seed-expectations` ran once. "The app" is the FastAPI app
over Head DB, `ARP_AUTH_MODE` unset, with the users file of the slice 2 spec (`ana` analyst, `bo` and `cy`
approver, `vi` viewer, tokens `tok-<id>`); a request "as X" sends `Origin: http://holdout.invalid` and
`Authorization: Bearer tok-<x>`. "Stage S" is `PUT /api/stewardship/lifecycle/<uuid>/stage` with
`{"actions": S}`; `I(p)` is `{"programme_id": p, "action": "INCLUDE"}`, `K(p)` the same with `CONTINUE`.
"Stack" is the app after `bash backend/scripts/e2e_stack.sh up`, then `cd backend && arp stewardship seed-expectations` with the stack's `ARP_POSTGRES_DSN`, plus Head DB's three `companies` rows and holdings inserted with the same SQL
(the stack's own demo seed writes `legacy_companies`, not `companies`), driven by a browser signed in as the
dev user unless the row says otherwise.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Head DB, Seeded, the app | `GET /api/stewardship/lifecycle/candidates` as vi | `200`; `queue "all"`, `count 3`; names in order `Alpha AG`, `Beta plc`, `Gamma SA`; `exposure_eur` `55000000.0`, `10000000.0`, `0.0`; every `active_programmes` `[]`, every `open_review` `null` | holdout |
| AC-2 | AC-1's state | `…/candidates?queue=bogus` | `422`, `detail` `queue must be one of: all, inclusion, continuation, staged` | holdout |
| AC-3 | AC-1's state | `…/candidates?search=%20BETA%20` | `count 1`, the one name `Beta plc` | holdout |
| AC-4 | AC-1's state | `…/candidates?limit=2` and `…?limit=0` | First: `count 2`, `Alpha AG`, `Beta plc`. Second: `422` | holdout |
| AC-5 | Head DB, Seeded, the app | as ana: stage A `[I("climate")]` | `200`; `review_id` matches `^rev_[0-9a-f]{12}$`; `review_status "Pending_Four_Eyes"`, `four_eyes_required true`, `analyst_id "ana"`, `exposure_eur_snapshot 55000000.0`, `actions` `[{"programme_id":"climate","action":"INCLUDE","exit_reason_code":null,"non_selection_rationale":null,"promoted_expectation_ids":[]}]`; `SELECT source, scope, policy_version FROM stw_selection_reviews` is one row `app`, `house`, `v0` | holdout |
| AC-6 | AC-5 done | `…/candidates?queue=staged` and `…?queue=inclusion` | Staged: `count 1`, `Alpha AG`, its `open_review` has `review_status "Pending_Four_Eyes"`, `analyst_id "ana"`, `four_eyes_required true`, `action_count 1`. Inclusion: `count 3` | holdout |
| AC-7 | AC-5 done | as ana: stage A `[K("climate")]` again | `422` `Programme climate is not active for this company`; A's open review is still AC-5's (`GET …/dossier` `open_review.review_id` unchanged) | holdout |
| AC-8 | AC-5 done | as ana: stage A `[I("nature")]` | `200`; `SELECT count(*) FROM stw_selection_reviews WHERE company_uuid = A` is `1` and its `review_id` is the new one | holdout |
| AC-9 | Head DB, Seeded, the app | as ana: stage A `[]` | `422` `At least one lifecycle action is required` | holdout |
| AC-10 | as AC-9 | stage A `[I("climate"), K("climate")]` | `422` `Programme climate appears twice` | holdout |
| AC-11 | as AC-9 | stage A `[I("tiers")]` | `422` `Unknown programme tiers` | holdout |
| AC-12 | as AC-9 | stage A `[{"programme_id":"climate","action":"TERMINATE"}]`, then with `"exit_reason_code":"bored"` | Both `422` `TERMINATE needs exit_reason_code, one of: below_threshold_divested, consolidated, exclusion_referral, objectives_met, unresponsive_exhausted` | holdout |
| AC-13 | as AC-9 | stage A `[{"programme_id":"ai","action":"DECLINE_MONITOR","non_selection_rationale":"  "}]` | `422` `DECLINE_MONITOR needs a non_selection_rationale` | holdout |
| AC-14 | as AC-9 | stage A `[{"programme_id":"climate","action":"INCLUDE","promoted_expectation_ids":["exp_nature_tnfd"]}]` | `422` `Expectation exp_nature_tnfd does not belong to programme climate` | holdout |
| AC-15 | as AC-9 | stage A `[{"programme_id":"climate","action":"ESCALATE"}]`, and stage A `[I("climate")]` with `"coalition_role":"Chair"` | Both `422` | holdout |
| AC-16 | Head DB, the app | as ana: stage `not-a-uuid` `[I("climate")]`, and stage `00000000-0000-0000-0000-0000000000ff` `[I("climate")]` | First: `422` `company_uuid must be a UUID`. Second: `404` `Unknown company 00000000-0000-0000-0000-0000000000ff` | holdout |
| AC-17 | AC-5 done | as bo: `POST …/A/ratify` | `200`; `review_status "Ratified"`, `ratified_by "bo"`; `events` has 1 entry: `programme_id "climate"`, `action "INCLUDE"`, `actor_id "ana"`, `validator_id "bo"`, `review_id` = AC-5's, `lifecycle_event_id` matches `^lce_[0-9a-f]{12}$`. Then `…/candidates`: A's `active_programmes` `["climate"]`, `open_review null`; `SELECT count(*) FROM stw_engagements` and `FROM stw_objectives` both `0` | holdout |
| AC-18 | AC-5 done | as ana: `POST …/A/ratify` | `403` `Requires role 'approver' for selection ratification` (slice 2 checks the role first); review still `Pending_Four_Eyes`; 0 rows in `stw_programme_lifecycle_events` | holdout |
| AC-19 | Head DB, Seeded, the app, as bo: stage A `[I("climate")]` | as bo: `POST …/A/ratify` | `403` `Four-eyes rule: selection ratification needs an approver who is not an author` | holdout |
| AC-20 | Head DB, Seeded, the app, as ana: stage B `[{"programme_id":"ai","action":"DECLINE_MONITOR","non_selection_rationale":"Low exposure"}]` | read the response; then as ana: `POST …/B/ratify` | Stage: `four_eyes_required false`, `review_status "Staged"`. Ratify: `200`, `ratified_by "ana"`, one event with `actor_id "ana"`, `validator_id null`, `action "DECLINE_MONITOR"` | holdout |
| AC-21 | AC-17 done; as ana: stage A `[{"programme_id":"climate","action":"TERMINATE","exit_reason_code":"objectives_met"}]` | as vi: `POST …/A/ratify`; as cy: `POST …/A/ratify` | vi: `403` `Requires role 'analyst' or higher`. cy: `200`; then A's `active_programmes` `[]`; dossier `history` first entry `action "TERMINATE"`, `exit_reason_code "objectives_met"`, `validator_id "cy"` | holdout |
| AC-22 | AC-17 done; as ana: stage A `[K("climate")]` | as ana: `POST …/A/ratify` | `200`, `ratified_by "ana"`, event `action "CONTINUE"`, `validator_id null`; A's `active_programmes` `["climate"]` | holdout |
| AC-23 | Head DB, Seeded, the app, as ana: stage A `[I("climate")]`; then `INSERT INTO stw_programme_lifecycle_events (lifecycle_event_id, company_uuid, programme_id, action, actor_id) VALUES ('lce_manual', '<A>', 'climate', 'INCLUDE', 'x')` | as bo: `POST …/A/ratify` | `409` `Programme climate is already active for this company`; review still `Pending_Four_Eyes`; exactly 1 lifecycle event row for A | holdout |
| AC-24 | Head DB, the app | as bo: `POST …/C/ratify` | `409` `No open review for company 00000000-0000-0000-0000-00000000000c` | holdout |
| AC-25 | AC-5 done | as ana: `DELETE …/A/stage` twice | First `{"company_uuid":"00000000-0000-0000-0000-00000000000a","withdrawn":1}`, second `withdrawn 0`; `…/candidates?queue=staged` `count 0` | holdout |
| AC-26 | Head DB (not Seeded) | `cd backend && ARP_POSTGRES_DSN=$ARP_TEST_POSTGRES_DSN arp stewardship seed-expectations`, twice | First prints `Seeded 12 expectations (0 already present)`, second `Seeded 0 expectations (12 already present)`; both exit 0; `SELECT count(*) FROM stw_programme_expectations` is `12` | holdout |
| AC-27 | Head DB, Seeded, the app | `GET /api/stewardship/lifecycle/programmes` as vi | `200`; programme ids in order `ai`, `climate`, `governance`, `nature`, `norm_violations`, `supply_chain`; `climate`'s expectation ids in order `exp_climate_targets`, `exp_climate_capex` | holdout |
| AC-28 | AC-27's state | as bo: `POST /api/stewardship/lifecycle/programmes/climate/expectations` `{"title":"Methane intensity disclosed","expectation_rule":"Reports methane intensity yearly","ambition_level":"Transparency"}` | `200`; `expectation_id` matches `^exp_[0-9a-f]{12}$`, `display_order 3`; `GET /lifecycle/programmes` lists it third under `climate` | holdout |
| AC-29 | AC-27's state | the AC-28 request as ana; as bo with `"title":"  "`; as bo to `/lifecycle/programmes/tiers/expectations` | ana: `403` `Requires role 'approver' or higher`. Blank: `422` `title and expectation_rule must not be blank`. tiers: `404` `Unknown programme tiers` | holdout |
| AC-30 | Head DB, Seeded, the app | `GET …/lifecycle/<A>/dossier` as vi | `200`; `company.name "Alpha AG"`; 6 `programmes` in AC-27's order, each `active false`; every expectation `status "No Data"`, `assessed_by null`; `history []`, `open_review null` | holdout |
| AC-31 | AC-30's state | as ana: `POST …/A/assessments` `{"expectation_id":"exp_climate_targets","status":"Gap","observed_value":"No SBTi target"}`, then the same with `"status":"Partial"` | Both `200` with `source_kind "MANUAL"`, `assessed_by "ana"`, `assessment_id` matching `^pas_[0-9a-f]{12}$`; dossier then shows `exp_climate_targets` with `status "Partial"`, `assessed_by "ana"`; `exp_climate_capex` still `No Data` | holdout |
| AC-32 | AC-30's state | as ana: assessment with `"status":"Excellent"`; with `"expectation_id":"exp_nope"` | First `422`; second `404` `Unknown expectation exp_nope` | holdout |
| AC-33 | AC-30's state | as vi: the AC-31 request | `403` `Requires role 'analyst' or higher` | holdout |
| AC-34 | AC-21 done | `GET …/A/dossier` | `history` has 2 entries, newest first: `TERMINATE` then `INCLUDE`; `programmes` entry `climate` has `active false` | holdout |
| AC-35 | Stack | open `#/selection` | The StewardIQ workspace row shows `Selection Workbench` right after `Workbench`, and the command palette lists `Selection Workbench`; heading `Selection Workbench`; queue buttons `All` (pressed), `Inclusion`, `Continuation`, `Staged`; a list of companies with `EUR … m` amounts | evaluator |
| AC-36 | Stack, a company with no open review and no active programme | choose it, set `Climate` to `Include`, type a memo, press `Stage review` | The open review panel appears with `Needs a second person to ratify`; the company shows `Awaiting four-eyes` in the list and under `Staged` | evaluator |
| AC-37 | AC-36 done, signed in as the dev user (who staged it) | press `Ratify` | An alert shows `Four-eyes rule: selection ratification needs an approver who is not an author`; the review stays open | evaluator |
| AC-38 | Stack; as the dev user stage `Climate` → `Include` for Alpha AG, then from the same machine `POST /api/stewardship/lifecycle/<A>/ratify` with `Authorization: Bearer t_approver1` (`config/users.e2e.json`); reload, choose Alpha AG, set `Climate` to `Terminate` | look at the form | An `Exit reason` select with the five codes is shown and `Stage review` refuses to send without one (button disabled or alert from the API) | evaluator |
| AC-39 | Stack, a company with no active programme and no open review; `AI` set to `Decline (monitor only)` with a rationale and staged by the dev user | press `Ratify` | The review panel disappears; the first history line is `<today> · AI · DECLINE_MONITOR · dev`; the AI card shows `Not active` | evaluator |
| AC-40 | Stack, a company chosen | pick `Gap` for one expectation and press `Save` | That expectation shows `Gap` after the page refreshes the dossier | evaluator |
| AC-41 | Stack, browser width 390 px | open `#/selection`, choose a company | No horizontal page scroll; list and dossier stack vertically; every button reachable | evaluator |
| AC-42 | Slice 6 PR head | `cd backend && python scripts/export_openapi.py`, diff with `main`'s `frontend/src/api/openapi.json` | Only paths under `/api/stewardship/lifecycle` and their schemas are added; no existing path or schema changes | unit |
| AC-43 | Slice 6 PR head | `git diff --name-only origin/main -- backend/migrations backend/arp/db/postgres_models.py` | Empty | unit |
| AC-44 | Slice 6 PR head | `git grep -n -i -w -E '<pattern>' -- backend/arp/domains/stewardiq/lifecycle.py backend/arp/api/routers/stewardship_lifecycle.py frontend/src/features/stewardiq/SelectionWorkbench.tsx` | Exit 1. `<pattern>` is `coverage_tier`, `escalation_step`, `gorules`, `zen`, `stw_policy_versions`, `stw_case_programmes` joined by a plain pipe | unit |
| AC-46 | Head DB, the app | `GET /api/stewardship/programmes` as vi | Same status and body shape as on `main` (the worklist's `ProgrammeList`) | unit |
| AC-47 | Slice 6 PR head | the `TABS` ids in `frontend/src/App.tsx` with `selection` removed, and `WORKSPACES` screens in `frontend/src/lib/processes.ts` with `#/selection` removed | Both equal `main`'s, same order | unit |
| AC-45 | Slice 6 PR head | the parent spec's guard test `backend/tests/test_stewardiq_slicing_guards.py` and `python3 .github/scripts/arch_guard.py --strict` | Both pass | unit |

Must not change: every existing route and schema (AC-42, AC-46); the other navigation entries (AC-47); migrations and the ORM (AC-43); the removed features stay
removed (AC-44, parent AC-1 to AC-10 via AC-45).

## Non-goals

- Creating engagements or SMART objectives from a ratified `INCLUDE` (War-Room, slice 7, or later).
- Client overlays and mandate scope (slice 9); `scope` stays `house`.
- Batch ratify, capacity budget, tier recommendation, risk scores.
- An approver "reject" action: the analyst withdraws and re-stages.
