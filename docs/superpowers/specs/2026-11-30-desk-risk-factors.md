# Research Desk answers from 10-K risk factors

Status: Approved by the thread on 2026-11-30 after spec-critic findings were resolved. Basis: the owner's standing rule
of 2026-11-28 23:37 Berlin, re-confirmed 2026-11-29 12:40 Berlin ("threads approve specs themselves after resolving all
spec-critic findings"); the owner chose this feature ("Option 1") in the project chat on 2026-11-30.
Slug: `desk-risk-factors`
Risk: `risk:normal` (read-only use of existing facts; no migration, no auth, no money path).
Size: S, one PR. Builds on `research-desk-wave1` and `company-risk-facts`.

## Why

The demo package holds the risk factors of 20 US companies from their 10-Ks (563 risks, 272 mitigations, imported by
`arp risk-view import` as `company_facts`). Today only the company page shows them. Research Desk, the chat that
checks every sentence against its sources, cannot answer "Which US companies name tariffs as a risk, and how do they
mitigate it?" from them.

## What the user can do afterwards

1. Open `#/argus/desk`. Each company that has 10-K risk factors shows `N 10-K risks` in "Saved company data", and one
   button adds all of them to the scope.
2. Ask a question in English about risks. The answer cites risk factors as sources of kind `risk_factor`
   ("10-K risk factor"), each sentence checked word for word like any other source.
3. Open a citation and follow a link to the 10-K on sec.gov.

## What exists today (`origin/main` `37275a1`)

- `arp/research_desk/turn.py`: a turn picks reports (`_pick_sources`) and saved rows (`_saved_sources`: reviewed values,
  XBRL facts, best `MAX_SAVED_ROWS = 20` by BM25), the model writes from numbered sources, `check_answer` checks
  every sentence. A source that is not a report is checked against its `text` only (`(text, [], 0)`).
- `GET /api/desk/companies` lists a company only when it has reports, reviewed values or XBRL facts.
- `arp/db/company_view.py::risk_factors(session, company_id)` returns a company's current risks of the newest period,
  each with heading, theme, category, mitigations, and the filing (title, `source_url`, `period_end`).
- A company's key in the Desk is its `UNIVERSE` identifier, else its id. The import registers each company with
  `UNIVERSE` = ticker, so the key is the ticker (`CVX`).

## Goals

- G1 A scope company's current 10-K risks are sources of a turn, one source per risk, with its theme, category and
  mitigations in the source text.
- G2 A scope of 20 companies still yields risks from many companies (at most 3 per company).
- G3 A company with only risk facts (no reports) can be picked and asked about.
- G4 The start page shows the count and one button adds every company that has risks.
- G5 The citation panel labels the source and links to the 10-K.

## Non-goals

- No change to the sentence check, the model prompt, retrieval of reports, reviewed values or XBRL rows.
- No German-language matching: retrieval is keyword based on the English filing text.
- No year-on-year risks, no theme filter, no new scope kind, no migration, no new endpoint.

## Anti-goals (must stay true)

- The model never decides a sentence's status (research-desk-wave1 AC-21 to AC-24).
- A chat whose scope has no risk facts behaves exactly as before.
- The cap of 20 saved rows (`MAX_SAVED_ROWS`) for reviewed values and XBRL facts is unchanged; risks have their own.

## Design

**Source rows.** `research_desk/turn.py` gets `_risk_sources(keys, question)`. For each scope company key it finds the
company (same key rule as `company_names`) and calls `risk_factors`. Each risk becomes a row
`{"kind": "risk_factor", "company_id", "company_name", "risk_id", "theme", "category", "period_end", "filing_title",
"source_url", "text", "used": False}`. `text` is
`<company> · 10-K <period_end> · risk <id> · theme <theme> · <category, when there is one> · Risk factor: <heading>`
followed by ` · Mitigation: <quote>` once per mitigation. The question becomes search terms with `re.findall(r"\w+", question)` minus a short list of phrasing words (`which`, `who`,
`how`, `they`, `companies`, `name`, `mention`, `us` ...) and of words every row holds (`risk`, `factor`, `mitigate`,
`mitigation`), minus words that occur in more than a quarter of the rows (at least 3); if nothing is left, all words are
kept; a question with no word left gives no risk source. Without this, the filler words of a natural question rank unrelated risks above the right ones. the rows are ranked with
`select_relevant_chunks(max_chunks=<all rows>, require_hit=True, fallback_to_all=False)` (BM25), then at most `MAX_RISK_PER_COMPANY = 3` per company in rank order, at most
`MAX_RISK_ROWS = 18` in all. Source numbers `n` run: report passages, then reviewed values and XBRL rows, then risks. So a question with no keyword hit adds none.
`saved_rows` in the `pick_sources` stage detail counts reviewed values, XBRL rows and risks together (no new key), and a scope that has risks but no reports
no longer ends in "I found no reports or saved data in this chat's scope."

**Companies list.** `GET /api/desk/companies` items gain `risk_factors: int` (count of current, i.e. `valid_to` null, `risk_factor` facts of
the company's newest `period_end`; 0 when none). A company with `risk_factors > 0` is listed even without reports, and `limit` stays 20 by
default, max 100.

**Frontend.** `DeskStart`: the count line reads `… · N 10-K risks` when N > 0; a button `Add all N companies with 10-K
risks` (N = companies with `risk_factors > 0` from one list call with limit 100; shown only when N ≥ 1; at most the first
50 by name, the scope limit) adds those not yet in the scope as company chips, keeping chips already there; one more "Try" chip: `Which companies name cybersecurity as a risk, and how do they mitigate it?`.
`CitationPanel`: kind label `10-K risk factor`; the subtitle reads `10-K <period_end>`; when the source has a
`source_url`, a link `Open the 10-K` opens it in a new tab (`rel="noreferrer"`).

**Contract.** Run `export_openapi.py` and `npm run gen:api`; add the line in `frontend/src/api/contract.ts` only if
`tsc -b` asks for it.

## Acceptance

Unit fixtures (the `pg` test database, stand-in model, `research_desk` hybrid and rerank off):
`CVX` (UNIVERSE identifier `CVX`, name `Chevron Corp.`) with current facts for period 2025-12-31: r1 heading
`Tariff exposure raises our costs.` theme `geopolitical`, category `Operations`, one mitigation `We diversify suppliers.`;
r2 heading `Weather disrupts sites.` theme `climate_physical`, no category, no mitigations; r3 heading
`Tariff rules change often.` theme `geopolitical`, no category, with two mitigations `We hedge.` and `We lobby.`; plus an older period-2024 `risk_factor` fact
and a superseded (`valid_to` set) `risk_factor` fact. Filing: title `Chevron Corp. 10-K FY2025`, `source_url`
`https://www.sec.gov/x/cvx-20251231.htm`. `BETA`: one text report, no risk facts. `ONLYRISK`: risk facts, no reports.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | CVX fixture | `GET /api/desk/companies?q=CVX` | The CVX item has `risk_factors=3` (older-period and superseded facts not counted); `GET ...?q=BETA` gives `risk_factors=0` | unit |
| AC-2 | ONLYRISK with 2 current risks, no reports | `GET /api/desk/companies?q=ONLYRISK` | Listed with `reports=0`, `reviewed_values=0` and `risk_factors=2` | unit |
| AC-3 | Scope `CVX` | Ask `What about tariff exposure?` | `GET /api/desk/turns/{id}`: `sources` has exactly 2 entries of `kind="risk_factor"`, `risk_id` `r1` and `r3`, in that order after any other sources | unit |
| AC-4 | AC-3 | Read the r1 source | `company_name="Chevron Corp."`, `period_end="2025-12-31"`, `source_url="https://www.sec.gov/x/cvx-20251231.htm"`, `text="Chevron Corp. · 10-K 2025-12-31 · risk r1 · theme geopolitical · Operations · Risk factor: Tariff exposure raises our costs. · Mitigation: We diversify suppliers."` | unit |
| AC-5 | AC-3 | Read the r3 source | `text="Chevron Corp. · 10-K 2025-12-31 · risk r3 · theme geopolitical · Risk factor: Tariff rules change often. · Mitigation: We hedge. · Mitigation: We lobby."` | unit |
| AC-6 | Scope `CVX` | Ask `Is there weather risk?` | One `risk_factor` source, `risk_id="r2"`, `text="Chevron Corp. · 10-K 2025-12-31 · risk r2 · theme climate_physical · Risk factor: Weather disrupts sites."` | unit |
| AC-7 | AC-3 and the stand-in answer has one sentence quoting `Tariff exposure raises our costs.` from source 1 | The turn finishes | Sentence `status="found"`; its citation `grounded=true`, `source_kind="risk_factor"`; source 1 `used=true` and source 2 `used=false` | unit |
| AC-8 | Scope of 7 companies, each with 5 risks that match the question | Ask a question every risk matches | Exactly 18 `risk_factor` sources, at most 3 from any one company and exactly 3 from at least one | unit |
| AC-9 | Scope of 4 companies, each with 5 matching risks | Same | Exactly 12 `risk_factor` sources | unit |
| AC-10 | Scope `ONLYRISK` | Ask a question that matches one of its risks | Turn `status="done"`; the first sentence is not `I found no reports or saved data in this chat's scope.`; `stages[0].detail` is `{"companies": 1, "documents": 0, "saved_rows": 1}` | unit |
| AC-11 | Scope `ONLYRISK` | Ask `zzzz`, and separately `What are the risks?` | Each turn `done`; sources empty; the first sentence is `I found no reports or saved data in this chat's scope.` | unit |
| AC-12 | Scope `BETA` (report, no risk facts) | Ask `capex` | `sources` is the report passages only, no `risk_factor`; `stages[0].detail` is `{"companies": 1, "documents": 1, "saved_rows": 0}` | unit |
| AC-13 | Scope `CVX` plus 25 matching reviewed values of CVX | Ask a question matching them and r1 | Exactly 20 `review_value` sources and 1 `risk_factor` source | unit |
| AC-14 | The stand-in answer quotes `Tariff exposure is cheap.` (not in the source) from risk source 1 | The turn finishes | That sentence has `status="to_check"`; its citation `grounded=false` | unit |
| AC-15 | Committed `frontend/src/api/openapi.json` | Read the `DeskCompany` schema | `risk_factors` is a required integer property | unit |
| AC-16 | Citation panel with a `risk_factor` source (`source_url` set, `period_end` 2025-12-31) | Open it | Kind label `10-K risk factor`; subtitle `10-K 2025-12-31`; a link `Open the 10-K` with `href` = the `source_url`, `target="_blank"`, `rel` containing `noreferrer`. With `source_url` null there is no such link | unit |
| AC-17 | Start page, companies list with CVX `risk_factors=3` and BETA `0` | Render `DeskStart` | CVX's line ends `· 3 10-K risks`, BETA's has no `10-K risks`; the button reads `Add all 1 companies with 10-K risks`; the Try chip `Which companies name cybersecurity as a risk, and how do they mitigate it?` is present and fills the question when clicked | unit |
| AC-18 | Demo package imported on the dev stack (20 US companies) and `ARP_ANTHROPIC_API_KEY` or the gateway set | Open `#/argus/desk`, click the button | Button reads `Add all 20 companies with 10-K risks`; 20 chips appear | evaluator |
| AC-19 | AC-18 scope, real model | Ask `Which companies name cybersecurity as a risk, and how do they mitigate it?` | At least 2 sentences marked "found in source" cite `10-K risk factor` sources of at least 2 companies; opening one shows its quote and `Open the 10-K` | evaluator |

Must not change: the sentence check (research-desk-wave1 AC-21 to AC-24; AC-14 above), reviewed-value and XBRL source rows
(AC-13), reports-only scopes (AC-12), Quick and Thorough stages. The existing `backend/tests/test_desk_api.py` passes
unchanged (checked by CI).
