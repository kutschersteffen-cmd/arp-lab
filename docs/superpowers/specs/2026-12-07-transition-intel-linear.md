# Transition Intel screens in the Linear look (Schneeweiß + Marine)

Status: Approved 2026-12-06, self-approved under the owner rule of 2026-11-28 (threads approve specs once every spec-critic finding is resolved); the relay of 2026-12-06 21:51 UTC names the factory order and the self-approval.
Slug: `transition-intel-linear`
Risk: `risk:normal` (frontend only; no API, schema or migration change)
Size: M, one slice, one PR

## In two sentences

The owner's order of 2026-12-06 21:51 UTC: "auch hier müssen wir das layout anpassen". The ten inner screens of Transition Intel (Plan Analysis, company page, Policies & Pathways, Plan Indicators, Evidence & Action-Barriers, Scorecard, Assessments & Rankings, Extraction Schemas, Risk Monitoring, Transition Barriers) get the page language of `app-layout-linear`: a breadcrumb head, a free KPI strip, bordered boxes, fixed-height tables that scroll inside, pill tabs, and the `--arp-*` form controls. Content, endpoints and behaviour do not change.

## Basis

- `app-layout-linear` (spec merged as #365) moves the whole app to the Linear sidebar and the Marine/Schneeweiß palettes. Its slice 4 builds the Transition Intel overview `#/transitionIntel`. Its decision 2 leaves screens without a mockup with their content and gives them only the palette. The owner now wants these ten screens in the new layout too.
- No mockup exists for them. The reference is the language of the boards in `docs/superpowers/specs/assets/app-layout-linear/`: `ledger-{snow,marine}.png` (head, KPI strip, boxes, tables, tabs), `transition-{snow,marine}.png` (Transition Intel overview) and `review-{snow,marine}.png`. Where this text and a board differ, this text wins. The screenshots of the ten screens before this change are the owner's project files `transition-intel-stand/*.png` (outside the repo, for the reviewer only).
- This spec works with the old shell (top bar) and the new shell (sidebar): it uses only `--arp-*` tokens and its own classes, never the shell's.

## Decisions for the owner (defaults taken)

1. **The overview is not touched.** `#/transitionIntel` stays with `app-layout-linear` slice 4.
2. **The kicker line is dropped.** "Climate Transition (ACT / IEA)" above each title and the company page's "← Back to Plan Analysis" link are replaced by the breadcrumb.
3. **The company switch stays a `select`** in the head's right slot (no search box).
4. **Every screen keeps its content,** its filters, sub-views, endpoints and wording. Only the frame changes.
5. **The Evidence viewer keeps its 58/42 split** (a document needs the width).
6. **Tables get a fixed height** (item 3) because the spec of `app-layout-linear` says tables scroll inside.

## What changes

### 1 Screen head: `components/ScreenHead.tsx`

`ScreenHead({ crumbs, title, lead, aside })` renders `<header class="scr-head">` and imports `styles/screenLinear.css`:

- `nav[aria-label="Breadcrumb"]` holding an `ol` of crumbs, 48 px high, 14 px, `--arp-ink2`; each crumb but the last is a link, `/` between them; the last has `aria-current="page"` and `--arp-ink`. The first crumb is `Transition Intel` linking to `#/transitionIntel`.
- `h1`: Geist (`--font-display`), 32 px, weight 600, line-height 1.1, letter-spacing −0.01em, colour `--arp-ink`; 28 px at viewport widths of 640 px and less.
- `p.scr-lead` when `lead` is given: 14 px, `--arp-ink2`, max width 72ch, line-height 1.5, margin 8 px 0 0.
- `aside` (optional node, for example the company `select`) sits right of the title block, top-aligned with the `h1`; at 640 px and less it moves below the lead.

Every page of the ten routes puts `scr-page` next to its existing root class (`page ti-page scr-page`; the two pages without `ti-page` get `page scr-page`). `.scr-page` has no max width and adds no side padding of its own (the shell's page padding stays). Crumbs, title and lead per route:

| Route | Crumbs after `Transition Intel` | `h1` | Lead |
|---|---|---|---|
| `#/transition/plans` | `Plan Analysis` | `Plan Analysis` | the text the page shows today |
| `#/transition/company/<ref>` | `Plan Analysis` (link `#/transition/plans`), `<company>` | `<company>` | none |
| `#/transition/pathways` and its sub-views | `Policies & Pathways` | the title the page shows today | the text it shows today |
| `#/transition/indicators` | `Plan Indicators` | `Plan Indicators` | as today |
| `#/transition/evidence` | `Evidence & Action-Barriers` | as today | as today |
| `#/transition/scorecard` | `Scorecard` | `Scorecard` | as today |
| `#/transition/assessments` | `Assessments & Rankings` | as today | as today |
| `#/transition/schemas` | `Extraction Schemas` | `Extraction Schemas` | as today |
| `#/portfolio-monitoring` | `Risk Monitoring` | `Risk Monitoring` | `Pick portfolios and a date. The choice applies to every tab.` |
| `#/transitionBarrier` | `Transition Barriers` | `Transition Barriers` | the text the page shows today |

Sub-views replace their back link by crumbs. The cell workbench (`#/transition/pathways/cell/<code>/<region>`): `Policies & Pathways` (link `#/transition/pathways`), then the page's `h1` (today's title). The sector workbench (`#/transition/pathways/sector/<sector>`): `Policies & Pathways` (link `#/transition/pathways/sectors`), then the `h1`. The indicator workbench (`#/transition/indicators/<id>` and `/new`): `Plan Indicators` (link `#/transition/indicators`), then the `h1`. The Evidence screen has no sub-view crumb (`#/transition/evidence/<ref>` only picks the company). The Barriers cell page (`#/transitionBarrier/cell/<code>/<region>`): `Transition Barriers` (link `#/transitionBarrier`), then `<code> — <region>`; its `h1` stays `<code> — <region>`. In the `FocusLayout` sub-views the former kicker (`<sector> · <region>`, `Sector pathway & benchmarks`, `<category> · <classification>`, `New indicator`) becomes `p.scr-id` under the title; the Barriers cell page's `<sector> / <category> · <criterion>` line already is such a line and gets the class `scr-id`.

Heads with an own right-hand control keep it as `aside`: Evidence the company `select`, Plan Indicators the link `+ Add Indicator` (`a.button-link`, styled as the primary button of item 4), the company page the company `select`.

The company page shows under the title one mono line (`p.scr-id`, 13 px, `--arp-ink3`): `<sector> · <region> · <issuer_ref>` with the parts that exist (no `Sector not set` text), joined by ` · `; the company switch is its `aside`. The loading and error states of a page (while its first request is open or failed) show the head with the crumbs and the route's title (the company page: `Company`) and the message below it. The fallback `Not found` page of `TransitionWorkbench` gets the same head (crumbs after `Transition Intel`: `Not found`; title `Not found`).

### 2 KPI strip

Inside `.scr-page` the `.stat-tile-grid` is free, not boxed: 1 px `--arp-line` on top and bottom, no background, radius or shadow, a 1 px `--arp-line` vertical rule between cells, padding 14 px 20 px per cell. The number (`.stat-value`) is 34 px Geist, weight 600, line-height 1; the label (`.stat-label`) 13 px Geist, `--arp-ink2`, normal case. At 640 px and less the cells wrap to two per row.

### 3 Boxes, tables, scrolling

- `.card` and `.table-wrap` inside `.scr-page`: background `--arp-ground`, 1 px `--arp-cardEdge`, radius 10 px, `--arp-shadow`.
- `.table-wrap` inside `.scr-page` has `max-height: max(360px, calc(100vh - 320px))` and `overflow: auto` (both axes); its scrollbar is thin with thumb `--arp-segEdge` and no track; its `thead th` are sticky with the box background.
- Table header cells: 13 px Geist, weight 400, `text-transform: none`, letter-spacing 0, `--arp-ink3`. Body rows: hairline `--arp-line` between rows, hover background `--arp-hover` set on the row's cells. Ids, numbers and codes keep their mono font.
- Links inside a table or a box: `--arp-teal`, no underline until hover.

### 4 Pills, buttons, fields

- Tabs and mode switches inside `.scr-page` (`.nav-tab` buttons and anchors, `[role="tab"]`, `.sub-nav button`, `.ti-ver`, and any `button[aria-pressed]` of these screens): 30 px high, padding 0 12 px, radius 6 px, 14 px Geist, `--arp-ink2`, transparent; the selected one (`aria-selected="true"`, `aria-pressed="true"` or `.active`) has background `--arp-sel`, colour `--arp-ink`, weight 500; hover `--arp-hover`; a disabled button keeps its shape with `--arp-ink3` text on `--arp-band`. The old filled accent look of `.nav-tab.active` is not used here.
- Buttons inside `.scr-page` (`button` and `a.button-link`) that are not tabs and not `.link-button`: 32 px high, padding 0 14 px, radius 6 px, 14 px, weight 500. Default (primary): background `--arp-btn`, colour `--arp-onBtn`. `.secondary` and `.danger-outline` (ghost): transparent, 1 px `--arp-ghostEdge`, colour `--arp-ink`. `.link-button`: transparent, `--arp-teal`.
- `input` (not checkbox, radio, file), `select`, `textarea` inside `.scr-page`: background `--arp-ground`, 1 px `--arp-ghostEdge`, radius 6 px, colour `--arp-ink`, 14 px; single-line ones and selects 32 px high. Focus: border `--arp-navy`.
- Every `a`, `button`, `input`, `select`, `textarea`, `summary` and `[tabindex="0"]` inside `.scr-page` shows on `:focus-visible` a 2 px solid `--arp-navy` outline with 2 px offset.
- Badges (`.ti-rating`, `.ti-status`, `.proposed-tag`) and the segmented bars keep their shapes; their colours come from `--arp-green`, `--arp-amber`, `--arp-red`, `--arp-ink3`.

### 5 Small screens

1024 px: the head's `aside` stays right. 390 px: item 1 phone rules (the `aside` below the title block); boxes and tables use the full width (the table box scrolls sideways inside); `document.documentElement.scrollWidth` never exceeds the viewport width on any of the ten routes at 1440, 1024 and 390 px, on `main` as it is (top bar). When `app-layout-linear` slice 1 is on `main`, the same holds with its sidebar shell.

### Every slice

- New colours only through `var(--arp-*)` (CSS) or the mapped legacy variables; no hex, `rgb(`, `hsl(` or `oklch(` literal in added or changed lines of `.tsx` files or in `screenLinear.css`.
- Clickable things are `<button>` or `<a>`; pills keep their ARIA state.
- `frontend/package.json` `dependencies` stay as on `main`.

## Supersedes

Earlier holdout rows (`regression/transition-intel-workbench` and `regression/transition-barrier-*`) whose observable is the kicker line, the "← Back to Plan Analysis" link, the uppercase mono table header text, the boxed stat tiles or the filled `.nav-tab.active`, are retired or re-pointed by the test-writer in this spec's holdout PR. Rows about data, filters, sub-views and routing stay.

Frontend unit tests asserting the replaced markup may be rewritten; each change is listed in the PR with the AC row that now covers it. Tests of kept behaviour stay unchanged.

## Not in this spec

Backend changes; the overview `#/transitionIntel` (`app-layout-linear` slice 4); the sidebar and the palette (`app-layout-linear` slice 1); content, wording and data of the screens; new screens or KPIs; other workspaces' inner screens.

## Acceptance

"e2e stack" is `backend/scripts/e2e_stack.sh up`. It holds no transition issuers by itself, so every row that names issuers first fills the data the way its row says: the test seeds at least 12 issuers over at least 2 sectors, at least one with `redlines.breached` > 0 and none with a ratified scorecard, either through `PUT /api/transition-projects/climate_transition/companies/<issuer_ref>/inputs` or by intercepting `GET /api/transition-projects/climate_transition/analysis` (and the company, matrix and staleness GETs a route needs) with a fixed body of that shape. "Dark" = no stored theme; "light" = `localStorage["arp.theme"] = "light"` before load. Viewports are width × height 1440 × 960 unless stated. "Token T" means `getComputedStyle(document.documentElement).getPropertyValue("--arp-T")`, trimmed, converted to the `rgb(…)` form the browser reports a colour in. "The ten routes" are `#/transition/plans`, `#/transition/company/<ref>` (`<ref>` = the `issuer_ref` of the first row of the analysis answer), `#/transition/pathways`, `#/transition/indicators`, `#/transition/evidence`, `#/transition/scorecard`, `#/transition/assessments`, `#/transition/schemas`, `#/portfolio-monitoring`, `#/transitionBarrier`. Rows marked "both themes" run dark, then light. Breadcrumb text is the nav's text with whitespace and `/` separators (text or CSS-drawn) normalised to single spaces.

Must not change (AC-30 to AC-34 and AC-42): the data, filters, tabs, links and requests the rows name.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | e2e stack, seeded, 1440, dark | Open each of the ten routes | Exactly one `h1` and exactly one `header.scr-head` exist; inside it a `nav[aria-label="Breadcrumb"]` whose first link has text `Transition Intel` and href `#/transitionIntel` | holdout |
| AC-2 | The same | Read the `aria-current="page"` elements inside each breadcrumb nav | Exactly one, it is the last crumb, it has no `href`, and its text is the route's last crumb of the table in item 1 | holdout |
| AC-3 | The same | Read the breadcrumb text on each route | `Transition Intel Plan Analysis`; `Transition Intel Plan Analysis <company>` (company = the `h1` text; the `Plan Analysis` link has href `#/transition/plans`); `Transition Intel Policies & Pathways`; `Transition Intel Plan Indicators`; `Transition Intel Evidence & Action-Barriers`; `Transition Intel Scorecard`; `Transition Intel Assessments & Rankings`; `Transition Intel Extraction Schemas`; `Transition Intel Risk Monitoring`; `Transition Intel Transition Barriers` | holdout |
| AC-4 | The same, both themes | Read the `h1` of each route | Computed `font-size` `32px`, `font-weight` `600`, `color` equal to token ink | holdout |
| AC-5 | The same | Read each route's `nav[aria-label="Breadcrumb"]` | `getBoundingClientRect().height` is 48 ± 0.5 | holdout |
| AC-6 | The same | Open each of the ten routes | No element with class `ti-kicker` exists and no text `Climate Transition (ACT / IEA)` is visible | holdout |
| AC-7 | The same, company page of the first issuer | Look for a link with text `← Back to Plan Analysis` | None exists | holdout |
| AC-8 | The same, company page | Read `p.scr-id` | It exists, computed `font-family` contains `mono` (case-insensitive), `font-size` `13px`, and its text ends with the issuer's `issuer_ref` | holdout |
| AC-9 | The same, both themes, `#/transition/plans` | Read the first `.stat-tile-grid` | 4 cells; computed `border-top-width` and `border-bottom-width` `1px` with colour equal to token line; `box-shadow` `none`; `border-radius` `0px` | holdout |
| AC-10 | The same | Read the `.stat-value` and `.stat-label` of each cell | `.stat-value` `font-size` `34px`, `font-weight` `600`; `.stat-label` `font-size` `13px`, `text-transform` `none` | holdout |
| AC-11 | The same, both themes | Read the first `.table-wrap` of `#/transition/plans` | `background-color` equals token ground, `border-top-color` equals token cardEdge, `border-top-width` `1px`, `border-radius` `10px`, `box-shadow` is not `none` | holdout |
| AC-12 | The same, both themes, `#/transition/scorecard` | Read the first `.card` | The five values of AC-11 | holdout |
| AC-13 | The same, 1440 × 960, `#/transition/plans` with at least 20 issuers | Read that `.table-wrap` | Computed `max-height` is `640px`, `overflow-y` is `auto`, `offsetHeight` is 640 ± 1 and `scrollHeight` is greater than `clientHeight` | holdout |
| AC-14 | The same, both themes | Read the first `th` of that table | `text-transform` `none`, `font-size` `13px`, `font-weight` `400`, `color` equal to token ink3 | holdout |
| AC-15 | The same | Hover the first body row of that table | The computed `background-color` of that row's first `td` equals token hover | holdout |
| AC-16 | The same, both themes, `#/transition/indicators` | Read the link named `+ Add Indicator` | It is inside `header.scr-head`; `background-color` equals token btn, `color` equals token onBtn, height 32 ± 0.5 | holdout |
| AC-17 | The same, both themes, company page | Read the tab with `aria-selected="true"` and one with `aria-selected="false"` | Selected: `background-color` equals token sel, `color` equals token ink, `font-weight` `500`, `border-radius` `6px`, height 30 ± 0.5; unselected: `background-color` `rgba(0, 0, 0, 0)`, `color` equals token ink2 | holdout |
| AC-18 | The same, `#/transition/pathways` | Read the two mode tabs (`a[role="tab"]`) | The one with `aria-selected="true"` has `background-color` equal to token sel and height 30 ± 0.5; the other `rgba(0, 0, 0, 0)` | holdout |
| AC-19 | The same, both themes, `#/transition/scorecard` in its template state (no scorecard saved), after typing a character into the field `Name` | Read the button named `Save draft` and the button named `Reset to template` | Save draft: `background-color` equals token btn, `color` equals token onBtn, `border-radius` `6px`, height 32 ± 0.5; Reset: `background-color` `rgba(0, 0, 0, 0)`, `border-top-color` equals token ghostEdge, `border-top-width` `1px` | holdout |
| AC-20 | The same, `#/transition/plans`, both themes | Read `input[aria-label="Search issuers"]` and the `select` inside the label `Sector` | Each: height 32 ± 0.5, `border-top-color` equals token ghostEdge, `border-radius` `6px`, `background-color` equals token ground | holdout |
| AC-21 | The same, both themes | Read the first `a.ti-company` of `#/transition/plans` | Computed `color` equals token teal | holdout |
| AC-22 | The same, keyboard | On `#/transition/plans` press Tab until `Search issuers` has focus | Computed `outline-style` `solid`, `outline-width` `2px`, `outline-color` equal to token navy, `outline-offset` `2px` | holdout |
| AC-23 | The same, both themes, `#/portfolio-monitoring` | Read `p.scr-lead` | Its text is `Pick portfolios and a date. The choice applies to every tab.` | holdout |
| AC-24 | The same | Read the sub-nav button with `aria-pressed="true"` | `background-color` equals token sel | holdout |
| AC-25 | The same, `#/transitionBarrier` with the matrix answered and `GET …/staleness` answering | Read the page | A `.stat-tile-grid` with 4 `.stat-tile` cells exists, with the border, shadow and radius values of AC-9 | holdout |
| AC-26 | The same | Read the matrix `.table-wrap` of `#/transitionBarrier` | Computed `max-height` is `640px` and `overflow-y` is `auto` | holdout |
| AC-27 | The same, `#/transition/pathways`, then `#/transition/pathways/sectors` | Read the `h1` and the breadcrumb of each | Both `h1` read `Policies & Pathways`; both breadcrumbs read `Transition Intel Policies & Pathways` | holdout |
| AC-28 | The same, `#/transition/pathways`, click the first `a.ti-cell-link` of the matrix (cell workbench) | Read the page | The hash starts `#/transition/pathways/cell/`; the breadcrumb reads `Transition Intel Policies & Pathways <h1 text>` and its `Policies & Pathways` link has href `#/transition/pathways`; no `ti-kicker` exists; `p.scr-id` exists | holdout |
| AC-29 | The same, `#/transitionBarrier` with the matrix answered, click the first `button` in the second `td` of the first matrix `tbody tr` (first region column) | Read the cell page | The hash is `#/transitionBarrier/cell/` + `encodeURIComponent(<code>)` + `/` + `encodeURIComponent(<region>)`; the breadcrumb reads `Transition Intel Transition Barriers <code> — <region>` (raw text) with `Transition Barriers` a link to `#/transitionBarrier`; the `h1` is `<code> — <region>` | holdout |
| AC-30 | The same, `#/transition/plans` | Choose in the `Sector` select the sector of the first row | Every `tbody tr` that holds an `a.ti-company` shows that sector in its sub line, and their number equals the number of issuers of that sector in the analysis answer | holdout |
| AC-31 | The same | Choose `All sectors`, check `Redline breached` | The number of `tbody tr` holding an `a.ti-company` equals the number of issuers with `redlines.breached` > 0 (at least 1) | holdout |
| AC-32 | The same | Click the first `a.ti-company` | The hash is `#/transition/company/<encodeURIComponent(issuer_ref)>` of that row | holdout |
| AC-33 | The same, on that company page | Click the tab named `Capex & Pathway` | The hash ends `?tab=capex` and only that tab has `aria-selected="true"` | holdout |
| AC-34 | The same, `#/transition/scorecard` in its template state | Read the page | The button `Save draft`, a `textbox` named `Name` and a `region` named `Group G1` exist | holdout |
| AC-35 | The same, `#/transition/company/<ref>` with its request delayed by 2 s | Read the page before the answer | The `h1` text is `Company`; the breadcrumb reads `Transition Intel Plan Analysis Company` | holdout |
| AC-36 | The same, `#/transition/nothing` | Read the page | The `h1` text is `Not found`; breadcrumb `Transition Intel Not found`; no `ti-kicker` | holdout |
| AC-37 | The same, both themes, viewports 1440 × 960, 1024 × 960, 390 × 844 | Open each of the ten routes | `document.documentElement.scrollWidth` is at most the viewport width | holdout |
| AC-38 | The same, 390 × 844 | Read the `h1` of each of the ten routes | Computed `font-size` `28px` | holdout |
| AC-39 | The same, 390 × 844, `#/transition/company/<ref>` | Read the company `select` and `p.scr-id` | The select's top is at or below `p.scr-id`'s bottom and its right edge is at most 390 | holdout |
| AC-40 | The diff of the PR | Read it | No file under `backend/`, `frontend/src/api/` or `frontend/src/lib/transitionWorkbench.ts` changes; no added or changed line of a `.tsx` file or of `screenLinear.css` holds a hex, `rgb(`, `hsl(` or `oklch(` colour literal; `frontend/package.json` `dependencies` are unchanged | evaluator |
| AC-41 | The running PR build, 1440 and 390, both themes | Look at each of the ten routes next to the `ledger-*` and `transition-*` boards | The head (crumbs, title), KPI strip, boxes, tables and pills read as one family with the boards; nothing overlaps or clips; no tab is filled with the accent colour; rating and status badges keep their green, amber and red | evaluator |
| AC-42 | The same, `#/transition/scorecard` in its template state | Click `Reset to template` | 0 HTTP requests are sent | holdout |
| AC-43 | The same, `#/transition/pathways/sectors`, click the first sector link of the table | Read the page | The breadcrumb reads `Transition Intel Policies & Pathways <h1 text>`; its `Policies & Pathways` link has href `#/transition/pathways/sectors`; `p.scr-id` exists | holdout |
| AC-44 | The same, `#/transition/indicators`, click `+ Add Indicator` | Read the page | The breadcrumb reads `Transition Intel Plan Indicators Add indicator`; its `Plan Indicators` link has href `#/transition/indicators`; `p.scr-id` reads `New indicator` | holdout |
| AC-45 | The same, 1024 × 960, company page with more than one issuer | Read the company `select` and the `h1` | The select's top is at or above the `h1`'s bottom and its left edge is greater than 512 | holdout |
