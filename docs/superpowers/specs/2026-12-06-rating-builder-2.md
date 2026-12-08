# Rating Builder 2: pillars, rules and overrides on a visual Boards builder

Status: Approved by the owner on 2026-12-06 16:09 Berlin ("gut") after three spec-critic passes (last one clean).
Slug: `rating-builder-2`
Risk: `risk:normal` for every slice (no migration: definitions stay in `scorecards`, overrides in `app_documents`).
Size: L as a feature, delivered as five slices of size S or M (see `## Slices`).
Depends on: spec `rating-builder` (PR #252) and its slice 1, the `/api/ratings` API (PR #254), both merged on 2026-12-06.
Basis:
- The owner's research ask of 2026-12-02 ("aus 100 Inputfaktoren ein einziges Verdict mit 7 Ausprägungen") and the
  doc "Wie Ratings entstehen" https://claude.ai/artifact/8hnVkF923VjwDhxSWjCiyQ.
- The user journeys doc "Rating Builder: Nutzerwege" https://claude.ai/artifact/TLjDkdXYED7CD4mKJ61UQX.
- Prototype round 1 https://claude.ai/artifact/4n3spF5mC8h66RPQVL4cJR (verdict, approve and use screens).
- Prototype round 2 https://claude.ai/artifact/Rpa4kKsw9SpcekQkREwHsU; the owner picked variant 1, **Boards**, on
  2026-12-06 14:07 Berlin, after asking for "a more interactive, more drag and drop / visual style workbench and rule
  builder" on 2026-12-02 23:27 Berlin.

## Decisions taken as defaults (the owner can change each one)

1. **Peer group for ranking** is every company the rating covers. "Same sector" waits until Argus companies carry a
   sourced sector.
2. **Deductions** (minus points per controversy) are left out: no Argus field holds sourced controversy data yet.
   Caps and notches cover the "if X then at most / down" rules.
3. **Buffer bands** (a company keeps its band until it is clearly past a boundary) are left out: they need the
   previous ratified result per company, which no version stores yet.
4. **Return to analyst with a comment** is left out of the approve screen; the approver ratifies or leaves the draft.
5. Overrides belong to one version and are not copied into the next version.

## Why

Slice 1 of `rating-builder` gives one level of groups with weighted sums. Real ratings (MSCI, Sustainalytics, S&P,
TPI) combine many factors over several levels, mix sums with "weakest link" and staircase logic, rank companies
against peers, and apply rules after the score ("no net-zero target, at most BB"). Analysts also need to see why a
company got its letter and to override it with a reason that a second person approves. The owner wants all of this
built by dragging, not by filling forms.

## What the user can do afterwards

1. **Build** (`#/argus/ratings/{id}/v/{v}`): drag Argus fields from a palette onto theme cards inside pillar columns,
   move metric cards between themes, drag weight dividers, drag thresholds on a strip of company dots, drop rule
   blocks into a rules lane and a field into a rule's "if" slot, drag band boundaries. A live result column shows the
   letter per company and names the companies the last change moved. Ctrl+Z undoes.
2. **Understand a verdict** (`#/argus/ratings/{id}/v/{v}/company/{issuer_ref}`): one sentence, a waterfall from
   pillars to score to rules to letter, the trace from each metric to its quote and page, peers, and "what if" inputs.
3. **Approve**: see which companies change letter against the latest ratified version, ratify, and approve or reject
   overrides.
4. **Override** a company's letter with a reason; it counts once an approver who is not the proposer approves it.
5. **Use**: the Company Ledger lists the company's letter in every ratified rating; CSV stays as in slice 1.

## What exists after `rating-builder` slice 1

- `arp/domains/transition/ratings.py` and router `/api/ratings`: fields list, preview, versioned create/edit/ratify,
  results and CSV over a slice-1 definition (`ScorecardDefinition`: `groups` of indicators, `rating_scale`, `gates`).
- `arp/domains/transition/scorecard/engine.py`: the pure engine and its rule functions (`yes_no`, `scale`, `enum`).
- `arp/db/json_document_repo.py`: JSON documents in `app_documents`.
- `frontend/src/pages/ArgusLedger.tsx`: the Company Ledger (`#/argus/ledger/{company_id}`).

## Goals

- G1. A rating has pillars, each with themes, each with metrics; every level has a weight and a way to combine.
- G2. Metrics score by threshold, yes/no, points per value, or rank among the covered companies.
- G3. Cap and notch rules act on the letter after the score, and every rule that acted is listed in the result.
- G4. An override changes a letter only with a reason and a second person's approval; the calculated letter stays
  visible.
- G5. Every build step works by dragging and has a keyboard path.
- G6. Every number in a verdict traces to a stored value with status and citation (as `rating-builder` G2).

## Non-goals

- Deductions, buffer bands, return-with-comment, sector peer groups (see defaults 1 to 4).
- Sending letters to StewardIQ or Ask ARP; metrics from R&D Lab or StewardIQ.
- Any change to the transition engine or to slice-1 format results.

## Anti-goals (must stay true)

- A slice-1 format definition (`groups`) is accepted and evaluated exactly as before (AC-60).
- Transition scorecards do not change (`rating-builder` AC-19, AC-20 keep passing).
- No new Alembic revision.
- No threshold, point or weight is invented for a numeric metric; the strip starts empty.

## Design

### Definition format 2 (slice 1)

A definition with the key `pillars` is format 2; one with `groups` is the slice-1 format. Format 2:

```json
{"pillars": [
   {"id": "P1", "name": "Ambition", "weight": 60, "combine": "weighted",
    "themes": [{"id": "T1", "name": "Targets", "weight": 100, "combine": "weighted",
                "metrics": [{"field_id": "f_pct", "weight": 2, "missing_policy": "reweight",
                             "rule": {"type": "scale", "bands": [{"op": ">=", "value": 50, "score": 3}]}}]}]}],
 "rules": [{"type": "cap", "field_id": "f_bool", "op": "=", "value": false, "at_most": "BB"},
           {"type": "notch", "field_id": "f_num", "op": "<", "value": 15, "bands": 1}],
 "rating_scale": "7_band", "provisional_below": 50}
```

- `combine` of a pillar: `weighted` or `weakest`; of a theme: `weighted`, `weakest` or `staircase`.
- Metric rules: `yes_no`, `scale`, `enum` as in slice 1, and `{"type": "rank", "better": "higher" | "lower"}`.
- `missing_policy`: `reweight` (default), `score_0`, `exclude`, with slice-1 meaning.
- `rules[]`: `cap` (`at_most` a letter of the scale) and `notch` (`bands` 1, 2 or 3). `op` is one of `=`, `<`, `<=`,
  `>`, `>=`; for a boolean or enum field only `=`. `field_id` is any field from `GET /api/ratings/fields`, metric or not.
- `rating_scale`: `7_band`, `5_band` or own bands, as in slice 1. `provisional_below`: whole number 0 to 100,
  default 50.
- Pillar, theme and metric weights are whole numbers.

**Storage.** A format-2 version is a `scorecards` row like a slice-1 rating: `groups_jsonb` holds the `pillars` list,
`conditional_functions_jsonb` holds `{"format": 2, "rules": [...], "provisional_below": n}`, `rating_scale_jsonb` as in
slice 1, `indicator_rules_jsonb` `{}`. `ratings.py` validates and rebuilds format 2 itself and does not pass it through
`parse_definition`; a row whose `conditional_functions_jsonb.format` is 2 is read back as format 2. `GET /api/ratings/{id}`
returns each format-2 version's `definition` with the keys `pillars`, `rules`, `rating_scale`, `provisional_below`.

**Preview** (`POST /api/ratings/preview`) and what-if are open to every signed-in user, `viewer` included (owner's
decision 2026-12-06): they compute and store nothing. Preview skips the pillar and theme weight-sum checks, as slice 1 does; all other
validation applies.

Validation (422 with these details):

- `pillar weights sum to <n>, must be 100`; `theme weights in pillar <id> sum to <n>, must be 100`.
- `field <id> is used more than once` (across all metrics).
- `letter <x> is not on this rating's scale` (cap `at_most`, override letter).
- `rule <i>: only "=" works for a yes/no or list field` (i counted from 1); a rule field's data type is read from
  `field_definitions` as in `GET /fields`.
- `rule <i>: unknown field <id>` when the field is not in `GET /api/ratings/fields`.
- `weights must be whole numbers`.
- `band minimums must be whole numbers` (as slice 1).
- Anything else that does not fit the schema: 422 from validation.

### Evaluation (slice 1), pure module `arp/domains/transition/ratings_engine.py`

1. **Metric points.** `yes_no`, `scale`, `enum` reuse the scorecard engine's rule functions. `rank`: among the covered
   companies with a value for the field, `better` = how many have a strictly worse value; points =
   `round(3 × better / (n − 1), 1)`, `max_points` 3; with fewer than 2 such companies the points are 1.5.
2. **Theme score** (0 to 100), over the metrics that count (missing with `reweight` or `exclude` drops out, missing
   with `score_0` counts as 0 points):
   - `weighted`: `100 × Σ(weight × points) / Σ(weight × max_points)`.
   - `weakest`: `100 × min(points / max_points)`.
   - `staircase`: metrics in order; the level is how many metrics from the first reach full points before the first
     that does not or is missing (a missing metric stops the staircase whatever its `missing_policy`); score
     `100 × level / number of metrics in the theme`. A missing `exclude` metric leaves the theme without a score.
   - No metric counts, or a missing metric has `exclude`: the theme has no score.
3. **Pillar score**: `weighted` = weighted mean of its themes with a score (weights re-normalised); `weakest` = lowest
   theme score. **Composite** = weighted mean of pillars with a score. No score anywhere: `score` and `letter` null.
4. `score` = `floor(composite)`; the score letter is the first band whose `min` ≤ `score`.
5. **Rules**: all notches in definition order, then all caps. A notch moves the letter down by `bands`, not below the
   last band. A cap sets the letter to `at_most` when the letter is better. A rule whose field has no value for the
   company never acts. A rule is listed in `rules_applied` only when it changed the letter.
6. **Override**: an `approved` override replaces the letter.
7. Coverage, `sourced`, `indicators_total` and `provisional` (`coverage_pct < provisional_below`) as in slice 1,
   counted over metrics.
8. **Covered companies** are those with a counted fact for at least one metric field (as slice 1). Rule-only fields
   do not appear in `indicators` and do not make a company covered; rank `n` counts covered companies only.

### Result additions for format 2 (slice 1)

Each company keeps the slice-1 keys except `groups`, and adds:

```json
{"pillars": {"P1": {"score": 80, "themes": {"T1": 100}}},
 "calc_letter": "AA",
 "rules_applied": [{"rule": 2, "type": "notch", "from": "AA", "to": "A"}],
 "override": null}
```

- Pillar and theme scores are `floor`ed, `null` without a score. `rule` counts from 1.
- `calc_letter`: letter after rules, before an override. `letter`: final letter.
- `override`: `{"letter", "reason", "proposed_by", "status": "proposed" | "approved", "approved_by"}` or `null`.
- `indicators` keys are field ids, as in slice 1; a rank metric's `max_points` is 3.
- CSV of a format-2 version adds the column `calc_letter` after `letter`; the rest as slice 1.

### New calls (slices 1 and 2), base `/api/ratings`

| Call | Role | Does |
|---|---|---|
| `POST /{id}/versions/{v}/what-if` | any | body `{"issuer_ref", "values": {field_id: value}}`; returns that company's result entry with those values replaced (ranks recomputed with the new value). 404 unknown company, 422 `field <id> is not a metric or rule field of this rating` |
| `GET /{id}/versions/{v}/diff?against={w}` | any | `{"against": w, "changed": [{"issuer_ref", "company", "from", "to", "score_from", "score_to"}]}`: companies whose final letter differs, sorted by `company` |
| `GET /by-company/{issuer_ref}` | any | the latest ratified version of every rating that covers the company: `[{"rating_id", "name", "version", "letter", "score", "provisional"}]`, sorted by `name` |
| `POST /{id}/versions/{v}/overrides` (slice 2) | analyst | body `{"issuer_ref", "letter", "reason"}` → 201, `status` `proposed`; replaces an earlier override for that company. Empty or blank reason: 422 `an override needs a reason` |
| `POST /{id}/versions/{v}/overrides/{issuer_ref}/approve` (slice 2) | approver | `status` `approved`; the proposer: 403 `the proposer cannot approve their own override` |
| `DELETE /{id}/versions/{v}/overrides/{issuer_ref}` (slice 2) | approver | removes it; 204 |

Overrides of a version are one `app_documents` document, namespace `ratings`, key
`rating_overrides:{rating_id}:{version}`. They can be proposed, approved and removed on draft and ratified versions;
they never change the stored definition.

### Screen: Boards builder (slice 3)

Layout as prototype round 2, variant 1, in the app's current design tokens: palette left, board centre, live result
right; under 1150 px the result column moves below; under 760 px one column.

- **Palette**: search (name or field id, ignoring case), fields grouped by preset with `companies_with_value / covered`,
  and two rule blocks `Cap · at most a band`, `Notch · down n bands`.
- **Board**: one column per pillar (editable name, score for the followed company, combine toggle), a weight bar for
  pillars and one per pillar with two or more themes; theme cards (name, combine toggle `weighted | weakest |
  staircase`, score); metric cards (name, rule type, weight `×n` to drag, `points / max` for the followed company).
  Drop zones: a theme card, `+ theme` at the foot of a column, `+ pillar` column. Dragging a metric shows a bin
  `Drop here to remove`. A column or theme that loses its last metric disappears and its weight goes to the largest
  sibling, so sums stay 100.
- **Weight bars**: dragging a divider moves whole-number weight between the two neighbours only; sums stay 100.
  Arrow keys move it by 1, Shift+arrow by 10.
- **Metric detail** under the board for the open card: rule type, `higher is better | lower is better`, missing
  policy, and a strip with one dot per company at its value, coloured by its points; thresholds are handles with
  `op value → points`; drag a handle to move it (snaps to 1, 5 or 10 by range), drag the points number, click the strip
  to add a threshold (or `Add threshold`, which adds one at the median value), `×` to remove. Step: 1 when
  max − min of the companies' values is at most 50, 5 when at most 500, else 10. A numeric metric with no threshold shows the strip in the awaiting colour and
  the text `Click the strip where a threshold should go. The system never invents one.` Yes/no and list fields show
  one bucket per value with its companies.
- **Rules lane**: one block per rule, `if [field slot] … then at most [band]` or `then down [n] band(s)`, with
  `<n> companies hit`; drop a field into the slot; drag a block's grip onto the bin, or press its `Remove`, to remove
  it; `Add rule` opens a menu `Cap` / `Notch`; a block's band and `n` are `select` controls. A new cap has `at_most` `BB`, a new notch `bands` 1. A yes/no field dropped in
  defaults to `= no`, a list field to `= <its last allowed value>`; a numeric field gets no value: the value box shows
  in the awaiting colour and `Save draft` is disabled until one is typed.
- **Bands**: an axis 0 to 100 with coloured band regions, a draggable handle per boundary and one dot per company at
  its score; a dot whose letter a rule changed has a ring.
- **Live result**: band histogram, companies sorted by score with letter and score, an up or down arrow where the last
  change moved the letter, and above it `Last change moved <n>: <company> <from> → <to>, …` or
  `Last change moved no company.` Clicking a company makes it the followed company. Under it:
  `Weights and bands are set by analysts, not calibrated.`
- **Undo**: button and Ctrl+Z / Cmd+Z, back to before the last change, at least 50 steps.
- **Keyboard**: every handle is a `role="slider"` moved by arrow keys (one step, Shift ten steps); every metric card
  and field chip has a `Move to…` menu listing the themes plus `New theme in <pillar>`, `New pillar` and (cards only)
  `Remove`; rule slots take a field from a `Choose field` menu.
- `Save draft` and `Review & ratify` are disabled while a weight sum is not 100, a numeric metric has no threshold or a
  rule has no value. `Review & ratify` saves the draft and opens the approve screen. On a ratified version the board is
  read-only with `New version`.
- **List** `#/argus/ratings` (the `Ratings` tab in the Argus row): ratings with name, latest version and a status pill
  (`Draft` in the awaiting colour, `Ratified` neutral), `New rating` (analysts: asks for a name, then opens `#/argus/ratings/new`, an unsaved
  board with one pillar `Pillar 1` and one theme `Theme 1`, weights 100; `Save draft` creates the rating as v1 and replaces the URL with `#/argus/ratings/{id}/v/1`). A `CSV` button on a saved version downloads `results.csv`.
- The preview call is debounced (300 ms) and uses `POST /api/ratings/preview`.

### Screens: verdict and approve (slice 4)

- **Verdict** `#/argus/ratings/{id}/v/{v}/company/{issuer_ref}`: company picker; a big letter tile and the sentence
  `<letter>, because <weakest pillar> is the weakest pillar (<score> of 100)` (lowest pillar score, ties by definition
  order, pillars without a score skipped; with none: `<letter>; no pillar has a score`) followed by `; <rule text> changed the
  result` per applied rule or `; no rule changed the result`; with an approved override the sentence starts
  `<letter> by override (calculated <calc_letter>): <reason>`. Waterfall: one bar per pillar (its weighted
  contribution), the score, then one step per applied rule. Trace: pillar › theme › metric with value or `missing`,
  `points / max`, and a `source` button that opens the quote with document title and page on the paper card.
  What-if: numeric metric values are inputs; changing one calls `what-if` and shows the new score and letter beside the
  real ones with `What if` and a `Reset` button. Peers: the five companies above and below by score.
- **Approve** `#/argus/ratings/{id}/v/{v}/approve`: `Changes against v<w>` (the latest ratified version) listing
  `diff` rows with from → to letters (with no ratified version: `No ratified version to compare with.`); `Ratify v<v>` for approvers; an overrides table (company, calculated letter,
  override, reason, proposed by, status) with `Approve` and `Reject` (which calls `DELETE …/overrides/{issuer_ref}`) for approvers other than the proposer.
- On the verdict screen analysts get `Propose override`: letter picker plus a required reason.

### Company Ledger (slice 5)

A `Ratings` section on `#/argus/ledger/{company_id}` lists `GET /api/ratings/by-company/{issuer_ref}` for the
ledger's company, with `issuer_ref` = `isin_<ISIN>` when the company has an ISIN, else `<company_id>` (as
`argus_values.py` builds it): name, version, letter tile, score, `provisional` when set, each linking to the verdict screen. With no
ratified rating it shows `No ratified rating covers this company yet.`

## Supersedes

`rating-builder` slice 2 (screen) is replaced by slices 3 and 4 here: rows AC-21 to AC-30 and AC-44 to AC-53 of
`2026-12-02-rating-builder.md` are retired. They are evaluator rows; no holdout tests exist for them.

## Slices

| Slice | PR content | Rows | Risk | After |
|---|---|---|---|---|
| 1 | format 2, `ratings_engine.py`, what-if, diff, by-company, OpenAPI + client | AC-1 to AC-26, AC-60, AC-61, AC-63 to AC-65, AC-67, AC-68, AC-77 | normal | `rating-builder` slice 1 |
| 2 | overrides API | AC-27 to AC-33, AC-66 | normal | 1 |
| 3 | list and Boards builder screen | AC-34 to AC-50, AC-62, AC-69 to AC-73, AC-76 | normal | 1 |
| 4 | verdict and approve screens | AC-51 to AC-57, AC-74, AC-75 | normal | 2, 3 |
| 5 | Company Ledger section | AC-58, AC-59 | normal | 1 |

## Acceptance

Fixture F ("the base format-2 rating"), `7_band`, `provisional_below` 50, no rules:

- Pillar `P1` (weight 60, `weighted`) with theme `T1` (weight 100, `weighted`): `f_pct` (scale `>= 50 → 3`,
  `>= 30 → 2`, `> 0 → 1`, weight 2), `f_bool` (yes_no, weight 1).
- Pillar `P2` (weight 40, `weighted`) with theme `T2` (weight 100, `weighted`): `f_num` (rank, `better: higher`,
  weight 1).
- All metrics `reweight`. Companies: X `f_pct 50, f_bool true, f_num 10`; Y `f_pct 31, f_bool false, f_num 20`;
  Z `f_pct 0, f_num 5` (no `f_bool`). All values are counted current facts.

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | F | `POST /api/ratings/preview` | X: `score` 80, `letter` `AA`, `pillars.P1.score` 100, `pillars.P2.score` 50 | holdout |
| AC-2 | F | same | Y: `score` 74, `letter` `AA`, `pillars.P1.themes.T1` 57 | holdout |
| AC-3 | F | same | Z: `score` 0, `letter` `CCC`, `coverage_pct` 66, `provisional` false, `indicators.f_bool.missing` true | holdout |
| AC-4 | F | same | `indicators.f_num.points`: X 1.5, Y 3.0, Z 0.0; `max_points` 3 for each | holdout |
| AC-5 | F with `f_num` `better: lower` | same | `indicators.f_num.points`: X 1.5, Y 0.0, Z 3.0 | holdout |
| AC-6 | F with `T1` `combine: weakest` | same | X `score` 80; Y `score` 40, `letter` `BBB` | holdout |
| AC-7 | one pillar `P` (weight 100) with theme `T` (weight 100, `staircase`), metrics in order `f_pct` (as F) then `f_bool`; company V `f_pct 60, f_bool false` | same | V: `score` 50, `letter` `BBB` | holdout |
| AC-8 | as AC-7 with `T` `combine: weakest` | same | V: `score` 0, `letter` `CCC` | holdout |
| AC-9 | as AC-7 with the order `f_bool` then `f_pct`; company V2 `f_pct 60` (no `f_bool`) | same | V2: `score` 0 | holdout |
| AC-10 | F with `P1` themes `T1` (weight 50) and `T1b` (weight 50, metric `f_x` yes_no), `P1` `combine: weakest`; X `f_x false` | same | X: `pillars.P1.score` 0, `pillars.P1.themes.T1b` 0 | holdout |
| AC-11 | F plus rule `cap` `f_bool = false` at most `BB` | same | Y: `letter` `BB`, `calc_letter` `BB`, `rules_applied` `[{"rule":1,"type":"cap","from":"AA","to":"BB"}]`; Z: `letter` `CCC`, `rules_applied` `[]` | holdout |
| AC-12 | F plus rule `notch` `f_num < 15`, `bands` 1 | same | X: `letter` `A`; Z: `letter` `CCC`, `rules_applied` `[]` | holdout |
| AC-13 | F plus rules, in this order: cap `f_num < 15` at most `BBB`, notch `f_num < 15` `bands` 1 | same | X: `letter` `BBB`, `rules_applied` has 2 entries, the notch (rule 2) first | holdout |
| AC-14 | F plus rule cap `f_bool = true` at most `CCC`, company Z | same | Z: `rules_applied` `[]` (no `f_bool` value) | holdout |
| AC-15 | F plus rule cap on field `f_other` (not a metric, counted fact `true` for X) `= true` at most `B` | same | X: `letter` `B` | holdout |
| AC-16 | F with pillar weights 60 and 30 | `POST /api/ratings` | 422, detail `pillar weights sum to 90, must be 100` | holdout |
| AC-17 | F with `T1` weight 80 | `POST /api/ratings` | 422, detail `theme weights in pillar P1 sum to 80, must be 100` | holdout |
| AC-18 | F with `f_pct` also in `T2` | `POST /api/ratings` | 422, detail `field f_pct is used more than once` | holdout |
| AC-19 | F plus cap at most `ZZ` | `POST /api/ratings` | 422, detail `letter ZZ is not on this rating's scale` | holdout |
| AC-20 | F plus cap `f_bool < 1` at most `BB` | `POST /api/ratings` | 422, detail `rule 1: only "=" works for a yes/no or list field` | holdout |
| AC-21 | F with `P1` `combine: staircase` | `POST /api/ratings` | 422 | holdout |
| AC-22 | F saved as v1 | `POST /api/ratings/{id}/versions/1/what-if` with `{"issuer_ref": <Y>, "values": {"f_pct": 50}}` | `score` 91, `letter` `AAA` | holdout |
| AC-23 | F saved as v1 | what-if with `values {"f_zz": 1}` | 422, detail `field f_zz is not a metric or rule field of this rating` | holdout |
| AC-24 | F ratified as v1; v2 = F with `f_pct` bands `>= 30 → 3`, `>= 10 → 2`, `> 0 → 1` | `GET /api/ratings/{id}/versions/2/diff?against=1` | `changed` is `[{"issuer_ref": <Y>, "company": "Y", "from": "AA", "to": "AAA", "score_from": 74, "score_to": 91}]` | holdout |
| AC-25 | F ratified as v1, draft v2 | `GET /api/ratings/by-company/{X}` | one entry: `version` 1, `letter` `AA`, `score` 80, `provisional` false | holdout |
| AC-26 | F saved as v1 | `GET /api/ratings/{id}/versions/1/results.csv` | header starts `company,issuer_ref,score,letter,calc_letter,coverage_pct` | holdout |
| AC-27 | F saved as v1, role `analyst` user `a1` | `POST …/versions/1/overrides` `{"issuer_ref": <X>, "letter": "A", "reason": "capex plan after report date"}` | 201, `status` `proposed` | holdout |
| AC-28 | AC-27, role `approver` user `b1` | `POST …/overrides/{X}/approve` | 200; results: X `letter` `A`, `calc_letter` `AA`, `override.approved_by` `b1` | holdout |
| AC-29 | AC-27, user `a1` also has role `approver` | `POST …/overrides/{X}/approve` as `a1` | 403, detail `the proposer cannot approve their own override` | holdout |
| AC-30 | F saved as v1 | override with `"reason": "  "` | 422, detail `an override needs a reason` | holdout |
| AC-31 | F saved as v1 | override with `"letter": "ZZ"` | 422, detail `letter ZZ is not on this rating's scale` | holdout |
| AC-32 | AC-28 | `DELETE …/overrides/{X}` as `b1`, then results | 204; X `letter` `AA`, `override` null | holdout |
| AC-33 | AC-28 | `POST /api/ratings/{id}/versions` (new v2), results of v2 | X `override` null, `letter` `AA` | holdout |
| AC-34 | demo pack imported, role `analyst`, a format-2 rating open | — | palette left, pillar columns centre, live result right at 1440 px | evaluator |
| AC-35 | builder open | type `capex` in the palette search | only fields whose name or id contains `capex`, ignoring case, show, each with its company count | evaluator |
| AC-36 | builder open | drag a palette field onto a theme card | a metric card for it appears in that theme and the live result updates without a reload | evaluator |
| AC-37 | builder open | drag a metric card onto another theme | the card moves there; it is no longer in the old theme | evaluator |
| AC-38 | builder open | drag a palette field onto `+ pillar` | a new pillar column with one theme and that metric appears; the pillar weight bar still sums to 100 | evaluator |
| AC-39 | builder open | drag a metric card onto the bin | the card is gone; a theme left empty disappears; every shown weight bar sums to 100 | evaluator |
| AC-40 | three pillars | drag the first divider of the pillar weight bar right | the first pillar's weight rises, the second's falls by the same amount, the third's is unchanged | evaluator |
| AC-41 | a numeric metric with no threshold open | — | the strip shows in the awaiting colour with `Click the strip where a threshold should go. The system never invents one.`; `Save draft` is disabled | evaluator |
| AC-42 | that metric open | click the strip | a threshold handle appears at the clicked value; `Save draft` is enabled when no other gap remains | evaluator |
| AC-43 | a metric with thresholds open | drag a handle | the dots change colour as companies cross it, and the live result updates | evaluator |
| AC-44 | builder open | drag `Cap · at most a band` into the rules lane, then drop a yes/no field into its slot | the block reads `Cap if <field> is no then at most BB` and shows `<n> companies hit` | evaluator |
| AC-45 | builder open | drag a band boundary | the boundary number changes and dots that cross it change colour | evaluator |
| AC-46 | any change that moves at least one letter | — | the live result shows `Last change moved <n>: …` naming each moved company with from → to | evaluator |
| AC-47 | after a change | press Ctrl+Z | the board and live result return to the state before the change | evaluator |
| AC-48 | keyboard only | focus a metric card, open `Move to…`, choose another theme | the card moves as in AC-37 | evaluator |
| AC-49 | keyboard only, a percentage metric whose company values span 0 to 40 | focus its threshold handle at 30, press → | the threshold reads 31 | evaluator |
| AC-50 | viewport 390 px | builder open | no horizontal page scroll; columns stack | evaluator |
| AC-51 | verdict screen for a company with no applied rule | — | the sentence reads `<letter>, because <pillar> is the weakest pillar (<score> of 100); no rule changed the result` | evaluator |
| AC-52 | verdict screen, a metric with a citation | press `source` | the quote shows with document title and page on the paper card | evaluator |
| AC-53 | verdict screen | change a numeric what-if input | a `What if` score and letter appear beside the real ones; `Reset` restores the inputs | evaluator |
| AC-54 | verdict screen for a company a rule changed | — | the waterfall ends with one step per applied rule and the sentence names each rule | evaluator |
| AC-55 | role `analyst`, verdict screen | `Propose override` with an empty reason | the request is not sent and the reason field is marked | evaluator |
| AC-56 | role `approver`, approve screen of a draft with a ratified earlier version | — | `Changes against v<w>` lists the `diff` rows; `Ratify` changes the pill to `Ratified` | evaluator |
| AC-57 | approve screen, an override proposed by another user | press `Approve` | its status shows `approved` and the company's letter on the verdict screen is the override letter | evaluator |
| AC-58 | a company covered by one ratified rating | open its Company Ledger | a `Ratings` section lists that rating with name, version, letter tile and score, linking to the verdict screen | evaluator |
| AC-59 | a company no ratified rating covers | open its Company Ledger | the `Ratings` section shows `No ratified rating covers this company yet.` | evaluator |
| AC-60 | the slice-1 base rating of `rating-builder` (format `groups`) | `POST /api/ratings/preview` | X `score` 100, `letter` `AAA`, `groups.G1` 100; Y `score` 66, `letter` `A`; no company entry has a key `pillars`, `calc_letter`, `rules_applied` or `override` | holdout |
| AC-61 | the PR of any slice | diff | no file added under `backend/migrations/versions/` | unit |
| AC-63 | F plus AC-15's cap rule on `f_other` (counted fact `true` for X) | `POST /api/ratings/preview` | X: `indicators_total` 3, no key `f_other` in `indicators` | holdout |
| AC-64 | F saved as v1, then AC-22 | `POST /api/ratings/preview` with F | Y `score` 74 | holdout |
| AC-65 | F saved as v1 | `GET /api/ratings/{id}` | `versions[0].definition` has keys `pillars`, `rules`, `rating_scale`, `provisional_below`, with `pillars` equal to F's | holdout |
| AC-66 | AC-27 | `GET /api/ratings/{id}/versions/1/results` | X `letter` `AA`, `override.status` `proposed` | holdout |
| AC-67 | F with pillar weights 60 and 30 | `POST /api/ratings/preview` | 200 | holdout |
| AC-68 | F plus cap on field `f_zz` (no such field) | `POST /api/ratings` | 422, detail `rule 1: unknown field f_zz` | holdout |
| AC-69 | role `analyst`, demo pack | open `#/argus/ratings` | the Argus row shows a `Ratings` tab, selected, and a `New rating` button | evaluator |
| AC-70 | list open | `New rating`, name it, drag one field onto `Theme 1`, add a threshold, `Save draft` | the rating appears in the list with a `Draft` pill | evaluator |
| AC-71 | a saved version open | press `CSV` | a file downloads whose first line starts `company,issuer_ref,score,letter,calc_letter` | evaluator |
| AC-72 | keyboard only | open a metric card's `Move to…` menu, choose `Remove` | the card is gone | evaluator |
| AC-73 | builder open | drop a numeric field into a new cap block's slot | the value box shows in the awaiting colour and `Save draft` is disabled until a value is typed | evaluator |
| AC-74 | approve screen, an override proposed by another user | press `Reject` | the override row is gone and the verdict screen shows the calculated letter | evaluator |
| AC-75 | approve screen of a draft v1 with no ratified version | — | `No ratified version to compare with.` shows | evaluator |
| AC-76 | keyboard only | `Add rule` › `Notch` | a notch block appears in the rules lane | evaluator |
| AC-77 | role `viewer`, F | `POST /api/ratings/preview` | 200 | holdout |
| AC-62 | builder open, preview shown | — | `Weights and bands are set by analysts, not calibrated.` is visible in the live result column | evaluator |

Must not change: slice-1 format ratings (AC-60), transition scorecards (`rating-builder` AC-19, AC-20), no migration
(AC-61).
