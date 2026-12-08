# StewardIQ slice 11: navigation and hash redirects for the new workspaces

Date: 2026-11-29
Slug: stewardiq-navigation-design
Parent: [`2026-11-28-stewardiq-slicing-design.md`](2026-11-28-stewardiq-slicing-design.md) (slice 11 of 13)
Risk: this spec PR is `risk:low` (one docs file). The slice 11 PR it describes is `risk:normal` (Slices table).

Status: **approved 2026-11-29** (Selbstfreigabe nach spec-critic, Owner-Karte 2026-11-29 11:40 UTC; spec-critic round 4 "Ready for approval").

## Summary

Slices 5b to 10b each add a StewardIQ page and, at most, one link to it. This slice gives StewardIQ one navigation:
the workspace row under the top bar (`WorkspaceRow`, fed by `WORKSPACES` in `frontend/src/lib/processes.ts`) lists
the StewardIQ pages in one fixed order, with the less used ones under **More**. The second tab strip inside Steward
Workflow (Workbench, Drafting, …), which repeats the row (design review 2026-11-29: "StewardIQ shows Workbench and
Drafting twice"), goes away. Old #63-style addresses (`#/stewardiq/monitor`, `#/stewardiq/war-room/<id>`, …) redirect
to the v2 pages.

The slice links only pages that exist: an entry or redirect whose page is not on `main` when the build branches off is
left out, so a slice that misses the 20:00 freeze is never linked.

## Why

- Each slice spec appends its page to `screens` on its own (#153 Triage, #162 Portfolio Monitor, #163 Selection) or to
  `STAGE_TABS` (#155 Reporting, #159 Client overlay); the War-Room (#160) has no link at all. The order is whatever
  merged first.
- Steward Workflow renders `STAGE_TABS` as an unstyled `.tab-bar` under the workspace row, so Workbench and Drafting
  appear twice on the same screen.
- #63 used `#/stewardiq/<page>` addresses; links shared from that branch should land on the v2 page.

## Goals

- G1: one StewardIQ navigation in a fixed order, row plus More (AC-1 to AC-4, AC-12 to AC-17, AC-23, AC-26).
- G2: no second tab strip in Steward Workflow (AC-5, AC-15, AC-16, AC-24, AC-25).
- G3: #63-style addresses redirect to the v2 pages, keeping the id after them (AC-6 to AC-8, AC-18, AC-19).
- G4: a page that is not on `main` is neither linked nor redirected to (AC-9, AC-10).
- G5: nothing else changes (AC-11, AC-20 to AC-22).

Anti-goals: new pages, changes to any page's content, Cockpit, Proxy Voting, Tiers, Escalation, a mandate switcher in
the top bar, sidebar or top-bar changes.

## Design

### D1. The StewardIQ entries

The full list, in this order (label, address, the page's slice, and how "present" is decided):

| # | Label | Address | Slice | Present when |
|---|---|---|---|---|
| 1 | Portfolio Monitor | `#/portfolioMonitor` | 5b | `portfolioMonitor` is a `TABS` id in `App.tsx` |
| 2 | Triage Inbox | `#/triage` | 8 | `triage` is a `TABS` id |
| 3 | Selection Workbench | `#/selection` | 6 | `selection` is a `TABS` id |
| 4 | Issuer War-Room | `#/issuerWarRoom` | 7 | `issuerWarRoom` is a `TABS` id |
| 5 | Client overlay | `#/stewardship/mandates` | 9 | `mandates` is an id in `STAGE_TABS` |
| 6 | Reporting | `#/stewardship/reporting` | 10a | `reporting` is an id in `STAGE_TABS` |
| 7 | Priority worklist | `#/stewardship/workbench` | on `main` | always |
| 8 | Drafting | `#/stewardship/drafting` | on `main` | always |
| 9 | Engagement | `#/engagement` | on `main` | always |
| 10 | RFP Answers | `#/rfp` | on `main` | always |

**Present** means true on `origin/main` at the merge base of the build PR's head (`git merge-base origin/main HEAD`).
The builder writes only the present entries into the code (no runtime feature check) and puts one line
`Present: <entry numbers>` (for example `Present: 1,2,3,4,5,6,7,8,9,10`) in the PR description; the evaluator reads it.
The unit tests (D4) work presence out themselves from the same sources: the `TABS` ids in the text of
`frontend/src/App.tsx` (the test reads the file; `App.tsx` is not changed) and the ids of `STAGE_TABS`.

`WORKSPACES` `stewardiq` gets `screens` = the present entries in this order, `row` = the present entries among 1 to 7,
`more` = the present entries among 8 to 10. Entry 7 keeps its address and only changes its label from `Workbench`
to `Priority worklist`, so it is not confused with the Selection Workbench. Only that `screens` label changes: the
`engage` process step label and the `STAGE_TABS` label (which the command palette shows) stay `Workbench`.
`processes` and its steps stay as they are.

**Late slices.** A slice among 1 to 6 that merges after this one adds its address to `screens` and `row` at its D1
position (and its D3 redirect), not at the end; its own spec's "appended to `screens`" is read that way.

### D2. One tab strip

`StewardWorkflow` stops rendering its `<nav className="tab-bar" aria-label="StewardIQ sections">`. `STAGE_TABS` stays
(the command palette and the routing in `StewardWorkflow` read it). The page header (title, help text, "Companies
covered") stays. The workspace row marks the current entry with `aria-current="page"` as it already does for any
`screens` address. Bare `#/stewardship` (no stage) shows the Workbench content and the row marks `StewardIQ` current,
as `WorkspaceRow` does today for an address no screen matches; no code change for it.

### D3. Redirects

`RETIRED` and `MOVED` in `frontend/src/lib/nav.ts` get these entries, each only when its target entry is present (D1):

| Old address | Lands on | Kind |
|---|---|---|
| `#/stewardiq/monitor` (and below) | `#/portfolioMonitor` | RETIRED |
| `#/stewardiq/triage` (and below) | `#/triage` | RETIRED |
| `#/stewardiq/selection` (and below) | `#/selection` | RETIRED |
| `#/stewardiq/war-room/<rest>` | `#/issuerWarRoom/<rest>` | MOVED |
| `#/stewardiq/overlay/<rest>` | `#/stewardship/mandates/<rest>` | MOVED |
| `#/stewardiq/reporting` (and below) | `#/stewardship/reporting` | RETIRED |

`#/stewardiq` itself stays the workspace page. `redirectHash` keeps its current matching rules (no query-string
handling is added).

### D4. Tests

`frontend/tests/stewardiqNav.test.ts`: works out presence (D1), then checks the `screens`, `row` and `more` lists for
the present entries and the absence of the others; that every `screens` address names a `TABS` id (for
`#/stewardship/<x>`, `x` is a `STAGE_TABS` id); the D3 redirects of present entries and `null` for absent ones.

## Superseded rows

These rows of other specs check the strip D2 removes or an order D1 changes. They are retired by this slice and
their checks move to the rows named:

- `stewardiq-client-overlay-design` AC-29 (the tab bar) → AC-1, AC-5; in AC-30 only "Click `Client overlay`" changes, to
  "Click `Client overlay` in the workspace row" (its Then, a `Mandate` select showing `House · €1,550`, stays, so AC-31
  keeps its start); the "tab marked active" part of AC-41 → AC-15, AC-16.
- `stewardiq-reporting-design` AC-36 (if that spec is on `main`) → AC-1, AC-12.
- `stewardiq-portfolio-monitor-design` AC-41 ("right after `Drafting`") → AC-1, AC-12.
- `stewardiq-triage-inbox-design` AC-34 stays valid: `Triage Inbox` is in the row (AC-1).

## Acceptance

"Full set" means entries 1 to 6 are all present (D1). "Running app" is `backend/scripts/e2e_stack.sh up` on the build
PR's head. Rows marked "(present)" apply to each entry the PR description's `Present:` line lists; an absent entry is
checked by AC-9 and AC-10 instead.

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | Running app | Open `#/stewardiq` | The workspace row reads `StewardIQ`, then the present entries among D1 1 to 7 in D1 order, then a `More` button. With the full set: `StewardIQ`, `Portfolio Monitor`, `Triage Inbox`, `Selection Workbench`, `Issuer War-Room`, `Client overlay`, `Reporting`, `Priority worklist`, `More` | evaluator |
| AC-2 | AC-1 | Press `More` | The menu lists `Drafting`, `Engagement`, `RFP Answers`, in that order | evaluator |
| AC-3 | Build PR head | The test of D4 reads `WORKSPACES` `stewardiq` | `screens` hrefs are the present D1 addresses in D1 order; `row` is the present ones among 1 to 7; `more` is entries 8 to 10 | unit |
| AC-4 | Build PR head | For every `screens` href of the StewardIQ workspace | Its first path part is a `TABS` id in `App.tsx`'s text; for `#/stewardship/<x>`, `x` is a `STAGE_TABS` id | unit |
| AC-5 | Running app | Open `#/stewardship/workbench` | The page has no element with `aria-label="StewardIQ sections"` | evaluator |
| AC-6 | Build PR head, War-Room present | `redirectHash` of `#/stewardiq/war-room/abc`, then of `#/stewardiq/war-room` | `#/issuerWarRoom/abc`, then `#/issuerWarRoom` | unit |
| AC-7 | Build PR head, each target present | `redirectHash` of `#/stewardiq/monitor`, `#/stewardiq/monitor/x`, `#/stewardiq/triage`, `#/stewardiq/selection`, `#/stewardiq/reporting`, `#/stewardiq/overlay/nordic`, `#/stewardiq/overlay` | `#/portfolioMonitor`, `#/portfolioMonitor`, `#/triage`, `#/selection`, `#/stewardship/reporting`, `#/stewardship/mandates/nordic`, `#/stewardship/mandates` | unit |
| AC-8 | Build PR head | `redirectHash("#/stewardiq")` | `null` | unit |
| AC-9 | Build PR head, an entry of 1 to 6 absent | Read `WORKSPACES` `stewardiq` | Its address is in none of `screens`, `row`, `more` | unit |
| AC-10 | Build PR head, an entry of 1 to 6 absent | `redirectHash` of its D3 old address | `null` | unit |
| AC-11 | Build PR head | `frontend/tests/nav.test.ts` as on `main` | Passes unchanged | unit |
| AC-12 | Running app (present) | Click the entry's link in the row | The address becomes the entry's D1 address | evaluator |
| AC-13 | Running app (present) | After AC-12's click | Exactly one link in the row has `aria-current="page"`, and it is the clicked one | evaluator |
| AC-14 | Running app | Click `Priority worklist` | The address becomes `#/stewardship/workbench` | evaluator |
| AC-15 | Running app | Open `#/stewardship/workbench` | `Priority worklist` has `aria-current="page"` | evaluator |
| AC-24 | Running app | Open `#/stewardship/workbench` | The `h2` `Workbench` is visible | evaluator |
| AC-16 | Running app | Open `#/stewardship/drafting` | The `More` button has `aria-current="page"` | evaluator |
| AC-25 | Running app | Open `#/stewardship/drafting` | The `h2` `Outreach drafting` is visible | evaluator |
| AC-17 | Running app at 390 px width | Open `#/stewardiq` | `document.documentElement.scrollWidth` is at most 390 | evaluator |
| AC-18 | Running app, War-Room present, then `backend/scripts/seed_war_room_demo.py --dsn <the stack's DSN>` run (prints `seeded 2 issuers`) | Open `#/stewardiq/war-room/<RWE AG's company_uuid from GET /api/stewardship/issuers>` | The address becomes `#/issuerWarRoom/<same id>` | evaluator |
| AC-19 | AC-18 | Look at the page | Its `h1` is that issuer's name from `GET /api/stewardship/issuers` | evaluator |
| AC-20 | Build PR head | `git diff --name-only origin/main...HEAD -- frontend/src` | A subset of `frontend/src/lib/processes.ts`, `frontend/src/lib/nav.ts`, `frontend/src/pages/StewardWorkflow.tsx` | unit |
| AC-21 | Build PR head | The D4 test compares every `WORKSPACES` entry except `stewardiq` with values it hard-codes, copied from `main` when the build branches off | `screens`, `row` and `more` deep-equal | unit |
| AC-22 | Build PR head | The D4 test reads `STAGE_TABS` and the `engage` process steps | `STAGE_TABS` labels are `Workbench`, `Drafting`, then `Client overlay` and `Reporting` where present; the `engage` step labels are `Workbench`, `Engagement`, `Drafting` | unit |
| AC-23 | Running app | Open `#/stewardship` | `StewardIQ` is the only row link with `aria-current="page"` | evaluator |
| AC-26 | Running app | Open `#/stewardship` | The `h2` `Workbench` is visible | evaluator |

Must not change: other workspaces (AC-21), `STAGE_TABS` and the process steps (AC-22), existing redirects (AC-11),
page content (AC-20).

## Non-goals

- Cockpit, Proxy Voting, Tiers, Escalation and their #63 addresses (`#/stewardiq/cockpit`, `#/stewardship/voting`):
  no redirect is added for them.
- Redirecting `#/stewardship` or `#/engagement` away: both pages stay.
- Links between pages (for example from Triage to the War-Room).
- A global mandate switcher.
