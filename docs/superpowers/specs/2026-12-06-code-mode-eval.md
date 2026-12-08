# Code mode that answers: 15-question eval, rules in the prompt, retry with the error, three semantic fixes

Status: Approved 2026-12-06 (self-approved after three spec-critic rounds, all findings fixed; owner rule of
2026-11-28 23:37, re-confirmed 2026-11-29).
Slug: `code-mode-eval`
Risk: `risk:normal` (no migration, no auth change, no money path; slice 3 changes three answers of the semantic layer:
metric search, `tp_*` facts without `company_ids`, `portfolio_weight_pct`).
Size: 3 slices, one PR each. Slice 1 merges first (the eval set); slices 2 and 3 are independent of each other.
The after-run of the eval (AC-28) is made once all three are on `main` and posted on the PR that merged last.
Basis: owner request 2026-12-06 08:37 (Berlin): "Verbessere code mode. Erstelle dazu 15 Testanfragen mit
unterschiedlicher Komplexität." The agent-layer end-to-end test of 2026-12-06 (report
`agent-layer-test/BERICHT.md` in the project files) found the code lane answered 0 of 3 free analysis questions.
Code mode stays Python only and stays on (owner decisions 2026-12-05/06). Plans are not touched (spec
`declarative-plans`).

## Why

Code mode (Explore, the router's `code` route, Quant Loop) lets the model write Python over `am_sdk`. The model's
code is usually sensible but trips over rules nobody told it, and a run that fails gets no second try. A baseline
over the 15 questions below (v2 main cb86b7a, demo pack arp-demo-data 4182bbd, model: the Gemini client against a
stand-in answered by Claude Sonnet 5.5, one fresh agent per call) passed **4 of 15**. The 11 failures:

| Cause | Cases |
|---|---|
| Called `query_operations(...)` instead of `am_sdk.query_operations(...)`: NameError | q03, q12, q14 |
| `tp_*` metrics refused without `company_ids` ("tp_* metrics need company_ids"), so "all assessed companies" cannot be asked | q08, q13, q15 |
| `search_metrics` matches the whole query as one substring: "risk factors", "weighted average carbon intensity WACI" find nothing | q05, q10 |
| Passed an `aggregation` the metric does not allow (`count` on `market_value_eur`) | q01 |
| Traversed `ISSUES`/`HELD_IN` to find a company's portfolios; only `SUPPLIES_TO` and `FLOWS_TO` traverse | q07 |
| Mixed two metrics into one value (model logic) | q11 |

Two more traps showed in the passing or failing code: `query_facts` returns at most 500 rows unless `limit` is
raised (563 risk-factor rows exist), and `portfolio_weight_pct` summed over a filter or a group answers 100.0
whatever the group's real share is.

## What exists today (v2 main cb86b7a)

- `arp/agent/explorations.py`: `PYTHON_SYSTEM` (rules + ontology skeleton), `build_prompt(question, retry)` (the
  `am_sdk.py` source and the question; a parse retry adds "Your previous code did not parse"), `write_code` (stand-in
  entry 1, entry 2 for the retry), `run_question` (one retry only when the sandbox's `/check` says the code does
  not parse), `explore`. The router's `code` route (`arp/api/routers/agent.py::_code`) and
  `POST /api/agent/explorations` with `max_turns=1` both call `explore`.
- `arp/agent/quant_loop.py`: `QUANT_SYSTEM`, multi-turn; it already shows the model each failed turn's error.
- `arp/agent/golden.py` + `arp agent golden --cases <jsonl> --min-pass <n>`: a case passes when the run is `done`
  and called each `expected_capabilities`. `tests/golden/explore.jsonl` has 4 cases; CI runs it with min-pass 3.
- `arp/platform/semantic/metrics.py`: `BUILTIN_METRICS` (21 built-ins), `_matches` (whole query as a substring of
  id, name, description, synonyms, XBRL tags, provider codes).
- `arp/platform/semantic/query_engine.py::_gather`: `tp_*` without `company_ids` raises `SemanticQueryError`;
  `_compute`: `portfolio_weight_pct` with `sum` answers 100.0 for any non-empty set of holdings.
- `arp/domains/transition/semantic.py::RunTransitionSource.plan_metrics(company_uuids, metric_ids)`: newest
  finished assessment run per given company.

## Decisions

- **D1 Eval set.** `backend/tests/golden/code_mode.jsonl`, one case per line: `id`, `level` (1 simple lookup and
  calculation, 2 several calls with aggregation, 3 several sources joined), `question`, `expected_capabilities`,
  `expect`. Five cases per level; questions in English and German. Expected values are those of the demo pack
  (arp-demo-data 4182bbd) and change with it.
- **D2 Expected-answer check.** `expect` has optional `numbers` (each a number, or `{"value", "tol"}`; default
  tolerance `max(0.5 % of the value, 0.05)`), `texts` (each a string, or a list meaning any one of them; case
  ignored) and `order` (strings that must first appear in this order, case ignored). Numbers are every number in
  the result's values (not its keys), also those inside strings (`"38.2 %"`; a comma between a digit and exactly
  three digits is a thousands separator; a `-` is a minus sign only when no digit comes right before it). Texts and order are searched in the result's JSON text written without
  ASCII escaping (`ensure_ascii=False`), keys included. Messages: `result lacks the number <value>`,
  `result lacks the text <a> or <b>`, `result does not list <a>, <b> in that order`; the first failing check wins,
  in the order numbers, texts, order. `arp agent golden` applies `expect` after the existing
  done and capability checks; cases without `expect` behave as before.
- **D3 Golden principal.** The golden runner's principal gets the grant `holdings_reader`, so portfolio cases can
  run.
- **D4 Rules in the prompt.** A block `SDK_RULES` is added to `PYTHON_SYSTEM` and to `QUANT_SYSTEM`. It says, in
  this order: call every function as `am_sdk.<name>(...)` (the bare names are not defined); the built-in metrics,
  one line each, `- <field_id>: <name> (<unit>), aggregation <policy>` (no `(<unit>)` when the unit is empty),
  generated from `BUILTIN_METRICS`; and these rules:
  - `aggregate_holdings`: leave `aggregation` out (each metric has one policy; another raises); count holdings with
    `holding_count`; portfolio ids come from `resolve_entities(query=<portfolio name or id>, kind="portfolio")`
    or from the group keys of `aggregate_holdings(metric_id="holding_count", group_by="portfolio_id")` with
    `portfolio_ids` left out (all portfolios); to find which portfolios hold a company pass `filters={"company_id": <uuid>}` and
    `group_by="portfolio_id"`; a filter takes one value per dimension.
  - `query_facts`: at most `limit` rows (default 500, up to 5000), so pass `limit=5000` to read a field for all
    companies; `tp_*` metrics are the newest transition plan assessment per company.
  - `traverse_relations`: only `SUPPLIES_TO` and `FLOWS_TO` can be traversed; holdings, sectors and themes are
    read with `aggregate_holdings`, `resolve_entities` and `query_themes`.
  - `query_operations`: every issue it returns is open; an issue row has `source` (`check`, `feed`,
    `security_master`), `severity` (`block` or `warn`), `title`, `detail`, `subject` and `ref`; `subject` is the
    company name for `check` issues, which also carry `run_id`.
  - `resolve_entities` answers `ambiguous` for any match that is not an exact id or name, even a single one (its
    anti-goal: never silently one company): the code uses the candidate whose name fits the question (the only
    one, if there is one) and stops only on `not_found`. Added after the first after-run, where three cases
    stopped on a single `ambiguous` portfolio candidate (`DAX (public ETF holdings, 2026-11-02)`).
  - Rows carry company UUIDs; `resolve_entities(query=<uuid>)` returns that company's name, sector and country
    (one call each; mind the call limit).
- **D5 Retry with the error.** Only code sent to `/execute` is retried. A run is retried when its `status` is
  `failed`, its `breach` is null and its `error` does not start with `sandbox at ` (a sandbox that did not answer
  or was busy); this includes Python exceptions, refused tool calls (`ToolError`), the call limit (`capability call
  limit 50 exceeded`, whose run `breach` is null) and the sandbox's own pre-check refusals at `/execute` (`code
  exceeds 500 lines`, a blocked import). A second parse failure ends the question with no run, as today.
  `timeout` is never retried. On a retry the model writes the code again; its prompt is the usual prompt plus the
  immediately previous code and `Your previous code failed when it ran:` with that run's error (only the last
  attempt, not earlier ones). At most 2 such retries, so at most 3 runs per question. The parse retry stays as it
  is (one, before any run). A rewrite that gets no code (its model call raises any exception, or stand-ins
  have no further entry) ends the retries and keeps the failed run; so does rewritten code that does not parse. Stand-in entry `n`
  answers the `n`-th model call for the question. The `code`, `status`, `result`, `error` and `tool_calls` stored,
  and the `warnings` returned, are those of the last run made; `cost_usd` is the sum of all model calls. A first
  model call that gets no code still answers 502, as today. Applies to every caller of `run_question`: Explore
  single-turn, the router's `code` route, the golden runner. Quant Loop keeps its own turns.
- **D6 Metric search by words.** A metric matches a query when the whole query is a substring of one of its
  texts (as today), or when every word of the query (split on whitespace, case ignored, a trailing `s` dropped
  from words longer than 3 letters) is a substring of its id, name, description and synonyms joined with spaces,
  in any order.
- **D7 `tp_*` for every assessed company.** `query_facts` with `tp_*` field ids and no `company_ids` returns, for
  each company that any finished, non-trial transition plan run scored, the metrics of the newest such run's row
  (the runs `plan_metrics` reads today). A row's company key names a company when `UNIVERSE:<key>` resolves to it;
  rows whose key resolves to no company are left out. This is narrower than the `company_ids` path (which also
  matches a security's universe id) on purpose: no company list is given to match against. With `company_ids`
  nothing changes.
- **D8 Portfolio weight is a share.** `aggregate_holdings` with `portfolio_weight_pct` (`sum`) answers the summed
  market value of the holdings it covers divided by the total market value of all holdings (same snapshot, before
  `filters`) of the portfolios that hold at least one of those holdings, times 100; `null` when there are no
  holdings or that total is 0. For each group the same, over the group's holdings and their portfolios. An
  unfiltered portfolio still answers 100.0.

- **D9 Running the eval.** Not in CI (CI has no demo pack). By hand: import the demo pack (`python
  scripts/demo_pack.py import <arpv2-demo-pack.tar.gz>` into an empty database, see the arp-demo-data README),
  start the node sandbox, give the model settings (`ARP_LLM_MODEL`, the provider key or the bank gateway), then
  `arp agent golden --cases tests/golden/code_mode.jsonl --min-pass 12`. The baseline and after-run of this spec
  use the Gemini client against a local Gemini stand-in whose answers come from Claude Sonnet 5.5, one fresh agent
  per call (`agent-layer-test/gateway.py`, started as in `agent-layer-test/stack.sh`, both in the project files),
  with `ARP_LLM_MODEL=gemini-3.8-flash-eu ARP_GEMINI_API_KEY=standin ARP_GEMINI_BASE_URL=http://127.0.0.1:8799
  ARP_GEMINI_TIMEOUT_SECONDS=1500 ARP_GEMINI_TIMEOUT_RETRIES=0`.

Out of scope: plans, the router's routing prompt, Quant Loop turn logic, sandbox runtime and limits, new
`am_sdk` functions, the AgentPanel.

## Slices

1. Eval set and check (D1-D3): `tests/golden/code_mode.jsonl`, `golden.check_result`, `PRINCIPAL` grant.
2. Prompt rules and retry (D4, D5): `explorations.py`, `quant_loop.py`.
3. Semantic fixes (D6-D8): `metrics.py`, `query_engine.py`, `ports.py`, `domains/transition/semantic.py`.

## Acceptance

`calls.jsonl` counts below are lines with `kind` `model`, `name` `ExplorationCode` and `question` `q` (the
question of the row; each row uses its own question text).

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | slice 1 | reading `backend/tests/golden/code_mode.jsonl` | 15 JSON lines, unique `id`s; `level` 1, 2 or 3 with exactly 5 cases each; each case has a non-empty `question`, `expected_capabilities` whose items are all in `sandbox.sandbox_capabilities()`, and an `expect` with at least one of `numbers`, `texts`, `order` | unit |
| AC-2 | `arp.agent.golden.check_result` | result `{"walk": "38.2 %", "n": 13}`, expect `{"numbers": [38.2, 13]}` | `None` | unit |
| AC-3 | same | result `{"total": "1,234.5"}`, expect `{"numbers": [1234.5]}`; result `{"a": "13, 16"}`, expect `{"numbers": [13, 16]}` | both `None` | unit |
| AC-4 | same | result `{"n": 51}`, expect `{"numbers": [50]}` | `"result lacks the number 50"` | unit |
| AC-5 | same | result `{"v": 0.3}`, expect `{"numbers": [{"value": 0.31, "tol": 0.02}]}`, then `{"numbers": [{"value": 0.35, "tol": 0.02}]}` | `None`, then `"result lacks the number 0.35"` | unit |
| AC-6 | same | result `{"name": "RWE AG"}`, expect `{"texts": ["rwe", ["BASF", "E.ON"]]}` | `"result lacks the text BASF or E.ON"` | unit |
| AC-7 | same | result `[{"s": "Industrials"}, {"s": "Financials"}]`, expect `{"order": ["industrials", "Financials"]}`, then `{"order": ["Financials", "Industrials"]}` | `None`, then `"result does not list Financials, Industrials in that order"` | unit |
| AC-7b | same | result `{"2027": "x"}`, expect `{"numbers": [2027]}`; result `{"n": "Müller"}`, expect `{"texts": ["müller"]}` | `"result lacks the number 2027"`; `None` | unit |
| AC-7c | same | result `{"r": "30-40", "d": "2026-12-31"}`, expect `{"numbers": [40, 12, 31]}` | `None` | unit |
| AC-8 | `arp agent golden` with `golden.run_question`, `golden.tool_route`, `golden.sandbox_service` and `build_llm_client` replaced; `run_question` returns a `done` run that called `query_operations`, result `{"open": 92}` | cases file with one case `{"id": "x", "question": "q", "expected_capabilities": ["query_operations"], "expect": {"numbers": [93]}}`, `--min-pass 1` | prints `x: fail: result lacks the number 93` and `explore golden: 0/1 passed (min 1)`; exit code 1 | unit |
| AC-9 | same, the case without `expect` | same | prints `x: pass` and `explore golden: 1/1 passed (min 1)`; exit code 0 (regression) | unit |
| AC-9b | same | the principal `run_question` receives | has role `analyst` and grants `["holdings_reader"]` | unit |
| AC-10 | slice 2, a fake LLM recording `system` and `prompt`, no stand-ins | `explorations.run_question` | the system text contains the literal strings `am_sdk.<name>(...)`, `limit=5000`, `SUPPLIES_TO`, `FLOWS_TO`, `filters={"company_id": <uuid>}` (angle brackets included), `severity`, `ambiguous` and, for each of the 21 built-in metrics, its D4 line, e.g. `- holding_count: Holding count, aggregation count` and `- market_value_eur: Market value (EUR), aggregation sum` | unit |
| AC-11 | slice 2, Quant Loop with a fake LLM recording `system` | one turn | the system text contains the same lines as AC-10 | unit |
| AC-12 | stand-ins `explore.json` `{"q": [{"code": "raise ValueError('boom')"}, {"code": "RESULT = 7"}]}`, the e2e sandbox | `POST /api/agent/explorations {"question": "q"}` | 200; `status` `done`, `result` 7, `code` `RESULT = 7`; 2 `calls.jsonl` lines | holdout |
| AC-13 | three entries each `raise ValueError('boom <n>')` (n = 1, 2, 3), a fourth `RESULT = 1` | same | 200; `status` `failed`, `error` starts with `ValueError: boom 3`; exactly 3 `calls.jsonl` lines | holdout |
| AC-14 | one entry `raise ValueError('only')`, no second entry | same | 200; `status` `failed`, `error` starts with `ValueError: only`; exactly 2 `calls.jsonl` lines | holdout |
| AC-15 | fake LLM recording prompts, no stand-ins; first answer raises `ValueError('first')`, second `RESULT = 1` | `explorations.run_question` | the second prompt contains the first code and `Your previous code failed when it ran:` followed by text containing `ValueError: first`; the run is `done` | unit |
| AC-15b | fake LLM; answers `raise ValueError('a')`, `raise ValueError('b')`, `RESULT = 1` | same | the third prompt contains `ValueError: b` and not `ValueError: a`; the run is `done`; `cost` is the sum of the 3 calls | unit |
| AC-16 | entries `while True: pass` and `RESULT = 1` | `POST /api/agent/explorations {"question": "q"}` | 200 within 90 s; `status` `timeout`; exactly 1 `calls.jsonl` line | holdout |
| AC-17 | sandbox refuses the connection; two entries | `explorations.run_question` | `status` `failed`, `error` `sandbox at <url> did not answer: ConnectError`; one model call | unit |
| AC-17b | sandbox answers 429; two entries | same | `status` `failed`, error starts `sandbox at <url> is busy`; one model call | unit |
| AC-17c | sandbox answers `failed` with `breach` `"operation not allowed"`; two entries | same | `status` `failed`; one model call | unit |
| AC-17d | entry 1 raises `ValueError('x')`, entry 2 does not parse (the sandbox `/check` says `code does not parse`) | same | `status` `failed`, error starts `ValueError: x`, `code` is entry 1's; two model calls | unit |
| AC-17i | fake LLM: first answer raises in the sandbox, the second model call raises `httpx.ReadTimeout` | same | `status` `failed` with the first run's error; no exception | unit |
| AC-17f | the sandbox `/check` says `code does not parse` for entries 1 and 2; entry 3 `RESULT = 1` | same | `status` `failed`, error starts `code does not parse`; exactly 2 model calls; no `/execute` | unit |
| AC-17g | entry 1's run fails with `capability call limit 50 exceeded` (run `breach` null); entry 2 `RESULT = 1` | same | `status` `done`, result 1; 2 model calls | unit |
| AC-17h | entry 1's run fails with `ToolError: tp_* metrics need company_ids (line 3)`; entry 2 `RESULT = 1` | same | `status` `done`; 2 model calls | unit |
| AC-17e | fake LLM: first answer raises in the sandbox, the second model call raises `RuntimeError` | same | `status` `failed` with the first run's error; no exception | unit |
| AC-18 | entry 1 `RESULT = (`, entry 2 `RESULT = 2` | `POST /api/agent/explorations {"question": "q"}` | 200; `status` `done`, `result` 2 (regression: parse retry) | holdout |
| AC-18b | stand-ins `explore.json` `{}` | `POST /api/agent/explorations {"question": "q"}` | 502 (regression) | holdout |
| AC-19 | `model/TurnRouting.json` = `{"output": {"route": "code", "standalone_question": "q", "reason": "r"}}`; `explore.json` as in AC-12 | `POST /api/agent/turns {"question": "q", "context": {"workspace": "home"}}` | 200; `route` `code`, `status` `done`, `result` 7 | holdout |
| AC-20 | slice 3, the built-in catalog | `POST /api/semantic/query/search-metrics {"query": "weighted average carbon intensity WACI"}` | `metrics` contains `waci` | holdout |
| AC-20b | same | `search-metrics {"query": "emissions scopes"}` | contains `scope1_emissions`, `scope2_emissions`, `scope3_emissions` | holdout |
| AC-21 | same | `search-metrics {"query": "Scope 1 emissions"}` and `{"query": "scope1"}` | both contain `scope1_emissions` (regression: substring search) | holdout |
| AC-22 | same | `search-metrics {"query": "carbon zebra"}` | `metrics` is `[]` | holdout |
| AC-23 | a fake run store with one finished non-trial transition plan run scoring keys `K1`, `K2` (resolving as `UNIVERSE:K1`, `UNIVERSE:K2` to companies C1, C2) and `K3` (resolves to none), plus an older finished run scoring `K1` with walk share 11, and a trial run newer than both scoring `K2` with walk share 99 | `query_facts {"field_ids": ["tp_walk_share_pct"]}` | exactly 2 rows: C1 and C2 with the newest non-trial run's `Walk_Share_pct` (not 11, not 99), `tier` `auto_accepted` | unit |
| AC-24 | same | `query_facts {"field_ids": ["tp_walk_share_pct"], "company_ids": [C1]}` | 1 row for C1 (regression) | unit |
| AC-25 | portfolio P with holdings of companies A (market value 300) and B (700), both held by no other portfolio; caller with `holdings_reader` | `POST /api/semantic/query/aggregate-holdings {"portfolio_ids": ["P"], "metric_id": "portfolio_weight_pct", "filters": {"company_id": <A>}}` | `value` 30.0 | holdout |
| AC-26 | same plus portfolio Q holding only A (market value 100) | `aggregate-holdings {"portfolio_ids": ["P", "Q"], "metric_id": "portfolio_weight_pct", "filters": {"company_id": <A>}, "group_by": "portfolio_id"}` | `groups` exactly `P` 30.0 and `Q` 100.0 | holdout |
| AC-27 | same | `aggregate-holdings {"portfolio_ids": ["P"], "metric_id": "portfolio_weight_pct"}` | `value` 100.0 (regression) | holdout |
| AC-28 | all three slices on `main`; demo pack arp-demo-data 4182bbd imported; settings as D9; run by the session that builds this spec (its project files hold the stand-in) or by the owner with the bank model | `arp agent golden --cases tests/golden/code_mode.jsonl --min-pass 12` | exit 0 (at least 12 of 15 pass) | golden |
| AC-28b | AC-28 run | the PR that merged last | has a comment with a before/after table of the 15 cases (pass or the failure message, per case) | evaluator |

Must not change: `tests/golden/explore.jsonl` and its CI min-pass 3 (AC-9); the parse retry (AC-18); the 502
without any code (AC-18b); timeout, an unreachable or busy sandbox and a breach are not retried (AC-16, AC-17,
AC-17b, AC-17c); `tp_*` with `company_ids` (AC-24); an unfiltered
portfolio weight of 100.0 (AC-27); `search_metrics` substring matches (AC-21).
