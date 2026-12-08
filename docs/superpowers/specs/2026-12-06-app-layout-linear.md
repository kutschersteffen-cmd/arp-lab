# App layout in the Linear look: sidebar, Home, Argus and workspace screens (Schneeweiß + Marine)

Status: Approved 2026-12-06, self-approved under the owner rule of 2026-11-28 after 5 spec-critic rounds (all blocking findings fixed)
Slug: `app-layout-linear`
Risk: `risk:normal` for every slice (frontend only; no API, schema or migration change)
Size: XL as a feature, nine slices of size M, one PR each

## In two sentences

The whole app moves to the look the owner approved on the canvas "Argus Mockups · Linear": one sidebar in place of
the top bar and the workspace tab rows, the Schneeweiß (light) and Marine (dark) palettes everywhere, and new pages
for Home, the Argus screens (Overview, New extraction, Monitor, Inspector, Review, Company ledger) and the four other
workspace overviews. Every number on a new page comes from an endpoint that exists on `main` or from a backend slice
named under "Dependencies"; this spec changes no backend code.

## Basis

- Owner decisions (Berlin time): 2026-12-05 23:26 and 2026-12-06 01:15 (the new layout applies to the whole app;
  Schneeweiß + Marine app-wide; one sidebar with small icons; cards only where they help), 2026-12-05 23:56 (Argus
  screens are Overview, New extraction, Monitor, Review, Inspector, Research Desk; Company ledger stays, group DATA;
  settings are part of New extraction), 2026-12-06 01:12 (the mockup Review replaces the built Results, Detail, Source
  and Run review), 17:23 ("alles übernehmen": the improved Home, Argus and workspace pages), 17:30 (keyboard, contrast
  and the 1024/390 variants fixed in the mockup), 18:43 "wenn bereit dann bitte den build starten" and 18:46, scope
  "Alles auf einmal".
- Reference: canvas https://claude.ai/artifact/9FhHf1sJZaTQV6svThJdDx, page "Ganze App", version 1796578887-63c3.
  Screenshots of the boards are committed in `docs/superpowers/specs/assets/app-layout-linear/` (table under
  "Reference boards"). The mockup is the reference for spacing, sizes and layout. Where this text and a mockup
  differ, this text wins. Mockup numbers and names ("267", "ARG-114", "RWE") are sample data.
- Builds on `landing-linear` (the 28 `--arp-*` tokens in `frontend/src/index.css`, `lib/hubData.ts`) and `agent-panel`
  (`PinnedAsk` with a `context` prop, posting to `POST /api/agent/turns`; merged).

## Decisions for the owner (defaults taken)

1. **Settings variant.** The board "2 New extraction · Settings" (`L-Settings`) is built, not `L-Settings2`/`3`.
2. **Screens without a mockup keep their content** (Theme Builder, Theme Radar, Taxonomies, Company page, Triage
   Inbox, Report Builder, Run history and the rest). They get the sidebar and the new palette through the
   legacy-variable mapping (item 1.2), nothing else.
3. **Old routes stay reachable.** Every hash route of `main` still opens a page. Routes whose screen this spec
   replaces redirect (item 5.1). `#/argus/settings` (Extraction settings) and `#/argusWalkthrough` stay as pages but
   leave the navigation.
4. **No per-screen counts** inside a workspace's sidebar group (the mockup's "3" next to Theme Builder). Counts sit
   next to Needs you, Monitor, Review and each workspace.
5. **Asks.** The Argus chat card is `PinnedAsk` with `context {workspace: "argus"}`. On the four workspace pages the
   pinned ask box becomes a ghost head button `Ask about <short>` that shows the same `PinnedAsk` (same `context` as on
   `main`) in a popover under the head; Escape or the button closes it.
6. **No undo after a decision.** The mockup's `Rückgängig` needs a reopen endpoint that `main` lacks. The note after a
   decision links to the item in Review instead.
7. **Settings shows what a flow stores today.** The mockup's Name, Purpose, Export, Publish to ledger, Execution
   (scheduled, batch), cost estimate, `Copy settings from a run` and model prices are not built: `FlowSettings` and
   `ProfileOverrides` (`arp/argus/flows.py`, `arp/argus/profiles.py`) have no such fields. They follow with a backend
   spec.
8. **Workspace KPI pills are generic.** The mockup's per-workspace KPIs (On the radar, To ratify, Holdings monitored, …)
   have no common data source. Each workspace page shows the same four pills: `Needs you`, `Running`,
   `Runs this month`, `Last run` (item 4.2). Workspace-specific KPIs follow later.
9. **Review pills.** The mockup's `All · 52` needs the decided values of a run, which no list endpoint gives with the
   open items. The Review page shows `Needs you`, `Verifier disagrees` and `Failed` (item 8.2).
10. **Company ledger and exports show what `main` serves.** The ledger page uses `GET /api/argus/ledger/{company_id}`
    (`arp/argus/ledger.py`: identifiers, `rows`, `runs`). The mockup's `Open` and `Documents` KPIs, the
    `Documents`, `Classification` and `Relations` tabs, `Download Excel` and the Review head's `Export` (extraction
    Excel is `argus-run-backend` slice 6) are not built. They follow with the backend.

## Dependencies

| Slice | Needs merged on `main` first |
|---|---|
| 1 Shell and shared parts | nothing beyond `main` dfac3cd1 |
| 2 Home, 4 Workspace pages, 8 Review | slice 1 |
| 3 Argus Overview | slice 1; `argus-run-backend` slices 4 (`GET /api/argus/runs`) and 5 (`GET /api/argus/schedules`) |
| 5 New extraction | slice 1; `argus-run-backend` slice 3 (`GET /api/argus/model-roles`) |
| 6 Monitor | slice 1; `argus-run-backend` slices 1 and 2 (`/progress`, `/attempts`, resume) |
| 7 Inspector | slice 1; `argus-run-backend` slice 1 (`/calls`, `GET /api/model-calls/{id}`) |
| 9 Company ledger | slice 1 (the page builds on `pages/ArgusLedger.tsx` of `main`) |

Slices 2 to 9 can run in parallel once their dependencies merge. A holdout row for a route or slice that is not on
`main` yet is skipped, not failed.

## Reference boards

`docs/superpowers/specs/assets/app-layout-linear/`, Schneeweiß `-snow`, Marine `-marine`:

| Screen | 1440 × 960 | 1024 × 960 | 390 × 844 |
|---|---|---|---|
| Sidebar | `rail-snow.png` | compact (item 1.5) | menu (item 1.6) |
| Home | `home-{snow,marine}.png` | `home-1024-{snow,marine}.png` | `home-390-{snow,marine}.png` |
| Argus Overview | `argus-{snow,marine}.png` | `argus-1024-{snow,marine}.png` | `argus-390-{snow,marine}.png` |
| R&D Lab | `rdlab-{snow,marine}.png` | `rdlab-1024-{snow,marine}.png` | `rdlab-390-{snow,marine}.png` |
| StewardIQ, Transition Intel, Data Hub | `stewardiq-…`, `transition-…`, `datahub-{snow,marine}.png` | as R&D Lab | as R&D Lab |
| New extraction | `settings-…`, `companies-…`, `documents-…`, `schema-{snow,marine}.png` | — | — |
| Monitor, Inspector, Review, Company ledger | `monitor-…`, `inspector-…`, `review-…`, `ledger-{snow,marine}.png` | — | — |

The renders had no WebGL, so Orb areas are empty in them.

## What changes

### Slice 1: Shell, palette and shared parts

1.1 **Tokens.** In `frontend/src/index.css` the Schneeweiß block (`:root[data-theme="light"]`) changes
`--arp-ink3` to `#526577` and `--arp-amber` to `#9A5218` (both now 4.5:1 on `--arp-sel`). Both blocks gain
`--arp-tint` (Marine `#131824`, Schneeweiß `#F3F6F9`) and `--arp-scrim` (Marine `rgba(0, 0, 0, 0.55)`, Schneeweiß
`rgba(7, 20, 38, 0.32)`). No other `--arp-*` value changes.

1.2 **Legacy variables follow the palette.** In both theme blocks each legacy variable is set to `var(<token>)`:

| Legacy | Token | Legacy | Token |
|---|---|---|---|
| `--bg` | `--arp-ground` | `--accent`, `--accent-ink` | `--arp-teal` |
| `--panel`, `--panel-2` | `--arp-card` | `--on-accent`, `--on-hi` | `--arp-ground` |
| `--panel-border` | `--arp-cardEdge` | `--hi`, `--hi-ink`, `--await-edge` | `--arp-amber` |
| `--panel-border-strong` | `--arp-ghostEdge` | `--high` | `--arp-green` |
| `--well` | `--arp-band` | `--low` | `--arp-red` |
| `--text` | `--arp-ink` | `--run` | `--arp-run` |
| `--muted` | `--arp-ink2` | `--sidebar-bg` | `--arp-rail` |
| `--field-border` | `--arp-segLine` | | |

`--paper`, `--ink`, `--paper-mark`, `--mid`, the `--cat-*` and `--brand-apex` keep their values. The theme switch is
unchanged (`data-theme` on `<html>`, `localStorage["arp.theme"]`, default dark; dark shows Marine, light Schneeweiß).

1.3 **The shell.** `AppTopbar` and `WorkspaceRow` are no longer rendered (their files may go). The app is a
two-column grid: the sidebar `nav[aria-label="Main"]` (class `app-sidebar`, 240 px wide, background `--arp-rail`, 1 px
`--arp-line` right edge, viewport height, scrolls on its own) and `main#main`. The skip link, the
`#announcer` live region, the command palette and its Ctrl K / ⌘K shortcut, every route of `App.tsx`, `ProcessBar`
and the hub sub-nav stay. The landing page (`#/welcome`) stays without the shell.

1.4 **Sidebar content**, top to bottom (`rail-snow.png`):

- Head row: the pixel ARP lockup (the `LOCKUP` path of `AppTopbar.tsx` in an `svg role="img" aria-label="ARP"`, as
  `Landing.tsx` does) in a link to `#/home`,
  and a button showing `Ctrl K` with the accessible name `Search or ask (Ctrl K)` that opens the command palette.
- `Home` (`#/home`) and `Needs you` (`#/review`). Needs you shows the `total` of `GET /api/waiting` in `--arp-amber`,
  13 px mono, right-aligned; no count when it is 0 or unknown.
- The current workspace's groups. The current workspace is Argus on every route whose first segment is `argus`
  (Research Desk and `#/argus/new/<preset>` included), on `#/home`, `#/review` and every route `workspaceOfRoute`
  gives no workspace for; else `workspaceOfRoute(hash)`. Argus has fixed groups: `Argus` with Overview `#/argus`,
  New extraction `#/argus/new`, Monitor `#/argus/monitor`, Review `#/argus/review`, Inspector `#/argus/inspector`,
  Research Desk `#/argus/desk`; then `Data` with Company ledger `#/argus/ledger`. Other workspaces use
  `sidebarGroups(w)` (item 1.7). Monitor's count is the number of runs in `GET /api/runs` with `run_type`
  `extraction` and status `running` or `pending`; Review's count is the number of items in
  `GET /api/review/items` whose `run_type` is in `ARGUS_RUN_TYPES`. Both in `--arp-ink3`, hidden at 0.
- `Workspaces`: the workspaces in the fixed order Argus, R&D Lab, StewardIQ, Transition Intel, Data Hub, without the
  current one, each with its 2D icon (item 1.8) and `short ?? name`, linking to `#/<id>`. Its count is the number of
  items in `GET /api/review/items` whose `run_type` is in that workspace's `runTypes`, in `--arp-amber`, hidden at 0.
- Footer, pinned to the bottom above a 1 px `--arp-line` hairline, shown only while a run in `GET /api/runs` has
  status `running`: a link `<n> run(s) · <label>`, 12 px mono, where n counts the running runs and `<label>` is the
  label (see "Every slice") of the newest running run (by `created_at`); then
  `<p> %` with p = `floor(100 × (completed_count + failed_count) / company_count)` (left out when `company_count`
  is 0); below, a 3 px bar in `--arp-run`, p % wide. It links to `#/argus/monitor/<run_id>` for an `extraction`
  run, else `#/history/<run_id>`.
- Under it: `SignedInAs` and the theme button (accessible names `Switch to light theme` / `Switch to dark theme`,
  behaviour unchanged).

Group titles: 11 px mono, `text-transform: uppercase`, letter-spacing 0.06em, `--arp-ink3`. Rows: 30 px high, 14 px
Geist, `--arp-ink2`, 16 px icon, 10 px gap, radius 5 px; hover `--arp-hover`. The current row carries
`aria-current="page"`: the sidebar link with the longest href that the hash equals or extends with `/…`, except that
on `#/argus/<flow_id>` and `#/argus/<flow_id>/…` (a flow id: any segment other than `new`, `desk`, `ledger`,
`settings`, `monitor`, `inspector`, `review`) it is New extraction. The current row has `--arp-ink` text, weight 500,
and sits on the selection indicator: one absolutely placed 30 px block `.app-sidebar-indicator`
(`aria-hidden="true"`) in `--arp-sel`, radius 5 px, whose `top`
transitions over 320 ms `cubic-bezier(.2,.8,.2,1)`; the new row's icon scales 1 → 1.12 → 1 over 180 ms. Under
`prefers-reduced-motion: reduce` neither animates. Every link and button of the app shows a 2 px solid `--arp-navy`
outline with 2 px offset on `:focus-visible`.

1.5 **Compact sidebar, viewport 641 to 1279 px.** 64 px wide; icons only, centred; each link keeps its accessible
name and, on hover and focus, shows an element with `role="tooltip"` holding that name; a count becomes a 6 px dot
in the count's colour at the icon's top right; group titles become 1 px `--arp-line` hairlines; the footer shows only
the bar.

1.6 **Phone, viewport 640 px and less.** No sidebar column. A 52 px bar `header.app-phonebar` (`--arp-rail`, 1 px
`--arp-line` bottom edge) holds a 44 × 44 px button `Open navigation` (`aria-expanded`), the current workspace's
`short ?? name` and `/ <label of the current sidebar link>`. The button opens the 240 px sidebar as a drawer from the
left over a `--arp-scrim` backdrop (`role="dialog"`, `aria-modal="true"`, focus moves into it); Escape, a backdrop
click or choosing a link closes it and focus returns to the button. Sidebar links are 44 px high in the drawer.
`document.documentElement.scrollWidth` never exceeds the viewport width.

1.7 **`sidebarGroups(w)`** in the new `frontend/src/lib/sidebar.ts`, pure, returns
`{ title: string; links: [href: string, label: string][] }[]`: first `{ title: w.short ?? w.name, links:
[["#/" + w.id, "Overview"]] }`; then, per process in `w.processes` order, `{ title: process.title, links }` where links
are the entries of `w.screens` whose href `h` satisfies `stepHref(step) === h` or
`stepHref(step).startsWith(h + "/")`, for each step that is not `planned`, in step order, each screen once and only in the first process that names it; empty process groups
are left out; last `{ title: "More", links }` with the screens no process group took, in `w.screens` order, left out
when empty.

1.8 **Workspace icons.** `frontend/src/components/WorkspaceIcon.tsx` (`WorkspaceIcon({id, hot})`) draws the 16 px 2D
icon of board `W-Icons` (Argus: slab bar, two outline towers, filled middle block; R&D Lab: top view, growing box
filled; StewardIQ: slabs with the lifted top one; Transition Intel: rising fins, one highlighted; Data Hub: four
rounded layers, the second from the bottom filled). Strokes use `currentColor`; the highlighted piece carries
`data-hot` and is filled `var(--arp-amberDot)` when `hot`, else `currentColor` with `opacity: 0.35`. The icon is
`aria-hidden="true"`. The sidebar passes `hot` = the workspace has open review items.

1.9 **Shared parts** for slices 2 to 4, built here so those slices run in parallel:
- `components/WorkspaceHead.tsx`: padding 36 px 40 px 16 px; a 48 px breadcrumb row `<workspace> / Overview`; a pill
  (26 px high, line-height 1, 7 px square dot); the animated `WorkspaceDrawing` at 150 × 117 px left of the `h1` in
  Geist Mono 40 px, weight 600, line-height 1, letter-spacing −0.02em; a purpose line; a button row (gap 10 px).
- `components/DecisionPanel.tsx`, root `section[aria-label="Decision"]`: for one review item (run id, item key):
  company · field, the value in 24 px mono (`String(context.value.value)`, else `String(payload.field.value)`, else `—`), the
  reason, the quoted passage and `<document> · p. <page>` from `GET /api/review/runs/{run_id}/items/{item_key}/context`,
  and the buttons `Approve` (primary: `{decision: "approve", reason_code: "confirmed", context_etag}`) and
  `Send back` (ghost: `{decision: "reject", reason_code: "other", context_etag}`), both to
  `POST /api/review/runs/{run_id}/items/{item_key}/decision` (`context_etag` = the context answer's `etag`), then `Open →` (`#/argus/review/<run_id>/<item_key>` for
  an `ARGUS_RUN_TYPES` item, else `#/review`). After a decision it calls `onDecided`, and an `aria-live="polite"`
  region shows `Approved: <title>` or `Sent back: <title>` with an `Open in Review` link for 8 s. Escape calls
  `onClose`. Items whose kind needs more than approve/reject (`conflict`, `identity`, `security`, `barrier_cell`,
  `no_documents`, `quarantined_document`) show only `Open →`.

### Slice 2: Home (`#/home`, boards `home-*`)

2.1 Head: a 13 px mono caption (`heroCaption`), the pill `<n> agents working` (n = runs with status `running`; no pill
at 0 or unknown), the `h1` `Good morning|Good afternoon|Good evening[, <name>].` in Geist 36 px weight 600 (no name for
`dev`, as `StartPage` does), the lead (`workingSentence` + `needsYouText`, rules unchanged), and right of it ghost
`Reports` (`#/reporting`) and primary `Open Needs you` (`#/review`).

2.2 Workspaces band: `--arp-wash`, radius 12 px, padding 22 px 22 px 24 px; title `Workspaces`, line "Each runs its
own processes. Amber means a person must act."; five cards in the order Argus, R&D Lab, StewardIQ, Transition Intel,
Data Hub, in a 5-column grid; each card (`--arp-ground`, 1 px `--arp-line`, radius 10 px, `--arp-shadow`) is a link
to `#/<id>` with the animated `WorkspaceDrawing` (as `StartPage` drives it on `main`), the name, a mono line
`<k> process(es)[ · <n> need you]` (n as the sidebar count) and `purpose`.

2.3 "Needs you first": title, line "Oldest first, across all workspaces.", pills (`button[aria-pressed]`) `All <n>`
then one per workspace with open items, `<short ?? name> <n>`, by count descending (ties in the order of 2.2). Rows:
the items of `GET /api/review/items` (filtered by the pressed pill), sorted by their run's `created_at` from
`GET /api/runs` ascending, then `item_key`; at most 8; each a `div[role="button"][tabindex="0"]`, 42 px high, with
the title (`<payload.name> · <payload.field_id>` when both exist, else the item's kind), a kind chip, the value
(13 px mono, weight 500, right; `—` when the payload has none) and the run date (`d MMM`, 13 px mono). Enter and
Space activate a row. Under the list `Showing <shown> of <total>`.

2.4 Choosing a row opens the `DecisionPanel` in a second grid column of 400 px; with no row chosen the list takes the
full width. A decision removes the row and lowers the counts; Escape closes the panel.

2.5 1024 px: compact sidebar, cards in 3 columns, the page scrolls as a whole, panel column 340 px. 390 px: phone
bar; "Needs you first" above the workspaces; cards in a sideways-scrolling strip of 256 px cards; rows 56 px with
kind and date under the title; the two head buttons share the width at 44 px height; the panel is a bottom sheet
(`role="dialog"`, max-height 78 %, radius 14 px 14 px 0 0, over `--arp-scrim`).

### Slice 3: Argus Overview (`#/argus`, boards `argus-*`)

3.1 `WorkspaceHead` with the Argus drawing, `h1` `Argus`, the purpose of `WORKSPACES`, the pill
`<a> runs active · <b> values need you · <c> stopped`, all from `GET /api/runs` (a = runs of an `ARGUS_RUN_TYPES`
type with status `running` or `pending`, b = the sidebar's Review count, c = such runs with status `failed`,
`cancelled` or `partially_completed`; zero parts left out), and
buttons primary `New extraction run →` (`#/argus/new`) and ghost `Open Research Desk` (`#/argus/desk`).

3.2 Run list, a flat bordered box that fills the remaining height and scrolls inside. Pills (`aria-pressed`): `All runs`,
`Running`, `Needs you`, `Drafts`, `Planned`, `Completed`, each with its count; a `Filter Ctrl F` search box that
filters by run id and label. Groups in that order, each with title and count. Sources: every page of
`GET /api/argus/runs` (follow `cursor`), one row per run or batch (a batch counts once); the flows of
`GET /api/argus/flows` with `run_id` null and at least one company (Drafts, as `argusRows` on `main`); `GET /api/argus/schedules` (Planned). `/api/argus/runs` lists
extraction runs only, so `transition_plan` runs are not in this list (they stay in Run history). The response body
and row fields are those of `argus-run-backend` slice 4's response model; holdout fixtures follow that model. Each row's
status is mapped by the page (a value that is already mapped passes through): `pending` → `open`; `failed`,
`cancelled`, `partially_completed` → `interrupted`; `completed` with `review_count` > 0 → `review`; `completed` with
`review_count` 0 → `completed`. Groups by that status: Running = `open` or `running`; Needs you = `interrupted` or `review`;
Completed = `completed`. A run row shows the run id (mono), its label · `company_count` companies, a 10-segment bar and
percent (`floor(100 × (completed_count + failed_count) / company_count)`, `--arp-run` while running). A batch row
shows the `batch_id` (mono), `<children> runs`, the bar and percent from the batch's sums. One action per row:
`Resume` (status `interrupted`; `POST /api/runs/{id}/resume`, for a batch on each interrupted child), `<n> to review`
(status `review`, n = `review_count`; `#/argus/review/<run_id>`), `Continue setup` (a draft row, which shows its `flow_id` (mono) and the first two company names:
`#/argus/<flow_id>/settings`), else the date (`d MMM`).

3.3 Right column, 380 px: the `DecisionPanel` of the oldest open Argus item (order of 2.3), its top level with the
pills; below it the chat card (1 px `--arp-cardEdge`, radius 10 px, `--arp-shadow`) holding `PinnedAsk` with
`context {workspace: "argus"}`. 3.4 Under both, the strip `01 · Plan`, `02 · Cite`, `03 · Approve` with the landing
page's three texts.

3.5 1024 px: compact sidebar; right column 340 px; the chat card is replaced by a ghost button
`Chat with documents` that shows it as a popover. 390 px: phone bar; head stacked (drawing 96 × 75, `h1` 32 px);
decision first, then the list (the page scrolls, the list does not); bars hidden; strip one column; 44 px buttons.

### Slice 4: Workspace pages (`#/rdLab`, `#/stewardiq`, `#/transitionIntel`, `#/dataHub`; boards `rdlab-*`, …)

4.1 `WorkspaceHead` with that workspace's drawing, `name`, `purpose`, the pill `<n> items need you[ · <m> step(s)
running]` (n = the sidebar count, m = steps whose `stepState` is `now`), the buttons of the boards (R&D Lab
`New theme →` `#/theme`, `Open Theme Radar` `#/emergingThemes`; StewardIQ `New engagement →` `#/stewardship`,
`Open Triage Inbox` `#/triage`; Transition Intel `Run monitoring →` `#/portfolio-monitoring`, `Open Scorecard`
`#/transition`; Data Hub `Load feed →` `#/feeds`, `Open Security Master` `#/securityMaster`) and, when asking is
allowed, `Ask about <short ?? name>` (decision 5).

4.2 Four KPI pills (`aria-pressed`, the first pressed by default), for the workspace's runs (runs whose `run_type`
is in its `runTypes`) and items (as the sidebar count): `Needs you <n>`; `Running <n>` (status `running` or
`pending`); `Runs this month <n>` (`created_at` in the current UTC month); `Last run <d MMM>` (newest `created_at`,
`—` when none). The pressed pill opens a `--arp-wash` box below: the pill's title and number, then its first three
rows (items in the order of 2.3, or runs newest first) and `All →` (`#/review` for Needs you, else `#/history`), and
`Showing <min(3,n)> of <n>`.

4.3 Process bands: one `--arp-wash` band per process (radius 12 px) with its title, `cadence` chip, a primary `Run`
button where `run` is set (doing what the process's run button does on `main`) and `Done when …` (`outcome`); a grid
of step cards (`--arp-ground`, radius 10 px, `--arp-shadow`; 4 columns at 1440) with the step number, the state line
from `stepStatusLine` unchanged (amber for `wait`, violet `--arp-run` for `now`, red for `failed`), `label` and
`does` (two lines). A step card that is not `planned` is a link to `stepHref(step)`. The zoomable flow viewer
(`ProcessFlow`, `StepPanel`), the hand-off legend and the pinned ask box are not shown on these pages; the new step
cards do not use the `hub-step` classes.

4.4 Right column, 380 px: `Needs you in <name>` with pills per item kind and a `DecisionPanel` per item (the first
three, `Showing 3 of <n>`), then `Activity`: the workspace's running runs with a violet bar and percent, failed runs
with `Resume` (`POST /api/runs/{id}/resume`), and the newest finished run with its date.

4.5 1024 px: compact sidebar, step cards in 2 columns, right column 320 px. 390 px: phone bar, head stacked, KPI pills
wrap, Needs you before the bands, step cards in one column, right column full width.

### Slice 5: New extraction (setup chain; boards `settings-*`, `companies-*`, `documents-*`, `schema-*`)

5.1 Routes. `#/argus/new` creates a draft as on `main` and goes to `#/argus/<flow_id>/settings`. `#/argus/<flow_id>`
goes to `#/argus/<flow_id>/settings`. Steps: `/settings`, `/1` Companies, `/2` Documents, `/3` Schema. Redirects:
`/4` → `#/argus/monitor/<run_id>` when the flow has a run, else `/3`; `/5`, `/5/<item>`, `/5/<item>/<view>` and
`/review` → `#/argus/review/<run_id>` (with `/<item>` when given) when the flow has a run, else `/3`. A 40 px mono
chain under the head reads `Settings → Companies → Documents → Schema`: the current step has `aria-current="step"`
and a 1 px `--arp-ink` underline, earlier steps are `--arp-green` with ` ✓`; each step is a link.

5.2 Settings: head `New extraction / <flow_id> · <first company names>` with primary `Continue to companies`.
Section `Run` (title, one-line explanation, a box of field rows: label and line left, control right): Profile
(`GET /api/argus/profiles`, writes `settings.profile`), Mode (cheap, normal, max; `settings.overrides.mode`), Passages
per field (1–50; `settings.overrides.passages_per_field`), Cost limit (USD; `settings.overrides.cost_limit_usd`), Run
review (on/off; `settings.overrides.run_review`). Section `Pipeline`: one row per entry of `GET /api/argus/model-roles` (`stage` as the label, `inputs` as the
line, `default` as the value); the extractor row's value is a text field, empty = `default`, that writes `settings.overrides.model` (as
`ArgusProfileFields` does on `main`). Choosing
a row opens a panel on the right (`role`, `stage`, `default`, `inputs`, `independent_of`, `note`) that slides in over
260 ms (none under reduced motion). Every change is saved with `PATCH /api/argus/flows/{id}` `settings`, as step 3
saves it on `main`.

5.3 Companies: the step 1 screen of `main` in the board's layout (source tabs, search `Name, LEI or ISIN · Ctrl F`,
table with checkbox, company and identifiers, country, stored reports, last run; right column `Selected <n>`, the
open decisions and the upload drop zone), same endpoints. Primary `Continue to documents`.

5.4 Documents: the step 2 screen of `main` in the board's layout (counts strip, documents grouped by company, action
chips, preview panel), same endpoints. Primary `Continue to schema`.

5.5 Schema: the step 3 schema choice of `main` in the board's layout (`Choose a schema` list with state chips, the
right panel with tabs Overview, Fields to extract, Instructions and rules, Version; `Edit in Schema Workbench` /
`Create in Schema Workbench`). Head: ghost `Schema Workbench`, primary `Review and start`, which opens a confirm
panel summarising the four steps with `Start run`: `POST /api/argus/flows/{id}/start`, then
`#/argus/monitor/<run_id>`.

### Slice 6: Monitor (`#/argus/monitor[/<run_id>]`, boards `monitor-*`)

In slices 6 and 7 an "Argus run" is a run with `run_type` `extraction` (`/progress`, `/attempts` and `/calls` cover
extraction runs only).

Without a run id the page opens the newest Argus run with status `running` or `pending`, else the newest Argus run
(replacing the hash), else shows `No extraction runs yet` and a link `New extraction` (`#/argus/new`). Head
`Monitor / <run_id> · <label>`, ghost `Open inspector` (`#/argus/inspector/<run_id>`), ghost `Stop run` in
`--arp-red` (`POST /api/runs/{id}/cancel`; hidden when not running). The run (head, label, KPIs) is the entry of
`GET /api/runs` with that `run_id`, in slices 6, 7 and 8 alike (no `GET /api/runs/{id}`). KPI strip between two
hairlines, from that run: a 10-square bar and `<completed_count + failed_count> / <company_count> companies · <p>%`;
`<a> active · <f> failed` (companies of `/progress` with a stage `running` / `failed`); `<review_count> values need
review`; `<input_tokens + output_tokens> tokens · $<estimated_cost_usd> · <cache> % cached` (cache =
`round(100 × cache_read_tokens / input_tokens)`, left out when `input_tokens` is 0); elapsed since `created_at`.
Above the stage cards the chosen company's `name` from `/progress`; stage cards (Read, Find, Extract, Check, Combine)
of the chosen company (first by default): time, status word, one
line; a `failed` card is red and holds `Resume from checkpoint` (`POST /api/runs/{id}/resume`). The table: company,
status word, one glyph per stage with `aria-label="<Stage>: <status>"` (`done` ✓ green, `running` ● violet,
`failed` ✕ red, `skipped` – grey, `not_reached` □ grey), bar and `percent` (`—` when null), and `Needs you`
(`Resume` when a stage failed, else `<n> to review` linking to `#/argus/review/<run_id>`, n = items of
`GET /api/review/items?run_id=<run_id>` whose `payload.company_id` is the row's `company_id`, else `—`). Clicking a row (or Enter on it)
chooses that company. Footer `<shown> of <total> shown` and the glyph legend. `/progress` and `/attempts` are polled
every 3 s while the run is `running` or `pending`.

### Slice 7: Inspector (`#/argus/inspector[/<run_id>[/<company_id>/<field_id>]]`, boards `inspector-*`)

Without ids: the run as Monitor picks it, then its first company and field in `/calls` order with an `error`, else
the first. Head `Inspector / <run_id> / <company> · <field>`, ghost `Run overview` (Monitor) and `Open in review`.
Tabs `Inputs`, `Read`, `Find`, `Extract`, `Check`, `Combine`, `Issues`; the page opens on the first stage tab (order
Read to Combine) with at least one call, else `Read`. `Inputs` has no count and lists the run's companies and
documents of the run's flow: it finds the flow in `GET /api/argus/flows` (the flow whose `run_id` is the run), then
lists that flow's `companies` and the `files` of `GET /api/argus/flows/{flow_id}`. A stage tab's count is the length of
`GET /api/runs/{id}/calls?company_id=<c>&field_id=<f>&stage=<stage>`; `Issues` counts those calls with a non-null
`error` (red). The call strip of the newest call of the tab: time, model, tokens in/out, cost, cache. Pills
`Summary`, `Full answer`, `JSON` (`aria-pressed`) and `<stage> · attempt <i> of <n>` (from `/attempts`). Summary is
the `Action log`: one entry per call of the company and field, oldest first, with a coloured square, the stage in
mono, a one-line result and the time. Full answer and JSON show `GET /api/model-calls/{id}`; when `redacted` is true
they show `Hidden for your role` and no prompt. Right column `Events` with count: the same calls plus each attempt's
start and end, by time.

### Slice 8: Review (`#/argus/review[/<run_id>[/<item_key>]]`, boards `review-*`)

8.1 Replaces `ArgusResults`, `ArgusDetail`, `ArgusSource` and `ArgusRunReview` (routes redirect, item 5.1). Head
`Review / <run_id> · <label>` with `<n> need you` (no `Export`, decision 10). Without a
run id: the open items of all Argus runs, newest run first, with the run id in each row.

8.2 Pills (`aria-pressed`): `Needs you · <n>` (the run's items in `GET /api/review/items?run_id=<id>`),
`Verifier disagrees · <k>` (those whose `payload.reason_codes` holds `verifier_disagrees`), `Failed · <f>` (holds
`extraction_failed`). The table (Company, Field, Period, Value, Conf, Verifier, Review reason) has one
`div[role="button"]` row per item; the first row is chosen on load; the chosen row has `--arp-sel`. Under it the field definition card (definition,
instruction, rules from the context answer).

8.3 Right: company · field and the value; buttons `Approve`, `Override`, `Reject`; the source pane, which shows the
context answer's evidence passage text (no page fetch) highlighted with background `var(--paper-mark)`, page stepper and zoom; `Passages` with page, chunk and score (no `Open Source` button). Approve sends `{decision: "approve", reason_code: "confirmed", context_etag}`; Reject sends
`{decision: "reject", reason_code: "other", context_etag}`; Override opens an inline form whose confirm sends
`{decision: "correct", reason_code: "other", corrected_value: {value: <typed>}, correction_citation: <the quoted
passage's citation>, context_etag}`, all to `POST /api/review/runs/{run_id}/items/{item_key}/decision`. After a
decision the next row is chosen.

8.4 Keyboard, when focus is not in an `input`, `textarea` or `select`: ↓ / ↑ choose the next / previous row, `A`
approves, `R` rejects, `O` opens Override.

### Slice 9: Company ledger (`#/argus/ledger[/<company_id>]`, boards `ledger-*`)

`pages/ArgusLedger.tsx` of `main` in this look, same data (`GET /api/argus/ledger?q=` for the search,
`GET /api/argus/ledger/{company_id}`; decision 10): head `Company ledger / <name>` with the switch-company search, the
name in an `h1` (32 px Geist, weight 600) and the identifier line (ticker, LEI, ISIN, CIK, country, sector, those
present) in mono, primary `New extraction for <name>` (creates a draft with `POST /api/argus/flows`, adds the company
with `POST /api/argus/flows/{id}/companies` (body `{company: {name, ticker, isin, lei, cik}}` from the ledger), then `#/argus/<flow_id>/settings`). The KPI row stands free between two
hairlines with vertical hairlines between cells: `Approved values` (length of `rows`), `Runs` (length of `runs`),
`Last run` (`runs[0].date` as served, `—` when `runs` is empty) (34 px numbers). Tabs `Values`, `Runs`. Values: the
box `Approved values over time` (field, one column per year key of `values`, `change`) that scrolls inside; Runs:
one row per `runs` entry (run id, label, date) linking to `#/argus/review/<run_id>`.

### Every slice

- `<label>` of a run, wherever this spec uses it (sidebar footer, Overview rows, Monitor, Review, filters), is
  `label(r)` of `frontend/src/lib/argusStart.ts`, exported (schema name and version, `Transition Plan`); for any
  other `run_type` it is the first 8 characters of `run_id`. `params.label` is not used.
- New colours only through `var(--arp-*)` or the mapped legacy variables; no hex, `rgb(` or `oklch(` literal in
  added or changed lines of `.tsx` files.
- Tables have a fixed height and scroll inside (thin scrollbar, thumb `--arp-segEdge`, no track).
- Clickable things are `<button>`, `<a>`, or `div[role="button"][tabindex="0"]` that Enter and Space activate; pills
  are buttons with `aria-pressed`.
- `frontend/package.json` `dependencies` stay as on `main`.

## Supersedes

This spec replaces the top bar, the workspace tab rows, the start page (hero with Orb, cards), the workspace overview
layout (flow viewer, hand-off legend, pinned ask box), Argus Start, and the Argus Results, Detail, Source and Run
review screens. In this spec's holdout PR the test-writer retires every earlier row whose observable is one of those,
and re-points rows whose observable survives under a new locator (the theme button names, the Needs you link to
`#/review`, the command palette). Candidates: `regression/expressive-ui-orb` (start-page and workspace-page rows),
`regression/light-theme-e` (top-bar rows), `regression/process-flow-viewer`, `regression/rd-lab-rename` (start cards,
Workspaces menu), `regression/ui-trim-workspaces` (top-bar rows), `regression/app-robustness` (rows that go through
the top bar), and `landing-linear` AC-2 and AC-17c (the two changed Schneeweiß values). Rows about data, APIs, the
landing page's Orb and the screens of decision 2 stay.

Frontend unit tests asserting replaced behaviour (`startTopbar`, `startPage`, `startPageOrb`, `workspaceOrb`,
`ArgusOverview`, `TechLookPages`, `HomeSignIn`, `ThemeToggle`, `RdLabSlice1`, `SchemaWorkbenchPaths`,
`AgentPanelContext`, `nightDeskTokens` in `frontend/tests/`) may be rewritten for the new layout; each change is
listed in the PR with the AC row that now covers it. Tests of kept behaviour stay unchanged.

## Slices

| Slice | Rows |
|---|---|
| 1 Shell, palette, shared parts | AC-1 to AC-27 |
| 2 Home | AC-28 to AC-38 |
| 3 Argus Overview | AC-39 to AC-45 |
| 4 Workspace pages | AC-46 to AC-53 |
| 5 New extraction | AC-54 to AC-61 (AC-58 and AC-61 also need slices 6 and 8 for the target page) |
| 6 Monitor | AC-62 to AC-67 |
| 7 Inspector | AC-68 to AC-71 |
| 8 Review | AC-72 to AC-81 |
| 9 Company ledger | AC-82 to AC-85 |

AC-86 to AC-97 hold for every slice. PR bodies say `Spec: app-layout-linear` and `Slice: <n>`.

## Not in this spec

Backend changes; screens of decision 2; per-screen counts (4); undo (6); the Settings fields of decision 7;
workspace-specific KPIs (8); the Review `All` pill (9); the ledger's cut KPIs and tabs and both Excel exports (10);
DESIGN.md.

## Acceptance

"e2e stack" is `backend/scripts/e2e_stack.sh up` with the demo data. "Dark" = no stored theme; "light" =
`localStorage["arp.theme"] = "light"` before load. Widths are viewport widths, height 960 (844 at 390). "Intercepted" means the test answers the request through a Playwright route. Rows whose data the demo data does
not hold deterministically intercept the named GETs with the fixed bodies the row gives, and answer every
`POST …/decision`, `…/resume`, `…/cancel` and `…/start` the page sends with 200 (the real response shape) while
recording them; "one request" means one recorded request. A "value item" is a review item of kind `value` whose
`payload.field_id` is not in the high-risk list (one approve closes it).

Must not change: the landing page's structure and its Marine colours (its Schneeweiß `--arp-ink3` and `--arp-amber`
follow item 1.1; `landing-linear` AC-2 and AC-17c are retired), the command palette and its shortcut, the skip link, the announcer, `ProcessBar`,
the theme switch and its default, the routes of decision 3, every screen of decision 2 (AC-86 to AC-97).

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | `frontend/src/index.css` | Read the `:root[data-theme="light"] {` block | `--arp-ink3: #526577`, `--arp-amber: #9A5218`, `--arp-tint: #F3F6F9` and `--arp-scrim: rgba(7, 20, 38, 0.32)` (hex case-insensitive, spaces inside `rgba()` ignored) | holdout |
| AC-2 | The same block | Read the other 26 `--arp-*` declarations | Each equals `landing-linear`'s Schneeweiß column | holdout |
| AC-3 | `index.css`, the first `:root {` block | Read it | `--arp-tint: #131824`, `--arp-scrim: rgba(0, 0, 0, 0.55)`; the 28 `--arp-*` of `landing-linear`'s Marine column unchanged | holdout |
| AC-4 | e2e stack, 1440, dark, then light | Open `#/home`; for each legacy variable of item 1.2 read `getComputedStyle(document.documentElement).getPropertyValue(v)` and the same for its token | The two strings are equal (trimmed, case-insensitive) | holdout |
| AC-5 | e2e stack, 1440, dark | Open each of `#/home`, `#/argus`, `#/rdLab`, `#/theme` | No `header.start-topbar` and no `nav.ws-row` exist; exactly one `nav[aria-label="Main"]` exists | holdout |
| AC-6 | The same | Read that nav's bounding box | Width 240 ± 0.5, x 0, height equal to the viewport height ± 0.5 | holdout |
| AC-7 | e2e stack, 1440, `#/home` | Read the nav's computed `background-color` | `rgb(17, 21, 29)` dark, `rgb(242, 242, 244)` light | holdout |
| AC-8 | The same | Read the nav's links | The first is a link to `#/home` holding `svg[aria-label="ARP"]`; the next two are `Home` (`#/home`) and `Needs you` (`#/review`) | holdout |
| AC-9 | The same | Read the links after `Needs you` (names normalised, counts stripped) | `Overview` `#/argus`, `New extraction` `#/argus/new`, `Monitor` `#/argus/monitor`, `Review` `#/argus/review`, `Inspector` `#/argus/inspector`, `Research Desk` `#/argus/desk`, `Company ledger` `#/argus/ledger`, `R&D Lab` `#/rdLab`, `StewardIQ` `#/stewardiq`, `Transition Intel` `#/transitionIntel`, `Data Hub` `#/dataHub`, in this order, then nothing but the footer link (when shown) | holdout |
| AC-10 | The same, `#/rdLab` | Read the links after `Needs you` | The hrefs of `sidebarGroups(rdLab)` flattened in order, then `#/argus`, `#/stewardiq`, `#/transitionIntel`, `#/dataHub` | holdout |
| AC-11 | `sidebarGroups` from `frontend/src/lib/sidebar.ts`, `WORKSPACES` of `main` | Call it for `stewardiq`, `transitionIntel`, `rdLab`, `dataHub` | The result equals the groups the rule of item 1.7 gives (the test computes them from `WORKSPACES` and `stepHref`) | holdout |
| AC-12 | The same | Read each result | No group is empty; every entry of `w.screens` appears exactly once across the groups | holdout |
| AC-13 | e2e stack, 1440 | Open `#/argus/new`, then `#/argus/desk`, then `#/theme` | Exactly one sidebar link has `aria-current="page"`: `New extraction`, then `Research Desk`, then the `sidebarGroups(rdLab)` link with href `#/theme` | holdout |
| AC-14 | e2e stack, a draft flow F | Open `#/argus/F/2` | The link with `aria-current="page"` is `New extraction` | holdout |
| AC-15 | e2e stack, `GET /api/waiting` intercepted: the real body with `total` 267 | Open `#/home` | The `Needs you` link's normalised text is `Needs you 267`; the count's computed `color` is `rgb(240, 160, 110)` dark, `rgb(154, 82, 24)` light | holdout |
| AC-16 | The same with `total` 0 | Open `#/home` | The link's normalised text is `Needs you` | holdout |
| AC-17 | e2e stack, `GET /api/runs` intercepted with one run R, `run_type` `extraction`, status `running`, `company_count` 4, `completed_count` 1, `failed_count` 0, `params.schema_name` `S` | Open `#/home` | The `Monitor` link's normalised text is `Monitor 1` | holdout |
| AC-18 | The same | Read the footer link | Its normalised text is `1 run · S 25 %` and its href is `#/argus/monitor/R` | holdout |
| AC-19 | e2e stack, `GET /api/runs` intercepted with 2 runs, status `completed` and `failed` | Open `#/home` | The sidebar holds no footer link | holdout |
| AC-20 | e2e stack, 1440 | Click `Search or ask (Ctrl K)`; close it; press Control+K | Each time the command palette opens | holdout |
| AC-21 | e2e stack, 1440, dark | Click `Switch to light theme` | `<html data-theme>` is `light`, `localStorage["arp.theme"]` is `light`, and the button is named `Switch to dark theme` | holdout |
| AC-22 | e2e stack, 1440 | Go from `#/argus` to `#/argus/new`, wait 600 ms | `.app-sidebar-indicator`'s top equals the `New extraction` link's top ± 0.5 and its computed `transition-duration` includes `0.32s`; with `reducedMotion: "reduce"` every listed duration is `0s` | holdout |
| AC-23 | e2e stack, 1024, `#/home` | Read the nav, then hover `Monitor` | Width 64 ± 0.5; every link keeps its accessible name; an element with `role="tooltip"` and text `Monitor` is visible | holdout |
| AC-24 | e2e stack, 390, `#/home` | Read the page | No `nav[aria-label="Main"]` is visible; `header.app-phonebar` is 52 ± 0.5 high; the button `Open navigation` is 44 × 44 ± 0.5 | holdout |
| AC-25 | The same | Click `Open navigation`, press Escape; open again, click `Data Hub` | A `role="dialog"` with the sidebar links opens with focus inside; after Escape it is gone and focus is on `Open navigation`; after the click the hash is `#/dataHub` and no dialog is open | holdout |
| AC-26 | e2e stack, 1440, keyboard | Tab to the sidebar's `Home` link | Computed outline 2 px solid `rgb(169, 195, 238)` dark / `rgb(31, 58, 138)` light, `outline-offset` 2 px | holdout |
| AC-27 | e2e stack, dark, `GET /api/review/items` intercepted with one `extraction` item and no item of an R&D Lab run type | Open `#/rdLab` and read the sidebar icons of `Argus` and (on `#/argus`) `R&D Lab` | Argus's `[data-hot]` computed `fill` is `rgb(236, 132, 74)`; R&D Lab's `[data-hot]` computed `opacity` is `0.35` | holdout |
| AC-28 | e2e stack, 1440, dark | Open `#/home` | One `h1` whose text matches `^Good (morning|afternoon|evening)(, .+)?\.$`, computed `font-size` `36px`, `font-weight` `600` | holdout |
| AC-29 | The same | Read `main#main` | Links `Reports` (`#/reporting`) and `Open Needs you` (`#/review`) are inside it | holdout |
| AC-30 | The same | Read the workspace cards | Exactly five links in the band, to `#/argus`, `#/rdLab`, `#/stewardiq`, `#/transitionIntel`, `#/dataHub` in this order, each holding its `name` and `purpose` from `WORKSPACES` | holdout |
| AC-31 | e2e stack, `GET /api/review/items` intercepted with 10 value items of run type `extraction` from 2 runs, `GET /api/runs` with those 2 runs, and each item's `…/context` with `etag` `E<n>` (n = its position, 1–10), a `value` and one evidence passage | Open `#/home` | 8 rows; `Showing 8 of 10` shows; the pill `All 10` has `aria-pressed="true"` | holdout |
| AC-32 | `GET /api/review/items` intercepted with 3 items of run types `extraction`, `extraction`, `theme` and `GET /api/runs` with their runs | Open `#/home`, press the pill `R&D Lab 1` | It gets `aria-pressed="true"` and the list holds exactly the one `theme` item | holdout |
| AC-33 | The same as AC-31, each context `value` `{"value": "6<n>.0", "citations": []}` | Focus the first row, press Enter | A `region` named `Decision` appears holding that item's `6<n>.0`; the grid's second column is 400 ± 0.5 px wide | holdout |
| AC-34 | The same, a `value` item open | Press `Approve` | Exactly one `POST /api/review/runs/<run>/items/<key>/decision` with body `decision` `approve`, `reason_code` `confirmed`, `context_etag` the item's `E<n>` | holdout |
| AC-35 | The same; after the decision `GET /api/review/items` answers without that item | After the answer | The row is gone; an `aria-live="polite"` element contains `Approved: ` | holdout |
| AC-35b | The same | After the answer | The pill reads `All 9` | holdout |
| AC-36 | The same | Press `Send back` on another value item | One decision request with `decision` `reject`, `reason_code` `other` | holdout |
| AC-37 | e2e stack, 390, the intercepts of AC-31 | Open `#/home`, choose the first row | "Needs you first" is above the workspace band; a `role="dialog"` opens whose bottom edge is at 844 ± 1 | holdout |
| AC-38 | 1440, 1024, 390, light and dark | Open `#/home`, compare with `home-*.png` | Layout, sizes and colours match the board of that width and theme, with real data | evaluator |
| AC-39 | e2e stack | Open `#/argus` | The `h1` reads `Argus`, its `font-family` starts with `Geist Mono`, `font-size` `40px`; links `New extraction run` (`#/argus/new`) and `Open Research Desk` (`#/argus/desk`) exist | holdout |
| AC-40 | e2e stack, `GET /api/argus/runs` intercepted with 3 runs (`running`, `review`, `completed`) and no `cursor`, `GET /api/argus/flows` with 2 flows of which 1 has `run_id` null and one company, `GET /api/argus/schedules` with 1 schedule | Open `#/argus` | Buttons `All runs`, `Running`, `Needs you`, `Drafts`, `Planned`, `Completed` with `aria-pressed`; `All runs`'s number = rows of all pages of `GET /api/argus/runs` + flows of `GET /api/argus/flows` with `run_id` null + entries of `GET /api/argus/schedules` | holdout |
| AC-41 | e2e stack, `GET /api/argus/runs` intercepted with 1 run, status `interrupted` | Open `#/argus`, press its `Resume` | One `POST /api/runs/<id>/resume` | holdout |
| AC-42 | e2e stack, a draft flow F (`POST /api/argus/flows`, then one company with `POST /api/argus/flows/F/companies`) | Open `#/argus`, press `Continue setup` in the row holding `F` | The hash is `#/argus/F/settings` | holdout |
| AC-43 | e2e stack | Open `#/argus`, ask `Which feeds are stale?` in the chat card | `POST /api/agent/turns` with `context` `{"workspace":"argus"}` | holdout |
| AC-44 | 1440 | Open `#/argus` | The decision card's top equals the pills' top ± 1 px | evaluator |
| AC-45 | 1440, 1024, 390, light and dark | Open `#/argus`, compare with `argus-*.png` | Matches the board of that width and theme with real data, including the `Chat with documents` button at 1024 and the decision first at 390 | evaluator |
| AC-46 | e2e stack | Open each of `#/rdLab`, `#/stewardiq`, `#/transitionIntel`, `#/dataHub` | One `h1` with the workspace `name`, Geist Mono 40 px; the `purpose` is in the head | holdout |
| AC-47 | The same | Read the page | No `.hub-step`, no `aside[aria-label="Ask ARP"]` outside a popover, no `.ask-panel` visible before the ask button is pressed | holdout |
| AC-48 | The same | Read the KPI pills | Four buttons `Needs you <n>`, `Running <n>`, `Runs this month <n>`, `Last run <d MMM or —>`, the first with `aria-pressed="true"` | holdout |
| AC-49 | The same, `GET /api/runs` answered | Compare `Running` and `Runs this month` with the API | Equal to the counts item 4.2 defines | holdout |
| AC-50 | The same | Read the process bands | One per process of the workspace with its `title` and `outcome`; one step card per step; each non-`planned` card is a link to `stepHref(step)` | holdout |
| AC-51 | e2e stack, analyst (`localStorage["arp.token"] = "t_analyst1"`) | Open `#/rdLab`, press `Ask about R&D Lab`, ask `Which themes rose?` | `POST /api/agent/turns` with `context` `{"workspace":"rd_lab"}` | holdout |
| AC-52 | e2e stack, `GET /api/runs` intercepted with 1 `theme` run, status `failed` | Open `#/rdLab`, press `Resume` in Activity | One `POST /api/runs/<id>/resume` | holdout |
| AC-53 | 1440, 1024, 390, light and dark | Open each workspace page, compare with its boards | Matches the boards (layout, sizes, colours) with real data and the pills of decision 8 | evaluator |
| AC-54 | e2e stack | Open `#/argus/new` | A draft is created; the hash becomes `#/argus/<flow_id>/settings`; the chain reads `Settings`, `Companies`, `Documents`, `Schema` and `Settings` has `aria-current="step"` | holdout |
| AC-55 | e2e stack, a draft flow F | Open `#/argus/F` | The hash becomes `#/argus/F/settings` | holdout |
| AC-56 | e2e stack, a draft flow F; `GET /api/argus/flows/F` intercepted with that flow's body and `run_id` R | Open `#/argus/F/4` | The hash becomes `#/argus/monitor/R` | holdout |
| AC-57 | The same | Open `#/argus/F/5`, then `#/argus/F/review`, then `#/argus/F/5/K` | The hash becomes `#/argus/review/R`, `#/argus/review/R`, `#/argus/review/R/K` | holdout |
| AC-58 | e2e stack, `argus-run-backend` slice 3 merged, a draft F | Open `#/argus/F/settings` | One pipeline row per entry of `GET /api/argus/model-roles`, labelled with its `stage`; clicking the extractor row opens a panel holding its `role` and `default` | holdout |
| AC-59 | The same | Set Mode to `max`, reload | `GET /api/argus/flows/F` has `settings.overrides.mode` `max`, and the control shows `max` | holdout |
| AC-60 | e2e stack, a draft with companies, documents and a schema chosen on `main`'s steps | Open `/3`, press `Review and start`, then `Start run` | Exactly one `POST /api/argus/flows/F/start`; the hash becomes `#/argus/monitor/<run_id>` | holdout |
| AC-61 | 1440, light and dark | Open each setup step, compare with `settings-*`, `companies-*`, `documents-*`, `schema-*` | Matches the boards with real data and without the fields of decision 7 | evaluator |
| AC-62 | e2e stack, slices 1+2 of `argus-run-backend` merged; `GET /api/runs` intercepted with one extraction run R, status `running`, `company_count` 2; `GET /api/runs/R/progress` with companies C1 (all stages `done`) and C2 (`extract` `failed`, later stages `not_reached`); `GET /api/runs/R/attempts` with 1 attempt | Open `#/argus/monitor` | The hash becomes `#/argus/monitor/R`; the table has one row per company of `GET /api/runs/R/progress` | holdout |
| AC-63 | The same | Read the stage cells of a row | Five cells with `aria-label` `Read: <s>`, `Find: <s>`, `Extract: <s>`, `Check: <s>`, `Combine: <s>`, s = that stage's `status` in `/progress` | holdout |
| AC-64 | The same | Click C2's row, press `Resume from checkpoint` | C2's `name` shows above the stage cards; one `POST /api/runs/R/resume` | holdout |
| AC-65 | e2e stack, `GET /api/runs` intercepted with 1 run of `run_type` `theme` | Open `#/argus/monitor` | `No extraction runs yet` and a link `New extraction` to `#/argus/new` | holdout |
| AC-66 | The same as AC-62 | Press `Stop run` | One `POST /api/runs/R/cancel` | holdout |
| AC-67 | 1440, light and dark | Open the Monitor of a running run, compare with `monitor-*.png` | Matches the board with real data | evaluator |
| AC-68 | e2e stack, `argus-run-backend` slice 1 merged; `GET /api/runs` intercepted with a completed extraction run R; `GET /api/runs/R/calls…` with 3 calls for company C and field F (stage `read` 1, `extract` 1 with an `error`, `check` 1), filtered by the query's `stage`; `GET /api/runs/R/attempts` with 1 attempt; `GET /api/model-calls/<id>` with each call's body (`prompt` `PROMPT-<id>`, `redacted` false; for `t_viewer1` `prompt` null and `redacted` true) | Open `#/argus/inspector/R/C/F` | Tabs `Inputs`, `Read`, `Find`, `Extract`, `Check`, `Combine`, `Issues`; each stage tab's count equals the length of `GET /api/runs/R/calls?company_id=C&field_id=F&stage=<stage>` | holdout |
| AC-69 | The same, `localStorage["arp.token"] = "t_viewer1"` | Press `Full answer` | `Hidden for your role` shows; no text of the call's prompt shows | holdout |
| AC-70 | The same, `t_analyst1` | Press `Full answer` | The page opened on `Read`; `PROMPT-<id>` of the `read` call shows | holdout |
| AC-71 | 1440, light and dark | Compare with `inspector-*.png` | Matches the board with real data | evaluator |
| AC-72 | e2e stack; `GET /api/runs` intercepted with a completed extraction run R; `GET /api/review/items?run_id=R` with 4 value items: 2 with `payload.reason_codes` [`verifier_disagrees`], 1 [`extraction_failed`], 1 [`low_confidence`]; each item's `…/context` with an `etag`, a `value` and one evidence passage | Open `#/argus/review/R` | Pills `Needs you · <n>`, `Verifier disagrees · <k>`, `Failed · <f>` with n, k, f as item 8.2 defines them from `GET /api/review/items?run_id=R` | holdout |
| AC-72b | The same | Read the pills | `Needs you · 4`, `Verifier disagrees · 2`, `Failed · 1` | holdout |
| AC-73 | The same | Press `Verifier disagrees` | It gets `aria-pressed="true"`; the table has 2 rows | holdout |
| AC-74 | The same, on load (first row chosen), focus on the table | Press ↓ | The second row becomes the chosen row (`--arp-sel` background) | holdout |
| AC-75 | The same, a value item chosen, focus not in a text field | Press `A` | One decision request with `decision` `approve`, `reason_code` `confirmed` | holdout |
| AC-76 | The same | Press `R` | One decision request with `decision` `reject`, `reason_code` `other` | holdout |
| AC-77 | The same | Press `O`, type `61.0`, confirm | One decision request with `decision` `correct` and `corrected_value.value` `61.0` (string or number) | holdout |
| AC-78 | The same, focus in the Override input | Type `a` | No decision request is sent | holdout |
| AC-79 | The same | Read the source pane | The chosen item's quoted passage sits in an element whose computed `background-color` equals the computed `background-color` of a probe element styled `background: var(--paper-mark)` | holdout |
| AC-80 | e2e stack, `GET /api/review/items` intercepted with 2 `extraction` items and 1 `theme` item, no run id | Open `#/argus/review` | One row per item of `GET /api/review/items` with an `ARGUS_RUN_TYPES` `run_type` | holdout |
| AC-81 | 1440, light and dark | Compare with `review-*.png` | Matches the board with real data and the pills of decision 9 | evaluator |
| AC-82 | e2e stack, `GET /api/argus/ledger/C` intercepted with name `Acme`, 3 `rows`, 2 `runs`, newest first (dates `1 Dec`, `2 Nov`) | Open `#/argus/ledger/C` | The `h1` holds `Acme`; KPIs `Approved values 3`, `Runs 2`, `Last run 1 Dec` in this order | holdout |
| AC-83 | The same | Read the tabs | `Values`, `Runs` in this order, nothing else; no `Download Excel` button | holdout |
| AC-84 | e2e stack, `GET /api/argus/ledger/C` intercepted with name `Acme`, `lei` `L1`, `isin` `I1`, no `rows` or `runs` | Press `New extraction for Acme` | One `POST /api/argus/flows/<flow_id>/companies` with body `{"company": {"name": "Acme", "lei": "L1", "isin": "I1"}}` (other keys absent or null); the hash becomes `#/argus/<flow_id>/settings` | holdout |
| AC-85 | 1440, light and dark | Compare with `ledger-*.png` | Matches the board with real data | evaluator |
| AC-86 | e2e stack, 390, each of `#/home`, `#/argus`, `#/rdLab`, `#/theme`, `#/history` and the merged slices' routes `#/argus/monitor`, `#/argus/review`, `#/argus/ledger` | Open it | `document.documentElement.scrollWidth` ≤ 390 | holdout |
| AC-87 | e2e stack, 1440 | Open each of `#/home`, `#/review`, `#/history`, `#/theme`, `#/emergingThemes`, `#/taxonomy`, `#/stewardship`, `#/triage`, `#/transition`, `#/portfolio-monitoring`, `#/feeds`, `#/securityMaster`, `#/reporting`, `#/agent`, `#/argus/settings`, `#/argusWalkthrough`, `#/argus/desk`, `#/companies/50a8df2d-cffa-44f3-91e2-cee0f3f0b9cf` | Each renders inside `main#main`, no uncaught page error, no error-boundary message | holdout |
| AC-88 | e2e stack | Open `#/home` | No sidebar link points to `#/argus/settings` or `#/argusWalkthrough` | holdout |
| AC-89 | e2e stack | Open `#/welcome` | No `nav[aria-label="Main"]` and no `header.app-phonebar` exist; `.landing` is rendered with the link `Open ARP` (`#/home`) | holdout |
| AC-90 | e2e stack, 1440 | Press Tab once on `#/home`, then Enter | The skip link was focused first; after Enter `main#main` has focus | holdout |
| AC-91 | e2e stack | Open `#/home` | `#announcer` exists with `role="status"` and `aria-live="polite"` | holdout |
| AC-92 | e2e stack, no stored theme | Open `#/home` | `<html data-theme>` is `dark` or absent, and the nav background is `rgb(17, 21, 29)` | holdout |
| AC-93 | Each slice's diff | Read the added and changed lines of `.tsx` files | No hex colour, `rgb(` or `oklch(` literal | holdout |
| AC-94 | Each slice | Compare `frontend/package.json` `dependencies` with `main` | Equal | unit |
| AC-95 | Each slice | `npm run lint`, `npx tsc -b`, `npm test` | All pass; every test changed under "Supersedes" is listed in the PR | unit |
| AC-96 | Each slice | CI runs the holdout regression rows this spec does not retire | Each passes | holdout |
| AC-97 | 1440, light and dark | Open `#/theme`, `#/companies/50a8df2d-cffa-44f3-91e2-cee0f3f0b9cf`, `#/history` | Each shows its `main` content in the new shell and palette | evaluator |
