# StewardIQ slice 7: Issuer War-Room

Date: 2026-11-29
Slug: stewardiq-issuer-war-room-design
Risk: this spec PR is `risk:low` (one docs file). The slice 7 PR it describes is `risk:normal` (read-only API
and one page; no schema, no permissions change).
Umbrella: `docs/superpowers/specs/2026-11-28-stewardiq-slicing-design.md` (slice 7, F24/F25 without the
Escalation ladder and without Ballot Override). Its rules 1 to 9 and rows AC-1 to AC-12 hold for this slice too.

Status: **approved by the owner on 2026-11-29** (button, on head `c9d20bb`).

## Summary

A stewardship analyst or PM opens one page per issuer (a company in the `companies` registry) and sees
everything StewardIQ knows about it: the six engagement programmes, the open engagements with their VOICE
fields, the objectives, the commitment watchdog, the programme and VOICE assessments, the sector's transition
barriers, the N-PX vote record and one timeline. The page is read-only. A "PM brief" button returns the same
facts as a short Markdown text.

## Why

Slice 1 (`0004_stewardiq_voice`) put the VOICE columns, assessments, programmes and vote links into Postgres,
but no screen reads them per issuer. #63's War-Room (`stewardship_cases.py::get_issuer_warroom`,
`IssuerWarRoom.tsx` on `feat/stewardiq-consolidated`) did, but it reads `coverage_tier`,
`current_escalation_step`, `stw_case_programmes` and `stw_escalation_changes`, which v2 does not have, and it
sits in legacy packages.

## Goals

- G1: One read-only API payload per issuer, keyed by `companies.id` (AC-1 to AC-16, AC-26, AC-27, AC-36).
- G2: An issuer list to pick from (AC-17 to AC-19, AC-35).
- G3: A timeline of dialogue, commitments and votes (AC-20 to AC-23).
- G4: A PM brief as Markdown (AC-24, AC-25, AC-37, AC-38).
- G5: A War-Room page that shows the payload (AC-28 to AC-31, AC-39 to AC-41).
- G6: The War-Room shows nothing of the removed features (AC-32, AC-33).
- G7: Demo data for the two showcase issuers (AC-34).

Anti-goals, each with a row: writes of any kind (programme add/remove, outreach ratify, capture, ballot
override) (AC-42); a new Alembic revision (AC-43); ORM classes for `0004` tables (AC-44); Red-Team sparring
(LLM), PDF export and navigation entries (slice 11) are out of scope and get no row.

## Design

### Placement

- `backend/arp/domains/stewardiq/war_room.py`: the queries and payload assembly (plain SQL through
  `sqlalchemy.text` for every `0004` table and column, because the ORM does not map them).
- `backend/arp/api/routers/stewardship_war_room.py`: the four routes below, included by
  `arp/api/routers/stewardship.py` like the other area routers. Reads need `viewer` (`current_user`).
- Transition barriers: the slice adds `barrier_scores` and `barrier_sectors` to `arp.domains.transition.public`
  (re-exports of `arp.transition_barrier.dataset.filter_scores` and `sectors`). The router passes them into
  `war_room.py`, which does not import Transition: Transition's facade already imports StewardIQ, so that
  direction would be a package cycle.
- Response models in `backend/arp/schemas/war_room.py`; `openapi.json` and `schema.gen.ts` regenerated.
- Frontend: `frontend/src/features/stewardiq/IssuerWarRoom.tsx` (page), exported lazily from
  `frontend/src/features/stewardiq/index.ts`; route `#/issuerWarRoom` (issuer list) and
  `#/issuerWarRoom/<company_uuid>` (one issuer) in `App.tsx`'s `TABS` with label `Issuer War-Room`. Not in a
  hub's sub-nav (slice 11 does navigation); the command palette lists it because it lists every tab.

### Which rows belong to an issuer

For a company `U` (a `companies.id`):

- **Linked stewardship companies** `C(U)`: the `stw_companies.company_id` values where
  `stw_companies.company_uuid = U`, or where `company_id = 'isin_' || v` for an active
  (`valid_to IS NULL`) `company_identifiers` row of `U` with `scheme = 'ISIN'` and value `v`.
- **Engagements** `E(U)`: `stw_engagements` rows with `company_uuid = U`, or with `company_id` in `C(U)`.
- **Objectives, activities, commitments, evidence assessments**: rows whose `engagement_id` is in `E(U)`.
- **Programme assessments, lifecycle events**: rows with `company_uuid = U`.
- **Votes**: `vote_decisions` joined to `vote_items` and `vote_meetings`, where the meeting has
  `company_uuid = U`, or `company_id` in `C(U)`, or `isin` equal to one of `U`'s active ISINs. Each decision once.

### `GET /api/stewardship/issuers?q=<text>`

Issuers with at least one engagement in `E(U)`. Response `{"issuers": [...]}`, each
`{company_uuid, name, sector, country, engagement_count}`, ordered by `name` then `company_uuid`.
`q` (optional) keeps rows whose `name` contains `q`, case-insensitive. At most 200 rows.

### `GET /api/stewardship/issuers/{company_uuid}/warroom`

- `company_uuid` that is not a UUID → `422` with `detail` `"company_uuid must be a UUID"`.
- Unknown company → `404` with `detail` `"Unknown company <company_uuid>"`.

200 body (keys exactly these):

| Key | Content |
|---|---|
| `company_uuid`, `issuer_name`, `sector`, `country` | from `companies` |
| `identifiers` | object `scheme → value` of the active `company_identifiers` rows, one entry per scheme; with several active values for a scheme, the alphabetically smallest |
| `programmes` | the active `stw_programmes` rows ordered by `programme_id`, each `{programme_id, label, status, objective_count}`; `status` per the rule below |
| `engagements` | `E(U)` ordered by `started_at` (nulls last) then `engagement_id`, each `{engagement_id, theme, status, interaction_class, voice_eligible, collaboration_mode, coalition_role, max_allowed_influence, started_at}` |
| `objectives` | ordered by `engagement_id`, `objective_id`, each `{objective_id, engagement_id, description, programme_id, objective_status, milestone_progress_pct}`; `milestone_progress_pct` a JSON number |
| `watchdog` | `{commitments: [...], counts: {total, open, fulfilled, broken}}`; commitments ordered by `made_at` (nulls last) then `commitment_id`, each `{commitment_id, engagement_id, text, status, watchdog_verdict, verified_doc_id, verified_xbrl_tag, target_date}`; `open` counts status `open` or `Monitoring`, `fulfilled` counts `verified` or `Fulfilled`, `broken` counts `Broken` or `missed` |
| `programme_assessments` | latest row per `expectation_id` (by `assessed_at`, ties by `assessment_id` descending), ordered by `expectation_id`, each `{assessment_id, expectation_id, programme_id, status, source_kind, observed_value, assessed_at}` |
| `voice_assessments` | ordered by `assessment_date` desc, then `created_at` desc, then `assessment_id`, each `{assessment_id, objective_id, engagement_id, assessment_date, influence_level, validation_required, validation_status, assessed_by, validator_name}` |
| `sector_barriers` | `{sector, barriers: [...]}` per the rule below |
| `votes` | ordered by `meeting_date` desc then `item_number`, each `{decision_id, meeting_date, item_number, description, vote, against_management, linked_objective_ids}`; `linked_objective_ids` from `stw_objective_vote_links`, sorted |

**Programme status.** Take the latest `stw_programme_lifecycle_events` row for `(U, programme_id)` by
`effective_at`: action `INCLUDE` or `CONTINUE` → `"enrolled"`; `PROPOSE` → `"proposed"`; `TERMINATE`,
`REMOVE` or `DECLINE_MONITOR` → `"exited"`. With no event: `"enrolled"` if `objective_count > 0`, else `"none"`.
`objective_count` counts the issuer's objectives with that `programme_id`.

**Sector barriers.** The barrier sectors are the `linked_barrier_sector` values of the
`stw_sector_material_risks` rows whose `sector_code` equals `companies.sector` (case-insensitive), plus
`companies.sector` itself when it equals one of `barrier_sectors()` case-insensitively; each matched to the
`barrier_sectors()` spelling, unmatched ones dropped. `sector` is the first one in alphabetical order, or `null`.
`barriers` lists `barrier_scores(sector=s)` for every barrier sector `s`, ordered by `sector`, `region`, `code`,
each `{code, sector, region, category, criterion, rating, confidence, last_verified}`. `region` is mapped from
`BarrierScore.region`: `European Union` → `EU`, `United States` → `US`, `China` → `China`. `rating` is
`H`, `M` or `L`; `category` and `confidence` are the enum values (`Technology`, `high`, …).

### `GET /api/stewardship/issuers/{company_uuid}/history?kind=all|dialogue|commitment|vote`

Same 422/404 as the War-Room. Another `kind` → `422` with `detail`
`"kind must be one of: all, dialogue, commitment, vote"`. Default `all`. Response `{"items": [...]}`, newest first by
`occurred_at` (nulls last), ties by `id`. Item `{id, kind, occurred_at, summary, actor}`:

- `dialogue`: one per `stw_activities` row of `E(U)`: `id` = `activity_id`, `occurred_at` = `occurred_at`,
  `summary` = `summary`, `actor` = `logged_by`.
- `commitment`: one per `stw_commitments` row of `E(U)`: `id` = `commitment_id`, `occurred_at` = `made_at`,
  `summary` = `"<status>: <text>"`, `actor` = `recorded_by`.
- `vote`: one per vote of the War-Room `votes`: `id` = `decision_id`, `occurred_at` = `meeting_date`,
  `summary` = `"Item <item_number>: <description> (<vote>)"`, `actor` = `decided_by`.

### `GET /api/stewardship/issuers/{company_uuid}/brief`

Same 422/404. 200 with `Content-Type: text/markdown; charset=utf-8`. Lines, in this order:

1. `# PM brief: <issuer_name>`
2. `Sector: <sector or "Unclassified"> | Country: <country or "n/a">`
3. `Programmes enrolled: <labels of programmes with status enrolled, comma-separated, or "none">`
4. `Engagements: <n> (<m> VOICE-eligible)`
5. `Commitments: <open> open, <fulfilled> fulfilled, <broken> broken`
6. `Latest VOICE assessment: L<level> <validation_status> (<assessment_date>)` for the first item of
   `voice_assessments`, or `Latest VOICE assessment: none`
7. `Low-feasibility barriers: <count of barriers with rating L>`
8. `Votes against management: <count of votes with against_management true> of <total votes>`

### Page

`#/issuerWarRoom` shows a search box (`aria-label="Search issuers"`) and the issuer list as links to
`#/issuerWarRoom/<company_uuid>`, or the text `No issuers with engagements yet.` when the list is empty.
`#/issuerWarRoom/<company_uuid>` shows, top to bottom: the issuer name as the page's `h1`; a line
`<sector> · <country>`; six programme chips with the programme label and a status word (`Enrolled`, `Proposed`,
`Exited`, `None`); five tabs `Engagements`, `Watchdog`, `VOICE`, `Barriers`, `Votes` (the first selected); a
`Timeline` section (heading `Timeline`) listing every `history?kind=all` item as `<occurred_at date> · <summary>`, or
`No history yet.`; a `PM brief` button that downloads the brief as
`brief_<company_uuid>.md`. Unknown issuer: the text `Unknown company <company_uuid>`. Styling uses the app's
existing CSS classes (dark theme); no Tailwind. Typing in the search box filters the list through `?q=`.

What each tab shows, one row per item, with its empty text:

| Tab | Per item | Empty text |
|---|---|---|
| Engagements | `theme`, `status`, `interaction_class`, `coalition_role`, `VOICE cap L<max_allowed_influence>` | `No engagements.` |
| Watchdog | the four counts as `Open <n> · Fulfilled <n> · Broken <n> · Total <n>`, then per commitment `text`, `status`, `target_date` | `No commitments.` |
| VOICE | `L<influence_level>`, `validation_status`, `assessment_date`, `assessed_by` | `No VOICE assessments.` |
| Barriers | `region`, `category`, `criterion`, `rating` | `No barrier data for this sector.` |
| Votes | `meeting_date`, `Item <item_number>: <description>`, `vote`, `Against management` when true | `No votes recorded.` |

### Demo data

`backend/scripts/seed_war_room_demo.py --dsn <dsn>` seeds two issuers, `RWE AG` (sector `Power & Utilities`,
country `DE`, ISIN `DE0007037129`) and `BASF SE` (sector `Chemicals`, country `DE`, ISIN `DE000BASF111`). For each:
the `companies` row and its active ISIN identifier, inserted only when no company with that exact name exists
(else the existing row is used); one `stw_companies` row `wrdemo_<rwe|basf>` with `company_uuid` set; one
engagement, two objectives (`programme_id` `climate`), two commitments (`open`, `Fulfilled`), one activity, one
VOICE assessment (`influence_level` 2, `validation_status` `Not Required`) and one lifecycle event (`INCLUDE`,
`climate`). Every new primary key starts `wrdemo_`, `source` is `war_room_demo` where the table has the column,
and every insert is `ON CONFLICT DO NOTHING`, so a second run changes nothing. It prints `seeded 2 issuers`.
It writes no other table.

## Acceptance

"Head DB" is an empty database at `ARP_TEST_POSTGRES_DSN` after `cd backend && alembic upgrade head`.
"Issuer X" is a `companies` row inserted by the test with name `Test Issuer X`, sector `Power & Utilities`,
country `DE`, and an active `company_identifiers` row `ISIN = DE000TEST0001`. Rows are inserted with plain SQL.
Requests carry a `viewer` token unless a row says otherwise.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Head DB | `GET /api/stewardship/issuers/not-a-uuid/warroom` | `422`, `detail` = `"company_uuid must be a UUID"` | holdout |
| AC-2 | Head DB | `GET /api/stewardship/issuers/<random uuid4>/warroom` | `404`, `detail` = `"Unknown company <that uuid>"` | holdout |
| AC-3 | Head DB, Issuer X, no stewardship rows | `GET …/<X>/warroom` | `200`; `engagements`, `objectives`, `programme_assessments`, `voice_assessments`, `votes` are `[]` | holdout |
| AC-4 | AC-3's state | `GET …/<X>/warroom` | `programmes` has 6 items with `programme_id` in order `ai, climate, governance, nature, norm_violations, supply_chain`, each `status` `"none"` and `objective_count` 0 | holdout |
| AC-5 | AC-3's state | `GET …/<X>/warroom` | `issuer_name` = `"Test Issuer X"`, `country` = `"DE"`, `identifiers` = `{"ISIN":"DE000TEST0001"}` | holdout |
| AC-6 | Issuer X; `stw_companies` row `isin_DE000TEST0001` (no `company_uuid`) with engagement `e1` (no `company_uuid`) | `GET …/<X>/warroom` | `engagements` has 1 item, `engagement_id` `"e1"` | holdout |
| AC-7 | Issuer X; `stw_companies` row `acme` with `company_uuid = X`, engagement `e2` on `acme` | `GET …/<X>/warroom` | `engagements` has 1 item, `engagement_id` `"e2"` | holdout |
| AC-8 | Issuer X; another company Y; engagement `e3` with `company_uuid = Y` | `GET …/<X>/warroom` | `e3` is not in `engagements` | holdout |
| AC-9 | Issuer X; engagement `e1` linked to X, `collaboration_mode = 'Collaborative'`, `coalition_role = 'Passive Signatory'`, `interaction_class = 'Engagement'` | `GET …/<X>/warroom` | that item has `voice_eligible` true, `max_allowed_influence` 2, `coalition_role` `"Passive Signatory"` | holdout |
| AC-10 | Issuer X; engagement `e1`; objective `o1` on `e1` with `programme_id = 'climate'`; no lifecycle events | `GET …/<X>/warroom` | programme `climate` has `status` `"enrolled"`, `objective_count` 1; the other five `status` `"none"` | holdout |
| AC-11 | AC-10's state plus lifecycle events for (X, `climate`): `INCLUDE` at 2026-01-01, then `TERMINATE` (exit code `objectives_met`) at 2026-06-01 | `GET …/<X>/warroom` | programme `climate` has `status` `"exited"` | holdout |
| AC-12 | Issuer X; lifecycle event `PROPOSE` for (X, `nature`) | `GET …/<X>/warroom` | programme `nature` has `status` `"proposed"` | holdout |
| AC-13 | Issuer X; engagement `e1`; commitments on `e1` with status `open`, `Monitoring`, `Fulfilled`, `verified`, `Broken`, `missed`, `Withdrawn` | `GET …/<X>/warroom` | `watchdog.counts` = `{"total":7,"open":2,"fulfilled":2,"broken":2}` | holdout |
| AC-14 | Issuer X; expectation `x1` (programme `climate`); two programme assessments of X on `x1`, status `Gap` at 2026-01-01 and `Met` at 2026-05-01 | `GET …/<X>/warroom` | `programme_assessments` has 1 item: `status` `"Met"`, `programme_id` `"climate"` | holdout |
| AC-15 | Issuer X; engagement `e1`, objective `o1`; evidence assessment with `influence_level` 3, `validation_status` `'Pending Review'`, `external_confounders` non-blank, by `alice` | `GET …/<X>/warroom` | `voice_assessments` has 1 item with `influence_level` 3, `validation_required` true, `validation_status` `"Pending Review"`, `validator_name` null | holdout |
| AC-16 | Issuer X; a vote meeting with `isin = 'DE000TEST0001'` (no `company_id`, no `company_uuid`), item `3` "Approve climate plan", decision `FOR` against management false; objective `o1` of X linked to that item | `GET …/<X>/warroom` | `votes` has 1 item: `item_number` `"3"`, `vote` `"FOR"`, `against_management` false, `linked_objective_ids` `["o1"]` | holdout |
| AC-17 | Issuers X (1 engagement) and Z named `Alpha Corp` (2 engagements), company W with none | `GET /api/stewardship/issuers` | `issuers` = 2 items in order `Alpha Corp`, `Test Issuer X`; `engagement_count` 2 and 1; W absent | holdout |
| AC-18 | AC-17's state | `GET /api/stewardship/issuers?q=alpha` | `issuers` has 1 item, `name` `"Alpha Corp"` | holdout |
| AC-19 | Head DB, no engagements | `GET /api/stewardship/issuers` | `200`, body `{"issuers": []}` | holdout |
| AC-20 | Issuer X; engagement `e1` with activity `a1` at 2026-03-01 (summary `Call with CFO`, logged by `bob`), commitment `c1` made 2026-04-01 (status `open`, text `Publish SBTi target`); AC-16's vote with meeting 2026-05-01 | `GET …/<X>/history` | `items` ids in order `<decision_id>`, `c1`, `a1`; kinds `vote`, `commitment`, `dialogue` | holdout |
| AC-21 | AC-20's state | `GET …/<X>/history?kind=commitment` | `items` = 1 item, `summary` `"open: Publish SBTi target"`, `occurred_at` starting `2026-04-01` | holdout |
| AC-22 | AC-20's state | `GET …/<X>/history?kind=vote` | `items` = 1 item, `summary` `"Item 3: Approve climate plan (FOR)"` | holdout |
| AC-23 | Issuer X | `GET …/<X>/history?kind=escalation` | `422`, `detail` = `"kind must be one of: all, dialogue, commitment, vote"` | holdout |
| AC-24 | AC-10's state | `GET …/<X>/brief` | `200`, `Content-Type` starts `text/markdown`, line 1 `# PM brief: Test Issuer X` | holdout |
| AC-25 | AC-10's state | `GET …/<X>/brief` | line 3 `Programmes enrolled: Climate` | holdout |
| AC-26 | Head DB, Issuer X (sector `Power & Utilities`) | `GET …/<X>/warroom` | `sector_barriers.sector` = `"Power & Utilities"`; `barriers` non-empty; every item's `sector` `"Power & Utilities"`, `region` in `EU`/`US`/`China`, `rating` in `H`/`M`/`L` | holdout |
| AC-27 | Head DB, Issuer X with sector `Software` and no material-risk rows | `GET …/<X>/warroom` | `sector_barriers` = `{"sector": null, "barriers": []}` | holdout |
| AC-28 | e2e stack up, then `seed_war_room_demo.py --dsn <its DSN>` run | open `#/issuerWarRoom`, click `RWE AG` | the URL becomes `#/issuerWarRoom/<RWE uuid>`; `h1` reads `RWE AG`; six programme chips are visible | evaluator |
| AC-29 | AC-28's page | click each of the five tabs | each shows the per-item fields or the empty text of the Page section's tab table (Votes: `No votes recorded.`; VOICE: `L2`); no console error | evaluator |
| AC-30 | AC-28's page | click `PM brief` | a file `brief_<RWE uuid>.md` downloads whose first line is `# PM brief: RWE AG` | evaluator |
| AC-31 | e2e stack | open `#/issuerWarRoom/00000000-0000-4000-8000-000000000000` | the page shows `Unknown company 00000000-0000-4000-8000-000000000000` | evaluator |
| AC-32 | Any War-Room response from AC-3 to AC-16 | read every key at every depth | no key contains `escalation`, `tier` or `override` | holdout |
| AC-33 | Slice 7 PR head | `git grep -n -i -E 'escalation\|coverage_tier\|override' -- backend/arp/domains/stewardiq/war_room.py backend/arp/api/routers/stewardship_war_room.py frontend/src/features/stewardiq/IssuerWarRoom.tsx` | Exit 1 | unit |
| AC-34 | Head DB | run `seed_war_room_demo.py` twice | both runs print `seeded 2 issuers`; then `SELECT count(*) FROM stw_engagements WHERE source='war_room_demo'` = 2 and `SELECT count(*) FROM companies WHERE name IN ('RWE AG','BASF SE')` = 2 | unit |
| AC-35 | App with `ARP_AUTH_MODE=local`, `ARP_SANDBOX_SHARED_SECRET` set to any non-empty value, and a users file with one viewer | `GET /api/stewardship/issuers` with no `Authorization` header | `401`, `detail` `"Missing or invalid bearer token"` | unit |
| AC-36 | AC-3's state | `GET …/<X>/warroom` | `watchdog.counts` = `{"total":0,"open":0,"fulfilled":0,"broken":0}` | holdout |
| AC-37 | AC-10's state plus AC-15's assessment dated 2026-05-02 | `GET …/<X>/brief` | line 6 `Latest VOICE assessment: L3 Pending Review (2026-05-02)` | holdout |
| AC-38 | AC-3's state | `GET …/<X>/brief` | line 3 `Programmes enrolled: none`, line 5 `Commitments: 0 open, 0 fulfilled, 0 broken`, line 6 `Latest VOICE assessment: none` (three fixed lines of one empty brief) | holdout |
| AC-39 | AC-28's page | read the `Timeline` section | it lists the seeded activity's summary and the commitment line `open: <its text>` | evaluator |
| AC-40 | AC-28's state | open `#/issuerWarRoom`, type `bas` into `Search issuers` | the list shows `BASF SE` and not `RWE AG` | evaluator |
| AC-41 | a fresh `e2e_stack.sh up`, checked before `seed_war_room_demo.py` runs (AC-28 to AC-30, AC-39, AC-40 come after) | open `#/issuerWarRoom` | the page shows `No issuers with engagements yet.` | evaluator |
| AC-42 | Slice 7 PR head | `cd backend && python scripts/export_openapi.py`, read the paths starting `/api/stewardship/issuers` | every one has only a `get` operation | unit |
| AC-43 | Slice 7 PR head | `cd backend && alembic heads` | prints one head, the same revision id as on `main` | unit |
| AC-44 | Slice 7 PR head | `git grep -n -E '__tablename__ = "stw_(programmes\|programme_expectations\|programme_assessments\|sector_material_risks\|evidence_assessments\|objective_vote_links\|programme_lifecycle_events)"' -- backend/arp` | Exit 1 | unit |
| AC-45 | Slice 7 PR head | `git diff --stat origin/main -- backend/arp/api/routers/` | the only existing file changed is `stewardship.py`, and its diff is the import line plus one `include_router` line | unit |
| AC-46 | Slice 7 PR head | the umbrella spec's AC-1 to AC-12 | all pass | unit |

Must not change: the existing `/api/stewardship` routes (AC-45), the umbrella's rows (AC-46), the single Alembic
head (AC-43).

## Non-goals

- Writes from the War-Room (programme add/remove, outreach and E6 ratify, zero-form capture, ballot override).
- Red-Team sparring, PDF brief, `coverage_tier`, the Escalation ladder, voting execution.
- Links from other pages or the sidebar to the War-Room (slice 11).
- Linking `stw_companies` to the registry by name or by any rule other than the two above.
