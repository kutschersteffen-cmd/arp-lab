# Rating builder: ratings and scores from sourced Argus values

Status: Approved by the thread on 2026-12-02 after two spec-critic passes (all findings resolved). The owner chose approach A on the decision card (21:57 Berlin); approval basis: the owner's standing rule of 2026-11-28 23:37 Berlin, re-confirmed 2026-11-29 12:40 Berlin (threads approve specs themselves after resolving all spec-critic findings).
Slug: `rating-builder`
Risk: `risk:normal` for both slices (no migration: ratings reuse the `scorecards` table).
Size: M as a feature, delivered as two slices of size S (see `## Slices`).
Basis: the owner's ask of 2026-12-02 21:02 Berlin ("ich benötige einen einfachen Weg um ratings und scoring zu
bauen") and the proposal page https://claude.ai/artifact/Pkd2dA1gDnu3UHMdmBvVCq (approach A, with mock).

## Decisions for the owner

1. **Approach.** Decided: A (own Ratings area on the existing scorecard engine), chosen by the owner on
   2026-12-02. B (open Transition Screen 5) and C (ratings as files plus CLI) were not chosen.
2. **Where the screen sits.** Default taken: a `Ratings` tab in the Argus row (`#/argus/ratings`), because every
   rating is built from Argus values. Moving it later changes one route.

## Why

The owner wants to define ESG, thematic and stewardship ratings without a developer. v2 already has a
deterministic scorecard engine (four rule types, groups, three normalisations, 7- or 5-band scales) with versions and
ratification, but it only runs inside a Transition project, only reads the four transition presets and carries
transition-only gates (redlines, consistency flags, walk/talk). Opening it for any sourced Argus value gives a
rating builder with almost no new logic.

## What the user can do afterwards

1. Open `Argus › Ratings`, start a new rating and give it a name.
2. Pick metrics from every Argus field that has at least one sourced value, and see for each how many companies
   have one. The rule is pre-filled from the field's data type; the user sets thresholds, points and weights.
3. Choose the 7-band or 5-band scale, or enter own bands.
4. See a live preview: one row per company with score, letter, how many metrics are sourced, and "provisional"
   when fewer than half are. A row opens to show each metric's value, its points and the quote and page it came from.
5. Save a draft, let an approver ratify it, and download the results of a version as CSV.

Not in this feature: sending rating letters to the StewardIQ worklist, R&D Lab or StewardIQ values as metrics,
combined (`conditional`) rules, peer-relative weights learnt from data.

## What exists today (`origin/main` `6951845`)

- `arp/domains/transition/scorecard/` (`definition.py`, `engine.py`, `ast.py`): the pure engine,
  `evaluate_scorecard(definition, companies)`. Company gates read `redlines_breached`, `consistency_flags`,
  `walk_pct`, `talk_pct` and `coverage_pct`; a gate whose input is absent has no effect; `provisional` is set when
  `coverage_pct < 50`.
- `arp/domains/transition/scorecards.py`: the versioned store on `ScorecardModel` (`scorecards` table, key
  `scorecard_id` + `version`, `project_id` a plain string column), D9 weights sum to 100, D10 draft/ratified, 409
  `scorecard version <v> is ratified` on edits to a ratified version.
- `arp/domains/transition/argus_values.py`: `argus_companies(field_ids)` reads the counted current facts (approved,
  auto-accepted, edited) of any field ids, latest period first, and keeps each value's `observation_id`;
  `citations(observation_ids)` returns quote, page, document title and id.
- Transition Screen 5 (`frontend/src/pages/transition/ScorecardBuilder.tsx`) edits the same definition format.

## Goals

- G1. Any Argus field with a sourced value can be a rating metric; fields without one are not offered.
- G2. Every number in a result traces back to a stored value with its status and citation.
- G3. A missing value is shown as missing, never silently as 0 in the UI.
- G4. Scores are shown as whole numbers; nothing in the UI or CSV claims more precision than the inputs have.
- G5. Versions and ratification behave as for transition scorecards (D10).

## Non-goals

- Grade handoff to StewardIQ, assessments snapshots, analyst overrides (Transition keeps these).
- Metrics from R&D Lab exposures or StewardIQ fields. They join once they carry a citation per value.
- `conditional` rules and group caps in ratings.
- Any change to the engine's arithmetic.

## Anti-goals (must stay true)

- Transition scorecards, their list and their preview results do not change.
- No new Alembic revision.
- No default thresholds or points are invented for numeric metrics: the user enters them.

## Design

### Storage (slice 1)

A rating version is a row in `scorecards` with `project_id = "ratings"` (constant `RATINGS` in
`arp/domains/transition/ratings.py`). Transition project ids are `climate_transition` or `prj_<hex>`, so they never
collide. Rating ids are `rt_<12 hex>`. Versioning reuses the store functions in `scorecards.py`; where they call
`get_project`, the ratings path skips it. Transition list endpoints filter by their own project id, so ratings never
appear there.

### Definition rules for ratings (slice 1)

Bodies are `{"name": str, "definition": <ScorecardDefinition>}` for create and edit, `{"definition": …}` for
preview; the transition shapes (key `scorecard`, or the definition at the top level) are not accepted (422). On top of
D9:

- An indicator `id` is an Argus `field_id`. Rule types `yes_no`, `scale` and `enum` only; `conditional` → 422
  `conditional rules are not available for ratings`. A group `cap` → 422 `group caps are not available for ratings`.
- A `field_id` appears at most once per rating, else 422 `field <id> is used more than once`.
- An indicator without `missing_policy` gets `reweight` (transition keeps its `score_0` default).
- Every band `min` of a custom scale is a whole number, else 422 `band minimums must be whole numbers`. A band's
  `stewardiq_grade` stays required by the format; the screen sends `"C"` for own bands (ratings do not use it).
- `gates.redline_cap`, `gates.flag_penalty` and `gates.divergence_tag` are stored as `false` whatever is sent;
  `gates.provisional` keeps the value sent (default `true`).

### Values (slice 1)

For a definition, the companies are those with a counted current fact (approved, auto-accepted, edited) for at least
one indicator field (`argus_companies(field_ids)`). Each company is passed to the engine with its indicator values and
`coverage_pct = floor(100 × sourced / indicators)`, where `sourced` counts the definition's indicators that have a
value for that company. No other company field is passed: an Argus fact named like a company field (for example
`coverage_pct`) that is not a metric never reaches the engine.

### Result format (slice 1)

```json
{"rating_id": "rt_…" | null, "version": 3 | null, "status": "draft" | "ratified" | null,
 "companies": [
   {"issuer_ref": "isin_DE0007037129", "company": "RWE AG", "score": 71, "letter": "A",
    "coverage_pct": 100, "sourced": 3, "indicators_total": 3, "provisional": false,
    "groups": {"G1": 80},
    "indicators": {"tp_h_target_pct": {"value": 50, "points": 3, "max_points": 3, "missing": false,
                    "status": "approved", "citation": {"quote": "…", "page": 47, "title": "…", "doc_id": "…"}}}}]}
```

- `score` is `floor` of the engine's `composite` (as returned, one decimal). `letter` is the first band of the scale,
  best first, whose `min` is at most `score` (a band without `min` catches the rest), so score and letter always
  agree. Both are `null` when the engine has no composite.
- `groups` values are `floor` of the engine's group score, `null` when it has none.
- `points` is the rule output before the indicator weight. `max_points` is the rule's highest possible output (largest
  band score, largest enum value, 1 for yes/no), also for a missing indicator.
- A missing indicator has `value: null`, `points: null`, `missing: true`, `status: null`, `citation: null`.
- `citation` is the fact's primary citation, `null` when it has none.
- Companies are sorted by `score` descending, `null` last, then by `company` ascending.

### API (slice 1), base `/api/ratings`

Reads need any signed-in user; writes role `analyst`; ratify role `approver`.

| Call | Does |
|---|---|
| `GET /fields` | see below |
| `POST /preview` | result format with `rating_id`, `version`, `status` null; weights need not sum to 100 here |
| `POST /` | create v1 `draft` → summary in the shape of transition `_summary` (`scorecard_id`, `name`, `version`, `status`, `versions`) |
| `GET /` | all ratings as summaries, newest first (by creation of version 1) |
| `GET /{id}` | one rating summary with all versions |
| `POST /{id}/versions` | new draft `v + 1`: the body's definition, else a copy of the latest version's definition |
| `PUT /{id}/versions/{v}` | edit a draft; 409 on a ratified version |
| `POST /{id}/versions/{v}/ratify` | ratify |
| `GET /{id}/versions/{v}/results` | result format for that version over today's values, with `rating_id`, `version`, `status` set |
| `GET /{id}/versions/{v}/results.csv` | CSV, see below |

`GET /fields` lists every field in `fields` with `retired_at` null and at least one counted current fact, whose data
type is `number`, `currency_amount`, `percentage`, `boolean` or `enum`, both `extracted` and `provider` kinds. Name,
data type and unit come from the highest `field_definitions.version` with `released_at` set (else the highest version);
`allowed_values` from that row's `definition.allowed_values` (enum only, else `null`). Each entry: `field_id`, `name`,
`data_type`, `unit`, `allowed_values`, `companies_with_value`, `suggested_rule`. `suggested_rule`: `boolean` →
`{"type": "yes_no"}`; `enum` → `{"type": "enum", "map": {<each allowed value>: 0}}`; numeric types →
`{"type": "scale", "bands": []}` (no thresholds are invented; saving with an empty list is the existing 422).

CSV: header `company,issuer_ref,score,letter,coverage_pct,provisional,rating_version,rating_status`, then per
indicator in definition order `<field_id>,<field_id>_points`; one row per company in result order; empty cells for
`null`; `provisional` as `true`/`false`; a whole number is written without a decimal point (`31`), any other number as
Python `repr` of the float; `score` and `*_points` the same way.

### Screen (slice 2), `#/argus/ratings`

- List view: ratings with name, latest version, status pill (`Draft` in the awaiting colour, `Ratified` neutral) and
  a `New rating` button (analysts).
- Builder: name field; groups with weight (sum shown, error colour when not 100, `Save draft` disabled then); per
  metric a field picker (search matches name or field id, ignoring case; shows `companies_with_value`), the rule pre-filled from
  `suggested_rule`, weight and missing policy (pre-selected `Missing: skip and reweight`; the others
  `Missing: counts as 0`, `Missing: no score for the group`); scale choice `7 bands`, `5 bands` or `Own bands`
  (editable rows of letter and minimum).
- On a ratified version the builder is read-only and shows `New version`, which calls `POST /{id}/versions` and opens
  the new draft.
- Preview beside the builder (below it under 760 px), refreshed after each change (debounced): columns Company,
  Rating, Score, Sourced (`sourced / indicators_total`), and the word `provisional` next to the score when set. A row
  expands to one line per metric: name, value with unit or `missing`, `points / max_points`, and the citation quote with
  title and page on the paper card.
- Under the preview, always: `Weights and bands are set by analysts, not calibrated.`
- Buttons `Save draft` (analyst), `Ratify` (approver, on a saved draft), `CSV` (on a saved version, downloads
  `results.csv`).

## Glossary and decisions

- **Rating**: a named, versioned scorecard definition over Argus fields, outside any Transition project.
- **Metric**: one indicator of a rating, bound to one Argus field.
- **Sourced**: a metric value that comes from a counted current Argus fact.
- Ratings live in the transition domain because the engine, the versioned store and the Argus value reader are
  there; a second engine elsewhere would duplicate them.

## Slices

| Slice | PR content | Rows | Risk |
|---|---|---|---|
| 1 | `ratings.py`, router `/api/ratings`, OpenAPI + generated client | AC-1 to AC-20, AC-31 to AC-43, AC-54, AC-55 | normal |
| 2 | `#/argus/ratings` screen | AC-21 to AC-30, AC-44 to AC-53 | normal |

## Acceptance

Fixture used by AC-12 onwards ("the base rating"): one group `G1`, weight 100, `pct_of_max`, `rating_scale` `7_band`,
`gates.provisional` `true`; metrics `f_pct` (scale `>= 50 → 3`, `>= 30 → 2`, `> 0 → 1`) and `f_bool` (yes_no),
both weight 1, both missing policy `reweight`. Company X has `f_pct = 50`, `f_bool = true`; company Y has only
`f_pct = 31`.

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | counted facts for `f_pct` (percentage, 3 companies) and `f_bool` (boolean, 1 company); field `f_str` (string) with counted facts; field `f_none` (number) with only a `pending_review` fact | `GET /api/ratings/fields` | contains `f_pct` with `companies_with_value: 3` and `suggested_rule {"type":"scale","bands":[]}`, `f_bool` with `companies_with_value: 1` and `suggested_rule {"type":"yes_no"}`; contains neither `f_str` nor `f_none` | holdout |
| AC-2 | enum field `f_enum` with allowed values `low`, `high` and one counted fact | `GET /api/ratings/fields` | `f_enum` has `suggested_rule {"type":"enum","map":{"low":0,"high":0}}` | holdout |
| AC-3 | role `analyst`, the base rating | `POST /api/ratings` | 201; `scorecard_id` starts `rt_`, `version` 1, `status` `draft` | holdout |
| AC-4 | role `viewer` | `POST /api/ratings` | 403 | holdout |
| AC-5 | the base rating with `f_bool` given a `conditional` rule | `POST /api/ratings` | 422, detail `conditional rules are not available for ratings` | holdout |
| AC-6 | the base rating with a group `cap` | `POST /api/ratings` | 422, detail `group caps are not available for ratings` | holdout |
| AC-7 | the base rating with `rating_scale` `[{letter "Hi", min 55.5, stewardiq_grade "C"}, {letter "Lo", stewardiq_grade "C"}]` | `POST /api/ratings` | 422, detail `band minimums must be whole numbers` | holdout |
| AC-8 | the base rating with all four gates `true` | `POST /api/ratings`, then `GET /api/ratings/{id}` | stored gates `redline_cap`, `flag_penalty`, `divergence_tag` are `false`, `provisional` is `true` | holdout |
| AC-9 | the base rating with a second group `G2` (metric `f_num`, yes_no), weights `G1` 60 and `G2` 30 | `POST /api/ratings` | 422, detail `group weights sum to 90, must be 100` | holdout |
| AC-10 | a ratified version 1 | `PUT /api/ratings/{id}/versions/1` | 409, detail `scorecard version 1 is ratified` | holdout |
| AC-11 | role `analyst`, draft v1 | `POST /api/ratings/{id}/versions/1/ratify` | 403 | holdout |
| AC-12 | the base rating | `POST /api/ratings/preview` | X: `score` 100, `letter` `AAA`, `coverage_pct` 100, `sourced` 2, `indicators_total` 2, `provisional` false | holdout |
| AC-13 | the base rating | same | Y: `score` 66, `letter` `A`, `coverage_pct` 50, `provisional` false | holdout |
| AC-14 | the base rating plus metric `f_num` (number, scale `>= 1 → 1`, weight 1, `reweight`); company Z has only `f_pct = 50` | same | Z: `coverage_pct` 33, `provisional` true | holdout |
| AC-15 | X's `f_pct` fact has primary citation quote `we aim for 50 %`, page 47, status `approved` | same | `indicators.f_pct.citation.quote` `we aim for 50 %`, `.page` 47, `indicators.f_pct.status` `approved` | holdout |
| AC-16 | X also has a counted Argus fact on field `coverage_pct` with value 10, not a metric | same | X: `coverage_pct` 100, `provisional` false | holdout |
| AC-17 | two groups `G1`, `G2` of weight 50, `G1` = `f_a` (scale `> 0 → 1`, `exclude`) + `f_b` (scale `> 0 → 1`, `reweight`), `G2` = `f_c` (scale `> 0 → 1`, `exclude`) + `f_d` (scale `> 0 → 1`, `reweight`); P has `f_a = 1`, `f_b = 0`, `f_c = 1`, `f_d = 0`; R has all four `= 1`; Q has only `f_b = 1`, `f_d = 1` | same | `companies` order R, P, Q; Q has `score` null, `letter` null | holdout |
| AC-18 | the base rating saved as v1 | `GET /api/ratings/{id}/versions/1/results.csv` | first line `company,issuer_ref,score,letter,coverage_pct,provisional,rating_version,rating_status,f_pct,f_pct_points,f_bool,f_bool_points` | holdout |
| AC-19 | a rating exists | `GET /api/transition-projects/climate_transition/scorecards` | the rating's id is not in the list | holdout |
| AC-20 | two company refs with no stored transition inputs in `climate_transition`; a preview body that sets every company field explicitly; its response recorded as a fixture on `main` `6951845` | `POST /api/transition-projects/climate_transition/scorecards/preview` with that body | response equals the fixture | holdout |
| AC-21 | demo pack imported, role `analyst` | open `#/argus/ratings` | the Argus row shows a `Ratings` tab, selected | evaluator |
| AC-22 | builder open | type `green` in the field picker | only fields whose name or id contains `green`, ignoring case, show, each with its count of companies with a value | evaluator |
| AC-23 | pick a percentage field | — | the rule shows as a scale with no bands and a prompt to add one; no threshold is pre-filled | evaluator |
| AC-24 | pick a boolean field | — | the rule shows as yes/no | evaluator |
| AC-25 | group weights 60 + 30 | — | the sum shows `90` in the error colour | evaluator |
| AC-26 | a complete definition | change a band threshold | the preview updates within 2 s without a page reload | evaluator |
| AC-27 | preview shown | open a company row | one line per metric with value or `missing` and `points / max` | evaluator |
| AC-28 | preview shown | — | the line `Weights and bands are set by analysts, not calibrated.` is visible under the table | evaluator |
| AC-29 | role `approver`, saved draft | press `Ratify` | the status pill changes to `Ratified` | evaluator |
| AC-30 | viewport 390 px | open the builder with a preview | no horizontal page scroll | evaluator |
| AC-31 | role `approver`, draft v1 | `POST /api/ratings/{id}/versions/1/ratify` | 200, `status` `ratified` | holdout |
| AC-32 | the base rating | `POST /api/ratings/preview` | Y: `indicators.f_bool` is `{"value":null,"points":null,"max_points":1,"missing":true,"status":null,"citation":null}` | holdout |
| AC-33 | the base rating with `f_pct` weight 2 | same | Y: `indicators.f_pct.points` 2, `max_points` 3 | holdout |
| AC-34 | the base rating with `f_bool`'s `missing_policy` omitted | `POST /api/ratings`, then `GET /api/ratings/{id}` | stored `f_bool.missing_policy` is `reweight` | holdout |
| AC-35 | body `{"name": "x", "scorecard": <base rating>}` | `POST /api/ratings` | 422 | holdout |
| AC-36 | the base rating with `rating_scale` `5_band` | `POST /api/ratings/preview` | X: `letter` `A+` | holdout |
| AC-37 | custom scale `[{letter "Hi", min 50, stewardiq_grade "C"}, {letter "Lo", stewardiq_grade "C"}]` | `POST /api/ratings/preview` | X: `letter` `Hi`; Y: `letter` `Hi` | holdout |
| AC-38 | the base rating | same | X: `groups.G1` 100; Y: `groups.G1` 66 | holdout |
| AC-39 | the base rating saved as v1 | `GET /api/ratings/{id}/versions/1/results` | `rating_id` the id, `version` 1, `status` `draft`; `companies` equal the preview's | holdout |
| AC-40 | ratings `first` then `second` created | `GET /api/ratings` | `second` is listed before `first` | holdout |
| AC-41 | the base rating saved as v1 | `POST /api/ratings/{id}/versions` with no body | 201, `version` 2, `status` `draft`, definition equal to v1's | holdout |
| AC-42 | the base rating saved as v1 | `GET /api/ratings/{id}/versions/1/results.csv` | Y's row has `score` `66`, `letter` `A`, `provisional` `false`, `f_pct` `31`, `f_pct_points` `2`, and empty `f_bool` and `f_bool_points` cells | holdout |
| AC-54 | one group `G1`, weight 100, `pct_of_max`, `7_band`; metrics `f_a` (yes_no, weight 1749) and `f_b` (yes_no, weight 751), `reweight`; company W has `f_a = true`, `f_b = false` | `POST /api/ratings/preview` | W: `score` 70, `letter` `AA` | holdout |
| AC-55 | the base rating with a second metric on `f_pct` in `G1` | `POST /api/ratings` | 422, detail `field f_pct is used more than once` | holdout |
| AC-43 | the PR of slice 1 or 2 | diff | no file added under `backend/migrations/versions/` | unit |
| AC-44 | pick a boolean field | — | its missing policy shows `Missing: skip and reweight` | evaluator |
| AC-45 | group weights 60 + 30 | — | `Save draft` is disabled | evaluator |
| AC-46 | a complete definition | preview shown | every score is a whole number | evaluator |
| AC-47 | preview shown | open the row of a company with a sourced value | the line shows the citation quote with document title and page | evaluator |
| AC-48 | preview with a company that has 1 of 2 metrics sourced | — | its Sourced cell shows `1 / 2` | evaluator |
| AC-49 | preview with a company whose `provisional` is true | — | `provisional` shows next to its score | evaluator |
| AC-50 | role `analyst`, valid definition | press `Save draft` | the rating appears in the list with a `Draft` pill | evaluator |
| AC-51 | a saved version | press `CSV` | a file downloads whose first line is the header of AC-18 for that rating's metrics | evaluator |
| AC-52 | a ratified version open | press `New version` | the builder shows the next version number with a `Draft` pill | evaluator |
| AC-53 | viewport 390 px, builder with a preview | — | the preview sits below the builder | evaluator |

Must not change: transition scorecards and their preview (AC-19, AC-20).
