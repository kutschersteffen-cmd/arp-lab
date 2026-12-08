# StewardIQ slices 4, 5a, 5b: Portfolio Monitor (ChartSpec, monitor API, ask charts, page)

Date: 2026-11-29
Slug: stewardiq-portfolio-monitor-design
Parent: [`2026-11-28-stewardiq-slicing-design.md`](2026-11-28-stewardiq-slicing-design.md) (slices 4, 5a and 5b of 13)
Risk: this spec PR is `risk:low` (one docs file). The build PR it describes is `risk:high` (portfolio maths, slices 4
and 5a in the parent's Slices table).

Status: **approved** (Owner-Regel 2026-11-29, Selbstfreigabe nach spec-critic: Steffen chose "Ja, selbst freigeben"
on the dispatcher's card at 11:40 UTC). spec-critic: round 1 13 findings, round 2 6 findings, all fixed.

## Summary

A stewardship analyst gets one page, **Portfolio Monitor** (`#/portfolioMonitor`, linked from the StewardIQ
workspace), that shows across all portfolios, or one, which issuers carry the EUR exposure, the financed emissions
and the risk, which of them are hotspots, and which are already under engagement. Its numbers come from one new
endpoint, `GET /api/portfolio/monitor`, computed deterministically from the latest holdings snapshots and the
`v_portfolio_issuer_risk_hotspots` view that slice 1 (Alembic `0004_stewardiq_voice`) created. Charts are a small
EUR-only `PortfolioChartSpec` that the page draws, that `arp portfolio chart` renders to JSON, SVG or PNG through
Vega-Lite, and that `POST /api/portfolio/ask` now attaches to each resolvable answer.

Source: PR #63's branch `feat/stewardiq-consolidated` (`d179f8d`): `arp/schemas/chart_spec.py`,
`arp/portfolio/chart_engine.py`, `arp/portfolio/monitor.py`, `arp/cli/portfolio.py` (`chart`),
`arp/api/routers/portfolio.py` (`/monitor`), `frontend/src/lib/portfolioMonitor.ts`,
`frontend/src/components/ChartSpecRenderer.tsx`, `frontend/src/pages/steward/PortfolioMonitor.tsx`. The builder ports
from these files and trims them to this spec; it does not merge the branch.

One PR. The dispatcher grouped slices 4, 5a and 5b under this one spec for the 2026-11-29 feature freeze, so the
parent's rule 1 ("one slice, one PR") is read as "one spec, one PR" here. The PR carries `risk:high` and one line
`Spec: stewardiq-portfolio-monitor-design`.

## Why

- Today StewardIQ has no portfolio-wide view: the Workbench ranks companies, Risk Monitoring (`#/portfolio-monitoring`)
  raises alerts per rule, but nothing shows where the money and the emissions sit across funds and which hotspots
  have no engagement.
- `v_portfolio_issuer_risk_hotspots` exists on `main` since slice 1 and nothing reads it.
- Ask the Portfolio returns figures but no chart; the demo needs a chart the audience can reproduce from the CLI.

## Goals

- G1: `GET /api/portfolio/monitor` returns the EUR issuer ledger, KPIs, sector and region breakdowns, programme gaps
  and two charts, with the filters below (AC-1 to AC-24).
- G2: `PortfolioChartSpec` is EUR-only, and `arp portfolio chart` reproduces the monitor's charts as JSON, SVG or PNG
  (AC-25 to AC-35).
- G3: `POST /api/portfolio/ask` attaches a `chart_spec` to each resolvable answer and changes nothing else
  (AC-36 to AC-40).
- G4: The Portfolio Monitor page shows the above and is reachable from the StewardIQ workspace (AC-41 to AC-52, AC-57).
- G5: v2's rules hold: parent AC-1 to AC-12, layer rules, no new table, no ORM class, no Alembic revision
  (AC-53 to AC-56, AC-58, AC-59).

Anti-goals: tiers, coverage tiers, escalation steps, ballot override, GoRules (parent rule 5); a keyword-based
"deterministic" ask without the model; a `ledger.csv` or `cli-chart` endpoint; heatmaps and the region-barrier matrix;
a Vega runtime in the frontend; pinning charts to a canvas; changing `#/portfolio-monitoring`.

## Decisions

**D1. Placement.** New backend code lives in `backend/arp/domains/stewardiq/portfolio_monitor/`:
`chart_spec.py` (the model), `vega.py` (Vega-Lite conversion and rendering), `monitor.py` (SQL and maths),
`ask_chart.py` (chart for an ask answer). Routes go into the existing `backend/arp/api/routers/portfolio.py`; the CLI
command into the existing `backend/arp/cli/portfolio.py`. Legacy packages (`arp.portfolio`, `arp.schemas`) do not
import the new package; the router and the CLI do. Frontend code lives in
`frontend/src/features/stewardiq/portfolio-monitor/` and is exported lazily from `frontend/src/features/stewardiq/index.ts`.
No new table, column, view, ORM class or Alembic revision; the code reads with `sqlalchemy.text` queries.

**D2. Data source.** "Latest snapshot" of a portfolio is the greatest `holdings.as_of_date` among its rows with
`kind = 'portfolio'`, over all its holdings, before any filter. An issuer is `COALESCE(holdings.company_id,
securities.company_uuid)` joined to `companies.id`; holdings with neither are left out. Per issuer:

| Field | Value |
|---|---|
| `company_id` | `companies.id` as a string |
| `issuer_name`, `sector`, `region` | `companies.name`, `companies.sector`, `companies.country`; `sector` and `region` are `"Unclassified"` when null |
| `exposure_eur` | sum of `market_value_eur` (null counts 0) over the filtered latest-snapshot holdings, rounded to 2 decimals |
| `equity_eur` | the same sum over holdings whose `lower(securities.asset_class) = 'equity'` |
| `fixed_income_eur` | the same sum over holdings whose `lower(securities.asset_class)` is one of `corporate_bond`, `government_bond`, `fixed_income`, `fixed income`, `bond` |
| `portfolio_ids` | sorted distinct `portfolio_id`s of those holdings; `portfolios_holding` is their count |
| `waci_tco2e_per_eur_m`, `walk_talk_gap`, `composite_risk_score`, `active_engagement_id` | the view's columns of the same name for that `company_id`; `waci` and `composite` stay null when the view has null |
| `financed_emissions_ktco2e` | `round(view.financed_emissions_ktco2e × exposure_eur / view.aggregated_eur, 2)`, `0.0` when `view.aggregated_eur` is 0 |
| `is_hotspot` | `composite_risk_score ≥ 72` and `exposure_eur ≥ threshold`; threshold is `105000000` without `portfolio_id`, `28000000` with one |
| `programme_gaps` | object with one key per active `stw_programmes` row (`programme_id`), value the issuer's score or null (D4); on `main` that is the six built-in programmes |

Without filters, `exposure_eur`, `equity_eur`, `fixed_income_eur` and `financed_emissions_ktco2e` equal the view's
`aggregated_eur`, `equity_eur`, `fixed_income_eur` and `financed_emissions_ktco2e`.

**D3. Filters** (query parameters, all optional, combined with AND):

| Parameter | Effect | Invalid |
|---|---|---|
| `portfolio_id` | only holdings of that portfolio | not in `portfolios` → `422`, `detail` = `unknown portfolio_id '<id>'` |
| `asset_class` | `equity` or `fixed_income`: only holdings of that class (D2's lists) | anything else → `422`, `detail` = `asset_class must be equity or fixed_income` |
| `sector`, `region` | issuers whose `sector` / `region` equals the value, case-insensitive | none |
| `hotspots_only` | `true`: only issuers with `is_hotspot` | FastAPI's bool parsing |
| `top_n` | rows in each chart, default `10`, `1` to `200` | FastAPI's `422` |

`portfolio_id` and `asset_class` filter holdings (so they change `exposure_eur`); `sector`, `region` and
`hotspots_only` filter issuers after D2. KPIs, breakdowns, programme gaps and charts are computed over the issuers
left after all filters.

**D4. Programme gaps.** For each issuer and each `stw_programme_expectations` row with `active = true`, take the issuer's newest
`stw_programme_assessments` row for that `expectation_id` (by `assessed_at`, then `assessment_id`, both descending).
Status scores: `Met` 0, `Partial` 40, `Gap` 75, `Broken` 100; `No Data` is skipped. An issuer's programme score is
the mean of its scored expectations of that programme, rounded to 2 decimals, or null when it has none.
`programme_gaps` in the response is one entry per row of `stw_programmes` with `active = true`, ordered by
`programme_id`: `programme_id`, `label`, `assessed_issuers` (issuers with a non-null score), `flagged_issuers`
(score ≥ 60), `avg_gap_score` (mean of the non-null scores, 2 decimals, null when none).

**D5. Response of `GET /api/portfolio/monitor`** (a Pydantic response model; `openapi.json` and `schema.gen.ts`
regenerated). Requires a signed-in user of any role.

- `currency`: `"EUR"`. `as_of_date`: the greatest latest-snapshot date among the issuers left, `YYYY-MM-DD`, or null.
- `filters`: the five filter values as received (`null` / `false` when absent), plus `top_n`.
- `portfolios`: every row of `portfolios` as `{portfolio_id, name}`, ordered by `portfolio_id`, unfiltered.
- `kpis`: `exposure_eur`, `equity_eur`, `fixed_income_eur`, `financed_emissions_ktco2e` (sums, 2 decimals);
  `waci_tco2e_per_eur_m` (exposure-weighted mean over issuers with a non-null WACI and `exposure_eur > 0`, 2 decimals,
  null when none); `waci_coverage_pct` (their exposure / `exposure_eur` × 100, 2 decimals, `0.0` when
  `exposure_eur` is 0); `issuer_count`; `hotspot_count`; `engaged_exposure_pct` (exposure of issuers with an
  `active_engagement_id` / `exposure_eur` × 100, 2 decimals, `0.0` when `exposure_eur` is 0).
- `issuers`: D2's rows, ordered by `exposure_eur` descending, then `issuer_name` ascending. Not cut by `top_n`.
- `by_sector`, `by_region`: one entry per value: `label`, `exposure_eur`, `weight_pct` (share of `kpis.exposure_eur`,
  2 decimals), `financed_emissions_ktco2e`, `issuer_count`; ordered by `exposure_eur` descending, then `label`.
- `programme_gaps`: D4.
- `charts`: exactly two `PortfolioChartSpec`s, in this order: `exposure_by_sector` (`bar`, `group_by` `sector`,
  `metric` `exposure_eur`) and `emissions_pareto` (`pareto`, `group_by` `issuer`, `metric` `financed_emissions`), each
  built by D7 over the issuers left, with `top` = `top_n`.

With no holdings at all: `200`, `issuers` `[]`, sums `0.0`, counts `0`, `waci_tco2e_per_eur_m` null, `as_of_date`
null, both charts with `data` `[]`.

**D6. `PortfolioChartSpec`.** Fields: `chart_id` (str), `chart_type` (`bar` | `pareto` | `donut` | `trend`), `title`
(1 to 240 chars), `subtitle` (str, default `""`), `currency` (literal `"EUR"`), `metric` (str), `group_by` (str),
`unit` (str), `as_of_date` (str or null), `coverage_pct` (0 to 100 or null), `cli_command` (str or null), `data`
(list of rows `{label: str, value: float, cumulative_pct?: float}`; a row without `cumulative_pct` omits the key in JSON, it is never `null`). Validation: a `unit` containing `$`, `£`, `USD`
or `GBP` (case-insensitive) is rejected; a `currency` other than `EUR` is rejected; a NaN or infinite `value` becomes
`0.0`.

**D7. Chart building** (`metric` × `group_by`), shared by the monitor, the CLI and nothing else:

| `metric` | unit | per issuer | per group (`sector` / `region`) |
|---|---|---|---|
| `exposure_eur` | `EUR` | `exposure_eur` | sum |
| `financed_emissions` | `ktCO2e` | `financed_emissions_ktco2e` | sum |
| `waci` | `tCO2e/EUR m` | `waci_tco2e_per_eur_m` (null → issuer left out) | exposure-weighted mean of the non-null values |
| `composite_risk` | `score` | `composite_risk_score` (null → left out) | exposure-weighted mean of the non-null values |
| `walk_talk_gap` | `score` | `walk_talk_gap` | exposure-weighted mean |

`group_by` is `issuer` (label = `issuer_name`), `sector` or `region`. Rows are ordered by `value` descending, then
`label` ascending, and cut to `top`; values are rounded to 2 decimals. `subtitle` = `As of <as_of_date> · Currency: EUR`
(`As of – · Currency: EUR` when the date is null). For `pareto`, each row also gets
`cumulative_pct` = running sum of `value` / sum of all kept rows' `value` × 100, 2 decimals, and the last row is
exactly `100.0`; when that sum is 0 every `cumulative_pct` is `0.0`. `title` is `"<Metric label> by <Group label>"`
with metric labels `Exposure`, `Financed emissions`, `WACI`, `Composite risk`, `Walk-talk gap` and group labels
`Issuer`, `Sector`, `Region`. `as_of_date` is the monitor's; `coverage_pct` is `kpis.waci_coverage_pct` for `waci`,
else null. `chart_id` is `<metric>_<group_by>_<chart_type>` except for D5's two named charts. `cli_command` is the
exact command that rebuilds the chart:
`arp portfolio chart --type <t> --group-by <g> --metric <m> --top <n>` followed by ` --portfolio <id>`,
` --asset-class <c>`, ` --sector "<s>"`, ` --region "<r>"`, ` --hotspots-only` for each filter that is set, in that
order; sector and region are written as received (not the matched label), with any `"` escaped as `\"`.

**D8. `arp portfolio chart`.** Options: `--type` (default `bar`), `--group-by` (default `issuer`), `--metric` (default
`exposure_eur`), `--top` (default `10`), `--portfolio`, `--asset-class`, `--sector`, `--region`, `--hotspots-only`,
`--export` `json` | `svg` | `png` (default `json`), `--output PATH`. It builds the chart with D3 and D7 against
`ARP_POSTGRES_DSN`. `json` prints `PortfolioChartSpec` as JSON (or writes it to `--output`); `svg` prints or writes the
SVG; `png` needs `--output` and writes PNG bytes. An unknown `--type`, `--group-by`, `--metric`, `--asset-class` or
`--export`, `--top` below 1, an unknown `--portfolio`, or `png` without `--output` prints one line to stderr naming the
bad option and exits `2`. The options are plain strings and integers checked in the command body (no Click `Choice`),
and the lines are exactly: `--type must be one of bar, pareto, donut, trend`, `--group-by must be one of issuer, sector,
region`, `--metric must be one of exposure_eur, financed_emissions, waci, composite_risk, walk_talk_gap`,
`--top must be at least 1`, `--asset-class must be equity or fixed_income`, `--portfolio: unknown portfolio_id '<id>'`,
`--export must be one of json, svg, png`, `--export png needs --output`. `svg` and `png` need `vl-convert-python` from the `reporting` extra; without it the command
prints `install the reporting extra: pip install -e ".[reporting]"` to stderr and exits `2`.

**D9. Vega-Lite.** `to_vega_lite(spec)` returns a Vega-Lite v5 dict: `$schema`
`https://vega.github.io/schema/vega-lite/v5.json`, `data.values` = `spec.data`, `title.text` = `spec.title`,
`title.subtitle` = `spec.subtitle`, with ` · Currency: EUR` appended when it does not already end in `Currency: EUR`. `bar` is a bar per row, `pareto` a bar layer plus a `cumulative_pct` line
layer, `donut` an arc with `innerRadius`, `trend` a line with points. Empty `data` gives a text mark
`No data for this selection`. SVG output has its generated ids renumbered from 1 in order of appearance, so the same
spec renders to the same bytes.

**D10. Ask.** `POST /api/portfolio/ask` keeps its request, validation, audit row and every existing response field.
Its response model becomes a subclass of `QAAnswer`, defined in the router, with one more field `chart_spec`
(`PortfolioChartSpec` or null). For a resolvable answer with `result`: a `bar` chart, one row per `result.rows` entry
(`label` = `group_value`, `value` = `market_value_eur` for `market_value_sum`, `holding_count` for `count`,
`weighted_avg_value` (null → `0.0`) otherwise), ordered and cut to 10 as in D7. For a resolvable answer with `trend`:
a `trend` chart, one row per point (`label` = `as_of`), in date order, with `value` = that point's
`result.total_market_value_eur` for `market_value_sum`, the sum of that point's `result.rows[].holding_count` for
`count`, and for `weighted_avg_datapoint` the mean of that point's `result.rows[].weighted_avg_value` weighted by
`market_value_eur` (rows with a null value left out; `0.0` when
none), 2 decimals.
`unit` is `EUR` for `market_value_sum`, `count` for `count`, else the answer's `unit` (or `score` when it is empty or
contains a currency the D6 check rejects). `title` = `spec.name`, `metric` = `spec.metric`, `group_by` = `spec.group_by` (`as_of` for a trend), `chart_id` =
`ask_<spec.metric>_<chart_type>`, `subtitle` as in D7 with `result.as_of` for a bar chart and the last trend point's
`as_of` for a trend, `cli_command` null (the ask aggregates holdings
through `arp.portfolio.aggregation`, which the CLI does not reproduce). Unresolvable answers: `chart_spec` null.
No model call is added or removed.

**D11. Page.** `frontend/src/features/stewardiq/portfolio-monitor/PortfolioMonitor.tsx`, a new App tab id
`portfolioMonitor` labelled `Portfolio Monitor`, and the screen `["#/portfolioMonitor", "Portfolio Monitor"]` added to
the StewardIQ workspace's `screens` in `frontend/src/lib/processes.ts` after `Drafting`. It calls the monitor and ask
through the typed client (`src/api/typedClient.ts`) and TanStack Query. Top to bottom:

1. Filter bar: `Portfolio` select (`All portfolios` plus each portfolio's `name`), `Asset class` select (`All`,
   `Equity`, `Fixed income`), `Sector` and `Region` selects (`All` plus the labels of `by_sector` / `by_region` from
   the unfiltered load), a `Hotspots only` checkbox. Each change refetches with the matching query parameters.
2. KPI tiles, in order: `Exposure`, `Financed emissions`, `WACI` (with `Coverage <waci_coverage_pct>%` under it),
   `Issuers`, `Hotspots`, `Engaged exposure`.
3. The two charts from `charts`, each with its title, subtitle line (`As of <date> · Currency: EUR`), one horizontal
   bar per row with its label and formatted value (pareto rows also show `<cumulative_pct>% cum.`), and its
   `cli_command` in a code line with a `Copy` button.
4. `Programme gaps` table: programme label, `Assessed`, `Flagged`, `Avg gap` (`–` when null).
5. `Issuers` ledger: columns `Issuer`, `Sector`, `Region`, `Exposure`, `Financed emissions`, `WACI`, `Composite`,
   `Walk-talk gap`, `Status`; a search box filtering by issuer name (case-insensitive substring); clicking the
   `Exposure`, `Financed emissions`, `WACI`, `Composite` or `Walk-talk gap` header sorts by it descending, a second
   click ascending (nulls last both ways); `Status` shows `Hotspot` when `is_hotspot` and `Engaged` when
   `active_engagement_id` is set; the issuer name links to `#/companies/<company_id>`.
6. `Ask the portfolio` box: a text field and an `Ask` button, sending the selected portfolio (if any) as
   `portfolio_ids`; shows `answer_text` and draws `chart_spec` like item 3 when present; an error shows the response's
   `detail`.

Percentages with 1 decimal and `%` (`25.0%`). Numbers: EUR amounts as `EUR 1.23bn` (≥ 1e9), `EUR 12.3m` (≥ 1e6), `EUR 12.3k` (≥ 1e3), else `EUR 12`; ktCO2e and
scores with at most 1 decimal; WACI with its unit `tCO2e/EUR m`. No `$`, `£`, `USD` or `GBP` anywhere on the page.
With no issuers (no holdings linked to a registry company), the page shows `No registry-linked holdings yet.` in
place of the charts and the ledger. Demo holdings seeded by `arp portfolio seed-demo` carry no registry company
(`company_for` never creates one), so on a freshly seeded stack the page shows that message; linking demo data to
the registry is the demo-data work's job, not this spec's.

## Fixture F1 (for the acceptance rows)

Loaded by the test after emptying, with `TRUNCATE ... CASCADE`, exactly these tables: `holdings`, `securities`,
`portfolios`, `field_observations`, `stw_programme_assessments`, `stw_programme_expectations`, `stw_engagements`,
`stw_companies`, `companies`. Then:

- `companies`: Alpha Power (`sector` `Utilities`, `country` `DE`), Beta Steel (`Materials`, `FR`), Gamma Soft
  (`Information Technology`, `US`).
- `portfolios`: `P1` "Fund One", `P2` "Fund Two", both with `tags` `{}`.
- `securities` (each with `company_uuid` of its company, `currency` `EUR`): `A-EQ` equity Alpha, `A-BD` `corporate_bond`
  Alpha, `B-EQ` equity Beta, `C-EQ` equity Gamma.
- `holdings` (`kind` `portfolio`, `market_value_eur` in EUR): `P1` `2026-06-30` `A-EQ` 999,000,000; `P1` `2026-09-30`
  `A-EQ` 100,000,000 and `B-EQ` 50,000,000; `P2` `2026-09-30` `A-BD` 20,000,000 and `C-EQ` 30,000,000.
- `fields` (`kind` `provider`) and `field_definitions` (version 1, `name` = the field id, `data_type` `number`,
  `definition` `{}`), each inserted if missing (`ON CONFLICT DO NOTHING`): `composite_risk_score`,
  `climate_carbon_intensity`, `financed_emissions_factor`, `walk_score`, `talk_score`.
- `field_observations` (`field_version` 1, `source_kind` `provider`, `value_state` `found`, value in `canonical_value`): Alpha `composite_risk_score` 80, `climate_carbon_intensity` 400,
  `financed_emissions_factor` 0.5, `walk_score` 30, `talk_score` 50; Beta `composite_risk_score` 50,
  `climate_carbon_intensity` 200, `financed_emissions_factor` 1.0. Gamma has none.
- `stw_companies`: `company_id` `beta`, `source` `test`, `company_uuid` Beta. `stw_engagements`: `engagement_id` `ENG-B`,
  `source` `test`, `company_id` `beta`, `company_uuid` Beta, `case_status` `Active`; every other column at its default
  (`voice_eligible` and `max_allowed_influence` are generated).
- `stw_programme_expectations`: `E1` and `E2` under `climate`, `title` and `expectation_rule` = their id, `active` true.
  `stw_programme_assessments` (`assessed_by` `analyst`), ids `A1` to `A4`: Alpha `E1` `Met` at `2026-01-01`, Alpha
  `E1` `Broken` at `2026-02-01`, Alpha `E2` `Gap` at `2026-02-01`, Beta `E1` `Partial` at `2026-02-01`.

Expected under F1 without filters: Alpha exposure 120,000,000 (equity 100,000,000, fixed income 20,000,000), Beta
50,000,000, Gamma 30,000,000; total 200,000,000; WACI (120·400 + 50·200) / 170 = 341.18 on 85.00 % coverage;
financed emissions Alpha 60.00, Beta 50.00, Gamma 0.00; Alpha is the only hotspot; Alpha climate score
(100 + 75) / 2 = 87.5, Beta 40.0.

## Acceptance

"Stack" is the app started by `backend/scripts/e2e_stack.sh up`, then F1 loaded into its database (which empties the
tables F1 lists, including the demo data the script seeds), requests sent as an `analyst`. "Empty stack" is the same
with those tables emptied and nothing loaded. "Monitor" is `GET /api/portfolio/monitor` on the Stack. The parent spec's AC-1 to AC-12 also hold for this
PR (parent AC-13 and AC-14 are slice 3 only).

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Stack | Monitor | `200`; `currency` = `EUR`; `as_of_date` = `2026-09-30` | holdout |
| AC-2 | Stack | Monitor | `issuers` has 3 entries, `issuer_name`s in order `Alpha Power`, `Beta Steel`, `Gamma Soft` | holdout |
| AC-3 | Stack | Monitor | Alpha: `exposure_eur` 120000000.0, `equity_eur` 100000000.0, `fixed_income_eur` 20000000.0, `portfolio_ids` `["P1","P2"]`, `portfolios_holding` 2 | holdout |
| AC-4 | Stack | Monitor | Alpha `financed_emissions_ktco2e` 60.0; Beta 50.0; Gamma 0.0 | holdout |
| AC-5 | Stack | Monitor | Alpha `walk_talk_gap` 20.0, `composite_risk_score` 80.0, `waci_tco2e_per_eur_m` 400.0; Gamma `composite_risk_score` null, `waci_tco2e_per_eur_m` null | holdout |
| AC-6 | Stack | Monitor | `is_hotspot` true for Alpha only | holdout |
| AC-7 | Stack | Monitor | Beta `active_engagement_id` = `ENG-B`; Alpha's and Gamma's are null | holdout |
| AC-8 | Stack | Monitor | `kpis`: `exposure_eur` 200000000.0, `equity_eur` 180000000.0, `fixed_income_eur` 20000000.0, `financed_emissions_ktco2e` 110.0 | holdout |
| AC-9 | Stack | Monitor | `kpis`: `waci_tco2e_per_eur_m` 341.18, `waci_coverage_pct` 85.0 | holdout |
| AC-10 | Stack | Monitor | `kpis`: `issuer_count` 3, `hotspot_count` 1, `engaged_exposure_pct` 25.0 | holdout |
| AC-11 | Stack | Monitor | `by_sector` labels in order `Utilities`, `Materials`, `Information Technology` with `weight_pct` 60.0, 25.0, 15.0 | holdout |
| AC-12 | Stack | Monitor | `by_region` labels in order `DE`, `FR`, `US`; `issuer_count` 1 each | holdout |
| AC-13 | Stack | Monitor | `programme_gaps` has 6 entries ordered by `programme_id` (`ai`, `climate`, `governance`, `nature`, `norm_violations`, `supply_chain`); the `climate` entry has `assessed_issuers` 2, `flagged_issuers` 1, `avg_gap_score` 63.75; Alpha's `programme_gaps.climate` = 87.5, Gamma's = null | holdout |
| AC-14 | Stack | Monitor `?portfolio_id=P1` | `issuers` = Alpha (`exposure_eur` 100000000.0, `financed_emissions_ktco2e` 50.0) and Beta (50000000.0); `kpis.exposure_eur` 150000000.0 | holdout |
| AC-15 | Stack | Monitor `?portfolio_id=P2` | Alpha `exposure_eur` 20000000.0 and `is_hotspot` false (20,000,000 < 28,000,000); Gamma 30000000.0 | holdout |
| AC-16 | Stack | Monitor `?asset_class=fixed_income` | `issuers` = Alpha only, `exposure_eur` 20000000.0, `equity_eur` 0.0 | holdout |
| AC-17 | Stack | Monitor `?sector=materials` | `issuers` = Beta only; `kpis.exposure_eur` 50000000.0 | holdout |
| AC-18 | Stack | Monitor `?region=us` | `issuers` = Gamma only | holdout |
| AC-19 | Stack | Monitor `?hotspots_only=true` | `issuers` = Alpha only; `kpis.hotspot_count` 1 | holdout |
| AC-20 | Stack | Monitor `?portfolio_id=NOPE` | `422`; `detail` = `unknown portfolio_id 'NOPE'` | holdout |
| AC-21 | Stack | Monitor `?asset_class=crypto` | `422`; `detail` = `asset_class must be equity or fixed_income` | holdout |
| AC-22 | Stack | Monitor `?top_n=0` and `?top_n=201` | Each `422` | holdout |
| AC-23 | Empty stack | Monitor | `200`; `issuers` `[]`; `kpis.exposure_eur` 0.0; `kpis.waci_tco2e_per_eur_m` null; `as_of_date` null; `charts` has 2 entries, each with `data` `[]` | holdout |
| AC-24 | Test app with `auth_mode` other than `dev`, no `Authorization` header | Monitor | `401` | unit |
| AC-25 | Stack | Monitor | `charts[0]`: `chart_id` `exposure_by_sector`, `chart_type` `bar`, `currency` `EUR`, `unit` `EUR`, `subtitle` `As of 2026-09-30 · Currency: EUR`, `data` = `[{label: Utilities, value: 120000000.0}, {label: Materials, value: 50000000.0}, {label: Information Technology, value: 30000000.0}]` (no other keys per row) | holdout |
| AC-26 | Stack | Monitor | `charts[1]`: `chart_id` `emissions_pareto`, `chart_type` `pareto`, `unit` `ktCO2e`, `data` labels `Alpha Power`, `Beta Steel`, `Gamma Soft`, values 60.0, 50.0, 0.0, `cumulative_pct` 54.55, 100.0, 100.0 | holdout |
| AC-27 | Stack | Monitor | `charts[0].cli_command` = `arp portfolio chart --type bar --group-by sector --metric exposure_eur --top 10` | holdout |
| AC-28 | Stack | Monitor `?portfolio_id=P1&top_n=1` | `charts[1].cli_command` = `arp portfolio chart --type pareto --group-by issuer --metric financed_emissions --top 1 --portfolio P1`; `charts[1].data` has 1 row, `cumulative_pct` 100.0 | holdout |
| AC-29 | F1 loaded at `ARP_POSTGRES_DSN` | `arp portfolio chart --type bar --group-by sector --metric exposure_eur --top 10` | Exit 0; stdout parses as JSON whose `data` equals AC-25's | holdout |
| AC-30 | F1 at `ARP_POSTGRES_DSN` | `arp portfolio chart --group-by region --metric waci` | Exit 0; `data` = `[{label: DE, value: 400.0}, {label: FR, value: 200.0}]`; `coverage_pct` 85.0; `unit` `tCO2e/EUR m` | holdout |
| AC-31 | F1 at `ARP_POSTGRES_DSN` | each of `arp portfolio chart --metric dollars`, `... --type bubble`, `... --top 0`, `... --portfolio NOPE` | Each exits 2; stderr is exactly one line, D8's line for that option (`--metric must be one of ...`, `--type must be one of ...`, `--top must be at least 1`, `--portfolio: unknown portfolio_id 'NOPE'`) | holdout |
| AC-32 | F1 at `ARP_POSTGRES_DSN`, `reporting` extra installed | `arp portfolio chart --group-by sector --export svg` twice | Exit 0; stdout starts with `<svg`; both outputs byte-identical | unit |
| AC-33 | F1 at `ARP_POSTGRES_DSN`, `reporting` extra installed | `arp portfolio chart --export png --output /tmp/c.png` | Exit 0; the file starts with the PNG signature `\x89PNG` | unit |
| AC-34 | `vl_convert` not importable | `arp portfolio chart --export svg` | Exit 2; stderr contains `install the reporting extra` | unit |
| AC-35 | — | `PortfolioChartSpec(chart_id="x", chart_type="bar", title="t", metric="m", group_by="g", unit="USD", data=[])`, then the same with `unit="EUR m$"`, then with `currency="USD"`, then with `chart_type="heatmap"` | Each raises `pydantic.ValidationError`; with `unit="EUR"` and a row value `float("nan")` it validates and the row's `value` is `0.0` | unit |
| AC-36 | Stack with a stub model client that drafts a `market_value_sum` by `sector` query | `POST /api/portfolio/ask` `{"question": "exposure by sector"}` | `200`; `chart_spec.chart_type` `bar`, `chart_spec.unit` `EUR`, `chart_spec.data` labels and values equal the answer's `result.rows` `group_value` / `market_value_eur`, ordered by value descending | unit |
| AC-37 | Same stub, request with `date_range` covering two snapshot dates | `POST /api/portfolio/ask` | `chart_spec.chart_type` `trend`; `data` has one row per `trend` point, labels = their `as_of` in ascending order | unit |
| AC-38 | Stub returns an unresolvable draft | `POST /api/portfolio/ask` | `200`; `resolvable` false; `chart_spec` null | unit |
| AC-39 | Same stub as AC-36 | `POST /api/portfolio/ask` | The response minus `chart_spec` equals `qa_agent.answer_question(...)`'s answer for the same stub and request, dumped to JSON; exactly one `qa_audit` row is written | unit |
| AC-40 | Stack | `POST /api/portfolio/ask` `{"question": "x", "as_of": "2026-13-01"}` | `422`, `detail` = `as_of must be YYYY-MM-DD` (unchanged) | holdout |
| AC-41 | Stack, browser | open `#/stewardiq` | the screens list shows `Portfolio Monitor` right after `Drafting`; clicking it opens `#/portfolioMonitor` | evaluator |
| AC-42 | Stack, browser | open `#/portfolioMonitor` | six KPI tiles in D11's order; `Exposure` reads `EUR 200.0m`; `Hotspots` reads `1`; `Engaged exposure` reads `25.0%` | evaluator |
| AC-43 | Stack, browser | open `#/portfolioMonitor` | two charts titled `Exposure by Sector` and `Financed emissions by Issuer`, three bars each; the pareto's last row shows `100.0% cum.` | evaluator |
| AC-44 | Stack, browser | press `Copy` under the first chart | the clipboard holds AC-27's command | evaluator |
| AC-45 | Stack, browser | choose `Fund One` in `Portfolio` | the ledger shows Alpha Power and Beta Steel only; `Exposure` tile reads `EUR 150.0m` | evaluator |
| AC-46 | Stack, browser | tick `Hotspots only` | the ledger shows Alpha Power only, with `Hotspot` in `Status` | evaluator |
| AC-47 | Stack, browser | click the `Composite` header, then again | first Alpha, Beta, Gamma; then Beta, Alpha, Gamma (null last) | evaluator |
| AC-48 | Stack, browser | type `gam` in the ledger search | the ledger shows Gamma Soft only | evaluator |
| AC-49 | Stack, browser | click `Beta Steel` in the ledger | the address becomes `#/companies/<Beta's company_id>` | evaluator |
| AC-50 | Stack, browser | read the whole page | no `$`, `£`, `USD` or `GBP` appears in its text | evaluator |
| AC-51 | Empty stack, browser | open `#/portfolioMonitor` | the page shows `No registry-linked holdings yet.` and no ledger table | evaluator |
| AC-52 | Stack, browser at 390 px width | open `#/portfolioMonitor` | no horizontal page scroll; the ledger scrolls inside its own box | evaluator |
| AC-53 | This PR | `git diff --name-only origin/main -- backend/migrations/versions backend/arp/db/postgres_models.py` | Empty | unit |
| AC-54 | This PR | `git grep -n -i -e coverage_tier -e escalation_step -e ballot -e heatmap -e gorules -e region_barrier -e pin_chart -- backend/arp/domains/stewardiq/portfolio_monitor frontend/src/features/stewardiq/portfolio-monitor` | Exit 1 | unit |
| AC-55 | This PR | `git grep -n "domains.stewardiq" -- backend/arp/portfolio backend/arp/schemas` | Exit 1 | unit |
| AC-56 | Stack | `GET /api/portfolio/portfolios` | `200`; `[{"portfolio_id":"P1","name":"Fund One","tags":[]},{"portfolio_id":"P2","name":"Fund Two","tags":[]}]` | holdout |
| AC-57 | Stack, browser | open `#/portfolio-monitoring` | it shows the tabs `Alerts` and `Company profiles`, as on `main`; `#/portfolio-monitoring/ask` and `#/portfolio-monitoring/holdings` open Ask the Portfolio and Holdings Intake (amended 2026-11-29: matches `SHOWN_SUB_TABS` on `main`) | evaluator |
| AC-58 | This PR | `git diff origin/main -- frontend/package.json \| grep -i '^+.*vega'` | Exit 1 (no Vega package in the frontend) | unit |
| AC-59 | This PR | `git grep -n -e 'ledger.csv' -e 'cli-chart' -- backend/arp frontend/src` | Exit 1 | unit |

Must not change: the ask's existing fields, validation and audit (AC-39, AC-40); Risk Monitoring and the portfolio
list (AC-56, AC-57); schema and ORM (AC-53); removed features stay removed (AC-54, parent AC-2 to AC-4, AC-8, AC-9).

## Non-goals

- Heatmaps, the region-barrier matrix, `ledger.csv`, `cli-chart`, chart pinning (anti-goals above).
- A model-free ask, a new model call, or a `cli_command` for ask charts (D10).
- `group_by` `portfolio`, `programme` or `asset_class` in charts; `bubble`, `stacked` or `heatmap` chart types.
- The Navigation slice (11): only one tab and one workspace screen are added here.
- Demo data for walk/talk scores or programme assessments; the monitor shows what the database holds.
