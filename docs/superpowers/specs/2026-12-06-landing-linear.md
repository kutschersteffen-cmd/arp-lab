# Landing page in the Linear layout (Schneeweiß + Marine)

Status: Approved. The owner approved the landing proposal on 2026-12-06 at 12:47 Berlin ("Freigeben und bauen"). This spec is self-approved under the owner's standing rule of 2026-11-28 (threads approve specs once all spec-critic findings are resolved), after six critic passes.
Slug: `landing-linear`
Risk: `risk:normal` (frontend only, no API or schema change)
Size: `S`, one slice, one PR

## Summary

The landing page (`frontend/src/pages/Landing.tsx`, route `#/welcome`, also the empty hash) moves to the new
app look that the owner chose on 2026-12-05/06: the Linear layout, the light palette **Schneeweiß** and the
dark palette **Marine**. It is the first screen built in that look. The other screens follow in later specs.

The reference is the canvas "Argus Mockups · Linear" (https://claude.ai/artifact/9FhHf1sJZaTQV6svThJdDx), page
"Ganze App", boards `0 Landing · Schneeweiß` (file `L-Landing.dc.html`) and `0 Landing · Marine`
(`M-Landing.dc.html`). Copies are in `assets/landing-linear/`: the two board files and screenshots of them (scaled down to fit), `board-schneeweiss.png` and
`board-marine.png`. In those renders the Orb's area is empty because
the renderer had no WebGL; `orb-schneeweiss.png` and `orb-marine.png` show the Orb itself. The mock is the reference for spacing and layout. Where this text and the mock differ,
this text wins. The mock's caption under the Orb ("LIVE · CLICK THE ORB …") is a note for the owner, not
page content, and is not built.

Theme mapping: the app's existing theme switch stays as it is (`data-theme` on `<html>`, `localStorage`
`arp.theme`, default dark, `public/theme-init.js`). Dark shows **Marine**, light shows **Schneeweiß**. The
landing page has no toggle; it follows the stored choice.

## What changes

1. **Tokens.** `frontend/src/index.css` gets the 28 `--arp-*` tokens below. The Marine values go into the
   `:root` block. The Schneeweiß values go into the `:root[data-theme="light"]` block. No existing token
   line changes. Only the landing page uses the new tokens in this spec.

   | Token | Marine (`:root`) | Schneeweiß (`:root[data-theme="light"]`) |
   |---|---|---|
   | `--arp-ground` | `#0B0E14` | `#FFFFFF` |
   | `--arp-rail` | `#11151D` | `#F2F2F4` |
   | `--arp-wash` | `#07090D` | `#F6F6F8` |
   | `--arp-band` | `#131824` | `#F7FAFC` |
   | `--arp-hover` | `#171D2A` | `#F1F6FA` |
   | `--arp-sel` | `#1C2A46` | `#E4EEFB` |
   | `--arp-line` | `#222A38` | `#D5DFE6` |
   | `--arp-ink` | `#EAF1F7` | `#071426` |
   | `--arp-ink2` | `#A8B0BD` | `#455B6E` |
   | `--arp-ink3` | `#8B94A7` | `#5B6F81` |
   | `--arp-btn` | `#A9D8E2` | `#071426` |
   | `--arp-onBtn` | `#071426` | `#FFFFFF` |
   | `--arp-ghost` | `#131824` | `#FFFFFF` |
   | `--arp-ghostEdge` | `#323C50` | `#C1D1DE` |
   | `--arp-card` | `#131824` | `#F7FAFC` |
   | `--arp-cardEdge` | `#2A3345` | `#C1D1DE` |
   | `--arp-teal` | `#73C4CA` | `#1C5E63` |
   | `--arp-fill` | `#73C4CA` | `#226B70` |
   | `--arp-amber` | `#F0A06E` | `#A65A1C` |
   | `--arp-amberDot` | `#EC844A` | `#D2731F` |
   | `--arp-red` | `#F06A7D` | `#C8281E` |
   | `--arp-green` | `#6FD08C` | `#1B7F31` |
   | `--arp-run` | `#B3A1EC` | `#6B55C2` |
   | `--arp-navy` | `#A9C3EE` | `#1F3A8A` |
   | `--arp-segEdge` | `#465266` | `#B5C6D4` |
   | `--arp-segLine` | `#606E87` | `#7D8FA1` |
   | `--arp-chip` | `#1C2A46` | `#EDF4F9` |
   | `--arp-shadow` | `0 1px 2px rgba(0,0,0,.35), 0 6px 18px rgba(0,0,0,.28)` | `0 1px 2px rgba(7,20,38,.05), 0 4px 14px rgba(7,20,38,.06)` |

2. **Page ground and grid.** `.landing` has `background: var(--arp-ground)` and `color: var(--arp-ink)`. There
   is no stage box behind the Orb: the Orb sits straight on the ground. At widths of 701 px and more,
   the bar's content, the main area and the footer's content start 40 px from the left page edge and end 40 px
   from the right (today 32 px). The bar's bottom hairline and the footer's top hairline start 40 px from the
   left edge and end 40 px from the right edge of the window. Above 860 px,
   `.landing-main` is a grid of `minmax(0, 1fr) minmax(0, 560px)` with a 56 px gap: copy left, Orb right. At
   1440 × 960 the Orb's box is 560 px wide. The copy column is centred vertically in the main area. In it, from
   top to bottom: the pill, the `h1`, the line, the buttons and the workspace row. The gaps are 22 px between pill,
   `h1` and line, 28 px above the buttons and 40 px above the workspace row.

3. **Top bar.** It is 64 px high. Its bottom border is a 1 px `var(--arp-line)` hairline, inset 40 px from both
   page edges at widths of 701 px and more (item 2). On the left is the ARP lockup (the existing SVG,
   `role="img" aria-label="ARP"`, 24 px high, ink `var(--arp-ink)`, apex `var(--brand-apex)`), then
   "Agentic Research Platform" in `var(--arp-ink3)`, 14 px. On the right is "Signed in as <name>" in
   Geist Mono 13 px, `var(--arp-ink3)`. `<name>` is `useMe()`'s `name`, trimmed. The text is absent while
   the name is unknown, empty or `dev`.

4. **Status pill.** Above the `h1` is a pill, `<p class="landing-pill">`: 26 px high, `line-height: 1`, a 1 px `var(--arp-ghostEdge)`
   border, radius 999 px, 13 px text in `var(--arp-ink2)`. It starts with a 7 px square in `var(--arp-run)`, an
   empty `<i aria-hidden="true">`, so the pill's `textContent` is the text alone.
   Its text comes from a new pure function `pillText(running, waiting)` in `frontend/src/lib/landing.ts`:

   - `running` is the number of runs from `useRuns()` whose status is `running` or `pending` (the same count
     as `workingSentence`). It is `null` while `runs` is `null`. After a later poll fails, the last known count
     stays.
   - `waiting` is `useWaitingTotal()` (from `api.getWaiting().total`), or `null` while unknown or on error.
   - The function returns `null` when both are `null`. Then the pill is not rendered.
   - Otherwise it joins the known parts with ` · `:
     - The running part reads `No agents at work`, `1 agent at work` or `<n> agents at work`.
     - The waiting part reads `Nothing needs you`, `1 item needs you` or `<n> items need you`.

   `useWaitingTotal` (today a private function in `ProcessHub.tsx`) and `useRuns` move to
   `frontend/src/lib/hubData.ts`. `ProcessHub.tsx`, `AppTopbar.tsx` and `DesignStrategy.tsx` import them from
   there, and `ProcessHub.tsx` does not re-export them. `frontend/tests/ThemesSlice4.test.tsx` moves its
   `useRuns` mock to `vi.mock("../src/lib/hubData", …)`; `ProcessFlow`, `useActivity` and `useHouseFlow` stay
   mocked from `ProcessHub`. That is a path change, not a weakened test, and the PR lists it. Their behaviour does not change.
   `Landing.tsx` does not import `ProcessHub.tsx`.

5. **Headline and line.** The `h1` keeps its text "Company research and stewardship at scale.". It uses
   `var(--font-display)` (Geist), weight 600, `letter-spacing: -0.03em` and `line-height: 1.02`, with
   `max-width: 13ch`. The font size is `clamp(40px, 4.45vw, 64px)`, which is 64 px at a 1440 px wide window.
   The pixel font is no longer used on this page. The line "Leveraging expert judgement through Agents."
   stays: 19 px, `line-height: 1.5`, `var(--arp-ink2)`, `max-width: 40ch`.

6. **Buttons.** There are two links in a row, 12 px apart, each 44 px high with radius 6 px.
   - **"Open ARP →":** `href="#/home"`, background `var(--arp-btn)`, text `var(--arp-onBtn)`, 15 px,
     weight 500. While it is hovered or focused, the Orb speaks, as today.
   - **"Needs you":** `href="#/review"`, transparent, 1 px `var(--arp-ghostEdge)` border, text
     `var(--arp-ink)`. When `waiting` is a whole number above 0, the link is `Needs you <span>N</span>`: one space,
     then the count in Geist Mono 13 px, `var(--arp-amber)`. Its normalised text (`textContent` with runs of
     whitespace collapsed to one space, then trimmed) is `Needs you 267`. Otherwise the link's normalised text is
     exactly `Needs you`.

7. **Workspace row.** Under the buttons is a wrapping row of five links, 8 px vertical and 22 px horizontal
   gap, 14 px text in `var(--arp-ink2)`. In order:

   | Label | Link |
   |---|---|
   | Argus | `#/argus` |
   | R&D Lab | `#/rdLab` |
   | StewardIQ | `#/stewardiq` |
   | Transition Intel | `#/transitionIntel` |
   | Data Hub | `#/dataHub` |

   Each label follows a 16 × 16 px `aria-hidden` SVG. The SVG takes its paths from
   `assets/landing-linear/workspace-icons.json` (keys: `argus` → Argus, `rdlab` → R&D Lab, `stewardiq` →
   StewardIQ, `transition` → Transition Intel, `datahub` → Data Hub; each has an `outline` and a `hot` path),
   with `viewBox="0 0 16 16"`. The ten path strings are copied into a new file,
   `frontend/src/lib/workspaceIcons.ts`; the frontend imports nothing from `docs/`. The outline path is drawn with a
   1.4 px stroke in `var(--arp-ink3)` and no fill. The status piece (`hot`) is drawn with a 1.6 px stroke and
   fill in `var(--arp-amberDot)`.

8. **The Orb on the ground.** The landing page's Orb (`<Orb place="landing" intro label speaking=…>`) keeps
   its scene, motion, intro, speaking, click-to-transform, quality rules, still fallback and data attributes.
   Only the last post-processing pass changes, and only for `place="landing"`:
   - **The pass runs at every quality.** At `high` and `medium` it is the existing final pass. At `low`, which
     today renders without post-processing, the landing Orb renders RenderPass → final pass (no bloom, and no
     change to the pixel ratio `low` uses). At `low` `uGainAll` stays 1.35 and the net stays hidden, as today.
     So the compositing below also applies at `low`.
   - **What `c` is.** At every quality the final pass is `FINAL_FRAG` unchanged up to and including the
     vignette line (`c *= 1.0 - smoothstep(0.47, 0.5, …)`). `c` is its result at that point. The compositing
     below replaces only the last line, `gl_FragColor = vec4(c, 1.0)`.
   - **No CSS blending on the landing canvas.** One new rule,
     `.landing .orb > canvas, :root[data-theme="light"] .landing .orb > canvas { filter: none; mix-blend-mode: normal; opacity: 1; }`,
     gives the landing canvas no filter, no blend and full opacity in both themes. The existing rules stay
     unchanged. The rules `.orb > canvas { mix-blend-mode: lighten }`
     and `:root[data-theme="light"] .orb > canvas { filter: invert(1) … }` no longer reach it. The still picture
     (`.orb > img`) keeps those rules, so the still fallback looks as it does on `main` in each theme.
   - **The ground colour.** At mount, the Orb reads `--arp-ground` from `getComputedStyle(document.documentElement)`
     and passes it to the scene as raw 0–1 RGB components, not sRGB-decoded.
   - **Dark theme (Marine).** The pass screens the Orb onto the ground:
     `out = 1 − (1 − c) · (1 − ground)`. The box edge, where `c` is 0, equals the ground.
   - **Light theme (Schneeweiß).** Let `a = clamp(max(c.r, c.g, c.b), 0, 1)`. The pass then computes
     `out = mix(ground, (c / a) · 0.62, smoothstep(0.04, 0.55, a))`, with `out = ground` where `a` is 0.001
     or less.
   - **Glow in light.** A new pure function `orbGlow(light: boolean)` in `frontend/src/lib/orbMotion.ts`
     returns `{ gain: 1, radius: 0.62, sprite: 3.2 }` for dark and `{ gain: 0.65, radius: 0.5, sprite: 2.5 }`
     for light. Each frame, the scene multiplies the whole bloom strength
     (`0.62 + punch·0.55 + voice·0.1`) and the whole glow sprite opacity (`0.06 + beat·0.015 + punch·0.14 + voice·0.04`)
     by `gain`, and uses
     `radius` as the bloom radius and `sprite` as the glow sprite's scale. Dark keeps today's values.
   - **Theme switch.** The theme is read once, when the Orb mounts. The landing page cannot switch the theme.
   - **Other places.** The Orb on other pages is unchanged.

   The canvas's own copy of the scene, `assets/landing-linear/orbScene.mock.ts.txt` (uniforms `uLight`, `uInk`,
   `uBg`, factor `GLOW`), shows one way to do it. `orb-schneeweiss.png` and `orb-marine.png` show the target
   look. The Orb's box is still the largest square that fits its column, at most 600 px.

9. **Promises.** The footer keeps the three promise titles and lines word for word. Above it is a 1 px
   `var(--arp-line)` hairline, inset 40 px at widths of 701 px and more. The footer is three equal columns,
   40 px apart, padded 22 px on top and 30 px at the bottom. Each column has three lines:
   - a label line, `01 · Plan`, `02 · Cite` or `03 · Approve`, in Geist Mono 13 px, `var(--arp-teal)`;
   - the title, 15 px, weight 600;
   - the line, 14 px, `var(--arp-ink2)`, `line-height: 1.5`.

   The 6 px squares before the titles are gone.

10. **Focus.** Every link on the page shows a `2px solid var(--arp-navy)` outline with a 2 px offset when it
    has keyboard focus (`:focus-visible`).

11. **Narrow screens.** The existing breakpoints stay:
    - Up to 860 px, the layout is one column with the Orb above the copy.
    - Up to 700 px, the footer is one column with 22 px between the promises (the existing rule), and the page scrolls, and the bar, main and footer use the existing `var(--s-4)` side padding.
      There the hairlines run the full width.
    - The workspace row wraps, and the page never scrolls sideways.

12. **No colour literals.** `Landing.tsx` and every `.landing*` rule in `index.css` stay free of hex, `rgb(`
    and `oklch(` literals: only the token blocks hold values. The Orb's ground colour comes from the token, not
    a literal in `Orb.tsx`.

13. **DESIGN.md.** `DESIGN.md` is not changed in this spec. Its sentences on the pixel-font landing headline
    and the landing caption go stale; the later spec that moves the whole app to Schneeweiß and Marine amends
    them, together with `frontend/tests/expressiveOrb.test.ts` (AC-30).

## Supersedes

- `landing-brand-refresh` AC-16. The 6 px promise squares are gone. Its unit test `ac16_promise_squares` in
  `frontend/tests/landing.test.ts` is retired in the build PR and listed there, with the `tests-weakened-ok`
  label.
- `expressive-ui-orb` rows (AC-1 to AC-5 were already contradicted by `light-theme-e` and are not run here):
  - AC-6 and AC-7: the landing page no longer loads the Geist Pixel Square font.
  - AC-8: the `h1` is no longer in the pixel font.
  - AC-68: the "Agents at work" caption is replaced by the status pill, which can be absent.
  - AC-72: the visual comparison with the gold, pixel-type mock is replaced by AC-20 below.

  Their holdout tests are retired in the holdout PR for this spec.

## Acceptance

"Pinned low" and "pinned high" mean `localStorage["arp.orb"] = "low"` or `"high"` is set before the app loads, as in
`expressive-ui-orb`. "Normalised text" means `textContent` with runs of whitespace collapsed to one space, then
trimmed.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | `frontend/src/index.css` | Read the first `:root {` block | It contains each of the 28 `--arp-*` declarations in the Marine column of the table in "What changes" item 1, with exactly those values (hex compared case-insensitively) | holdout |
| AC-2 | `frontend/src/index.css` | Read the `:root[data-theme="light"] {` block | It contains each of the 28 `--arp-*` declarations in the Schneeweiß column, with exactly those values (hex compared case-insensitively) | holdout |
| AC-3 | `pillText` from `frontend/src/lib/landing.ts` | Called with `(2, 267)`, `(1, 1)`, `(0, 5)`, `(3, 0)`, `(null, 267)`, `(2, null)`, `(null, null)` | Returns, in order: `"2 agents at work · 267 items need you"`, `"1 agent at work · 1 item needs you"`, `"No agents at work · 5 items need you"`, `"3 agents at work · Nothing needs you"`, `"267 items need you"`, `"2 agents at work"`, `null` | holdout |
| AC-4 | e2e stack, demo data, 1440 × 960, dark (no stored theme) | Open `#/welcome`; wait until a fetch of the waiting total has answered | The computed `background-color` of `.landing` is `rgb(11, 14, 20)`, and that of the `h1` color is `rgb(234, 241, 247)` | holdout |
| AC-5 | The same, `localStorage["arp.theme"] = "light"` before load | Open `#/welcome` | The computed `background-color` of `.landing` is `rgb(255, 255, 255)`, and the `h1` color is `rgb(7, 20, 38)` | holdout |
| AC-6 | e2e stack, 1440 × 960 | Open `#/welcome` | The `h1` reads "Company research and stewardship at scale.", the first family in its computed `font-family`, with quotes removed, is exactly `Geist`, its `font-size` is `64px` and its `font-weight` is `600` | holdout |
| AC-7 | e2e stack | Open `#/welcome` | The page shows a link "Open ARP" with `href="#/home"` and a link whose text starts with "Needs you" with `href="#/review"` | holdout |
| AC-8 | e2e stack | Open `#/welcome` | The page has exactly five links whose `href` is one of `#/argus`, `#/rdLab`, `#/stewardiq`, `#/transitionIntel`, `#/dataHub`, in that order. Their texts are "Argus", "R&D Lab", "StewardIQ", "Transition Intel" and "Data Hub", and each holds one `svg[aria-hidden="true"]` | holdout |
| AC-9 | e2e stack, 1440 × 960 | Open `#/welcome` | The `header` is 64 px high (bounding box height 64 ± 0.5) and contains "Agentic Research Platform" and an `svg[role="img"][aria-label="ARP"]` | holdout |
| AC-10 | e2e stack, `localStorage["arp.token"] = "t_analyst1"` before load (`config/users.e2e.json`, name `analyst1`) | Open `#/welcome` | The header's text contains "Signed in as analyst1" | holdout |
| AC-10b | e2e stack, no stored token (dev sign-in, name `dev`) | Open `#/welcome` | The header's text contains no "Signed in as" | holdout |
| AC-11 | e2e stack, 1440 × 960 | Open `#/welcome` | The footer holds three columns whose first lines read `01 · Plan`, `02 · Cite`, `03 · Approve`; their titles read "The LLM plans, code computes", "Every citation re-verified", "Nothing flagged ships" with the lines unchanged from `main` | holdout |
| AC-12 | `index.css`, `Landing.tsx` and `Orb.tsx` | Read | No `.landing*` rule, no attribute or `style` in `Landing.tsx` (SVG `fill` and `stroke` included), and no line of `Orb.tsx` contains a hex, `rgb(` or `oklch(` colour literal | holdout |
| AC-12b | `index.css` and `Landing.tsx` | Read | `Landing.tsx` and the `.landing*` rules contain no `--hi`, `--hi-ink` or `--await-edge` | holdout |
| AC-12c | `orbGlow` from `frontend/src/lib/orbMotion.ts` | Called with `false`, then `true` | Returns `{ gain: 1, radius: 0.62, sprite: 3.2 }`, then `{ gain: 0.65, radius: 0.5, sprite: 2.5 }` | holdout |
| AC-12d | e2e stack, pinned low, light, then dark | Open `#/welcome`, wait for `data-orb-mode="live"` | The computed `filter` of `.landing .orb > canvas` is `none`, its `mix-blend-mode` is `normal` and its `opacity` is `1` | holdout |
| AC-13 | pinned low, 1440 × 960, dark | Open `#/welcome`, wait until `data-orb-phase` is `idle`, take a screenshot | The pixel 4 px inside the top-left corner of the Orb's box is within 3 per channel of `rgb(11, 14, 20)` | evaluator |
| AC-14 | pinned low, 1440 × 960, light | The same | That pixel is within 3 per channel of `rgb(255, 255, 255)` | evaluator |
| AC-14b | The same | The same | Inside the circle of radius 0.3 × box width around the box centre at least 2 % of the pixels differ from white by 60 or more in some channel | evaluator |
| AC-14c | e2e stack, 1440 × 960 | Open `#/welcome` | The Orb's bounding box is 560 ± 1 px wide and lies right of the `h1` | holdout |
| AC-15 | pinned high, light and dark | Open `#/welcome`, wait for `idle`, compare with `assets/landing-linear/orb-schneeweiss.png` and `orb-marine.png` | The Orb reads as the same object in the same colours as the reference for that theme: no dark disc or box behind it in light, no visible box edge in dark, and in light the glow is visibly softer than in dark | evaluator |
| AC-16 | e2e stack, keyboard | Tab through the page | Each link ("Open ARP", "Needs you", the five workspace links) shows a 2 px solid outline in `var(--arp-navy)` (`rgb(169, 195, 238)` dark, `rgb(31, 58, 138)` light) with a 2 px offset | evaluator |
| AC-17 | e2e stack, 1440 × 960 | Open `#/welcome`, wait until `GET /api/runs` and `GET /api/waiting` have answered | `.landing-pill`'s `textContent`, trimmed, equals `pillText(R, W)` (AC-3), where R is the number of entries in the `runs` array of the `GET /api/runs` answer whose `status` is `running` or `pending`, and W is the `total` of `GET /api/waiting` | holdout |
| AC-17b | e2e stack, the browser answers `GET /api/waiting` with 500 (Playwright route) | Open `#/welcome`, wait until `GET /api/runs` has answered | `.landing-pill`'s `textContent`, trimmed, equals `pillText(R, null)`, and the "Needs you" link's normalised text is exactly `Needs you` | holdout |
| AC-17c | e2e stack, the browser passes the real `GET /api/waiting` answer through with only its `total` set to 267 (Playwright route) | Open `#/welcome` | The "Needs you" link's normalised text is exactly `Needs you 267`, and the count's computed `color` is `rgb(240, 160, 110)` in dark and `rgb(166, 90, 28)` in light | holdout |
| AC-18 | Regression | `npm test` runs `frontend/tests/landing.test.ts` | `r5_ac1`, `r5_ac2`, `phones_can_scroll_the_landing_page`, `ac3_lockup_svg`, `ac14_copy`, `ac4_brand_apex`, `ac5_orb_token`, `ac6_no_signal_on_landing`, `ac6_no_signal_in_landing_tsx`, `ac7_no_colour_literals_in_landing_css` and `ac7_no_colour_literals_in_landing_tsx` pass unchanged | unit |
| AC-17d | e2e stack, the browser answers both `GET /api/runs` and `GET /api/waiting` with 500 (Playwright route) | Open `#/welcome`, wait for both answers | No `.landing-pill` element exists, and the "Needs you" link's normalised text is exactly `Needs you` | holdout |
| AC-17e | e2e stack; the browser lets the first `GET /api/runs` through and answers every later one with 500 (Playwright route) | Open `#/welcome`, wait up to 20 s for the second `GET /api/runs` (answered 500), then 1 s more | `.landing-pill`'s normalised text equals `pillText(R1, W)`, where R1 is the running or pending count of the first answer and W is the `total` of `GET /api/waiting` | holdout |
| AC-19 | Regression | CI runs these `expressive-ui-orb` holdout rows: AC-9, AC-10, AC-12, AC-13, AC-20 to AC-25, AC-31, AC-61, AC-63, AC-66, AC-67, AC-69 to AC-71, AC-83, AC-84, AC-89 | Each passes | holdout |
| AC-20 | 1440 × 960, light and dark | Open `#/welcome`, read computed styles, compare with `board-schneeweiss.png`, `board-marine.png` | Every px value and token named in items 2 to 9 matches the computed style of its element (±0.5 px; tokens as the computed colour of that theme's value), and the page reads like the board of its theme | evaluator |
| AC-20b | 390 × 844, light and dark | Open `#/welcome` | The Orb is above the `h1`, the footer is one column, and `document.documentElement.scrollWidth` is at most 390 | holdout |
| AC-24 | Regression, pinned low, `#/home` | Open it in dark, then in light, wait for `data-orb-mode="live"` | In dark the `.orb > canvas` computed `mix-blend-mode` is `lighten`; in light its `filter` is `invert(1) hue-rotate(180deg)`, `mix-blend-mode` is `multiply` and `opacity` is `0.8` | holdout |
| AC-25 | Regression, pinned low and pinned high, `#/home`, dark and light | Compare the Orb with `main` | It looks as on `main` (no change from the landing compositing or glow) | evaluator |
| AC-21 | Regression, the PR's diff | Read `git diff origin/main -- frontend/src/index.css` | No line is removed or changed outside the landing section (from the comment `/* The landing page` to the end of the landing `prefers-reduced-motion` block); the only lines added outside that section are blank lines, comment lines, the 56 `--arp-*` declarations and the lines of the rule `.landing .orb > canvas, :root[data-theme="light"] .landing .orb > canvas` | evaluator |
| AC-22 | e2e stack, 1440 × 960 | Open `#/welcome`, take a screenshot | The bar's bottom hairline and the footer's top hairline are each a 1 px line in `--arp-line` that starts at x = 40 ± 1 and ends at x = 1400 ± 1; at x = 20 on those rows the pixel is the ground colour | evaluator |
| AC-23 | `Landing.tsx`, `ProcessHub.tsx`, `lib/hubData.ts` | Read | `Landing.tsx` has no import from `./ProcessHub`; `lib/hubData.ts` exports `useRuns` and `useWaitingTotal`; `ProcessHub.tsx` exports neither | unit |

Must not change: the routes `#/welcome` and empty hash (AC-18), the Orb's behaviour and data attributes
(AC-19), the landing copy (AC-11, AC-18), every other page's look (AC-21).
