# StewardIQ slice 9: Client Overlay and mandate switcher

Date: 2026-11-29
Slug: stewardiq-client-overlay-design
Parent: [`2026-11-28-stewardiq-slicing-design.md`](2026-11-28-stewardiq-slicing-design.md) (slice 9 of 13)
Risk: this spec PR is `risk:low` (one docs file). The slice 9 PR it describes is `risk:normal` (Slices table).

Status: **approved 2026-11-29** (Selbstfreigabe nach spec-critic, Owner-Karte 2026-11-29 11:40 UTC; spec-critic round 3 "Ready for approval" on head `4525d39`).

## Summary

StewardIQ keeps one **house view** per company: one engagement record, one set of issues. A client mandate (a
pension fund, a sovereign fund) holds only part of the house universe and sometimes wants something different for a
company it holds, for example to exclude it or to report it differently. The Client Overlay shows the house view
through one mandate: which companies the mandate holds, which of them the house engages, and the few places where
the mandate departs from the house view. Those departures are **client exceptions**, rows in slice 1's
`stw_client_exceptions` table; the house record is never copied per client.

This slice adds:

- `backend/arp/domains/stewardiq/overlay.py`: mandates from portfolio tags, the overlay of one mandate, and client
  exceptions read and written with SQL (`sqlalchemy.text`), with no ORM class for `stw_client_exceptions`.
- Five routes in a new router `backend/arp/api/routers/stewardship_mandates.py` (prefix `/api/stewardship`).
- A viewer test user `viewer1` (token `t_viewer1`) in `config/users.e2e.json`, so the e2e stack has all three roles.
- A third StewardIQ tab, **Client overlay** (`#/stewardship/mandates`, `#/stewardship/mandates/<client_id>`), with
  the mandate switcher, the mandate's figures, its holdings and its exceptions.

Source: PR #63's `backend/arp/stewardship/client_overlay.py`, `stores/overlay_store.py`,
`frontend/src/lib/clientOverlay.ts` and `pages/steward/ClientOverlay.tsx` (`feat/stewardiq-consolidated`), without
the parts that are fixed demo numbers or belong to removed features (see "Left out").

## Why

- `stw_client_exceptions` exists on `main` since slice 1 (`0004_stewardiq_voice`) but nothing reads or writes it.
- The worklist already has `portfolio:<id>` and `group:<id>` scopes, but no notion of a client and no place to
  record that a client departs from the house view.
- #63's version cannot be copied as is: its counterfactual "alpha" rows are hard-coded (68.5 %, 41.0 %), its
  packet buttons only print a message, its exception kinds include `tier_*` and `escalation_*` (removed in v2), and
  it uses an ORM class for a 0004 table, which slice 1's spec rules out.

## Goals

- G1: list the mandates and switch between them (AC-1 to AC-6, AC-29 to AC-33).
- G2: show one mandate's holdings, house engagement coverage and exceptions in EUR (AC-7 to AC-9, AC-45, AC-12, AC-13, AC-46, AC-20, AC-34 to AC-36).
- G3: record a client exception for a held company, with the role and input checks (AC-10, AC-11, AC-14 to AC-19, AC-37, AC-47, AC-38).
- G4: decide an exception under the four-eyes rule of slice 2 (AC-21 to AC-27, AC-39, AC-40).
- G5: change nothing that exists (AC-28, AC-41 to AC-43); anti-goals AC-42 to AC-44.

Anti-goals: regulatory packets (UK SC, SRD II, SFDR), counterfactual attribution, Tiers, Escalation, voting
overrides, an ORM class for `stw_client_exceptions`, a new Alembic revision, a mandate filter on other pages
(Triage, Reporting and Navigation are slices 8, 10a/10b and 11).

## Design

### Mandates

A **mandate** is a client id `<cid>` and the portfolios that carry the tag `client:<cid>` (from
`PortfolioStore.list_portfolios()`). `<cid>` is the tag text after `client:`, trimmed and lower-cased; a tag whose
`<cid>` does not match `^[a-z0-9][a-z0-9_-]{0,63}$`, or is `house`, is ignored. A portfolio with two client tags belongs to both
mandates.

The mandate's **label** is the text after `client_name:` in the first tag of that form, looking at the mandate's
portfolios in `portfolio_id` order; with no such tag it is `<cid>`.

A client mandate whose portfolios hold nothing is still listed, with `aum_eur` `0.0` and `company_count` `0`.

The **house** is the pseudo-mandate `house` with label `House`: `portfolio_ids` = every `list_portfolios()` id, holdings over all portfolios, and every holding row has `live_exceptions` `0`.

### Holdings and figures

Holdings come from `worklist.fund_holdings(store)` (each portfolio's newest snapshot on or before the global latest
snapshot date, only holdings that resolve to a company, values in `market_value_eur`). For a mandate:

- `exposure_eur` of a company = the sum of its `market_value_eur` over the mandate's portfolios, rounded to 2 decimals.
- `holdings` = the companies with `exposure_eur > 0`, sorted by `exposure_eur` descending, then `company_id`.
- `weight_pct` = `exposure_eur / aum_eur * 100`, rounded to 2 decimals.
- `aum_eur` = the sum of the unrounded exposures, rounded to 2 decimals.
- A company is **engaged** when the engagement store holds a record for its `company_id` with at least one issue
  whose status is `open` or `stalled` (`monitoring.OPEN`). Each holding row carries `engaged: true|false` and
  `open_issues` (that count).
- An exception is **live** when its `status` is `open`, `acknowledged`, `pending` or `active`.
- `house_view_pct` = companies in `holdings` with no live exception of this mandate, divided by the number of
  companies in `holdings`, times 100, rounded to 1 decimal; `100.0` when `holdings` is empty.

Company `name` is `PortfolioStore.get_company(company_id).name`, else the `company_id`.

### Exceptions

A client exception row written by this slice has: `exception_id` = `cexc_` + 12 lowercase hex characters,
`source` = `app`, `client_id` = `<cid>`, `client_name` = the mandate label, `legacy_company_id` = the company id
(`company_uuid` stays `NULL`: stewardship company ids are not `companies.id` UUIDs), `exception_type` from the
request, `theme` from the request or `NULL`, `note` from the request (trimmed), `status` = `open`,
`decision` = `pending`, `decided_by` and `decided_at` `NULL`, `extension_metadata` = `{"created_by": <user id>}`.

`exception_type` is one of the four values slice 1's CHECK allows: `exclusion_list`, `programme_override`,
`threshold_override`, `reporting_overlay`. `kind`, `domain`, `subject_id`, `detail` and `rule_payload` are not
written.

A decision sets `decision` to `adopt` or `decline`, `status` to `active` (adopt) or `dismissed` (decline),
`decided_by` to the approver's normalized id and `decided_at` to now. Only an exception whose `decision` is
`pending` can be decided. The approver is checked with `arp.domains.stewardiq.public.check_approval(authors=[created_by],
approver_id=principal.user_id, approver_role=principal.role, action="client exception decision")`; an
`ApprovalRefused` answers `403` with its message as `detail`.

### Routes

All under `/api/stewardship`, response models in the router, `openapi.json` and `schema.gen.ts` regenerated.

| Method and path | Role | Answer |
|---|---|---|
| `GET /mandates` | viewer | `{"mandates": [Mandate]}`: `house` first, then client mandates by `mandate_id` |
| `GET /mandates/{mandate_id}/overlay` | viewer | `Overlay` of `house` or a client mandate; 404 for an unknown id |
| `GET /mandates/{mandate_id}/exceptions` | viewer | `{"exceptions": [ClientException]}`, newest `created_at` first; 404 for an unknown or `house` id |
| `POST /mandates/{mandate_id}/exceptions` | analyst | 201 and the new `ClientException`. Checks in this order: no valid sign-in → 401; role below analyst → 403; body schema (unknown type, missing field) → 422; unknown or `house` mandate → 404; blank note → 422 `Note must not be blank`; company not in the mandate's `holdings` → 422 `Company <id> is not held by mandate <cid>` |
| `POST /mandates/{mandate_id}/exceptions/{exception_id}/decision` | signed in (four-eyes decides) | 200 and the updated `ClientException`. Body `{"decision": "adopt"\|"decline"}`, else 422. Checks in this order: no valid sign-in → 401; body schema → 422; unknown mandate, or no exception with that id for that mandate → 404; `decision` not `pending` → 409 with `detail` `Exception <id> is already decided`; then `check_approval` → 403 |

- `Mandate`: `mandate_id`, `label`, `kind` (`house` or `client`), `portfolio_ids` (sorted), `aum_eur`,
  `company_count` (= length of its `holdings`).
- `Overlay`: the `Mandate` fields plus `engaged_count`, `live_exception_count`, `house_view_pct`, `holdings`
  (`company_id`, `name`, `exposure_eur`, `weight_pct`, `engaged`, `open_issues`, `live_exceptions`: the number of live
  exceptions of this mandate for the company) and `exceptions` (the mandate's exceptions as in the list route; `[]` for
  `house`). For `house`, `live_exception_count` is `0` and `house_view_pct` is `100.0`.
- `ClientException`: `exception_id`, `client_id`, `company_id`, `exception_type`, `theme`, `note`, `status`,
  `decision`, `created_by`, `decided_by`, `decided_at`, `created_at` (ISO 8601 UTC, or `null`).
- Create body: `company_id` (str), `exception_type` (one of the four), `note` (str), `theme` (str, optional).

### Page

`StewardWorkflow`'s tab bar gets a third tab, **Client overlay**, after Workbench and Drafting
(`STAGE_TABS` id `mandates`). The page lives in `frontend/src/features/stewardiq/ClientOverlay.tsx`, lazy-loaded,
and calls the routes through the typed client and TanStack Query.

- A `<select>` labelled **Mandate** lists the mandates as `<label> · <aum in EUR>` (`House` for `house`); choosing
  one navigates to `#/stewardship/mandates/<mandate_id>` (`#/stewardship/mandates` for `house`). The URL is the
  only state: reload and Back land on the same mandate.
- Four figures: **AUM (EUR)**, **Companies held**, **Engaged by the house** (`engaged_count`), **Follows house
  view** (`house_view_pct` with `%`).
- A holdings table: Company, Exposure (EUR), Weight, House engagement (`<n> open issue(s)` or `Not engaged`),
  Client exceptions (count). The company name links to `#/companies/<company_id>`.
- For a client mandate, an **Exceptions** section: one row per exception with company name, type in words
  (`exclusion list`, `programme override`, `threshold override`, `reporting overlay`), note, status, `recorded by <created_by>` and, once
  decided, `decided by <decided_by>`. For an analyst or approver, a **Record exception** form (company `<select>` of the held
  companies, type `<select>`, note `<textarea>`, Save). For an approver, `Adopt` and `Decline` buttons on each
  pending row. A refused request shows the server's `detail` text in an alert under the form or row.
- For `house`, no Exceptions section; the line `Pick a client mandate to see where it departs from the house view.`
- With no client mandates at all, the house view still shows its figures and (empty) table, and the line
  `No client mandates yet. Tag a portfolio with client:<id> to add one.` replaces the `Pick a client mandate…` line.

EUR amounts use `Intl.NumberFormat("en-GB", {style: "currency", currency: "EUR", maximumFractionDigits: 0})`.

Routing: `App.tsx` passes `route.params[1]` to `StewardWorkflow` as `mandateId`; `StewardWorkflow` accepts
`mandates` as a tab id and renders `ClientOverlay` with that `mandateId` (absent = `house`).

### Left out (from #63)

`list_mandates`'s built-in `nordic`/`ukdb` mandates with 0 EUR, the hard-coded counterfactual attribution rows, the
UK SC / SRD II / SFDR packet buttons, exception kinds `tier_*` and `escalation_*`, `house_step` / `client_step`,
the `MandateContext` provider (one page uses the mandate today; slice 11 decides whether the switcher moves into the
shell), `stw_report_runs` writes (slice 10a).

## Acceptance

**Fixture.** The app from `backend/scripts/e2e_stack.sh up` (Postgres at head). That script seeds demo portfolios, so
every row first removes all existing data: `TRUNCATE holdings, security_resolutions, securities, portfolios,
legacy_companies, stw_client_exceptions` plus every table in `STEWARDSHIP_TABLES`, with `CASCADE`. "A database with
no portfolios" means that truncate and nothing seeded. The data below is written through
`PostgresPortfolioStore` and `PostgresEngagementStore` against `ARP_POSTGRES_DSN` (no API creates tagged portfolios or
sets issue statuses): companies `c_a` "Alpha AG", `c_b` "Beta plc", `c_c` "Gamma SA", `c_d` "Delta Oy" (`save_company`);
securities `s_a` to `s_d`, each with `company_id` the matching company and no resolution (`save_security`); portfolios
and one snapshot at `2026-06-30` (`save_portfolio`, `save_snapshot`):

| Portfolio | Tags | Holdings (`market_value_eur`) |
|---|---|---|
| `p_nordic_eq` | `client:nordic`, `client_name:Nordic Sovereign` | `s_a` 600.00, `s_b` 300.00 |
| `p_nordic_fi` | `client:nordic` | `s_b` 100.00 |
| `p_house` | none | `s_c` 500.00 |
| `p_bad` | `client:Not Valid!` | `s_d` 50.00 |

Engagement records: `c_a` with two issues, one left `open` and one set to `closed` (`set_issue_status`); `c_c` with one
issue set to `stalled`. Users from `config/users.e2e.json`: `analyst1` (analyst), `approver1` and `approver2`
(approver), and `viewer1` (viewer, token `t_viewer1`), which this PR adds. Every request sends
`Authorization: Bearer t_<user>`. "`E1`" is the exception created in AC-10.

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | Fixture | `GET /api/stewardship/mandates` as `viewer1` | 200; `mandates` is exactly `[{mandate_id: "house", kind: "house", label: "House", portfolio_ids: ["p_bad","p_house","p_nordic_eq","p_nordic_fi"], aum_eur: 1550.0, company_count: 4}, {mandate_id: "nordic", kind: "client", label: "Nordic Sovereign", portfolio_ids: ["p_nordic_eq","p_nordic_fi"], aum_eur: 1000.0, company_count: 2}]` | holdout |
| AC-2 | Fixture plus portfolio `p_x` tagged `client:ukdb` with a `2026-06-30` snapshot holding `s_c` 10.00 | `GET /api/stewardship/mandates` | 200; 3 entries; the third is `{mandate_id: "ukdb", kind: "client", label: "ukdb", portfolio_ids: ["p_x"], aum_eur: 10.0, company_count: 1}` | holdout |
| AC-3 | Fixture plus tag `client:NORDIC` on `p_house` | `GET /api/stewardship/mandates` | 200; 2 entries; `nordic` has `portfolio_ids` `["p_house","p_nordic_eq","p_nordic_fi"]`, `aum_eur` `1500.0` | holdout |
| AC-4 | A database with no portfolios | `GET /api/stewardship/mandates` | 200; `mandates` is `[{mandate_id: "house", kind: "house", label: "House", portfolio_ids: [], aum_eur: 0.0, company_count: 0}]` | holdout |
| AC-5 | Fixture plus tag `client:house` on `p_house` | `GET /api/stewardship/mandates` | 200; 2 entries; exactly one has `mandate_id` `house`, and its `kind` is `house` | holdout |
| AC-6 | Fixture plus portfolio `p_empty` tagged `client:empty` with no snapshot | `GET /api/stewardship/mandates` | 200; an entry `{mandate_id: "empty", kind: "client", label: "empty", portfolio_ids: ["p_empty"], aum_eur: 0.0, company_count: 0}` | holdout |
| AC-7 | Fixture | `GET /api/stewardship/mandates/nordic/overlay` | 200; `holdings` is `[{company_id: "c_a", name: "Alpha AG", exposure_eur: 600.0, weight_pct: 60.0, engaged: true, open_issues: 1, live_exceptions: 0}, {company_id: "c_b", name: "Beta plc", exposure_eur: 400.0, weight_pct: 40.0, engaged: false, open_issues: 0, live_exceptions: 0}]`; `aum_eur` `1000.0`; `company_count` 2; `engaged_count` 1; `live_exception_count` 0; `house_view_pct` `100.0`; `exceptions` `[]` | holdout |
| AC-8 | Fixture | `GET /api/stewardship/mandates/house/overlay` | 200; `holdings` company ids in order `c_a`, `c_c`, `c_b`, `c_d` with `exposure_eur` 600.0, 500.0, 400.0, 50.0; `c_c` has `engaged` true and `open_issues` 1; `engaged_count` 2; `live_exception_count` 0; `house_view_pct` `100.0`; `exceptions` `[]` | holdout |
| AC-9 | Fixture | `GET /api/stewardship/mandates/nobody/overlay` | 404 | holdout |
| AC-45 | Fixture plus a second `p_nordic_eq` snapshot at `2026-07-31` holding only `s_a` 200.00 | `GET /api/stewardship/mandates/nordic/overlay` | 200; `holdings` is `c_a` 200.0 then `c_b` 100.0; `aum_eur` `300.0` | holdout |
| AC-10 | Fixture | `POST /api/stewardship/mandates/nordic/exceptions` as `analyst1` with `{"company_id": "c_b", "exception_type": "exclusion_list", "note": " Client excludes coal "}` | 201; `client_id` `nordic`, `company_id` `c_b`, `exception_type` `exclusion_list`, `theme` `null`, `note` `Client excludes coal`, `status` `open`, `decision` `pending`, `created_by` `analyst1`, `decided_by` `null`, `decided_at` `null`; `exception_id` matches `^cexc_[0-9a-f]{12}$` | holdout |
| AC-11 | After AC-10 | `SELECT client_name, legacy_company_id, company_uuid, source, extension_metadata->>'created_by' FROM stw_client_exceptions` | One row: `Nordic Sovereign`, `c_b`, `NULL`, `app`, `analyst1` | holdout |
| AC-12 | After AC-10 | `GET /api/stewardship/mandates/nordic/overlay` | `live_exception_count` 1; the `c_b` row has `live_exceptions` 1; `house_view_pct` `50.0`; `exceptions` has 1 row, `E1` | holdout |
| AC-13 | After AC-10, and a second exception of `nordic` for `c_b` created the same way, then declined by `approver1` | `GET /api/stewardship/mandates/nordic/exceptions` | 200; 2 rows, the declined one first (newest `created_at`), with `status` `dismissed` | holdout |
| AC-46 | Same as AC-13 | `GET /api/stewardship/mandates/nordic/overlay` | `live_exception_count` 1; the `c_b` row has `live_exceptions` 1 | holdout |
| AC-14 | Fixture | The AC-10 request as `viewer1` | 403; `stw_client_exceptions` has 0 rows | holdout |
| AC-15 | Fixture | The AC-10 request as `viewer1` to mandate `nobody` | 403 | holdout |
| AC-16 | Fixture | The AC-10 request as `analyst1` with `company_id` `c_c` | 422; `detail` is `Company c_c is not held by mandate nordic`; 0 rows | holdout |
| AC-17 | Fixture | The AC-10 request as `analyst1` with `note` `"   "` | 422; `detail` is `Note must not be blank`; 0 rows | holdout |
| AC-18 | Fixture | The AC-10 request as `analyst1` with `exception_type` `escalation_override` | 422; 0 rows | holdout |
| AC-19 | Fixture | The AC-10 request as `analyst1` to mandate `house` | 404; 0 rows | holdout |
| AC-20 | Fixture | `GET /api/stewardship/mandates/house/exceptions` | 404 | holdout |
| AC-21 | After AC-10 | `POST /api/stewardship/mandates/nordic/exceptions/<E1>/decision` as `approver1` with `{"decision": "adopt"}` | 200; `decision` `adopt`, `status` `active`, `decided_by` `approver1`, `decided_at` not null | holdout |
| AC-22 | After AC-10 | The AC-21 request as `approver1` with `{"decision": "decline"}` | 200; `decision` `decline`, `status` `dismissed` | holdout |
| AC-23 | An exception of `nordic` for `c_b` created by `approver1` | `POST .../decision` on it as `approver1` with `{"decision": "decline"}` | 403; `detail` is `Four-eyes rule: client exception decision needs an approver who is not an author`; the row still has `decision` `pending` | holdout |
| AC-24 | After AC-10 | The AC-21 request as `analyst1` | 403; `detail` is `Requires role 'approver' for client exception decision`; `E1` still `pending` | holdout |
| AC-25 | After AC-21 | The AC-21 request as `approver2` with `{"decision": "decline"}` | 409; `detail` is `Exception <E1> is already decided`; `E1` still `adopt`, `active`, `approver1` | holdout |
| AC-26 | Fixture | `POST /api/stewardship/mandates/nordic/exceptions/cexc_000000000000/decision` as `approver1` with `{"decision": "adopt"}` | 404 | holdout |
| AC-27 | Fixture | The AC-26 request with `{"decision": "maybe"}` | 422 | holdout |
| AC-28 | Fixture | `GET /api/stewardship/worklist?scope=house` and `GET /api/stewardship/worklist/scopes`, before and after AC-10 | Each JSON body after equals the one before | holdout |
| AC-29 | Fixture, signed in as `viewer1` | Open StewardIQ's Steward Workflow | The tab bar shows `Workbench`, `Drafting`, `Client overlay` in that order | evaluator |
| AC-30 | AC-29 | Click `Client overlay` | The address is `#/stewardship/mandates`; a select labelled `Mandate` shows `House · €1,550` selected | evaluator |
| AC-31 | AC-30 | Choose `Nordic Sovereign · €1,000`, then reload | The address is `#/stewardship/mandates/nordic`, and after the reload Nordic is still selected | evaluator |
| AC-32 | AC-31 | Press Back | The address is `#/stewardship/mandates` and `House` is selected | evaluator |
| AC-33 | A database with no portfolios | Open `#/stewardship/mandates` | The four figures read `€0`, `0`, `0`, `100.0%`; the holdings table has no rows; the line `No client mandates yet. Tag a portfolio with client:<id> to add one.` is shown in place of the `Pick a client mandate…` line; no error alert | evaluator |
| AC-34 | Fixture | Open `#/stewardship/mandates/nordic` | Figures read AUM (EUR) `€1,000`, Companies held `2`, Engaged by the house `1`, Follows house view `100.0%` | evaluator |
| AC-35 | Fixture | Open `#/stewardship/mandates/nordic` | Table rows: `Alpha AG` with `1 open issue`, `Beta plc` with `Not engaged`; `Alpha AG` links to `#/companies/c_a` | evaluator |
| AC-36 | Fixture | Open `#/stewardship/mandates` | No Exceptions section and no Record exception form; the line `Pick a client mandate to see where it departs from the house view.` is shown | evaluator |
| AC-37 | Fixture, signed in as `analyst1` | On Nordic, record an exception for `Beta plc`, type `exclusion list`, note `Client excludes coal`, Save | Without a reload, the row appears in Exceptions with status `open` and `recorded by analyst1` | evaluator |
| AC-47 | After AC-37 | Look at the figures without a reload | Follows house view reads `50.0%` | evaluator |
| AC-38 | Fixture, signed in as `viewer1` | Open `#/stewardship/mandates/nordic` | No Record exception form | evaluator |
| AC-39 | After AC-37, signed in as `approver1` | Press `Adopt` on the row | The row shows status `active` and `decided by approver1`; its `Adopt` and `Decline` buttons are gone | evaluator |
| AC-40 | After AC-37, signed in as `analyst1` | Open `#/stewardship/mandates/nordic` | No `Adopt` or `Decline` buttons | evaluator |
| AC-41 | Slice 9 PR head | Open `#/stewardship/workbench`, then `#/stewardship/drafting` | Each renders its page with its tab marked active, as on `main`; no console error | evaluator |
| AC-42 | Slice 9 PR head | Open `#/engagement` and `#/portfolio-monitoring` | Neither shows a `Mandate` select | evaluator |
| AC-43 | Slice 9 PR head | `git diff origin/main --stat -- backend/migrations backend/arp/db/postgres_models.py` | Empty output (no Alembic revision, no ORM class) | unit |
| AC-44 | Slice 9 PR head | `git grep -n -i -E 'tier_\|escalation\|counterfactual\|srd ?(2\|ii)\|uk ?sc\|sfdr\|vot(e\|ing)' -- backend/arp/domains/stewardiq/overlay.py backend/arp/api/routers/stewardship_mandates.py frontend/src/features/stewardiq/ClientOverlay.tsx` | Exit 1 | unit |

Must not change: the worklist and its scopes (AC-28), the Workbench and Drafting tabs (AC-41), other pages (AC-42),
the schema and ORM (AC-43). The umbrella rows AC-1 to AC-10 and AC-12 of the parent spec hold for this PR too.

## Non-goals

- A mandate filter on Triage, Reporting or the Portfolio Monitor (their own slices).
- Editing or deleting an exception, or deciding it twice.
- Creating mandates in the UI: tags are set where portfolios are imported.
- Regulatory packets and counterfactual attribution.
