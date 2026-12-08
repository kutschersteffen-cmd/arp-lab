# Light theme E (Corporate Glass) and the paired Argus Detail

Status: Approved. The owner approved the E mock on 2026-12-01 at 22:21 Berlin. This spec is self-approved under the owner's standing rule of 2026-11-28 (threads approve specs once all spec-critic findings are resolved), after two critic passes.
Slug: `light-theme-e`
Risk: `risk:normal` (frontend only, no API or schema change)
Size: `M`, two slices, one PR each

## Summary

ARP has one theme, graphite (dark). The owner wants a light theme for corporate settings. It must sit beside
the dark one, not replace it. The look was picked from five directions on the canvas "ARPv2 Light Design"
(https://claude.ai/artifact/PKyokjKYV2HZ4phK9SuASo, page "E · Final (Mock zur Freigabe)": boards
`E final · Home`, `E final · Argus Detail (interaktiv)`, `E final · R&D Lab`). In the same pass, the Argus
Detail screen is reworked so that each value and the passage it was read from read as one pair. The screen also
gets a draggable column split, a draggable source panel width, zoom inside the source panel, and loses the
keyboard-hint clutter.

The mock is the reference for colours, spacing and layout. Where this text and the mock differ, this text wins.

## Slice 1: light theme and the toggle

1. **Toggle.** The app top bar (`AppTopbar`, `header.start-topbar`, every page but the landing page) gets
   one button as its last item. The landing page gets no toggle; it follows the stored choice. In dark
   mode its accessible name is `Switch to light theme`; in light mode it is `Switch to dark theme`. Its icon
   is a sun in dark mode and a moon in light mode, with no text. Clicking it switches at once, without a
   reload.
2. **Storage and default.** The choice is stored in `localStorage` under `arp.theme` as `"light"` or `"dark"`.
   With no stored value the app starts **dark**. This is a deliberate default: it keeps today's look for
   existing users and tests. The theme is set as `data-theme="light"` or `data-theme="dark"` on `<html>` before
   first paint, from an inline script in `index.html`, so a light user never sees a dark flash.
3. **Tokens.** Light mode is one `:root[data-theme="light"]` block in `index.css` that overrides the existing
   custom properties. Rules keep using tokens. A component rule that hard-codes a dark-only colour gets a
   token or a light override, whichever is fewer lines. The values:

   | Token | Light value | Note |
   |---|---|---|
   | `--bg` | `#F5F7FA` | page ground |
   | `--panel`, `--panel-2`, `--well` | `#FFFFFF`, `#FFFFFF`, `#EDF1F6` | cards white, wells tinted |
   | `--panel-border` / `--panel-border-strong` | `#E2E7EE` / `#C3CCD9` | |
   | `--field-border` | `#8A94A8` | ≥ 3:1 on white |
   | `--text` / `--muted` / `--text-2` | `#1A1F2C` / `#4E586D` / `#3A4255` | |
   | `--accent` / `--accent-ink` | `#2B3990` / `#2B3990` | indigo controls |
   | `--accent-tint`, `--hover-fill` | `rgb(43 57 144 / 0.08)` | |
   | `--on-accent` | `#FFFFFF` | |
   | `--hi`, `--await-edge` | `#E8914A` | amber fill, edge, dot |
   | `--hi-ink` | `#A65A1C` | amber as text (≥ 4.5:1 on white) |
   | `--await` | `rgb(232 145 74 / 0.12)` | |
   | `--on-hi` | `#1A1F2C` | ink on amber |
   | `--high` / `--mid` / `--low` | `#1B7F31` / `#8A6D00` / `#C8281E` | as text |
   | `--high-fill` / `--mid-fill` / `--low-fill` (new) | `#2ECC40` / `#EED500` / `#F2352B` | status dots and fills; in dark each equals today's `--high` / `--mid` / `--low` |
   | `--run` | `#7F57CF` | |
   | `--cat-1..4` | `#178B8C`, `#0B72D8`, `#687F9C`, `#7F57CF` | charts |
   | `--paper`, `--paper-mark`, `--paper-mark-edge` | `#FFFFFF`, `rgb(232 145 74 / 0.22)`, `#E8914A` | source highlight is amber |
   | `--shadow-md` | `0 0 0 1px #E2E7EE, 0 1px 2px rgb(26 31 44 / 0.05)` | cards get this soft edge in light |
   | `color-scheme` | `light` | |

   Radii stay at 4/6 px. Amber keeps its rule: it marks only what a person must act on.
4. **Top bar.** In light mode the top bar is `rgb(255 255 255 / 0.86)` with `backdrop-filter: saturate(180%)
   blur(20px)` and a `#E2E7EE` bottom rule. The ARP pixel wordmark is ink `#1A1F2C` with its amber dot (`#E8914A`), as in dark mode's black-and-amber mark (owner, 2026-12-01 22:50 Berlin).
5. **Workspace drawings.** The isometric drawings (`WorkspaceDrawing`) stay, with light gradients set through
   the existing `ws-g-*` stop classes: face `#FFFFFF`→`#E6EBF2`, top `#F7F9FC`→`#DCE3EE`, wait `#FDEBDC`→`#F6C9A2`
   (its shape stroke `#D9772F`), now `#E4E1F6`→`#C9C1EC`. The strokes of `.ws-face`, `.ws-top` and `.ws-detail`
   are `#C3CCD9` in light.
6. **Alignment.** On Home, the workspace cards in a row have equal height. Their drawing boxes, titles,
   descriptions and the "Waiting on you" line each start at the same y across the row (a shared grid row per
   part, as in the mock).
7. **Dark stays as it is.** With `data-theme="dark"` every page renders as on `main` before this change,
   except the Home card alignment (§6) and the Argus Detail rework (Slice 2), which apply in both themes.

## Slice 2: Argus Detail as pairs

On `#/argus/<flow>/5/<item>` (the page in `pages/ArgusDetail.tsx`, list in `components/argus/FieldFlow.tsx`):

1. **One card per value.** Each value and its passage are one card (`li.field-flow-row` becomes the card).
   The value half is a `button` whose accessible name is the field name; clicking it selects that value
   (as today's `button.field-card`). The card has:
   - the value half on the left;
   - a 20 px resize strip in the middle;
   - the passage half on the right, with a slightly tinted ground (light: `#FAFBFD`; dark: `--well`).

   Today's two separate cards and their connector go away.
2. **Value half.** The schema is loaded once per page with `GET /api/extraction/schemas/<record.schema_id>`
   (no `version`, so the latest). From top to bottom:
   - `<field_id> · <period>` in mono (the raw id, e.g. `A_skills_19 · FY 2025`; without a period just the id);
   - the question: the field's `description` from that schema;
   - one line with the field name (accent colour) and, after a 1 px rule, `<schema name> · <data type>`
     (for example `Transition plan assessment · Boolean`). The data type is shown with its first letter
     capitalised and `_` replaced by a space (`currency_amount` → `Currency amount`);
   - a foot line above a hairline: the verdict (the value, 18 px, weight 600, e.g. `false`) on the left, and
     `conf 0.00 · needs you` (amber square + amber text) or the decided state on the right.

   When the schema cannot be loaded, the question line is left out and the field name stays.
3. **Passage half.** From top to bottom:
   - the page label, one of `p. <n>`, `No page` (grounded, no page) or `No grounded page`, without today's
     `PASSAGE ·` prefix, and a `Show in source` link button on the right. It opens that passage in the side
     source panel (today's passage-card click). `Show in source` is disabled when the value has no passage. The rest of the
     passage half is not clickable;
   - the quote in Source Serif 4;
   - a foot line with a status dot and the existing passage line (green dot when the quote was found, red dot
     and red text when it was not).
4. **Selection.** The selected card gets a 2 px accent outline around the **whole card**, value and passage
   together, plus `aria-current="true"` on the row. The tinted passage half must not cover the outline. A
   row whose quote was not found has a 1 px `--low-fill` border when not selected.
5. **Column split.** The middle strip of every card is a `button` with accessible name
   `Resize value and passage columns`. Dragging it moves the split between the two halves for all cards at
   once. The split is the value half's share, in %, of (row width − 20 px). `ArrowLeft` / `ArrowRight` move
   it by 2. It stays between 30 and 70. It is stored in `localStorage` `arp.argus.split` (default 46). A
   column header row above the cards (`Value · <n> · <m> need you` on the left, `Passage in the source` on the
   right) follows the split. It replaces `p.argus-detail-summary` and the `COMPANY` row of `FieldFlow`. `<n>`
   is the number of values of this company, `<m>` those with an open item. The company name then shows only
   in the breadcrumb.
6. **Source panel width.** While the source panel sits beside the cards (viewport wider than 1100 px, where
   `argusReview.css` already moves it below), a `button` with accessible name `Resize source panel` sits
   between them. Dragging moves the panel width between 320 and 820 px. `ArrowLeft` widens and
   `ArrowRight` narrows it by 20 px. The width is stored in `arp.argus.panelW` (default 460).
7. **Zoom.** The source panel's header gets a group `Zoom` with:
   - `Zoom out` (`−`);
   - the level as text (`100%`);
   - `Zoom in` (`+`);
   - a `Fit width` button that resets to 100 %.

   Steps are 25 %, from 75 % to 300 %. At 75 % `Zoom out` is disabled, at 300 % `Zoom in` is disabled.
   Zooming scales the page image and the text excerpt inside the panel; the iframe view (`FileFrame`) hides
   the `Zoom` group. The panel keeps its size and scrolls in both directions. Zoom and the panel resize appear
   only on Argus Detail, not where `SourcePanel` is reused (`SourceSplit`, `ArgusDocuments`).
8. **No hint clutter.** Decision buttons read `Approve`, `Edit`, `Reject` (and the existing special labels)
   with no key letters, check marks or `kbd` hints. The line
   `J / K next · A approve · E edit · R reject (then Submit) · Esc closes the panel` is removed, and so are the
   `data-key` attributes and the `::after { content: attr(data-key) }` rule in `styles/argusReview.css` that
   draw the letters. The keyboard shortcuts themselves keep working.
9. **Below 900 px** the cards stack value above passage and the resize strips are hidden. The source panel
   keeps its current narrow-screen behaviour.

## Out of scope

- Following the OS colour scheme automatically.
- Light versions of exported reports and PDFs.
- Pages that render user-supplied HTML in a frame (`agent-miniapp`, `board-frame`) keep their own scheme.

## Acceptance

Rows marked "routed" drive the built page with the network answered by the test, as in `argus-target-state`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | empty `localStorage` | `#/home` loads | `document.documentElement.dataset.theme` is `dark`; a button named `Switch to light theme` is in the top bar | holdout |
| AC-2 | AC-1 | that button is clicked | `dataset.theme` is `light`, `localStorage["arp.theme"]` is `light`, the button's name is `Switch to dark theme`, and `getComputedStyle(document.body).backgroundColor` is `rgb(245, 247, 250)` | holdout |
| AC-3 | `localStorage["arp.theme"]="light"` | `#/home` reloads | `dataset.theme` is `light` when `document.readyState` first becomes `interactive` (a `readystatechange` listener added with `addInitScript`; this fires before module scripts run) | holdout |
| AC-3b | AC-3 | the page has loaded | the body background is `rgb(245, 247, 250)` | holdout |
| AC-4 | dark theme | `#/home` loads | the body background is `rgb(9, 13, 18)` (`--bg` unchanged) | holdout |
| AC-5 | light theme, Home with a workspace waiting on a person | the page loads | the workspace cards still show their `svg.ws-drawing`; the waiting card's status part fills with the amber gradient; card tops, title tops and "Waiting on you" lines of one row share a y within 1 px | evaluator |
| AC-6 | light theme, the `e2e_stack.sh` seed | Home, R&D Lab, StewardIQ, Data Hub are opened | axe `color-contrast` reports 0 violations on each page | holdout |
| AC-6b | light theme, Argus Results and Argus Detail routed as in AC-8 with one open item | both pages are opened | axe `color-contrast` reports 0 violations on each page | holdout |
| AC-7 | light theme | the same six pages are screenshot | they match the E mock's look: white cards with soft edges on `#F5F7FA`, indigo controls, amber only on "needs you" items; no dark panel left over | evaluator |
| AC-8 | routed Argus Detail with 3 values of one company, the 2nd selected; routed `GET /api/extraction/schemas/<id>` answers schema `name` `Transition plan assessment` and the 3 fields with `description` and `data_type` `boolean` | the page loads | 3 `li.field-flow-row` cards; each holds its `<field_id>`, its description text, `Transition plan assessment · Boolean`, the value, and its passage text; the 2nd row has `aria-current="true"` | holdout |
| AC-8b | AC-8 | the page loads | the column header reads `Value · 3 · <m> need you` with `<m>` the routed open items, and `Passage in the source` | holdout |
| AC-8c | AC-8 | row 3's value half (button named by its field name) is clicked | `location.hash` is row 3's detail href `#/argus/<flow>/5/<row 3 key>` | holdout |
| AC-9 | AC-8 | the selected row is measured | `li.field-flow-row[aria-current="true"]` has computed `outline-width` `2px` and `outline-style` `solid`, and its bounding box contains both halves | holdout |
| AC-10 | AC-8, viewport 1600×1000 | the `Resize value and passage columns` button of row 1 gets `ArrowRight` 3 times | in every row the value half's width grows by 6 % (±1 %) of (row width − 20 px); `localStorage["arp.argus.split"]` is `52` | holdout |
| AC-11 | AC-10 | `ArrowLeft` is pressed 20 times | the split stops at 30 | holdout |
| AC-12 | AC-8 at 1600×1000 with the source panel open | `Resize source panel` gets `ArrowLeft` 5 times | the panel is 560 px wide (from 460); after `ArrowRight` 20 times it is 320 px | holdout |
| AC-13 | AC-8, source panel open on a page image | `Zoom in` is clicked twice, then `Zoom out` once | the level reads `125%`; the panel's outer size is unchanged | holdout |
| AC-13b | AC-13 | `Fit width` is clicked, then `Zoom out` once | the level reads `75%` and `Zoom out` is disabled | holdout |
| AC-14 | an open review item on Argus Detail | the page loads | no button in `.review-dock` has a `data-key` attribute; `getComputedStyle(btn, '::after').content` is `none` for each decision button; no element contains `J / K next` | holdout |
| AC-15 | AC-14 | `j` is pressed | `location.hash` is `#/argus/<flow>/5/<next item key>` (the next row in the results order) | holdout |
| AC-20 | AC-14, routed decision endpoint | `Approve` is clicked | exactly one `POST /api/review/runs/<run_id>/items/<item_key>/decision` with body field `decision` `approve`, as on `main` | holdout |
| AC-16 | light theme, a value whose quote was not found | the page loads | its passage foot contains `quote not found` and its dot's computed `background-color` is `rgb(242, 53, 43)` | holdout |
| AC-16b | AC-16, that row not selected | the page loads | the row has a 1px border of `rgb(242, 53, 43)` | holdout |
| AC-19 | light theme, `#/home` | the page loads | `header.start-topbar` computed `backdrop-filter` contains `blur(20px)`; `.start-topbar-lockup` computed `color` is `rgb(26, 31, 44)` and its dot fills `rgb(232, 145, 74)` | holdout |
| AC-17 | viewport 390×844, Argus Detail | the page loads | each card shows value above passage, no resize button is visible, no horizontal page scroll | holdout |
| AC-18 | light theme, Argus Detail at 1600×1040 | screenshot | layout matches the board `E final · Argus Detail (interaktiv)`: one card per pair, the whole card framed when selected, tinted passage half, amber source highlight | evaluator |

Supersedes two assertions in `frontend/tests/ArgusDetailPage.test.tsx`: the two `Passage for …` buttons
(lines 48–49), replaced by `Show in source` (disabled without a passage), and `data-key` `A` (line 119),
replaced by AC-14. The implementer changes exactly these and lists them in the PR.

Must not change: dark theme look (AC-4); Argus keyboard shortcuts (AC-15); the Detail page's data and decision
flow (approve/edit/reject still post the same requests, covered by the existing tests).
