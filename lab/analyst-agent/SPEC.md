# Analyst agent prototype (arp-lab)

Slug: analyst-agent-lab · Status: Approved (2026-12-08, amended D7 same day) · Plan: https://claude.ai/artifact/LrR2wSHvxQUAFALqfDodfr

A question such as "Baue mir ein Universum für Netzspeicher und bewerte es" becomes one run that returns an
analyst package: brief, universe with roles and page evidence, rating, checked claims and a house deck.
This is a prototype in arp-lab (see `LAB.md`); after Steffen's verdict it is ported to v2 through the factory.

## Decisions already taken

- D1 (Steffen, card 2026-12-08): the 10-minute promise holds only on the warm path (theme ratified, companies in
  the ledger, reports indexed). A cold theme returns a preview after the time budget and finishes later.
- M3 (warm path speed, PR #39): the warm theme run is started with `prefilter_top=40`, `deep_check_budget=45`, the funnel
  off (`ARP_MODELS_UNIVERSE_FUNNEL_ENABLED=false`) and `field_request_budget=0`: at most 45 debate pairs x 3 calls = 135
  model calls. The analyst only reads the newest completed theme run, so whoever starts that run sets these. The 10-minute
  claim also needs the chunk vectors from slice G: without them the first run embeds every shortlisted report on CPU
  (40 reports x ~600 chunks at ~1,100 chunks/min is ~22 min). The prefilter reads only the full-text index, so a company
  without an indexed report (today almost all of MSCI EM: 1 of 1,186) is not in the run and only enters through
  off-ledger proposals. No indexed report matching the keywords at all: `POST /api/themes/runs` answers 422.
- D2 (recommendation, card open): two human gates, brief confirmation (skippable with defaults) and the existing
  Present storyline review.
- D3 (Steffen, card 2026-12-08 19:53 Berlin, replaces the earlier MSCI World default): base universe without a named one
  = global listed companies incl. small caps. Sources: ledger companies (MSCI World), `data/holdings/MSCI_EM.xlsx`,
  and companies outside both that the universe step proposes (pure plays such as Fluence, Nel, ChargePoint).
  Reason: only 50 of 134 dev-gold core companies are in MSCI World, 68 with EM. A company outside the ledger is a
  member with `in_ledger` false and `company_id` null; its evidence comes from a report pre-indexed by slice G or
  fetched in the run; without a report it stays in the universe with an open point. The universe step resolves every
  proposal in the ledger first (ISIN, then normalised name): a known company becomes a ledger member with its UUID
  (band, evidence by UUID). "Bericht im Lauf holen" is not built yet; only reports pre-indexed by G count.
- D4: no new tables in the lab. Briefs and runs are JSON documents in `app_documents` (namespaces
  `analyst_briefs`, `analyst_runs`) through `arp/db/json_document_repo.py`.
- D5: all model calls go through the platform LLM client and the cost tracker; tests use stand-ins.
- D6: new code lives in `backend/arp/analyst/` (shared kernel, reaches domains only through
  `arp.domains.<x>.public`), its routes in `backend/arp/api/routers/analyst.py`, wiring in `wire()`.
  `python3 .github/scripts/arch_guard.py --strict` stays green.
- D7 (Steffen 2026-12-08 19:26 Berlin, "in den Agenten-Screen und Agent-Layer zusammenführen"): the analyst is one
  agent of the unified agent layer, not a separate app. It is an entry `analyst` in `PLATFORM_AGENTS`
  (`backend/arp/runtime/platform_agents.py`; routes `POST /api/analyst/briefs`, `POST /api/analyst/runs`;
  outputs `AnalystBrief`, `AnalystPackage`; human gate `approve` = brief confirmation). The agent turn router
  (`backend/arp/agent/router.py`) gets the route `analyst`, so the question typed in the Agent screen's composer
  starts a brief. The UI is an Agent-screen thread `#/agent/analyst/<brief_id>` in the rail, not a page
  `#/analyst`. API paths stay under `/api/analyst/`; the code stays in `backend/arp/analyst/`.

## Slices (built in parallel; C integrates the others through the interfaces below)

| Slice | Milestone | Builds | Interface it owns |
|---|---|---|---|
| A eval | M0 | eval cases, `arp analyst eval`, `scripts/gateway_probe.py` | case format, package format read by the eval |
| B brief | M1 | `AnalystBrief`, `POST /api/analyst/briefs`, catalog resolution with German synonyms; turn-router route `analyst` (D7) | `AnalystBrief` |
| C run | M1 | `POST/GET /api/analyst/runs`, step order, time and cost budget, package; register entry `analyst` (D7); universe step adds off-ledger pure plays (D3) | `AnalystPackage` |
| D rating | M2 | Rating Builder 2 scorecard from a brief, theme exposure as metric | `rate(brief, universe) -> RatingResult` |
| E check | M2 | claim checker | `check(claims) -> list[ClaimVerdict]` |
| F deck | M2 | Present source kind `analyst_run`, sources slide | report id in the package |
| G index | M5 (early) | full-text index of the latest annual report for MSCI World companies (data job); then MSCI EM and off-ledger pure plays of the catalog themes in the eval set (D3) | documents in the index |
| H thread | M1 | Agent-screen thread `#/agent/analyst/<brief_id>`: brief, progress, package (D7) | none |

Slice E rules: the checker is deterministic (no model call). A claim number counts as quoted only if an evidence quote contains it, in German or English format, with the same unit: the unit is the word after the number in the claim text (`%`, `GWh`, `employees`, a scale word with its currency), and a bare year (1900 to 2100) has no unit. A number without a unit is never `supported` below 10 and needs only to appear in the quote from 10 up. A hyphen after a word character is a range, not a minus. A claim without numbers and with a non-blank quote is `supported` with the reason "quoted, but the claim has no numbers to check".

Interfaces (pydantic, in `backend/arp/analyst/models.py`, written by slice B first and only extended later):

- `AnalystBrief`: `brief_id`, `question`, `language`, `theme` {`catalog_id`, `name`, `taxonomy_id`|null,
  `taxonomy_version`|null, `status`: `ratified`|`draft`|`missing`}, `include`[str], `exclude`[str],
  `base_universe` (default `"msci_world"`), `rating_questions`[str], `confirmed` bool.
- `UniverseMember`: `company_id` (ledger UUID | null outside the ledger), `name`, `role`
  (`pure_play`|`significant`|`minor`), `reason` (one sentence), `evidence` [{`doc_id`, `page`, `quote`}],
  `in_ledger` bool, `index` (`world`|`em`|`other`), `isin`|null, `ticker`|null, `country`|null (D3).
- `Claim`: `claim_id`, `text`, `numbers`[float], `evidence` [{`doc_id`, `page`, `quote`}].
- `ClaimVerdict`: `claim_id`, `verdict` (`supported`|`unsupported`|`no_evidence`), `reason`.
- `AnalystPackage`: `run_id`, `brief`, `universe`[UniverseMember], `rating` {`scorecard_id`, `bands` per
  company_id, `drivers` per company_id}, `claims`[Claim], `verdicts`[ClaimVerdict], `report_id`|null,
  `open_points`[str], `trace` {`steps`: [{`name`, `status`, `seconds`, `model_calls`, `cost_usd`}],
  `seconds`, `cost_usd`}, `status` (`complete`|`partial`|`failed`), `partial_reason`|null.

## Acceptance

Stand-in LLM in every unit row (the repo's stand-in mechanism); "Netzspeicher" fixtures are seeded by the test.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | `lab/analyst-agent/eval/cases.jsonl` | the file is read | 8 lines, each with keys `id`, `question`, `catalog_theme`, `core` (15 to 30 companies), `edge`, `exclude` (at least 5), `top10`, `facts` (5, each with `company`, `value`, `unit`, `doc`, `page`) | unit |
| AC-2 | a package JSON whose universe holds 18 of a case's 20 core companies and 2 companies from its `exclude` list | `arp analyst eval --cases <file> --packages <dir>` | prints a row for the case with `recall 0.90`, `excluded_hits 2`; exit code 0 | unit |
| AC-3 | same, with `--gate` and a threshold file whose recall minimum is 0.95 | the command runs | prints `GATE FAIL recall 0.90 < 0.95` and exits 1 | unit |
| AC-4 | packages with claims, verdicts, bands, `trace.seconds` and `trace.cost_usd` | eval runs | each row also prints `role_acc`, `evidence_cov` (share of numbers with a supported verdict), `spearman`, `seconds`, `cost_usd`, rounded to 2 decimals | unit |
| AC-5 | an LLM client (stand-in in tests) | `python scripts/gateway_probe.py --calls 24 --concurrency 1,4,12` | prints one line per concurrency with `p50_s`, `p90_s`, `errors`, `calls_per_min`; exit 0 | unit |
| AC-6 | catalog seeded with "Grid-scale battery storage" | `POST /api/analyst/briefs` `{"question":"Baue mir ein Universum für Netzspeicher und bewerte es"}` | 201; `theme.name` = "Grid-scale battery storage"; `language` = "de"; `base_universe` = "msci_world"; `confirmed` false | unit |
| AC-7 | catalog without any matching theme | `POST /api/analyst/briefs` for "Universum für Quantensensorik" | 201; `theme.status` = "missing"; `theme.catalog_id` null | unit |
| AC-8 | a brief | `POST /api/analyst/briefs/{id}/confirm` with edited `exclude` | 200; stored brief has the new `exclude` and `confirmed` true | unit |
| AC-9 | a confirmed brief on the warm path (ratified taxonomy, theme run exists) | `POST /api/analyst/runs` `{"brief_id":…}` then poll `GET /api/analyst/runs/{id}` | final `status` "complete"; `trace.steps` names in order `theme_resolve`, `universe`, `fill_gaps`, `rating`, `check`, `deck`; every step has `seconds` and `cost_usd` | unit |
| AC-10 | `time_budget_s` 1 and a stand-in that sleeps 2 s per call | a run starts | final `status` "partial"; `partial_reason` "time_budget"; no step started after the budget ran out | unit |
| AC-11 | `cost_budget_usd` 0.01 and a stand-in that reports 0.02 USD per call | a run starts | `status` "partial"; `partial_reason` "cost_budget" | unit |
| AC-12 | a brief with `theme.status` "missing" | a run starts | `status` "partial"; `partial_reason` "cold_theme"; `open_points` contains "Thema nicht im Katalog" | unit |
| AC-13 | a universe of 5 companies with roles and 2 Argus fields | `rate(brief, universe)` | a format-2 scorecard is saved with project_id "ratings" and name starting "Analyst: "; each company gets a band; a company with role `minor` never gets the top band | unit |
| AC-14 | 3 claims: number found in the quoted chunk; number not in the chunk; no evidence | `check(claims)` | verdicts `supported`, `unsupported`, `no_evidence` in that order | unit |
| AC-15 | a package with one `unsupported` claim | the deck step runs | the claim's text is in `open_points`, and not in any slide text of the report | unit |
| AC-16 | a complete package | `POST /api/agent/presentations` with `source` {`kind`:"analyst_run", `id`: run_id} | the report's last slide is titled "Quellen" and lists each cited `doc_id` with its page | unit |
| AC-17 | the lab stack with the demo pack and the Netzspeicher case | a person types the question in the composer on `#/agent`, opens the brief from the turn card, confirms it and waits | the thread `#/agent/analyst/<brief_id>` shows each step with its seconds, then the universe table, bands, open points and a link to `#/agent/presentation/<report_id>`; the thread is listed in the Agent rail | evaluator |
| AC-18 | slice G finished | `arp documents coverage --universe msci_world` (or the existing filings-coverage command) | at least 1,000 of the MSCI World companies have their latest annual report in the full-text index | evaluator |
| AC-22 | the app wired | `GET` the agent register (`backend/arp/api/routers/agents.py`, `list_agents`) | it lists an agent with id `analyst`, human gate `approve`, routes `POST /api/analyst/briefs` and `POST /api/analyst/runs`; `tests/test_agent_register.py` passes | unit |
| AC-23 | a stand-in router model that answers route `analyst` | `POST /api/agent/turns` with "Baue mir ein Universum für Netzspeicher und bewerte es" | the turn has route `analyst` and a `brief_id` of a stored, unconfirmed brief; the turn card links to `#/agent/analyst/<brief_id>` | unit |
| AC-24 | the frontend build | open `#/analyst` | no separate analyst page exists; the router's other routes (`read`, `code`, `documents`, `plan`, `edit`) behave as before | unit |
| AC-25 | ledger without "Fluence Energy"; a stand-in universe step that proposes it as a pure play | a Netzspeicher run | the package universe has a member named "Fluence Energy" with `in_ledger` false, `company_id` null, `index` "other", role `pure_play`; if no report is found, `open_points` contains "Kein Bericht: Fluence Energy" | unit |
| AC-26 | eval cases whose core holds companies outside MSCI World | `arp analyst eval` | `recall` is over the whole core (`recall_all`); `recall_world` and `recall_world_em` are printed next to it, not gated | unit |
| AC-19 | the 8 dev cases, real or stand-in model, warm path | `arp analyst eval --gate` with thresholds recall 0.90, role_acc 0.80, evidence_cov 1.00, spearman 0.6, seconds 600 (p90), cost 5.00 | exit 0 | golden |

Must not change: existing `/api/agent/presentations` sources (`ask`, `exploration`, `plan`) work as before (AC-20, unit);
existing plan steps and their golden set pass (AC-21, unit: `arp agent golden --cases tests/golden/plans/plans.jsonl` exit 0).

Held-out cases (4 themes) are not in this repo; they are run by the plan thread, not by builders.
