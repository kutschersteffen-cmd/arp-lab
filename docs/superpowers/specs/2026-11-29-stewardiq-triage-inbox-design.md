# StewardIQ slice 8: Triage Inbox

Date: 2026-11-29
Slug: stewardiq-triage-inbox-design
Parent: [`2026-11-28-stewardiq-slicing-design.md`](2026-11-28-stewardiq-slicing-design.md) (slice 8, F26)
Risk: this spec PR is `risk:low` (one docs file). The slice 8 PR it describes is `risk:normal` (its Slices row).

Status: approved (Owner-Regel 2026-11-29: Steffen chose "Ja, selbst freigeben" on the dispatcher's decision card at 11:40 UTC; self-approved after spec-critic, two rounds, 14 findings fixed).

## Summary

One queue for every StewardIQ checkpoint that needs a second person. An approver opens `#/triage`, sees the items
other people proposed (VOICE L3+ evidence assessments, advocacy outreach, PM voice captures, broken commitments),
moves through them with `J` / `K` and ratifies each with one click or `A`. Ratifying writes the same columns the
slice 1 schema already has for that decision; the four-eyes rule comes from slice 2's `check_approval`. When nothing
is pending the page says "Inbox zero".

Source: PR #63's `get_triage_queue` / `post_triage_ratify` (`backend/arp/api/routers/stewardship_cases.py`) and
`frontend/src/lib/triageInbox.ts` / `pages/steward/TriageInbox.tsx` on `feat/stewardiq-consolidated`, cut to the
four categories whose tables exist on `main` and rewritten as raw SQL (no ORM for slice 1 tables).

## Why

- Slice 1 added four-eyes columns (`validator_name`, `approved_by`, `verified_by`) and CHECKs, but no screen lets
  anyone fill them. Without a queue, L3+ assessments and advocacy letters stay `Pending Review` / `draft` forever.
- An approver should not hunt through five screens to find what waits for them.

## Goals

1. `GET /api/stewardship/triage` lists the four categories' items, each `pending` or `ratified`, in a fixed order.
2. `POST /api/stewardship/triage/{item_id}/ratify` ratifies one item, refused unless the caller is an `approver` who
   did not propose it (slice 2's messages), and writes the decision to the item's own row.
3. A page at `#/triage` with two tabs, a category filter, keyboard shortcuts, and an Inbox zero state.
4. The page is reachable from the StewardIQ workspace row.

Anti-goals: no new table, column or Alembic revision; no ORM class for slice 1 tables; no escalation step on a broken
commitment; nothing from Proxy Voting, Tiers, Escalation, GoRules, Client Overlay (slice 9) or Selection Workbench
(slice 6).

## Decisions

D1. **Categories.** Exactly four, in this order (`category` key, `category_label`, source, pending when, ratified when):

| # | `category` | `category_label` | Rows | Pending | Ratified |
|---|---|---|---|---|---|
| 1 | `voice_l3_validation` | `VOICE L3+ validation` | `stw_evidence_assessments` with `influence_level >= 3` | `validation_status` in (`Pending Review`, `Revision Requested`) | `validation_status = 'Approved'` |
| 2 | `e6_outreach_advocacy` | `E6 advocacy outreach` | `stw_activities` with `e6_interaction_type = 'advocacy_pressure'` | `workflow_status = 'draft'` | any other `workflow_status` |
| 3 | `zero_form_capture` | `PM voice capture` | `stw_activities` with `channel = 'PM Voice Capture'` and `e6_interaction_type <> 'advocacy_pressure'` | `workflow_status = 'draft'` | any other `workflow_status` |
| 4 | `broken_commitment` | `Broken commitment` | `stw_commitments` with `status` in (`Broken`, `missed`) | `verified_by IS NULL` | `verified_by IS NOT NULL` |

Rows outside these filters are not items. Within a category, items sort by `id` ascending.

D2. **Item ids** are `<prefix>:<row id>` with prefixes `voice`, `e6`, `capture`, `commitment` (category 1 to 4). The
`e6` and `capture` prefixes both point at `stw_activities`; a `capture:` id whose row is an advocacy activity (or the
reverse) is unknown (404).

D3. **Item fields** (`TriageItem`): `id`, `category`, `category_label`, `status` (`pending` | `ratified`), `title`,
`issuer_name`, `engagement_id`, `proposed_by` (string or null), `ratified_by` (string or null).
- `title`: `VOICE L<influence_level> validation: <investor_described_outputs>`, `Advocacy outreach: <summary>`,
  `PM voice capture: <summary>`, `Broken commitment: <text>`; the part after the colon is cut to its first 100
  characters, and a null `summary` gives an empty string.
- `issuer_name`: `stw_companies.name` of the engagement's `company_id`; if that is null or missing, the `company_id`.
- `proposed_by`: `assessed_by`, `logged_by`, `logged_by`, `recorded_by` (category 1 to 4).
- `ratified_by`: `validator_name`, `approved_by`, `approved_by`, `verified_by`; null while pending.

D4. **List.** `GET /api/stewardship/triage?status=pending|ratified|all` (default `pending`; any other value `422`).
Response `TriageQueue`: `status` (echo), `count` (items returned), `pending_count` and `ratified_count` (over the
whole queue, whatever `status` is), `items`. Reads need `viewer` (the router-level `authorize`).

D5. **Ratify.** `POST /api/stewardship/triage/{item_id}/ratify`, body `{"comment": ""}` (optional; the field defaults
to `""`). Checks in this order:
1. Router `authorize` (analyst or higher; a viewer gets `403` `Requires role 'analyst' or higher`).
2. Unknown prefix, unknown row, or a row outside D1's filters: `404`, `detail` = `Unknown triage item <item_id>`.
3. `check_approval(authors=[proposed_by], approver_id=principal.user_id, approver_role=principal.role, action=<a>)`
   with `<a>` = `VOICE L3+ validation`, `advocacy outreach approval`, `PM voice capture approval`,
   `broken commitment confirmation`. `ApprovalRefused` → `403` with its message as `detail`.
4. Already ratified (D1): `409`, `detail` = `Triage item <item_id> is already ratified`.

On success, in one transaction, `<who>` being `principal.user_id` as sent (not lowercased, as in slice 2):
- Category 1: `validation_status = 'Approved'`, `validator_name = <who>`, `validation_date = now()`,
  `validator_comment = <comment>` or `Approved via Triage Inbox` when the comment is empty or only whitespace; plus one
  `stw_validation_events` row (`event_id` = `val_` + 12 lowercase hex characters, `from_status` = the old status,
  `to_status` = `Approved`, `actor` = `<who>`, `comment` = the same text as `validator_comment`).
- Categories 2 and 3: `workflow_status = 'approved'`, `approved_by = <who>`, `approved_at = now()`.
- Category 4: `verified_by = <who>`, `verified_at = now()`; `status` stays as it is.

Each UPDATE repeats D1's pending predicate in its `WHERE`; if it updates 0 rows (another approver was faster) the
answer is `409` as in step 4 and nothing else is written (no validation event).

Response `200`: the item as `GET` would now return it (`status` = `ratified`, `ratified_by` = `<who>`).

D6. **Placement.** Queries and ratify logic in `backend/arp/domains/stewardiq/triage.py` (SQL through
`sqlalchemy.text`, no ORM classes), exported through `arp/domains/stewardiq/public.py`. Routes in a new
`backend/arp/api/routers/stewardship_triage.py`, included by `stewardship.py` like the other four area routers (no
change to `arp/api/main.py`). Frontend in `frontend/src/features/stewardiq/triage/`, exported lazily from
`frontend/src/features/stewardiq/index.ts`, calls through the typed client and TanStack Query.

D7. **Page `#/triage`.** A new `triage` entry in `App.tsx`'s `TABS` (label `Triage Inbox`) and one entry
`["#/triage", "Triage Inbox"]` appended to the StewardIQ workspace's `screens` in `frontend/src/lib/processes.ts`.
Slice 11 may move it; no other navigation changes. The page loads `status=all` once and filters in the browser:
- Heading `Triage Inbox`.
- Two tab buttons `Needs ratification (<pending_count>)` and `Ratified (<ratified_count>)`; the first is active on
  load.
- A select labelled `Category` with `All categories` (default) and the four `category_label`s in D1's order.
- One row per item of the active tab and category, in the API's order, showing `category_label`, `title`,
  `issuer_name` and `Proposed by <proposed_by>` (`Proposed by unknown` when null); on the Ratified tab also
  `Ratified by <ratified_by>` (`Ratified by unknown` when null).
- Pending rows have a `Ratify` button. It is disabled, with that text as its `title`, when the signed-in user's
  role is not `approver` (`Requires role 'approver'`) or their `user_id` equals `proposed_by` ignoring case and
  surrounding spaces (`Four-eyes rule: you proposed this item`). When both apply, the title is `Requires role 'approver'`.
- After a `200` the item moves to the Ratified tab and a status line (`role="status"`) says `Ratified: <title>`.
  After an error the status line shows the response's `detail`.
- Selection: the first row is selected on load and after a tab or category change; the selected row has
  `aria-current="true"`. `J` selects the next row, `K` the previous (both stop at the ends). `A` on the Needs
  ratification tab ratifies the selected row if its button is enabled. Keys match in either case (`j` or `J`), and
  only with no Ctrl, Meta or Alt held. The three keys do nothing while focus is in an `input`, `select` or `textarea`.
  After a ratify, the row that took the ratified row's place is selected (else the new last row; none when the list is
  empty).
- Inbox zero: on the Needs ratification tab, when `pending_count` is 0, the list is replaced by `Inbox zero` and
  `All four-eyes checkpoints are cleared.` When items are pending but none in the chosen category:
  `No items in this category.` On the Ratified tab, no items in the active category also shows
  `No items in this category.`

## Files the slice 8 PR touches

`backend/arp/domains/stewardiq/{triage.py,public.py}`, `backend/arp/api/routers/{stewardship_triage.py,stewardship.py}`,
`backend/tests/test_stewardiq_triage.py`, `frontend/src/features/stewardiq/{index.ts,triage/*}`, `frontend/src/App.tsx`,
`frontend/src/lib/processes.ts`, `frontend/src/api/{openapi.json,schema.gen.ts,contract.ts}`, and frontend tests.

## Acceptance

The umbrella spec's AC-1 to AC-10 and AC-12 also hold for the slice 8 PR.

"Stack" is the app after `bash backend/scripts/e2e_stack.sh up` (its users file `config/users.e2e.json`: `analyst1`
analyst, `approver1` and `approver2` approver). A request "as X" sends `Authorization: Bearer t_<x>` (for example
`t_approver2`) and `Origin: http://holdout.invalid`. "Seeded" means the SQL below was run against the stack's
database (`ARP_POSTGRES_DSN` as `e2e_stack.sh` sets it) after deleting any earlier rows with these ids, and is
deleted again afterwards. "Seed items" are the response's items whose `id` ends in one of the `tri_` ids below;
rows only check those. "Signed in as X" in a browser row means `localStorage.setItem('arp.token', 't_<x>')` was run
in the page and the page reloaded; the header then shows `Signed in as <x> (<role>)`. Every row starts from a fresh seed; "then X's request" means that request ran first, after seeding.

```sql
INSERT INTO stw_companies (company_id, source, name) VALUES ('tri_co', 'seed', 'Triage Steel AG');
INSERT INTO stw_engagements (engagement_id, source, company_id) VALUES ('tri_eng', 'seed', 'tri_co');
INSERT INTO stw_objectives (objective_id, source, engagement_id) VALUES ('tri_obj', 'seed', 'tri_eng');
INSERT INTO stw_evidence_assessments (assessment_id, objective_id, engagement_id, assessment_date, assessed_by,
  investor_described_outputs, verifiable_outcomes, external_confounders, supporting_artifact_ref, influence_level,
  influence_rationale, validation_status) VALUES
  ('tri_va1', 'tri_obj', 'tri_eng', '2026-11-01', 'approver1', 'Asked for a dated plan', 'Plan published', 'Regulation', 'doc-1', 3, 'Direct ask', 'Pending Review'),
  ('tri_va2', 'tri_obj', 'tri_eng', '2026-11-02', 'analyst1', 'Asked for a target', 'Target set', 'Peers', 'doc-2', 4, 'Lead role', 'Revision Requested'),
  ('tri_va3', 'tri_obj', 'tri_eng', '2026-11-03', 'analyst1', 'Asked for disclosure', 'Disclosed', 'None seen', 'doc-3', 2, 'Minor', 'Not Required');
INSERT INTO stw_activities (activity_id, source, engagement_id, summary, logged_by, e6_interaction_type, workflow_status, channel) VALUES
  ('tri_e6', 'seed', 'tri_eng', 'Letter asking the board to vote on a plan', 'analyst1', 'advocacy_pressure', 'draft', 'Formal Letter'),
  ('tri_cap', 'seed', 'tri_eng', 'PM heard capex will slip', 'analyst1', 'informational', 'draft', 'PM Voice Capture'),
  ('tri_info', 'seed', 'tri_eng', 'Routine call', 'analyst1', 'informational', 'draft', 'Email');
INSERT INTO stw_companies (company_id, source, name) VALUES ('tri_co2', 'seed', NULL);
INSERT INTO stw_engagements (engagement_id, source, company_id) VALUES ('tri_eng2', 'seed', 'tri_co2');
INSERT INTO stw_activities (activity_id, source, engagement_id, summary, logged_by, e6_interaction_type, workflow_status, channel) VALUES
  ('tri_long', 'seed', 'tri_eng2', repeat('abcdefghij', 15), NULL, 'advocacy_pressure', 'draft', 'Formal Letter');
INSERT INTO stw_commitments (commitment_id, source, engagement_id, text, recorded_by, status) VALUES
  ('tri_cm1', 'seed', 'tri_eng', 'Publish a 2030 target by Q3', 'analyst1', 'Broken'),
  ('tri_cm2', 'seed', 'tri_eng', 'Disclose scope 3', 'analyst1', 'open');
```

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Stack, seeded | `GET /api/stewardship/triage` as `analyst1` | `200`; body `status` = `pending`; the seed items' `id`s, in response order, are exactly `voice:tri_va1`, `voice:tri_va2`, `e6:tri_e6`, `e6:tri_long`, `capture:tri_cap`, `commitment:tri_cm1` | holdout |
| AC-2 | Stack, seeded | AC-1's request | The seed items' `category` values in order are `voice_l3_validation`, `voice_l3_validation`, `e6_outreach_advocacy`, `e6_outreach_advocacy`, `zero_form_capture`, `broken_commitment`, and `category_label` values `VOICE L3+ validation`, `VOICE L3+ validation`, `E6 advocacy outreach`, `E6 advocacy outreach`, `PM voice capture`, `Broken commitment` | holdout |
| AC-3 | Stack, seeded | AC-1's request | The item `voice:tri_va1` equals `{"id": "voice:tri_va1", "category": "voice_l3_validation", "category_label": "VOICE L3+ validation", "status": "pending", "title": "VOICE L3 validation: Asked for a dated plan", "issuer_name": "Triage Steel AG", "engagement_id": "tri_eng", "proposed_by": "approver1", "ratified_by": null}` | holdout |
| AC-4 | Stack, seeded | AC-1's request | `title` of `e6:tri_e6` = `Advocacy outreach: Letter asking the board to vote on a plan`; of `capture:tri_cap` = `PM voice capture: PM heard capex will slip`; of `commitment:tri_cm1` = `Broken commitment: Publish a 2030 target by Q3` | holdout |
| AC-5 | Stack, seeded | `GET /api/stewardship/triage?status=all` as `analyst1` | No item's `id` is `voice:tri_va3`, `e6:tri_info`, `capture:tri_info` or `commitment:tri_cm2` | holdout |
| AC-6 | Stack, seeded | `GET /api/stewardship/triage?status=bogus` as `analyst1` | `422` | holdout |
| AC-7 | Stack, seeded | `GET /api/stewardship/triage?status=ratified` as `analyst1` | `200`; no seed items; `ratified_count` + `pending_count` equals the `count` of `GET /api/stewardship/triage?status=all` | holdout |
| AC-8 | Stack, seeded | `POST /api/stewardship/triage/voice:tri_va2/ratify` `{"comment": ""}` as `approver2` | `200`; body `id` = `voice:tri_va2`, `status` = `ratified`, `ratified_by` = `approver2` | holdout |
| AC-9 | Stack, seeded, then AC-8's request | `SELECT validation_status, validator_name, validator_comment, validation_date IS NOT NULL FROM stw_evidence_assessments WHERE assessment_id = 'tri_va2'` | `('Approved', 'approver2', 'Approved via Triage Inbox', true)` | holdout |
| AC-10 | Stack, seeded, then AC-8's request | `SELECT from_status, to_status, actor, comment, event_id ~ '^val_[0-9a-f]{12}$' FROM stw_validation_events WHERE assessment_id = 'tri_va2'` | Exactly one row: `('Revision Requested', 'Approved', 'approver2', 'Approved via Triage Inbox', true)` | holdout |
| AC-11 | Stack, seeded | `POST /api/stewardship/triage/voice:tri_va2/ratify` `{"comment": "Checked the minutes"}` as `approver2` | `validator_comment` of `tri_va2` = `Checked the minutes` | holdout |
| AC-12 | Stack, seeded | `POST /api/stewardship/triage/e6:tri_e6/ratify` `{}` as `approver1` | `200`; then `SELECT workflow_status, approved_by, approved_at IS NOT NULL FROM stw_activities WHERE activity_id = 'tri_e6'` = `('approved', 'approver1', true)` | holdout |
| AC-13 | Stack, seeded | `POST /api/stewardship/triage/capture:tri_cap/ratify` (no body) as `approver1` | `200`; then `SELECT workflow_status, approved_by FROM stw_activities WHERE activity_id = 'tri_cap'` = `('approved', 'approver1')` | holdout |
| AC-14 | Stack, seeded | `POST /api/stewardship/triage/commitment:tri_cm1/ratify` `{"comment": ""}` as `approver1` | `200`; then `SELECT status, verified_by, verified_at IS NOT NULL FROM stw_commitments WHERE commitment_id = 'tri_cm1'` = `('Broken', 'approver1', true)` | holdout |
| AC-15 | Stack, seeded, then AC-14's request | `GET /api/stewardship/triage?status=ratified` as `analyst1` | The seed items are exactly `commitment:tri_cm1`, with `ratified_by` = `approver1` | holdout |
| AC-16 | Stack, seeded | `POST /api/stewardship/triage/voice:tri_va1/ratify` `{"comment": ""}` as `approver1` | `403`, `detail` = `Four-eyes rule: VOICE L3+ validation needs an approver who is not an author`; `validation_status` of `tri_va1` stays `Pending Review` | holdout |
| AC-17 | Stack, seeded | `POST /api/stewardship/triage/e6:tri_e6/ratify` `{"comment": ""}` as `analyst1` | `403`, `detail` = `Requires role 'approver' for advocacy outreach approval` | holdout |
| AC-18 | Stack, seeded | `POST /api/stewardship/triage/commitment:tri_cm1/ratify` `{"comment": ""}` as `analyst1` | `403`, `detail` = `Requires role 'approver' for broken commitment confirmation` | holdout |
| AC-19 | Stack, seeded, then AC-12's request | `POST /api/stewardship/triage/e6:tri_e6/ratify` `{"comment": ""}` as `approver2` | `409`, `detail` = `Triage item e6:tri_e6 is already ratified` | holdout |
| AC-20 | Stack, seeded | `POST .../ratify` `{"comment": ""}` as `approver1` for each of `voice:tri_va3`, `capture:tri_e6`, `e6:tri_cap`, `commitment:tri_cm2`, `trigger:tri_cm1`, `nocolon` | Each `404`, `detail` = `Unknown triage item <that id>` | holdout |
| AC-21 | Stack, seeded | `POST /api/stewardship/triage/voice:tri_va1/ratify` `{"comment": ""}` with no `Authorization` and no `Origin` (dev sign-in as `dev`, role `approver`) | `200`, `ratified_by` = `dev` | holdout |
| AC-22 | Slice 8 PR head | `ls backend/migrations/versions/*.py \| wc -l` | Same number as on `main` | unit |
| AC-23 | Slice 8 PR head | `git grep -n -e stw_evidence_assessments -e stw_validation_events -- backend/arp/db/postgres_models.py` | Exit 1 | unit |
| AC-24 | Slice 8 PR head | `git diff --stat origin/main...HEAD -- backend/arp/api/main.py backend/arp/api/routers/stewardship_outreach.py backend/arp/domains/stewardiq/rbac.py` | Prints nothing | unit |
| AC-25 | Stack, seeded; signed in as `approver2` in the browser | open `#/triage` | Heading `Triage Inbox`; tab buttons `Needs ratification (<n>)` and `Ratified (<m>)` with `<n>` / `<m>` equal to the API's `pending_count` / `ratified_count`; the six seed items show with their `category_label`, `title`, `issuer_name` and their `Proposed by …` line | evaluator |
| AC-26 | AC-25 | choose `Broken commitment` in the `Category` select | Only items with label `Broken commitment` are listed, among them `Broken commitment: Publish a 2030 target by Q3` | evaluator |
| AC-27 | Stack, seeded; signed in as `approver1` | open `#/triage` | The `Ratify` button on `VOICE L3 validation: Asked for a dated plan` is disabled with title `Four-eyes rule: you proposed this item`; the one on `Advocacy outreach: Letter asking the board to vote on a plan` is enabled | evaluator |
| AC-28 | Stack, seeded; signed in as `analyst1` | open `#/triage` | Every `Ratify` button is disabled with title `Requires role 'approver'` | evaluator |
| AC-29 | AC-25 | click `Ratify` on `PM voice capture: PM heard capex will slip` | The status line reads `Ratified: PM voice capture: PM heard capex will slip`; the item is gone from Needs ratification; the first tab's count drops by 1; on the Ratified tab it shows `Ratified by approver2` | evaluator |
| AC-30 | AC-25, focus on the page body | press `J` twice, then `K` once | The second row has `aria-current="true"` and no other row does | evaluator |
| AC-31 | AC-25, `Broken commitment` chosen in `Category`, `J` pressed until the row `Broken commitment: Publish a 2030 target by Q3` has `aria-current="true"`, focus on the page body | press `A` | `commitment:tri_cm1` is ratified (status line `Ratified: Broken commitment: Publish a 2030 target by Q3`) | evaluator |
| AC-32 | AC-25, focus in the `Category` select | press `J` | The selected row does not change | evaluator |
| AC-33 | Stack with no pending items (every item ratified, or `status=pending` returns `count` 0), signed in as `approver2` | open `#/triage` | The list shows `Inbox zero` and `All four-eyes checkpoints are cleared.` | evaluator |
| AC-34 | Stack | open `#/stewardiq` | The StewardIQ workspace links `Triage Inbox`, and that link opens `#/triage` | evaluator |
| AC-35 | Slice 8 PR head | `cd backend && python3 -m pytest tests/test_stewardiq_rbac.py`, with `git diff --stat origin/main...HEAD -- backend/tests/test_stewardiq_rbac.py` empty | Exit 0 (slice 2's outreach approval behaves as before) | unit |
| AC-36 | Slice 8 PR head | `git grep -n -E 'workflow_status\|approved_by\|verified_by\|e6_interaction_type\|validator_name' -- backend/arp/db/postgres_models.py` | Exit 1 | unit |
| AC-37 | Stack, seeded | AC-1's request | Item `e6:tri_long` has `title` = `Advocacy outreach: ` followed by `abcdefghij` repeated 10 times (100 characters), `issuer_name` = `tri_co2`, `proposed_by` = null | holdout |
| AC-38 | Stack, seeded | `POST /api/stewardship/triage/voice:tri_va2/ratify` `{"comment": "  "}` as `approver2` | `validator_comment` of `tri_va2` = `Approved via Triage Inbox` | holdout |
| AC-39 | AC-25, focus on the page body | press Ctrl+A | No item is ratified (the status line stays empty, the tab counts are unchanged) | evaluator |
| AC-40 | AC-25 | ratify the first row with `A` | The row now first in the list has `aria-current="true"` | evaluator |
| AC-41 | AC-25 | find `Advocacy outreach: abcdefghij…` | It shows `Proposed by unknown` and `tri_co2` | evaluator |
| AC-42 | AC-25, Ratified tab, `Category` = `VOICE L3+ validation`, no ratified VOICE item | look at the list | `No items in this category.` | evaluator |
| AC-43 | Stack, seeded; two `POST /api/stewardship/triage/voice:tri_va2/ratify` `{"comment": ""}` sent at the same time, as `approver1` and `approver2` | `SELECT count(*) FROM stw_validation_events WHERE assessment_id = 'tri_va2'` | `1`; one request answered `200`, the other `409` | holdout |

Must not change: slice 2's outreach approval (AC-24, AC-35); no schema change (AC-22, AC-23, AC-36, umbrella AC-5, AC-6,
AC-10).

## Non-goals

- Reject, defer or "request revision" actions; bulk ratify.
- Any trigger, SLA stall, proxy conflict or selection-review category (their tables are absent or belong to slices 6
  and 9), client-overlay callouts, mandate filters, the evidence drawer.
- Escalating a broken commitment or changing its `status`.
- Sidebar or hub navigation beyond D7's two entries (slice 11).
