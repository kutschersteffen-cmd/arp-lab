# R&D Lab target state: tab row, Ask ARP, Theme Builder result first, Research Desk with chat list

Status: **approved 2026-11-30** (self-approval after spec-critic, four rounds, every finding of rounds 1 to 4 resolved; project rule of 2026-11-29 12:40 Berlin)
Slug: `rd-lab-target-state`
Risk: this spec PR is `risk:low` (one docs file). Every slice below is `risk:normal` (frontend only, no auth, money, secrets,
workflow-gate or schema path).
Size: `L`, four slices, one PR each (Slices table).

## Decisions for the owner

None open. Everything the canvas leaves open is under "Defaults taken"; approving the spec approves them. The three that
change the most rows if the owner wants them different:

1. **Sources (canvas screen R09) is not built.** The owner excluded it on 2026-11-30.
2. **Canvas items that need a backend that does not exist are left out** and listed under "Not built": the Theme Builder's
   `Publish scores` and `History` tab, the Research Desk's `Add to the theme review`, `Compare with last year` and
   `Save the figures`, the Taxonomies `Drafted from Theme Radar candidate` row, the Value Chain `Companies in this chain`
   card and the Universe theme picker. Each needs a data decision (which run belongs to which theme, what publishing means),
   not a layout.
3. **"Overview" becomes the label of the first link** of the R&D Lab row (today `R&D Lab`), as the canvas shows.

## Why

The canvas "ARP Zielbild R&D Lab" (https://claude.ai/artifact/EVVdvZE71Zv2i7hRWUsECH) marks in magenta what main
`74f33a7` lacks. For the demo on 2026-12-01 the visible gaps are: Theme Radar is hidden under `Themes › Emerging
themes`, the R&D Lab pages other than the Overview have no Ask ARP and none of them shows the R&D Lab drawing in its head, Theme Builder opens on a long form with the result at the bottom,
and the Research Desk has no list of chats beside the answer.

## What the user can do afterwards that they cannot do today

- Click `Theme Radar` in the R&D Lab row and land on the radar; reach `Themes` from `More`.
- Ask ARP a question with the answer window pinned beside the page (as on Argus Start) from Taxonomies, Value Chain Explorer and Build a thematic universe, and from the Themes page in a banner above the list. (The Overview gets its pinned panel from PR #212.)
- See the R&D Lab drawing left of the title on every R&D Lab page, as on the Overview and Argus Start.
- Open Theme Builder on a run and see the five steps and the result first: the company universe with "Needs me / Exposed /
  Excluded / All" filters, a side panel per company with tabs `Source`, `Debate` and `Checks`, and the run's quality,
  with the form that defines the theme one step down.
- In the Research Desk, see all chats in a list beside the conversation, read each answer's figures as a table
  (company, statement, source, check) and copy the answer with its sources.
- See on each Themes row a five-segment step bar and who the theme waits on.

## Three versions

- **Safe:** the tab row and Ask ARP only (slice 1).
- **Strong (specified here):** slice 1 plus Theme Builder result-first (2), Research Desk chat list, answer table and copy
  (3), Themes step bars with the Ask banner and the Universe result card (4).
- **Most ambitious:** the strong version plus the items under "Not built". Next step up would need: a stored link between a
  theme dossier and its runs, a publish endpoint for scores and a Desk-to-theme-review hand-off.

## Defaults taken

- D1. **The R&D Lab row** reads: `Overview` (`#/rdLab`), `Theme Radar` (`#/emergingThemes`), `Theme Builder` (`#/theme`),
  `Research Desk` (`#/argus/desk`), `Taxonomies` (`#/taxonomy`), then `More` holding `Themes` (`#/themes`), `Build a
  thematic universe` (`#/designStrategy`), `Value Chain Explorer` (`#/valueChain`), in that order. The first link's label comes from a new optional `rowLabel`
  field on the `rdLab` workspace (`rowLinks` uses `w.rowLabel ?? w.short ?? w.name`); `name` and `short` stay, so the nav's
  `aria-label` (`R&D Lab screens`), the `Ask about R&D Lab` label and the start page are unchanged. The screen label
  `Emerging Themes` becomes `Theme Radar` in `WORKSPACES.rdLab.screens` and in the `TABS` entry of `App.tsx` (so the
  command palette and the browser tab title read `Theme Radar`); the tab titles and palette hints that the code derives
  from the removed hub (D2) change as the code derives them, without a hand-written replacement. Routes do not change; `#/emergingThemes` keeps
  its address and `#/themes` stays reachable.
- D2. **The `Themes` hub strip** (`HUBS` in `lib/nav.ts`, `Dossiers | Emerging themes`) is removed: Theme Radar is a row
  tab now and `Themes` is a More entry, so the second strip duplicates the row. `#/themes` and `#/emergingThemes` open as
  before without it.
- D3. **Ask ARP panel** is the existing `PinnedAsk` component (`/api/agent/asks`), placed by a shared layout class like
  Argus Start's `argus-layout`, with `about` set per page (D3 table). No new endpoint. `canAsk` is `App.tsx`'s own
  (`me.role !== "viewer"`), passed down; Argus Start keeps its own `canAsk={canDelete}` and is not changed. The
  Overview (`#/rdLab`) has its pinned panel from PR #212 and this spec does not change it. Exactly these addresses get a
  new panel: `#/taxonomy` (no further path; page-level, so it shows on all five sub-tabs of `TaxonomyLibrary`: Library, New taxonomy, Compare & merge, Universe builder, ETF holdings overlap), `#/valueChain` (no further path), `#/designStrategy`. `#/taxonomy/<anything>` and `#/valueChain/<anything>` get none. The panel is sticky
  (`position: sticky`, as `.ask-panel` is).

  | Page | `about` | Suggestions (exact) |
  |---|---|---|
  | Taxonomies `#/taxonomy` (library, not `authority` runs) | `Taxonomies` | `Which taxonomies still need ratifying?`, `Which theme uses which taxonomy?` |
  | Value Chain Explorer `#/valueChain` | `Value Chain Explorer` | `What does an electrolyser need upstream?`, `Which inputs come mostly from outside the EU?` |
  | Build a thematic universe `#/designStrategy` | `Build a thematic universe` | `Which step is waiting on me?`, `Which themes have a universe?` |
- D4. **Themes banner** (not a panel): on `#/themes` (list only), a strip above the list with the Orb dot, one line
  `Ask ARP about your themes` and one text input labelled `Ask about Themes`; the dot is `.ask-panel-dot`. `App.tsx` passes
  `onAsk={canAsk ? askAgent : undefined}` to `ThemeDossiers`; the banner is absent when `onAsk` is undefined. Enter sends
  the trimmed text to the Agent screen as a new ask thread, exactly as the workspace Ask box does; empty text sends nothing.
- D5. **Theme Builder step bar** has five steps `Spot`, `Define`, `Match`, `Review`, `Report`. State per step, derived from
  the page state, no new endpoint: `Spot` and `Define` are `done` when a taxonomy (a loaded theme with at least one
  activity) is on the page, else `open`; `Match` is `done` when a run id is set and its manifest status (reported up by `RunProgress` through `onManifest`)
  is `completed` or `partially_completed`, `active` while the manifest status is `pending` or `running`, else `open`; `Review` is `active` when at least one result is `flagged_for_review` or `uncertain`, `done` when
  results exist and none is, else `open`; `Report` is always `open` (reporting has no state here). Exactly one step has
  `aria-current="step"`: the first `active`, else the first `open`, else `Report`. Opening `#/theme/<run id>` loads no
  theme, so `Spot` and `Define` read `open` there. The bar renders only when a run id is set (the pure state function
  is also defined with no run: all five `open`).
- D6. **Result first.** With a run id in the address (`#/theme/<run id>`) or a run started on the page, the page order is:
  head, step bar and counts line, then the results card (chips and filters, the sort select, the table with its side
  panel, `Save N companies as a universe` and `Argus →`, then `Run quality`, then run progress with `Refresh results`
  and `Export CSV`), then `ThemeRiskRegion` and `ThemeLayersTable` as today, then the form cards (`1. Define the
  theme` …) inside one `details` named `Theme definition and run settings`, closed. The sort select, the table and the
  side panel stay inside one `section`, and column 1 of the table stays the company name (existing tests find the table
  that way). With no run, the page is unchanged (form first, no step bar). Table columns, filters other than the verdict
  select, and all buttons stay.
- D7. **Counts and chips.** Counts line: `<n> screened · <n> exposed · <n> excluded · <n> uncertain` from the loaded results
  (screened = distinct companies; exposed = distinct companies with a verdict `include`; excluded = `exclude`;
  uncertain = `uncertain`; a company with several activities counts once by its strongest verdict: include over uncertain
  over exclude). Chips: `Needs me <n>` (companies with a row flagged for review or uncertain), `Exposed <n>` and `Excluded
  <n>` (the counts line's numbers), `All <n>` (`results.length`, the unfiltered number of rows, not changed by the activity filter or the flag checkbox).
  A chip shows the rows of the companies it counts (a company with an include row and an exclude row is `Exposed` and its
  both rows show). The chips replace the `Filter by verdict` select; the activity filter,
  flag checkbox and sort stay.
- D8. **Side panel** replaces the inline expansion: clicking a row opens a panel to the right of the table (`aside` with
  `aria-label="Company detail"`), tabs `Source`, `Debate`, `Checks`. `Source` = the citations list (today's
  `CitationList`); `Debate` = the advocate's and the opposing agent's stance, exposure estimate and rationale, then the
  adjudicator rationale and the calibrated-confidence sentence; `Checks` = today's revenue/CapEx and structural-exposure
  lists. Close button named `Close company detail`; Escape closes the topmost open panel. A citation click inside `Source`
  opens the existing source split as today (a second panel, closed first by Escape). A tab with no data shows `Nothing recorded for this company.`
- D9. **Research Desk chat list.** On `#/argus/desk` and `#/argus/desk/<id>` a column left of the conversation, `nav` with
  `aria-label="Chats"`, heading text `Chats (<n>)` where `<n>` is the number listed (the endpoint returns at most 20 of the caller's chats),
  with the line `No chats yet.` when the fetch succeeded and the list is empty; one link per chat from
  `GET /api/desk/chats` (title, and `updated_at` as `D Mon` in the browser's local time, e.g. `29 Nov`); the open chat is
  marked `aria-current="page"`; `New chat` links `#/argus/desk`. On a failed fetch (for example a 403 for a viewer or a
  500) the nav still renders with the heading `Chats` (no count) and the `New chat` link, and shows no chat links, no
  `No chats yet.` and no error. The nav sits inside both Desk pages. On the start page it replaces the `Recent chats`
  section (its links are the same chat links), so `No chats yet.` appears once; the DeskStart tests in
  `frontend/tests/ResearchDeskScreens.test.tsx` (the `Recent chats` ones, around lines 87 to 93 and 116 to 121) change to
  query the nav, and slice 3 lists each changed assertion.
- D10. **Answer table.** Under the lead sentence of a done answer, a table `aria-label="Answer figures"` with columns
  `Company`, `Statement`, `Source`, `Check`, one row per answer sentence that has at least one citation, in sentence
  order. `Company` = the `company_name` of the first citation's source (`—` if none); `Statement` = the sentence text cut
  to 90 characters with `…` when longer; `Source` = `[n] <label>` of the first citation where `<label>` is the source's `filename` if present, else
  `SOURCE_KIND_LABEL[kind]` (the raw `kind` when it has no label, as `CitationPanel` does), and `[n]` alone when the source is not found; `Check` = `exact quote` when the first citation is `grounded`, else `calculated` when the
  sentence status is `calculated`, else `to check`.
- D11. **Copy with sources.** A button `Copy answer with sources` under the answer copies, via the Clipboard API, the
  sentences (the lead sentence once) joined by a blank line, each followed by one space and its distinct citation
  markers in order `[n][m]`, then a blank line and one line per source cited by at least one sentence, once each, in
  ascending `n`: `[n] <company> · <label>` (label as in D10; `—` for a missing company; `[n]` alone for a cited source not found). A
  sentence with no citation is its text only, with no trailing space; with no cited source at all the text ends after the
  last sentence, with no blank line and no source lines; it then shows `Copied` for 2 seconds. If the clipboard is
  refused it shows `Copy failed`.
- D16. **Research Desk start page additions** (`#/argus/desk`, no chat open): under the ask box a `TRY` label and three
  chip buttons, texts in order `Which utilities name a coal exit year?`, `Compare green capex share 2024 vs 2025`,
  `Who mentions hydrogen DRI?`; pressing one puts its text into the ask input and focuses it, and starts nothing. Next to
  the company chips a select labelled `Pick a saved universe` listing `api.listOutputs("universe")` (as `components/UniversePicker.tsx`'s `InputPicker kind="universe"` does);
  choosing an item adds the scope item `{ kind: "universe", ref: <item id>, label: <item name> }` as one chip (the backend
  already accepts `universe` items); the select returns to its placeholder afterwards. The same select is on the chat page's
  scope row.
- D17. **How was this found, list.** In the `How this answer was found` view, under `Where the time went`, a heading
  `Every figure, checked` and one list item per answer sentence in order: its status word (`found in source`,
  `calculated` or `to check`, from the sentence's status) and the sentence text cut to 90 characters; and a line
  `<n> passages found · <m> cited` where `n` is the number of sources of the turn and `m` the number with `used` true.
- D12. **Themes step bar.** A dossier has four steps (`Spot`, `Define`, `Research`, `Find companies`). The list item
  carries only `current_step`, so each row loads its dossier (`GET /api/dossiers/<id>`, one request per listed dossier,
  failures leave the cell empty) and gains two cells. `Steps`: four segments, each `done` (state `done` or `skipped`),
  `active` (`waiting`, `running`, `failed`) or `open` (`not_started`, `not_built`), and the name of the first
  non-`done` step beside them (`Done` when all are). `Waiting on`: `you · <detail>` with `detail` of the first step in
  state `waiting`, else `nobody`. Markup: the cells are labelled `Steps` and `Waiting on`; each segment is an element with
  `data-state="done|active|open"` and the accessible name `<step title>: <state>`.
- D13. **Universe result card.** On `#/designStrategy`, under the process steps, a card `What the last step produced`
  for the latest theme run: `<n> screened · <n> exposed · <n> excluded · <n> unclear` from `GET /api/themes/runs/{run_id}/exposure`, as
  `RdLabOverview` reads it: screened = rows, exposed = rows with `tier` not `out`, excluded = rows with `tier` `out`,
  unclear = rows with `needs_check` (a row can be both exposed and unclear) and a link `Open the review` to
  `#/review/theme/<run id>`. With no theme run the card is absent.

- D14. **Page head.** The current design (graphite tokens, 4/6 px radii, pixel title) is used as on `main`; the canvas's
  own drawings and colours are not copied. Each of these pages shows the
  workspace drawing `WorkspaceDrawing id="rdLab"` (not lit) left of its `h1`, in the head Argus Start has after #212
  (`ArgusStart.tsx`'s `.argus-head` and `.argus-head-icon`, `WorkspaceDrawing` with `fit`; `accent={null}` means not lit,
  `known` is true). The head rules and the CSS variables they use (`--head-fs`, `--cap`, `--cap-top`, today scoped to
  `.argus-start`) move to a class the shared component sets, so the drawing has the same size and top alignment as on
  Argus Start. The `h1` is `flex: 1 1 0; min-width: 0`. It comes from one shared head component (new, in `components/`) that takes
  the title, the purpose line and an optional actions slot; slice 1 adds it and uses it on `#/emergingThemes`, `#/taxonomy`, `#/designStrategy` and `#/valueChain`, slice 2 on
  `#/theme`, slice 3 on `#/argus/desk`, slice 4 on `#/themes`. The wrapper carries `data-workspace-drawing="rdLab"`. Pages that get the head: the base addresses `#/emergingThemes`,
  `#/themes`, `#/theme`, `#/argus/desk`, `#/taxonomy`, `#/designStrategy`, `#/valueChain`, plus `#/theme/<run id>`,
  `#/emergingThemes/<id>` and `#/argus/desk/<id>`. The dossier (`#/themes/<id>`, `#/themes/<id>/research`), authority-run
  (`#/taxonomy/authority/...`) and Value Chain sub-views (`#/valueChain/<x>`) keep their heads unchanged.

- D15. **Named modules** (pure functions, so tests can call them; names are fixed here):
  - `lib/themeSteps.ts`: `stepStates({ taxonomyActivities: number, runId: string | null, manifestStatus: string | null,
    results: { verdict, flagged_for_review }[] }): ("done"|"active"|"open")[]` (five entries, D5);
    `resultCounts(results): { screened, exposed, excluded, uncertain }` and
    `chipRows(results, chip: "needs"|"exposed"|"excluded"|"all"): rows` (D7); a company's strongest verdict is include
    over uncertain over exclude. `Review` is `done` when `results.length > 0` and none is flagged or uncertain, `open`
    when `results` is empty.
  - `lib/deskAnswer.ts`: `answerTableRows(answer: DeskAnswer, sources: DeskSource[]): { company, statement, source, check }[]`
    (D10) and `copyText(answer, sources): string` (D11).
  - `lib/dossiers.ts`: `stepSegments(steps: { title, state, detail }[]): { segments: ("done"|"active"|"open")[], current:
    string, waitingOn: string }` (D12; `current` is the first non-done step's title or `Done`; `waitingOn` is
    `you · <detail>` or `nobody`).
  - `lib/radar.ts`: `universeCounts(rows: { tier, needs_check }[]): { screened, exposed, excluded, unclear }` (D13).
  - `components/RdLabHead.tsx`: `RdLabHead({ title, purpose, actions? })` (D14).
  - `components/ThemeStepBar.tsx`: `ThemeStepBar({ states })` (D5), rendering `aria-label="Theme Builder steps"`.

## Design

**Prerequisite met:** PR #212 (workspace drawing left of the title, pinned Ask ARP on the workspace pages) is merged to
`main` (`c40e219`); every slice branches from `main` at or after it. Frontend only. Reuse: `PinnedAsk` (`components/PinnedAsk.tsx`), `.ask-panel` styles, `lib/processes.ts` (`WORKSPACES`,
`rowLinks`, `moreLinks`), `components/WorkspaceRow.tsx`, `lib/radar.ts` `exposureCounts`, the Argus `CitationPanel`
labels (`SOURCE_KIND_LABEL`). Graphite tokens and 4/6 px radii as on `main` (#200); no new colours. The workspace drawing
left of the title (#212) is not touched. Mobile: at 390 px the Ask panel sits below the content (as Argus Start does),
the side panel opens below the table, and the page does not scroll sideways.

## Slices

Each PR's description has a `Rows:` line with its own rows; a row that names several pages is answered for the pages the
PR owns (D14 names the head's pages per slice).

| Slice | Size | Content | Rows |
|---|---|---|---|
| 1 | S | D1, D2, D3, D14: row, hub strip, Ask panels on Taxonomies, Value Chain, Universe, shared page head on `#/emergingThemes`, `#/taxonomy`, `#/designStrategy`, `#/valueChain` | AC-1 to AC-17, AC-82, AC-65 to AC-67 and AC-75 for those four pages, AC-80 |
| 2 | S | D5 to D8, D14: Theme Builder result first | AC-18 to AC-35, AC-68 to AC-70, AC-65 to AC-67 for `#/theme` and `#/theme/<run id>`, AC-63 for `#/theme/theme_8990bf15d12a` |
| 3 | S | D9 to D11, D16, D17, D14: Research Desk | AC-36 to AC-49, AC-71, AC-72, AC-76 to AC-79, AC-81, AC-65 to AC-67 for `#/argus/desk`, AC-63 for `#/argus/desk` |
| 4 | S | D4, D12, D13, D14: Themes banner and step bars, Universe result card | AC-50 to AC-62, AC-73, AC-74, AC-64, AC-65 to AC-67 and AC-63 for `#/themes` |

Scope note (reviewed, not a row): each PR changes only the files of its own pages plus `App.tsx`, `lib/processes.ts`,
`lib/nav.ts`, `components/` and `lib/` helpers and their tests; no `backend/arp` file and no API change. The only
`backend/` edits are the e2e tests named under "Superseded rows" and the wait fix of AC-80 (an existing flaky test, owner's request relayed 2026-11-30).

Slice 1 goes first (it adds the shared head); slices 2 to 4 branch from `main` once it has merged and run in parallel.

## Superseded rows

D8 removes the inline row expansion of Theme Builder, which earlier rows describe. Superseded, and restated for the side
panel as AC-68 to AC-70: showcase-themes-fixes AC-40, AC-41, AC-42, AC-43, AC-113, AC-114 and AC-115 as checked by
`backend/tests/e2e/test_showcase_themes_screens.py` (they click `cell "Acme"`, read the `view source` link and the
`.split-review .table-wrap` width, and `td.detail-cell`'s `scrollWidth`). The slice 2 PR edits that file to open the panel
instead of the expansion and lists every changed assertion. Existing tests also pin the old R&D Lab row, hub and labels;
slice 1 changes exactly these expectations and lists each in its PR description: `frontend/tests/processes.test.ts`
(line 41, the `Emerging Themes` label), `frontend/tests/searchOrAsk.test.ts` (lines 16 and 17, the row and More labels) `frontend/tests/stewardiqNav.test.ts` (lines 148 to 160, the whole `rdLab` entry) and
`backend/tests/e2e/test_ui_polish_1.py::test_ac6_hub_title_shows_and_links_are_tabs` (the `/#/themes` parameter goes, the
`/#/history` one stays, because the Themes hub strip no longer exists). `nav.test.ts` and `ThemeRadar.test.tsx`
stay unchanged (AC-17).

## Acceptance

"Running app" is `backend/scripts/e2e_stack.sh up` on the PR head at 1440 px width unless stated. "Row" is the nav with
`aria-label` `R&D Lab screens`. Rows marked **(demo)** need the demo pack imported before the stack starts: create a new empty Postgres database, run
`cd backend && ARP_POSTGRES_DSN=<that dsn> python scripts/demo_pack.py import <pack>.tar.gz` (the pack from the project's
`demo-pack` folder), then `ARP_POSTGRES_DSN=<that dsn> bash backend/scripts/e2e_stack.sh up` (its init and seed steps must
leave the imported data in place; if they do not, the evaluator reports `not run` for (demo) rows and says why). The pack
holds the Electrolyser makers run `theme_8990bf15d12a`, no desk chats and no dossiers. Rows marked **(seed)** say how
the evaluator creates the data: a dossier through the `New theme` form on `#/themes`, a desk chat through
`POST /api/desk/chats`.

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | Running app | Open `#/rdLab` | The row's link texts, in order, are `Overview`, `Theme Radar`, `Theme Builder`, `Research Desk`, `Taxonomies`, then a button `More` | evaluator |
| AC-2 | AC-1 | Press `More` | The menu's link texts are `Themes`, `Build a thematic universe`, `Value Chain Explorer`, in that order | evaluator |
| AC-3 | Slice 1 PR head | A test reads `WORKSPACES` `rdLab` | `row` is `["#/emergingThemes", "#/theme", "#/argus/desk", "#/taxonomy"]`, `more` is `["#/themes", "#/designStrategy", "#/valueChain"]`, the `screens` entry for `#/emergingThemes` has the label `Theme Radar`, `rowLinks` first entry is `["#/rdLab", "Overview"]`, and the workspace's `name` is still `R&D Lab` and has no `short` | unit |
| AC-4 | Running app | Open `#/emergingThemes` | `Theme Radar` is the only row link with `aria-current="page"` and the page `h1` is `Theme Radar` | evaluator |
| AC-5 | Running app | Open `#/themes` | The `More` button has `aria-current="page"` and the `h1` is `Theme dossiers` | evaluator |
| AC-6 | Running app | Open `#/themes` and `#/emergingThemes` | Neither page has a `nav` with `aria-label="Themes"` | evaluator |
| AC-7 | Slice 1 PR head | A test reads `HUBS` from `lib/nav.ts` | No entry has the label `Themes`; the entry `Runs` is unchanged (`Run history`, `Agent`, `Standing agents`) | unit |
| AC-8 | Running app, user may ask, viewport 1440 x 900, #212 merged | Open `#/rdLab` | Exactly one `aside` `aria-label="Ask ARP"` exists, with a text input labelled `Ask about R&D Lab` whose bottom edge is at most 900 px from the viewport top (regression: slice 1 must not remove it) | evaluator |
| AC-9 | AC-8 | Read the panel's computed `position` on `#/rdLab`, `#/taxonomy`, `#/valueChain`, `#/designStrategy` | `sticky` on each | evaluator |
| AC-10 | AC-8 | Count `aside` `aria-label="Ask ARP"` on `#/rdLab`, `#/taxonomy`, `#/valueChain`, `#/designStrategy` | Exactly one on each | evaluator |
| AC-11 | Running app, user may ask | Open `#/taxonomy`, `#/valueChain`, `#/designStrategy` | Each shows one `aside` `aria-label="Ask ARP"` with an input labelled `Ask about Taxonomies`, `Ask about Value Chain Explorer`, `Ask about Build a thematic universe` respectively | evaluator |
| AC-82 | AC-11 | On `#/taxonomy` press each of the five sub-tabs | The `aside` `Ask ARP` is present on each | evaluator |
| AC-12 | AC-11 | Read each page's suggestion buttons | Their texts are those of D3 for that page, in order | evaluator |
| AC-13 | Running app | Open `#/taxonomy/authority/new` and `#/valueChain/portfolio` | Neither has an `aside` `aria-label="Ask ARP"` | evaluator |
| AC-14 | Slice 1 PR head | A test renders `TaxonomyLibrary` (new prop `canAsk`) with `canAsk={false}` and its panel | The input is disabled and the text `Your role can read answers but not ask questions.` is shown | unit |
| AC-15 | Running app at 390 px width | Open `#/rdLab`, `#/taxonomy`, `#/valueChain`, `#/designStrategy` | On each, `document.documentElement.scrollWidth` is at most 390 | evaluator |
| AC-16 | Running app, user may ask, viewport 1440 x 900 | Open `#/rdLab`, then `#/argus` | On `#/rdLab` the Overview tiles `ON THE RADAR`, `COMPANIES SCREENED`, `EXPOSED` and `THEMES TO REVIEW` and the heading `What is gaining momentum` are still shown; on `#/argus` there is one `aside` `Ask ARP` with an input labelled `Ask about Argus` and its three suggestions are, in order, `Which extracted values are blocked by a data check?`, `Which Argus runs failed?`, `Which outputs have not been used yet?` | evaluator |
| AC-17 | Slice 1 PR head | `frontend/tests/PinnedAsk.test.tsx`, `nav.test.ts`, `ThemeRadar.test.tsx` and `RdLabOverview.test.tsx` as on `main` | Pass unchanged | unit |
| AC-18 | (demo) | Open `#/theme/theme_8990bf15d12a` | A step bar `aria-label="Theme Builder steps"` has five items whose texts, in order, are `Spot`, `Define`, `Match`, `Review`, `Report`, and it is above the first `table` on the page | evaluator |
| AC-19 | Slice 2 PR head | `stepStates` with `taxonomyActivities` 1, `runId` set, `manifestStatus` `completed`, 29 results of which 3 are `uncertain` | `Spot` done, `Define` done, `Match` done, `Review` active, `Report` open | unit |
| AC-20 | Slice 2 PR head | `stepStates` with the same inputs but no result flagged and none uncertain | `Review` is done | unit |
| AC-21 | Slice 2 PR head | `stepStates` with `taxonomyActivities` 0, `runId` null, `manifestStatus` null, no results | All five are `open` | unit |
| AC-22 | Slice 2 PR head | `stepStates` with `taxonomyActivities` 1, `runId` set, `manifestStatus` `running`, 0 results | `Spot` done, `Define` done, `Match` active, `Review` open, `Report` open | unit |
| AC-23 | Slice 2 PR head | `ThemeStepBar` rendered with states `done, done, done, active, open` | Exactly one item has `aria-current="step"`, and it is `Review` | unit |
| AC-24 | (demo) | Read the counts line on `#/theme/theme_8990bf15d12a` | It reads `29 screened · 9 exposed · 17 excluded · 3 uncertain` | evaluator |
| AC-25 | Slice 2 PR head | `resultCounts` with results: A include, B include and exclude (two activities), C uncertain, D exclude | `screened 4, exposed 2, excluded 1, uncertain 1` | unit |
| AC-26 | Slice 2 PR head | `chipRows` with the same results | `Exposed` shows 3 rows (A, and both rows of B), `Excluded` 1 row (D), `Needs me` 1 row (C), `All` 5 rows | unit |
| AC-27 | (demo) | Read the chips | Their texts are `Needs me <n>`, `Exposed 9`, `Excluded 17`, `All 29`, where `<n>` equals the number of companies in the unfiltered table whose Verdict is `uncertain` or whose Review cell is non-empty | evaluator |
| AC-28 | AC-27 | Press the chip `Exposed 9` | The table shows 9 rows, each of a company with an `include` row, and the chip has `aria-pressed="true"` | evaluator |
| AC-29 | AC-27 | Click the first row of the table | An `aside` `aria-label="Company detail"` appears right of the table with three tabs named `Source`, `Debate`, `Checks`, `Source` selected | evaluator |
| AC-30 | AC-29, a row whose result has an advocate and an opposing opinion | Press `Debate` | The panel shows the advocate's and the opposing agent's `stance` and `rationale` and the adjudicator rationale | evaluator |
| AC-31 | AC-29 | Press `Close company detail`; repeat AC-29 and press Escape | The `aside` is gone after each | evaluator |
| AC-32 | AC-29, a row with a citation | Press a citation in `Source`, then Escape | The source split opens; the first Escape closes it and the `Company detail` aside stays | evaluator |
| AC-33 | (demo) | Scroll to the end of the page | In document order after the table (other cards, such as the risk region and layers table, may sit between): `Run quality`, the run progress with `Refresh results` and `Export CSV`, then a closed `details` `Theme definition and run settings`; opening it shows the heading `1. Define the theme` | evaluator |
| AC-34 | Running app | Open `#/theme` with no run id | The page opens on the `1. Define the theme` card as on `main`, with no step bar and no `details` `Theme definition and run settings` | evaluator |
| AC-35 | Slice 2 PR head | `frontend/tests/ThemeBuilderQuickFixes.test.tsx` and `ThemeBuilderRunQuality.test.tsx` as on `main` | Pass unchanged | unit |
| AC-36 | (seed) two desk chats | Open `#/argus/desk` | A `nav` `aria-label="Chats"` is left of the page content, its heading reads `Chats (2)`, and it lists one link per chat, each with its title and `D Mon` date | evaluator |
| AC-37 | AC-36 | Open `#/argus/desk/<id>` of the second chat | That chat's link has `aria-current="page"`; no other link in the nav has | evaluator |
| AC-38 | AC-36 | Click `New chat` | The address becomes `#/argus/desk` | evaluator |
| AC-39 | Running app, no chats | Open `#/argus/desk` | The heading reads `Chats (0)` and the text `No chats yet.` is in the nav | evaluator |
| AC-72 | Slice 3 PR head | The chat nav rendered with a list fetch that rejects | The heading reads exactly `Chats`, the `New chat` link is present, there is no `No chats yet.` text, no chat link and no alert; the page content still renders | unit |
| AC-40 | Slice 3 PR head | `answerTableRows` for an answer whose sentence 1 cites source 1 with `grounded` true, sentence 2 is `calculated` with no citation, sentence 3 is `to_check` and cites source 2 with `grounded` false | Two rows, in sentence order, with `Check` `exact quote` then `to check` | unit |
| AC-41 | Slice 3 PR head | `answerTableRows` with a 120-character sentence that has a citation | `Statement` is its first 90 characters then `…` | unit |
| AC-42 | Slice 3 PR head | `answerTableRows` with a citation whose source has no `company_name` and kind `report`, then with a citation whose source is missing | `Company` is `—` in both; `Source` is `[n] <label>` in the first and `[n]` in the second | unit |
| AC-43 | Slice 3 PR head | `answerTableRows` with a `calculated` sentence that has a grounded citation | `Check` is `exact quote` | unit |
| AC-44 | Slice 3 PR head | `answerTableRows` with a source that has `filename` `a.pdf` and kind `report`, then one with no `filename` and kind `report`, then one with no `filename` and kind `zzz` | `Source` is `[n] a.pdf`, then `[n] Report`, then `[n] zzz` | unit |
| AC-45 | Slice 3 PR head | `copyText` with sentence 1 `S1` citing [source 1], sentence 2 `S2` citing [source 1, source 2, source 2]; source 1 has company `A` and filename `a.pdf`, source 2 has company `B` and filename `b.pdf` | `S1 [1]\n\nS2 [1][2]\n\n[1] A · a.pdf\n[2] B · b.pdf` | unit |
| AC-81 | Slice 3 PR head | `copyText` with one sentence `S1` that cites nothing and no cited source | The text is exactly `S1` | unit |
| AC-46 | Slice 3 PR head | `DeskChat` rendered with a mocked done turn and a clipboard whose write resolves; press `Copy answer with sources` | The button text reads `Copied` and the written text equals `copyText` of that turn | unit |
| AC-47 | Slice 3 PR head | The copy button's handler with a clipboard whose write rejects | The button text reads `Copy failed` | unit |
| AC-48 | Slice 3 PR head | `DeskChat` rendered with a mocked done turn; click a citation chip | The citation panel opens as on `main` and the `Chats` nav is still present | unit |
| AC-71 | Slice 3 PR head | `DeskChat` rendered with a mocked done turn (as `ResearchDeskSlice3.test.tsx` does) | `table[aria-label="Answer figures"]` exists with the column headers `Company`, `Statement`, `Source`, `Check`, between the lead sentence and the first paragraph, and the nav `Chats` has the heading text `Chats (<n>)` for the mocked list of n chats | unit |
| AC-49 | Slice 3 PR head | `frontend/tests/ResearchDeskScreens.test.tsx` (except the DeskStart `Recent chats` assertions D9 names) and `ResearchDeskSlice3.test.tsx` as on `main` | Pass unchanged | unit |
| AC-50 | Running app, user may ask | Open `#/themes` | A strip above the list shows an input labelled `Ask about Themes` and the text `Ask ARP about your themes` | evaluator |
| AC-51 | AC-50 | Type `Which themes wait on me?` and press Enter | The address becomes `#/agent/ask/<thread id>` and the thread's first question is `Which themes wait on me?` | evaluator |
| AC-52 | AC-50 | Press Enter with the input empty | The address stays `#/themes` | evaluator |
| AC-53 | Running app | Open `#/themes/<id>` of a (seed) dossier | No input labelled `Ask about Themes` | evaluator |
| AC-73 | Slice 4 PR head | `ThemeDossiers` list rendered without `onAsk` | No input labelled `Ask about Themes` and no text `Ask ARP about your themes` | unit |
| AC-54 | (seed) a dossier made with the `New theme` form, no taxonomy | Open `#/themes` | Its row has a `Steps` cell with four segments, whose `data-state` values in order are `done`, `open`, `open`, `open`, the name `Define` beside them, and `Waiting on` reads `nobody` | evaluator |
| AC-76 | Running app, no chat open | Open `#/argus/desk` | After `TRY` there are three buttons with the texts of D16, in order | evaluator |
| AC-77 | AC-76 | Press `Who mentions hydrogen DRI?` | The ask input holds `Who mentions hydrogen DRI?`, has focus, and the address is still `#/argus/desk` | evaluator |
| AC-78 | Slice 3 PR head | The start page rendered with `api.listOutputs("universe")` mocked to return one item `{ id: "_universes/eu.csv", name: "eu listed" }`; choose `eu listed` in `Pick a saved universe` | One scope chip labelled `eu listed` appears, the scope sent with the next ask has the item `{ kind: "universe", ref: "_universes/eu.csv" }`, and the select shows its placeholder again; the same holds when the page is `DeskChat` | unit |
| AC-79 | Slice 3 PR head | `DeskChat` rendered in the how view with a mocked done turn of 3 sentences (`found`, `calculated`, `to_check`) and 5 sources of which 2 used | Under `Every figure, checked` three items with the status words `found in source`, `calculated`, `to check` in that order, and the text `5 passages found · 2 cited` | unit |
| AC-74 | Slice 4 PR head | The dossier list rendered with a mocked dossier whose steps are `done, waiting (detail "ratify v1"), not_started, not_started` | `Steps` segments (`data-state`) `done, active, open, open`, name beside them is the second step's title, and `Waiting on` reads `you · ratify v1` | unit |
| AC-55 | Slice 4 PR head | `stepSegments` with step states `done, skipped, waiting, not_started` | segments `done, done, active, open`, `current` `Research`-titled step (the third), `waitingOn` `you · ` plus its detail | unit |
| AC-56 | Slice 4 PR head | `stepSegments` with all four `done` | segments `done, done, done, done`, `current` `Done`, `waitingOn` `nobody` | unit |
| AC-57 | Slice 4 PR head | `stepSegments` with states `done, done, failed, not_started` | segments `done, done, active, open`; `waitingOn` `nobody` | unit |
| AC-58 | (demo) | Open `#/themes` | The empty message reads `No dossiers yet. Create one above, or promote an Emerging Themes candidate.` | evaluator |
| AC-59 | Slice 4 PR head | `universeCounts` with exposure rows: 3 with `tier` `out`, 4 with another tier of which 1 has `needs_check`, and 1 `out` row with `needs_check` | `8 screened · 4 exposed · 4 excluded · 2 unclear` | unit |
| AC-60 | (demo) | Open `#/designStrategy` and `#/rdLab` | The card `What the last step produced` shows the same screened and exposed numbers as the Overview's `COMPANIES SCREENED` and `EXPOSED` tiles, and a link `Open the review` to `#/review/theme/theme_8990bf15d12a` | evaluator |
| AC-61 | Running app without the demo pack (no finished theme run) | Open `#/designStrategy` | No card `What the last step produced` | evaluator |
| AC-62 | Slice 4 PR head | `frontend/tests/dossiers.test.ts` as on `main` | Passes unchanged | unit |
| AC-63 | (demo) Running app at 390 px width | Open `#/themes`, `#/theme/theme_8990bf15d12a`, `#/argus/desk` | On each, `document.documentElement.scrollWidth` is at most 390 | evaluator |
| AC-80 | Slice 1 PR head | `backend/tests/e2e/test_rdlab_overview_screens.py::test_overview_shows_chart_and_ranked_companies` is run 5 times in a row on the e2e stack | All 5 runs pass; the test waits for the radar circles (a wait on the circle count, not an immediate `count()`) before asserting their number, and its assertions are otherwise unchanged | unit |
| AC-65 | Running app at 1440 px | Open `#/emergingThemes`, `#/themes`, `#/theme`, `#/argus/desk`, `#/taxonomy`, `#/designStrategy`, `#/valueChain` | On each, exactly one element `[data-workspace-drawing="rdLab"]` exists, at least 40 px high, and its right edge is left of the `h1`'s left edge; the same on `#/theme/theme_8990bf15d12a` (demo) and on `#/argus/desk/<id>` of a (seed) chat made with `POST /api/desk/chats` | evaluator |
| AC-66 | Slice 1 PR head | A test renders the shared head with title `X`, purpose `Y` and an actions slot `Z` | The output has the `h1` `X`, the text `Y`, `Z`, and one `[data-workspace-drawing="rdLab"]` before the `h1` in document order | unit |
| AC-67 | Running app at 390 px width | Open the base addresses of AC-65 | On each, the `h1` and the drawing are both fully inside the viewport (left edge at least 0, right edge at most 390) and `document.documentElement.scrollWidth` is at most 390 | evaluator |
| AC-68 | (demo) | Open `#/theme/theme_8990bf15d12a`, click a row whose adjudicator rationale is long, press `Debate` | The adjudicator rationale paragraph's `scrollWidth` is at most its `clientWidth` (no overflow) | evaluator |
| AC-69 | (demo) | Click a row with a citation that has a stored file or a safe web source, then press `Source` | The `view source` link (or the stored-file opener) is in `Source`; a citation without a safe source has no such link and no empty source panel | evaluator |
| AC-70 | (demo) | Open `#/theme/theme_8990bf15d12a` with no panel open | The table's width is at least 90 % of the content column's | evaluator |
| AC-64 | Running app | Open `#/themes/<id>` of a (seed) dossier | The page's `h1` is the dossier's name and its step list is shown as on `main` | evaluator |
| AC-75 | Slice 1 PR head | `frontend/tests/ThemeRadar.test.tsx` as on `main`, plus a test that renders `EmergingThemesDetector` with a radar id | The radar theme's side panel opens as on `main` and the page head has the drawing | unit |

Must not change: the routes (AC-4, AC-5, AC-64), Argus Start's panel and the Overview tiles (AC-16, AC-17), the Theme
Builder form and its API calls (AC-34, AC-35), the Research Desk citation panel and stage list (AC-48, AC-49), the
dossier create form and detail pages (AC-58, AC-62, AC-64).

## Not built

- Screen R09 `Sources` and the `Sources` tab.
- Theme Builder: `Publish scores` (no endpoint), `History` tab (no per-company decision history), the `Taxonomy v1` head
  button beyond what the page's existing taxonomy link gives.
- Research Desk: `Add to the theme review`, `Compare with last year`, `Save the figures`, the `SAVED DATA` footer, uploads in
  the chat, `Add to a report`, `Send to full extraction` (a follow-up slice once the Argus spec names the receiving link),
  the answer table's structured columns of the Argus canvas (A14: one column per asked figure; model output has no such
  structure, so the table is the sentence table of D10), the walkthrough link and the `dropped by the check` count.
- Taxonomies: `Drafted from Theme Radar candidate`, the `Ask ARP` answer proposing a draft (the generic panel answers).
- Value Chain Explorer: `Companies in this chain` and `Start a theme from this node`.
- Build a thematic universe: the theme picker and per-theme step statuses.
- Radar candidates' `Run company exposure` and other buttons the canvas shows that main already has.

## Non-goals

- New backend endpoints, schema changes, or changes to what Ask ARP answers.
- Changes under `components/argus/` other than additive ones (the Argus target-state thread edits them too).
- Changes to Argus Start and the Argus flows (`#/argus`, `#/argus/new`, `#/argus/<flow>`); the Research Desk pages
  (`#/argus/desk`) are in scope.
