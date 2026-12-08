# Risk factors as facts on the company page

Status: Approved by owner (29 Nov 2026, 09:10 Berlin, on PR #133 at 467f3ff). Revised for slice 2 (cleaner headings,
new counts, `Show all` button) approved by owner (29 Nov 2026, 13:06 Berlin, on PR #164 at 3e7db9d).
Slug: `company-risk-facts`
Risk: this spec PR is `risk:low`. The build is one PR, `risk:normal` (a CLI import, one read endpoint, one company-page
section; no migration, no auth, no money path).
Size: S. Builds on `theme-risk-mode` slice 1 (`backend/arp/risk_view/`, merged) and the semantic layer slice 2
(`query_facts`, `search_metrics`, merged). Needs PR #129 (`demo-data/us-risk-factors/`) merged first. PR #128 (section
finder fix) is needed only to regenerate the views, not by this build. Demo exception from the feature freeze until
Mon 30 Nov 12:00 Berlin (owner, 29 Nov).

## Decisions for the owner

None needed a question; the defaults below are approved with the spec.

## Why

`arp risk-view` writes each 10-K's Item 1A risks to a JSON file (`demo-data/us-risk-factors/views/<TICKER>/<FY>.json`,
20 US companies, 563 risks, 272 grounded mitigation quotes). Nothing reads those files back: the risks are not in the
fact ledger, so the company page does not show them and the agent's `query_facts` cannot find them.

## What the user can do afterwards

1. Run `arp risk-view import --dir demo-data/us-risk-factors` once. The 20 companies exist in the company registry,
   each with its 10-K as a document, and every risk and mitigation is a fact.
2. Open `#/companies/TICKER:OXY` and read a "Risk factors" section below Transition: each risk's heading verbatim, its
   theme and 10-K sub-heading, the mitigations the filing states, a theme filter and a link to the 10-K on sec.gov.
3. See the same risks in the page's Facts table, open a risk's fact trail and from there the 10-K.
4. Ask the agent about them: `search_metrics` lists the three risk fields and `query_facts` returns the risks.

## What exists today (`origin/main` `5afd0c0`)

- `backend/arp/risk_view/` builds the view; `backend/arp/cli/risk_view.py` has `run`, `batch`, `golden`. The CLI
  callback in `backend/arp/cli/__init__.py` skips the Postgres check for every `risk-view` command ("local files only").
- View JSON: `{company_id, fiscal_year, source, status, risks: [{id, heading, category, theme, section, change,
  prior_id, mitigations: [{quote, section}]}], dropped_quotes}`. `id` is `r1`, `r2`, … in filing order. `theme` is a
  key of `backend/arp/risk_view/data/themes.json` or `other`.
- `demo-data/us-risk-factors/companies.csv` (`ticker,name,sector,sub_industry,cik`) and `filings.json` (per company:
  `ticker`, `cik`, `accession`, `filing_date`, `fiscal_year`, `source_url`). Every `source_url` file name ends
  `-YYYYMMDD.htm`, the period end of the report (e.g. `oxy-20251231.htm`, `orcl-20260531.htm`).
- Fact ledger: `arp.db.observations.record` writes `field_observations`, `value_citations` and `company_facts`;
  `route=auto_accept` gives status `auto_accepted`. The current-fact key is (company, field, `period_end`, `basis`).
- Schemas: `arp.db.fields` registry `save` / `release`; only released extracted fields are in the metric catalog, and
  `query_facts` refuses a field id not in the catalog (`unknown field or metric`).
- Company page `frontend/src/pages/Company.tsx`: header, `TransitionSection`, Facts table (`FactsTable`, 500 rows),
  trail drawer (`FactTrailPanel`). A citation with no stored file and an `http(s)` `source_url` opens that URL in a
  new tab. `GET /api/companies/{ref}/facts` and the trail come from `arp/db/company_view.py`.
- Company refs: a UUID or `<SCHEME>:<value>` (`resolve_ref`). Unknown ref → HTTP 404 `Company not found`.

## Goals

- G1 One command imports a risk-view directory into the fact ledger, registering companies and filings, and is
  idempotent.
- G2 Each risk, its theme and each mitigation is a fact with a citation to the 10-K, so the Facts table, the fact
  trail and `query_facts` show it with no change to those.
- G3 A "Risk factors" section on the company page, below Transition.
- G4 The showcase loader runs the import as one step.

## Non-goals

- No change to how `arp risk-view run|batch` extract risks, or to the view JSON.
- No raw 10-K files stored; the document row carries only the sec.gov URL.
- No ISIN/LEI lookup and no rows in the holdings identifier map (`/api/security-master`); the companies get
  `TICKER`, `CIK` and `UNIVERSE` identifiers only.
- Risks that disappear from a later view are not closed; a re-import only adds or supersedes.
- No year-on-year display (`change`, `prior_id` are not imported).

## Anti-goals (must stay true)

- Every imported fact has a primary citation whose document has the filing's `source_url`.
- Companies with no risk facts look exactly as before: no Risk factors heading, no empty box.

## Design

### Fields (schema `sch_risk_factors_v1`, saved and released by the import)

| `field_id` | name | `description` | `data_type` | value | `basis` |
|---|---|---|---|---|---|
| `risk_factor` | Risk factor | A risk the company names in its 10-K Item 1A, as its heading verbatim. | `string` | the risk's `heading`, verbatim | risk `id` (`r1`) |
| `risk_factor_theme` | Risk factor theme | The house theme of a risk factor (`themes.json` key or `other`). | `enum`, `allowed_values` = the 10 keys of `themes.json` in file order, then `other` | the risk's `theme` | risk `id` |
| `risk_mitigation` | Risk mitigation | A mitigation the 10-K states for a risk factor, quoted verbatim from that risk's text. | `string` | the mitigation `quote`, verbatim | `<risk id>.m<n>`, `n` from 1 in file order (`r1.m1`) |

Every field has `extraction_instructions="Imported from arp risk-view; not extracted."` and `version=1`. Schema:
`schema_id="sch_risk_factors_v1"`, `name="Risk factors (10-K Item 1A)"`. The import saves the schema with these three fields (version 1) and releases it when no released version exists; a
released schema with the same fields is left as is; a released version with other fields gets the new fields saved as
the next version, which the import releases. `released_by="risk_view_import"`. Every observation: `source_kind="extraction"`, `run_id=null`,
`route="auto_accept"`, `value_state="found"`, `method="risk_view_import"`, `period_end` = the `YYYYMMDD` of the
filing's `source_url` file name.

### Companies and documents

For each `companies.csv` row: `resolve_company` with `company_id=<ticker>` (stored as the `UNIVERSE` identifier),
`name`, `cik` (the csv value, else `filings.json`'s), `country="US"`, `sector=<csv sector>`. Matching uses `CIK` and
`UNIVERSE` only, as `resolve` does (it never matches on TICKER), so an existing company with that CIK or universe id
is reused, not duplicated. After that the import adds an active `company_identifiers` row `TICKER`/`<ticker>` for the
company when it has no active `TICKER` identifier and no other company holds that active `TICKER` value (then it
prints `warn <TICKER>: ticker held by another company` and adds none), so `TICKER:<ticker>` opens the company page. When `resolve_company` reports a conflict (its identifiers match more than
one registered company), the import prints `skip <TICKER>: identifiers match more than one registered company`,
imports nothing for that ticker and exits 1 at the end.

For each filing: one document, `doc_id="sec-<accession>"`, `doc_type="10-K"`, `title="<name> 10-K FY<fiscal_year>"`
(e.g. `Occidental Petroleum Corp. 10-K FY2025`), `content_key=<accession>`, `source_url=<source_url>`,
`local_path=null`. An existing row with that `doc_id` is left as is (insert, on conflict do nothing).

### Citations

Each fact's observation gets one primary citation to the filing's document: `quote` = the fact's value for
`risk_factor` and `risk_mitigation`, the risk's heading for `risk_factor_theme`; `grounded=true`; `page=null`;
`location` = `Item 1A › <category>` when the risk has a shown category, else `Item 1A`.

**Shown category.** The view's `category` after trimming, kept only if it starts with an ASCII capital letter, does
not end with `.` or `:`, and its casefold is not `table of contents`, `risk factors summary`,
`consolidated financial statements`, `k factors` or the company's `companies.csv` name. Otherwise there is none
(`clean_category()` in `arp/risk_view/facts_import.py`). On the demo data 514 of 563 risks keep a category.

### Import command

`arp risk-view import --dir <dir>` (needs `ARP_POSTGRES_DSN`; the CLI callback stops skipping the Postgres check for
this one subcommand). Code: `backend/arp/risk_view/facts_import.py`, called from `backend/arp/cli/risk_view.py`. It
reads `companies.csv`, `filings.json` and every `views/<TICKER>/<FY>.json` in ticker order, in one transaction per
company, and prints one line per company, then a total:

```
ok OXY: 17 risks, 3 mitigations, 37 facts (37 new)
...
20 companies, 563 risks, 272 mitigations, 1398 facts (1398 new)
```

`new` counts facts whose current value was inserted or superseded by this run. Before calling `record`, the import
drops each observation whose key (company, field, `period_end`, `basis`) already has a current fact with an equal
value; only the rest go to `record` (which, with `run_id=null`, would otherwise always insert an observation). So a
second run adds no `field_observations`, `value_citations` or `company_facts` row. A view
whose ticker has no `companies.csv` row or no `filings.json` entry prints `skip <TICKER>: not in companies.csv` or
`skip <TICKER>: no filing in filings.json`; the others still import, and the command exits 1. A view with
`status` other than `ok` prints `skip <TICKER>: status <status>` and exits 1 at the end too.

### Read endpoint

`GET /api/companies/{ref}/risk-factors` (router `companies.py`, reader `company_view.risk_factors`), response model
`CompanyRiskFactors`:

```json
{
  "filing": {"doc_id": "sec-…", "title": "Occidental Petroleum Corp. 10-K FY2025", "source_url": "https://…", "period_end": "2025-12-31"},
  "risks": [
    {"fact_id": 1, "risk_id": "r1", "heading": "Volatile global …", "theme": "market", "category": null,
     "mitigations": [{"fact_id": 2, "quote": "Management may choose …"}]}
  ]
}
```

Current facts only, for the newest `period_end` that has `risk_factor` facts. `risks` in numeric risk-id order
(`r2` before `r10`); `mitigations` in `n` order; `theme` from the same basis's `risk_factor_theme` fact (`other` if
missing); `category` = the shown category from the citation `location` (text after `Item 1A › `), else null; `filing`
= the document of the risks' citations. No risk facts → `{"filing": null, "risks": []}`. Unknown ref → HTTP 404
`Company not found`. OpenAPI export, `npm run gen:api` and a `frontend/src/api/contract.ts` line as the repo's API
contract rule says.

### Company page section

New `frontend/src/pages/company/RiskFactorsSection.tsx`, rendered in `Company.tsx` directly after
`TransitionSection` and before Facts, only when the response has at least one risk (while loading or on error it
renders as Transition does: `Loading…` status line, or the error in `role="alert"`).

- `<h2>` `Risk factors`.
- Meta line: `<n> risks from the 10-K for the period ending <period_end> · <m> with mitigations` (`<m>` = number of
  risks with at least one mitigation), then a link
  `Open 10-K on sec.gov` (`href` = `filing.source_url`, `target="_blank"`, `rel="noopener"`).
- A `<select>` labelled `Theme`: first `All themes (<n>)`, then one option per theme present, `<Label> (<count>)`,
  sorted by count descending, then by key alphabetically. Label = key with `_` as a space and the first letter capital
  (`climate_transition` → `Climate transition`). Choosing one shows only that theme's risks; the meta line always shows the unfiltered totals.
- One list item per risk, in response order: the heading in quotation marks (“…”); below it a muted line
  `<Label>` or `<Label> · <category>`; then each mitigation as `Mitigation: “<quote>”`; a `Trail` button that opens
  the risk's `risk_factor` fact in the existing trail drawer.
- When more than 10 risks match the chosen theme, only the first 10 show, followed by a button
  `Show all <k> risks` (`<k>` = the matching count) that shows the rest; changing the theme shows the first 10 again.
- At 390 px wide the page has no horizontal scroll.

### Showcase loader

`backend/scripts/load_showcase_pack.py` gets a last step `us_risk_factors`: runs
`python -m arp risk-view import --dir <repo>/demo-data/us-risk-factors` with the loader's own environment (it needs
`ARP_POSTGRES_DSN`, as every other `arp` command) and reports
`ok us_risk_factors: <the command's last line>`, or `FAIL us_risk_factors: <last stderr or stdout line>` on a
non-zero exit.

## Acceptance

Stack: `backend/scripts/e2e_stack.sh up` (dev auth). **Import I**: on that stack's database,
`cd backend && arp risk-view import --dir ../demo-data/us-risk-factors` (PR #129's files) has run once. OXY figures
below come from `demo-data/us-risk-factors/views/OXY/2025.json`: 17 risks, 3 mitigations (on `r1`, `r10`, `r17`),
`r1` heading `Volatile global and local commodity pricing strongly affects the Company’s results of operations.`,
theme `market`, category null, mitigation `Management may choose to put hedges in place in the future for oil, NGL and
natural gas commodities.`; `r2` category null.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Stack database with no risk facts | Run Import I | Exits 0; the last line is `20 companies, 563 risks, 272 mitigations, 1398 facts (1398 new)`; one line reads `ok OXY: 17 risks, 3 mitigations, 37 facts (37 new)` | holdout |
| AC-2 | After AC-1 | Run Import I again | Exits 0; the last line is `20 companies, 563 risks, 272 mitigations, 1398 facts (0 new)`; the row counts of `field_observations`, `company_facts`, `companies`, `documents` and `value_citations` are unchanged | holdout |
| AC-3 | After Import I | `GET /api/companies/TICKER:OXY` | HTTP 200; `name="Occidental Petroleum Corp."`; `identifiers` contains `TICKER`/`OXY`, `CIK`/`797468` and `UNIVERSE`/`OXY` | holdout |
| AC-4 | A company already registered with `CIK` `797468` (name `Occidental`) before Import I | Run Import I; `GET /api/companies?q=Occidental` | Exactly 1 hit; its id equals the earlier company's id | holdout |
| AC-5 | After Import I | `SELECT doc_id, doc_type, title, source_url FROM documents WHERE doc_id='sec-0001628280-26-009059'` | One row: `10-K`, `Occidental Petroleum Corp. 10-K FY2025`, `https://www.sec.gov/Archives/edgar/data/797468/000162828026009059/oxy-20251231.htm` | holdout |
| AC-6 | After Import I | `GET /api/companies/TICKER:OXY/facts?limit=500` | 37 rows: 17 `risk_factor`, 17 `risk_factor_theme`, 3 `risk_mitigation`; all `period_end="2025-12-31"`, `status="auto_accepted"`, `source_label="Occidental Petroleum Corp. 10-K FY2025"` | holdout |
| AC-7 | After Import I | Same call as AC-6 | The `risk_factor` row with `basis="r1"` has the r1 heading as `value`; the `risk_factor_theme` row with `basis="r1"` has `value="market"`; the `risk_mitigation` row with `basis="r1.m1"` has the r1 mitigation as `value` | holdout |
| AC-8 | After Import I | `GET /api/facts/{fact_id}/trail` for the `r1` `risk_factor` fact | 1 version; its primary citation has `quote` = the r1 heading, `grounded=true`, `page=null`, `source_url` = the OXY URL of AC-5 | holdout |
| AC-9 | After Import I | `GET /api/semantic/metrics?q=risk` | HTTP 200; contains `risk_factor` (name `Risk factor`), `risk_factor_theme` (name `Risk factor theme`) and `risk_mitigation` (name `Risk mitigation`), each with `aggregation_policy="non_additive"` | holdout |
| AC-10 | After Import I; OXY's company UUID `<O>` | `POST /api/semantic/query/facts` `{"company_ids": ["<O>"], "field_ids": ["risk_factor"]}` | HTTP 200; 17 rows, `basis` values `r1`…`r17`, each `tier="auto_accepted"`; the `r1` row's `value` is the r1 heading | holdout |
| AC-11 | After Import I; `<O>` as AC-10 | `POST /api/semantic/query/facts` `{"company_ids": ["<O>"], "field_ids": ["risk_mitigation"], "include_citations": true}` | 3 rows with `basis` `r1.m1`, `r10.m1`, `r17.m1`; each has one citation whose `quote` equals the row's `value` | holdout |
| AC-12 | After Import I | `GET /api/companies/TICKER:OXY/risk-factors` | HTTP 200; `filing.title="Occidental Petroleum Corp. 10-K FY2025"`, `filing.period_end="2025-12-31"`, `filing.source_url` = AC-5's URL; `risks` has 17 entries with `risk_id` `r1`…`r17` in that order | holdout |
| AC-13 | After Import I | Same call as AC-12 | `risks[0]` = `risk_id "r1"`, the r1 heading, `theme "market"`, `category null`, one mitigation with the r1 quote and a non-null `fact_id`; `risks[1].category` is null | holdout |
| AC-14 | After Import I | `GET /api/companies/TICKER:CVX/risk-factors` | 16 risks; `category="BUSINESS AND OPERATIONAL RISK FACTORS"` on r1–r9, `category="LEGAL, REGULATORY AND ESG-RELATED RISK FACTORS"` on r10–r15 and `category="GENERAL RISK FACTORS"` on r16 | holdout |
| AC-15 | — | `clean_category(x, "Chevron Corp.")` for x = `" Legal and Regulatory Risks "`, `"Table of Contents"`, `"effectively."`, `"•"`, `"“—Climate Change”"`, `None`; and `clean_category("Acme Holdings", "Acme Holdings")` | `"Legal and Regulatory Risks"`, then `None` for each of the other six | unit |
| AC-32 | — | `build_risk_view` on small 10-K HTML fixtures | One heading split over bold runs of one paragraph is one risk (`CO<sub>2</sub>` reads `CO₂`); intro lines, group headings longer than 40 characters and colon run-ins set the category; a quoted cross-reference (`See “—…”`) and a forward-looking-statements heading are not risks; a risk sentence followed by sub-headings keeps them in its body; `We may have additional tax liabilities.` is a risk; a heading seen 3 times or more, or with fewer than 3 letters, is skipped | unit |
| AC-30 | After Import I | Count current `company_facts` rows of the three fields whose observation has no primary `value_citations` row joined to a `documents` row with non-null `source_url` | 0 (of 1398 current facts of the three fields) | holdout |
| AC-31 | After Import I | `GET /api/companies/TICKER:CVX` | HTTP 200; `name="Chevron Corp."`; `identifiers` contains `TICKER`/`CVX` | holdout |
| AC-16 | A registered company with no risk facts | `GET /api/companies/{ref}/risk-factors` | HTTP 200; body exactly `{"filing": null, "risks": []}` | holdout |
| AC-17 | — | `GET /api/companies/TICKER:NOPE/risk-factors` | HTTP 404; `detail="Company not found"` | holdout |
| AC-18 | A directory like `demo-data/us-risk-factors` plus `views/ZZZ/2025.json` (status `ok`, 1 risk) and no `ZZZ` row in `companies.csv` | `arp risk-view import --dir <that dir>` | Exits 1; prints `skip ZZZ: not in companies.csv`; the other 20 companies print `ok` lines | holdout |
| AC-19 | Stack database with no risk facts; a directory with the `companies.csv` and `filings.json` of `demo-data/us-risk-factors` and one view, `views/OXY/2025.json`, with `status` `"no_section"` | `arp risk-view import --dir <that dir>` | Exits 1; prints `skip OXY: status no_section`; afterwards no `risk_factor` fact exists for OXY | holdout |
| AC-20 | After Import I; `ARP_POSTGRES_DSN` set | `load_showcase_pack.py --only us_risk_factors` | Exits 0; prints `ok us_risk_factors: 20 companies, 563 risks, 272 mitigations, 1398 facts (0 new)` | unit |
| AC-20b | `ARP_POSTGRES_DSN` unset | `load_showcase_pack.py --only us_risk_factors` | Exits 1; prints `FAIL us_risk_factors: ARP_POSTGRES_DSN is required: Postgres is the system of record.` | unit |
| AC-21 | After Import I; 1280 px wide | Open `#/companies/TICKER:OXY` | Below the Transition section, before Facts: heading `Risk factors`; meta line `17 risks from the 10-K for the period ending 2025-12-31 · 3 with mitigations`; link `Open 10-K on sec.gov` to AC-5's URL opening in a new tab | evaluator |
| AC-22 | Same as AC-21 | Read the Risk factors list | 10 items in order r1…r10, then a button `Show all 17 risks`; after pressing it 17 items r1…r17. The first shows “<r1 heading>”, the muted line `Market`, and `Mitigation: “<r1 mitigation>”` | evaluator |
| AC-22b | After Import I; 1280 px wide | Open `#/companies/TICKER:CVX` and read the first Risk factors item | Its muted line is `Market · BUSINESS AND OPERATIONAL RISK FACTORS` | evaluator |
| AC-22c | After Import I | `GET /api/companies/TICKER:XOM/risk-factors`, then open `#/companies/TICKER:XOM` | API: 2 risks, 1 of them with mitigations (5 quotes in all); page meta line `2 risks from the 10-K for the period ending 2025-12-31 · 1 with mitigations` | evaluator |
| AC-23 | Same as AC-21 | Open the `Theme` select, choose `Regulation (4)` | Options start `All themes (17)`, then exactly `Financial (4)`, `Regulation (4)`, `Market (2)`, `Other (2)`, `Climate transition (1)`, `Cyber (1)`, `Geopolitical (1)`, `Supply chain (1)`, `Water (1)`; after the choice exactly 4 risks show | evaluator |
| AC-24 | Same as AC-21 | Press `Trail` on r1, then the citation in the drawer | The fact trail drawer opens for the r1 `risk_factor` fact showing the r1 heading as quote; the citation opens AC-5's URL in a new tab | evaluator |
| AC-25 | A company on the stack with no risk facts (any company `GET /api/companies` returns that is not one of the 20 tickers; the evaluator registers one if there is none) | Open its company page | No `Risk factors` heading and no empty box anywhere on the page | evaluator |
| AC-26 | Same as AC-21, 390 px wide | Open the page and scroll the Risk factors section | No horizontal page scroll; headings and quotes wrap | evaluator |

**Must not change (regression rows):**

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-27 | No Postgres DSN set | `arp risk-view run --help` and `arp risk-view batch --manifest m.csv --out o` with a missing file in `m.csv` | Both run without the Postgres error; `batch` prints `Missing file: <path>` and exits 1, as today | unit |
| AC-28 | Any company | `GET /api/companies/{ref}/facts`, `GET /api/companies/{ref}/transition`, `GET /api/facts/{fact_id}/trail` | OpenAPI response schemas of all three endpoints identical to `origin/main` | unit |
| AC-29 | This PR merged | `python3 .github/scripts/arch_guard.py --strict`; `cd backend && ruff check .` | Both exit 0 | unit |

## Slices

| # | Size | PR contents | Risk | Rows |
|---|---|---|---|---|
| 1 | S | `arp/risk_view/facts_import.py`, `import` command in `arp/cli/risk_view.py` and its Postgres check in `arp/cli/__init__.py`, `company_view.risk_factors` + `GET /api/companies/{ref}/risk-factors`, OpenAPI + generated types + contract line, `RiskFactorsSection.tsx` in `Company.tsx`, `us_risk_factors` step in `load_showcase_pack.py`, tests. Needs `UI review (factory)` | `risk:normal` | AC-1 to AC-31 (with AC-20b, AC-22b, AC-22c) |
| 2 | S | Heading rules in `arp/risk_view/view.py`, `demo-data/us-risk-factors/rebuild_views.py` and the rebuilt views (no new model calls: the earlier mitigation quotes and themes are carried over), new counts in tests, `Show all` button and clickable link and `Trail` styling. Needs `UI review (factory)` | `risk:normal` | AC-1, AC-2, AC-13, AC-14, AC-20, AC-22, AC-30, AC-32 changed; the rest re-run |
