# Argus target state: tab row, process cards, issue handling, live run, ledger, profiles, run review

Status: Approved by Steffen's standing rule (specs are self-approved after the spec-critic findings are resolved), 2026-11-30; two spec-critic passes, 53 findings fixed
Slug: `argus-target-state`
Risk: slices 1 to 7 and 10 `risk:normal`; slices 8 and 9 `risk:high` (the owner merges them)
Size: `L`, ten slices, one PR each

## Summary

Argus has five working steps and a Results page built to the "ARP Finale Layouts" canvas, but the rest of the
canvas "Argus overview, target" (14 screens, magenta "fehlt" marks) is missing: no tab row, no process cards,
no help for company or document problems, a bare live run, no run review, no company ledger, no settings
profiles. This spec builds the marked parts for analysts who run Argus extractions, in ten slices ordered by
what the 1 December demo shows first. Results and Detail keep their layout (PR #209, #211); only what the canvas
marks as missing is added to them. The Research Desk screens (canvas 13 and 14) belong to the R&D Lab thread's
spec `2026-11-30-rd-lab-target-state`; this spec owns only the tab row above them and the two hand-overs between
Desk and Argus.

Canvas: https://claude.ai/artifact/JrjvZpF8Ts9DTDfmcTttEk. Gap list against `main` `74f33a7`:
`/mnt/project-files/mockup-check-74f33a7/ABGLEICH.md`.

## Decisions for the owner

All taken as defaults below; approving the spec approves them.

1. Step 3 is called `Fields and settings` and step 5 `Review` everywhere (step bar, tiles, run table, filter line).
   This retires `3 Schema` and `5 Results`: the evaluator wording of showcase-argus-fixes AC-76 and AC-107 is superseded
   by AC-4 and AC-5; no hidden test changes.
2. Costs stay in USD (`$3.90`), as the server stores them; the canvas's `EUR` is not shown, and the profile limit is
   `cost_limit_usd`. No exchange-rate setting is added.
3. The canvas settings that have no switch in extraction today (`Evidence required`, `Second model checks every
   value`, `Ratio inputs must multiply out`, `Read tables as tables`, `Pages per document, max`), the `Estimate`
   line of step 3 and the run review tile `CHANGED VS LAST YEAR > 30 %` are not built. Profiles hold only
   settings that change a run (listed under slice 8).
4. Ask ARP on steps 1 and 2 offers the buttons the server can act on today: `Edit <company>` and `Find documents
   for <company>`. The canvas's `Use E.ON SE` needs issuer candidates the server does not return; it is not built.
5. Settings profiles and the run review change what an extraction reads and which values are called clean, so
   slices 8 and 9 are `risk:high` and the owner merges them.

## What the user can do afterwards that they cannot do today

- Move between Overview, New extraction, Research Desk, Company ledger, Walkthrough and Extraction settings from
  one tab row, and see each running and waiting extraction with where it started and with which settings.
- Fix a company or a missing document from a chat card on steps 1 and 2, and see how each file will be read (OCR).
- Watch a run per stage with tokens, cost and a live log, and stop it before it spends more.
- Review a value with the field's definition, a suggested decision and a note, and open the source as a
  full page with the list of passages.
- Open a run review that sorts the finished values into clean, to look at and not reported.
- See one company's approved values by year across all runs, and keep named extraction profiles.

## Defaults taken

- The tab row sits above the page content for every route in the table of AC-2. App.tsx renders it; the Research
  Desk files are not edited by this spec.
- The model writes one short paragraph per Ask ARP card from facts the server computed; every number and every
  button comes from those facts, never from the paragraph. The paragraph is a structured model call named
  `ArgusAssistText` (`{"message": str}`); with `ARP_STANDINS_DIR` set it is answered from
  `model/ArgusAssistText.json` (`{"output": {"message": "<text>"}}`), as other stand-in models are. Without a model key,
  or when the model call raises (also a missing stand-in), the answer's `message` is its `template` text, the answer is
  still `200` and nothing else changes. Assist answers carry `message`, `template`, `issues` and `actions`.
  The step-5 bar text (AC-30) is always the template; only steps 1, 2 and the item card use the model paragraph.
- `Started from` is one of `Saved universe`, `Upload`, `Research Desk`, `Typed`, stored on the flow as `started_from`
  when it gets its first companies (universe path → `Saved universe`; company upload → `Upload`; `from-desk` →
  `Research Desk`; typed or picked rows → `Typed`); flows without it read `Typed`.
- New routes sit under `/api/argus/`. Reading needs any signed-in user, writing the analyst role, as the existing flow
  routes do. An id that does not exist answers `404`; this repo has no per-team visibility.
- Profiles are global (not per user), keyed by name, stored as JSON documents through
  `arp/db/json_document_repo.py`; no Alembic revision.
- Dates read `29 Nov` (day, short month). Elapsed times read `N min ago` under 60 minutes, `N h ago` under 24 hours,
  else the date. Durations read `48 s` under 60 s, else `1 m 12 s`. Clock times are the browser's local time.

## Non-goals

- Research Desk screens and uploads (the R&D Lab spec; `research-desk-wave1` slice 4).
- A new design: colours, radii and the workspace drawing stay as `main` has them.
- Changing which values extraction finds; only what the pages show and what a profile sets.
- The items of decision 3.

## Slices

Built in order; each later slice merges `origin/main` first. Every PR carries `Spec: argus-target-state` and a
`Rows:` line, lists every test change, and says whether `openwiki/` needs an update.

| Slice | Risk | Size | Contents | Rows |
|---|---|---|---|---|
| 1 | normal | S | Tab row on all Argus routes, step names, process cards, `Started from`/`Settings` columns, needs-you list | AC-1 to AC-11 |
| 2 | normal | M | Step 1 matched column and issue rows, step 2 reading column, assist route and Ask ARP cards | AC-12 to AC-22 |
| 3 | normal | M | Step 4 stage columns, tokens and cost, live log | AC-23 to AC-29 |
| 4 | normal | M | Review bar on Results, Detail card with definition, suggestion, note | AC-30 to AC-37 |
| 5 | normal | M | Full-page source viewer with passage list | AC-38 to AC-42 |
| 6 | normal | M | Run-wide walkthrough | AC-43 to AC-47 |
| 7 | normal | M | Company ledger | AC-48 to AC-54 |
| 8 | high | M | Profiles, Extraction settings page, step 3 profile select | AC-55 to AC-67 |
| 9 | high | M | Run review and its page, links from Review | AC-68 to AC-75, AC-82 |
| 10 | normal | S | Desk hand-overs on the Argus side | AC-76 to AC-81 |

## Acceptance

"Routed" rows drive the real built page with the network answered by the test, as the rows of
`research-desk-wave1` do. Text in quotes is the exact on-screen text. `route → tab` for AC-1 and AC-2:

| Route | Marked tab |
|---|---|
| `#/argus` | `Overview` |
| `#/argus/new`, `#/argus/<flow>/<step or review>`, `#/argus/<flow>/5/<item>`, `.../source` | `New extraction` |
| `#/argus/desk`, `#/argus/desk/<chat>` | `Research Desk` |
| `#/argus/ledger`, `#/argus/ledger/<company>` | `Company ledger` |
| `#/argusWalkthrough`, `#/argusWalkthrough/**` | `Walkthrough` |
| `#/argus/settings` | `Extraction settings` |

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | `#/argus` | the page loads | `nav[aria-label="Argus"]` holds six links in this order: `Overview` (`#/argus`), `New extraction` (`#/argus/new`), `Research Desk` (`#/argus/desk`), `Company ledger` (`#/argus/ledger`), `Walkthrough` (`#/argusWalkthrough`), `Extraction settings` (`#/argus/settings`); `Overview` has `aria-current="page"` and no other link has it | holdout |
| AC-2 | each route of the table above | the page loads | the same six links show and exactly the marked tab has `aria-current="page"` | holdout |
| AC-3 | `#/argus`, routed `POST /api/argus/flows` answers `{"flow_id": "f9"}` | `New extraction` in the tab row is clicked | exactly one `POST /api/argus/flows`; the URL ends `#/argus/f9/1` | holdout |
| AC-4 | any flow with a step bar | the page loads | the step bar reads `1 Companies`, `2 Documents`, `3 Fields and settings`, `4 Extract`, `5 Review`; no step bar, tile or table cell reads `Schema` or `Results` as a step name | holdout |
| AC-5 | `#/argus` with runs at steps 3 and 5 | the page loads and tile 3 is clicked | the five tiles read the AC-4 names; the line above the table reads `Showing step 3 Fields and settings only.`; the run table's `Step` cell of a step-5 run reads `5 Review` | holdout |
| AC-6 | `#/argus`, routed `GET /api/desk/chats` answers two chats, titled `Low-carbon capex, RWE vs E.ON` with `updated_at` 12 minutes ago and `Old` with `updated_at` 3 days ago | the page loads | a card headed `Research Desk · quick look` with `per question`, a drop zone reading `Drop reports here, from any companies` and `PDF · Word · Excel` that is a link to `#/argus/desk`, and the line `Last question: Low-carbon capex, RWE vs E.ON · 12 min ago` | holdout |
| AC-7 | routed `GET /api/desk/chats` answers `[]` | `#/argus` loads | the Desk card's last line reads `No questions yet.` | holdout |
| AC-8 | two finished runs (the card shows the newest finished run by `created_at`), `Older` (10 companies, created 28 Nov) and `Transition capex, R&D and redline facts` (10 companies, created 29 Nov, 256 open review items) | `#/argus` loads | a card headed `Extract and score` with `per universe`, the five step names in order, the line `Transition capex, R&D and redline facts · 10 companies · 256 values wait for you` and a link `Check 256 values →` to that run's step 5 | holdout |
| AC-9 | runs whose flows have `started_from` `Saved universe` (settings profile `Standard`) and `Upload` (no `settings_profile`) | `#/argus` loads | the table `Your extractions` has columns `RUN`, `COMPANIES`, `STEP`, `STARTED FROM`, `SETTINGS`, `STATUS`; its header shows `2 runs`; the rows read `Saved universe` / `Standard` and `Upload` / `Standard` | holdout |
| AC-10 | 6 open review items returned by `GET /api/review/items` in this order | `#/argus` loads | a box `Needs you across flows` with the count `4 of 6`; the first four items in that order, each with the field label, the company, the value (`—` when none), a reason label (`Conflict` for kind `conflict`, `Document check` for `quarantined_document`, else `Awaiting review`) and a link `Review →` to that item | holdout |
| AC-11 | `POST /api/argus/flows/{id}/companies` with a typed company, then `POST .../companies` with `universe_path`, in two flows | `GET /api/argus/flows` | the typed flow has `started_from` `Typed`, the universe flow `Saved universe`; a flow stored before this change (no key) reads `Typed` | holdout |
| AC-12 | `GET /api/argus/flows/{id}` for a flow whose rows are one with `problem` null and one with `problem` `Two issuers match` | step 1 loads | the table has a `MATCHED` column: `✓ one issuer` on the first row, `● Two issuers match` on the second, whose row carries the class `argus-row-issue` | holdout |
| AC-13 | a flow with two company rows, one with a problem; `model/ArgusAssistText.json` is `{"output": {"message": "Check E.ON."}}` | `POST /api/argus/flows/{id}/assist` with `{"step": 1}` | `200`; `message` `Check E.ON.`; `issues` 1; `actions` holds exactly one `{kind: "edit_company", label: "Edit <name>", company_id}` for the problem row and nothing for the clean row | holdout |
| AC-14 | a flow whose company has no `FlowFile` (step 2 file row) and another that has one | `POST .../assist` with `{"step": 2}` | `actions` holds `{kind: "find_documents", label: "Find documents for <name>", company_id}` for the first only; `step` values other than 1, 2 and 5 answer `422` | holdout |
| AC-15 | a flow with no problem rows | `POST .../assist` with `{"step": 1}` | `issues` 0 and `actions` `[]` | holdout |
| AC-16 | a viewer | `POST .../assist` | `403` | holdout |
| AC-17 | step 1 routed with `assist` answering `issues` 2 and actions `Edit E.ON SE` and `Edit Nucor Corp` | the page loads | an `Ask ARP` card with `2 issues`, the message paragraph and two buttons with exactly those labels; with `issues` 0 no card shows | holdout |
| AC-18 | the card of AC-17 | `Edit E.ON SE` is clicked | the edit form of the `E.ON SE` row opens, as its `Edit` link does today | holdout |
| AC-19 | step 1 routed with problem rows | `Continue with <n> companies` is clicked | the flow's step becomes 2 and the page shows step 2 | holdout |
| AC-20 | step 2 listing a stored PDF whose parsed pages are 120 of which 34 have fewer than 20 extracted characters, a PDF with none, and an `.xlsx` | the page loads | `FlowFile.pages` and `scanned_pages` are 120 and 34, 212 and 0, and null and null; the `HOW IT WILL BE READ` cells read `scanned, 34 pages need OCR` (any `scanned_pages` of 1 or more), `born-digital` (0) and `—` (`pages` null: not a PDF or not parsed yet) | holdout |
| AC-21 | step 2 with 6 stored files for 5 companies | the page loads | a box `Ask these documents first` with a link `Open in Research Desk →` to `#/argus/desk?flow=<flow id>` and the line `6 documents · 5 companies` | holdout |
| AC-22 | step 2 routed with `assist` answering one `find_documents` action `Find documents for Nucor Corp` | the page loads and the button is clicked | one `POST /api/argus/flows/{id}/documents/find` with body `{"company_id": "<Nucor's id>"}`, which runs discovery for that company only (the route accepts the optional `company_id`; its `400` when the flow's source is not `filings` or `filings_web` is unchanged); the card shows the paragraph | holdout |
| AC-23 | `GET /api/argus/flows/{id}/progress` for a company whose step tally has counted nodes `identity`, `try_tagged`, `extract` and none of the later ones | called | the company's `stages` is `{"read": "done", "find": "done", "extract": "running", "check": "waiting", "combine": "waiting"}` (read: `identity`, `content_search`, `document_mgmt`, `parse_index`; find: `try_tagged`, `gather_evidence`; extract: `extract`, `answer`, `finalize_no_evidence`; check: `verify`, `adjudicate`, `finalize_answer_error`; combine: `aggregate`, `company`, `rules`); a Done company has all five `done`; for a Failed or Stopped company the stages before the last one reached are `done` and that one and every later stage `waiting`; a finished run reads the saved `step_counts.json` | holdout |
| AC-24 | progress routed with those stages | step 4 loads | the table has columns `READ`, `FIND`, `EXTRACT`, `CHECK`, `COMBINE`; `done` shows `●`, `running` `◐`, `waiting` `○` | holdout |
| AC-25 | a manifest with `input_tokens` 600 000, `output_tokens` 140 000 and `estimated_cost_usd` 3.9 | `GET .../progress` | `tokens` is 740000; step 4 shows a tile `TOKENS · COST` reading `0.74 M · $3.90` | holdout |
| AC-26 | a run folder whose `events.jsonl` holds 3 lines `{"at": "<ISO time>", "company": "<name>", "text": "..."}` | `GET /api/argus/flows/{id}/log?after=0` | `200`; `events` has the 3 entries in file order and `next` is 3; `?after=3` answers `events: []` and `next` 3 | holdout |
| AC-27 | a run executed with the stand-ins | the run ends | `events.jsonl` holds, per company, a line `{"at", "company": "<name>", "text": "reading documents"}` when it enters its read stage and a last line with `text` `done · <n> of <m> values` (n = its results rows with a non-null value, m = all its rows) or `failed · <error>` | holdout |
| AC-28 | step 4 routed with log events, polling every 2 s | the page loads, then a new event arrives | a `Live log` region lists events newest first as `HH:MM:SS company · text`; the new event shows on top within 3 s without a reload | holdout |
| AC-29 | a running run whose companies' `needs_you` are 3 and 1 | step 4 loads | a tile `NEED YOU` reads `4`; the button `Stop` is present | holdout |
| AC-30 | step 5 with 256 open values of which 38 have `confidence` of at least 0.8 on their results row, `len(citations)` 1 and no `verifier_disagrees` in `review_reasons`; `POST /api/argus/flows/{id}/assist` with `{"step": 5}` answers `issues` 38 | the page loads | an `Ask ARP` bar (none when `issues` is 0) whose text is the server's template, `38 of the 256 open values only need a yes: high score, one passage, second model agrees. Want to go through those first?`, with buttons `Show the 38` and `Ask about these results` | holdout |
| AC-31 | the bar of AC-30 | `Show the 38` is clicked | the table lists exactly those 38 rows and the toolbar shows a chip `38 shown` | holdout |
| AC-32 | the bar of AC-30 | `Ask about these results` is clicked | the pinned Ask ARP panel opens with the input holding `About these 256 open values of <run label>: ` | holdout |
| AC-33 | an item whose field definition is `taxonomy-aligned capex / total capex, CCM objective` and which meets the AC-30 criteria | `POST /api/argus/runs/{run}/items/{key}/assist` | `200` with `definition` that text, `suggestion` `Approve`, `message` and `template` | holdout |
| AC-33b | an item with `verifier_disagrees` in `review_reasons` and a non-empty `alternatives`; an item with neither the criteria nor alternatives | the same call | `suggestion` `Correct`; `Reject` | holdout |
| AC-34 | the Detail page of that item routed with AC-33's answer, suggestion `Approve` | the page loads | the `Ask ARP` card shows `FIELD DEFINITION · Low-carbon capex share = taxonomy-aligned capex / total capex, CCM objective`, the message, `Use another passage`, `Ask about this value` and a field `Note for your decision, e.g. "CCM only, adaptation not shown"` | holdout |
| AC-35 | the card of AC-34 with `CCM only` typed in the note field | `Approve` is clicked | the decision request body is `{"decision": "approve", "reason_code": "confirmed", ..., "comment": "CCM only"}` | holdout |
| AC-36 | an approver | `POST .../decision` with `comment` `CCM only` | `200`; the last entry of `decisions` in `GET /api/review/runs/{run}/items/{key}/context` has `comment` `CCM only` | holdout |
| AC-37 | Results and Detail pages on `main` `74f33a7` | after this slice | `frontend/tests/ArgusResultsList.test.tsx` and `frontend/tests/ArgusDetailPage.test.tsx` pass unchanged | unit |
| AC-38 | `#/argus/<flow>/5/<item>/source` for an item whose `used` passage is on p. 102 of a 309-page document, with passages p. 102 score 0.91, p. 101 score 0.74, p. 54 score 0.52, p. 309 score 0.41 | the page loads | the left list `Passages found` `4` shows `p. 102 · score 0.91 · used`, `p. 101 · score 0.74`, `p. 54 · score 0.52`, `p. 309 · score 0.41`; the viewer shows `p. 102 / 309` with `‹` and `›` | holdout |
| AC-39 | the source page, zoom label `110 %` | `+` is pressed twice | the label reads `130 %`; `−` lowers it by 10; it never goes below `50 %` or above `200 %` | holdout |
| AC-40 | the source page, a document whose text has 3 matches for `capex` | `capex` is searched | the label reads `1 of 3`; Enter moves to `2 of 3`, after `3 of 3` back to `1 of 3` | holdout |
| AC-41 | the source page of AC-38 | the p. 101 passage is clicked, then `Use this passage instead` | Detail opens with the edit form's source set to `p. 101` | holdout |
| AC-42 | Detail's source panel | `Open full document ↗` is clicked | the URL ends `/source` of the same item | holdout |
| AC-43 | a run with 60 values, a total of 462 s, `input_tokens` 1 000 000 and `output_tokens` 180 000, `estimated_cost_usd` 6.12 and 7 values whose `review_reasons` holds `verifier_disagrees` | `GET /api/argus/runs/{run}/walkthrough` | `200` with `values` 60, `seconds` 462, `tokens` 1180000, `cost_usd` 6.12, `disagreed` 7 and `cells`: one `{field, company_id, seconds}` per value, `cells[].seconds` the sum of that value's trace `seconds`; `seconds` is the manifest's `updated_at - created_at`; `disagreed` counts results rows whose `review_reasons` holds `verifier_disagrees` | holdout |
| AC-44 | `#/argusWalkthrough/run/<run>` routed with AC-43's answer | the page loads | five tiles read `VALUES 60`, `TIME 7 m 42 s`, `TOKENS 1.18 M`, `COST $6.12`, `SECOND MODEL DISAGREED 7`; the table has one row per field and one column per company, each cell its seconds (`48 s`, `1 m 12 s`) | holdout |
| AC-45 | the page of AC-44 | a cell is clicked | under the table the steps of that value show in the order `Read`, `Find passages`, `Extract`, `Check`, `Combine`, each with its seconds (`Read` shows the company's read-node seconds from the step tally, or `—`), plus the links `Open the value` and `Show the passage` | holdout |
| AC-46 | `#/argusWalkthrough` (no run) | the page loads | it shows the run list of `main`, and a switch `Whole run` / `One value` with `One value` selected | holdout |
| AC-47 | the per-value URL of `main` | the page loads | it shows what it showed before this slice, with `One value` selected | holdout |
| AC-48 | company `rwe` (the `CompanyRef.company_id` the flows use) with approved Total capex (a results row with a final `approve` or `correct` decision, or one that never needed review; the value is the accepted or corrected value, the year is that of the period end; rows key on `field_id` and show its name) 8 690 (2023, run of 12 Oct), 11 320 (2024) and 11 887 (2025, run of 29 Nov) | `GET /api/argus/ledger/rwe` | `200`; the `Total capex` row is `{"field": "Total capex", "values": {"2023": 8690, "2024": 11320, "2025": 11887}, "change": "+5 %", "last_run": "29 Nov"}`; `change` compares the last year with the year before, a whole percent with sign | holdout |
| AC-49 | two runs approved the same field and year with different values | called | the newer run's value is returned and no row has two values for one year; a year with no approved value is `null` | holdout |
| AC-50 | an id that is no company; a known company with no approved values | called | `404`; `200` with `rows: []` and `runs: []` | holdout |
| AC-50b | Total capex 0 in 2024 and 5 in 2025; Total capex null in 2024 | called | `change` null in both cases | holdout |
| AC-51 | `GET /api/argus/ledger/rwe` | called | `runs` lists the runs that hold approved values of this company, each `{run_id, label, date}`, newest first | holdout |
| AC-52 | `#/argus/ledger/rwe` routed | the page loads | the heading is the company name; the table `Approved values over time` has columns `FIELD`, one per year, `CHANGE`, `LAST RUN`; a null cell reads `open`; a box `Runs with RWE` with the count and one row per run with `Open` | holdout |
| AC-53 | the page of AC-52 | `Download CSV` is clicked | the downloaded file's first line is `field,2023,2024,2025,change,last_run` | holdout |
| AC-54 | `#/argus/ledger` | 3 letters are typed in `Switch company: name, ticker, LEI` | matching companies are listed; choosing one opens `#/argus/ledger/<company>`; the Results header shows `Open in Company ledger` for a single-company run | holdout |
| AC-55 | the profile store is empty | `GET /api/argus/profiles` | `200` `{"profiles": [{"name": "Standard", "default": true, "settings": {"mode": "normal", "passages_per_field": 12, "batch_size": 0, "send_below_score": 0.6, "model": null, "ocr": "auto", "cost_limit_usd": 25, "run_review": true}}]}` (the values of `MODES["normal"]`, so the default profile changes nothing a run does today) | holdout |
| AC-56 | an analyst | `POST /api/argus/profiles` with `{"name", "settings": {...all 8 keys}}` | `201` with the profile object of AC-55; the same name again answers `409` `A profile with this name exists.` | holdout |
| AC-57 | a viewer | `POST /api/argus/profiles` | `403` | holdout |
| AC-58 | settings with `mode` `fast`, `passages_per_field` 0 or 51, `batch_size` 21, `send_below_score` 1.5, `ocr` `maybe`, `cost_limit_usd` 0, a name of 0 or 61 characters | `POST /api/argus/profiles` | each `422` (allowed: `mode` `cheap`, `normal`, `max`; `passages_per_field` 1 to 50; `batch_size` 0 to 20; `send_below_score` 0 to 1; `ocr` `auto`, `always`, `off`; `cost_limit_usd` above 0; name 1 to 60 characters) | holdout |
| AC-59 | the default profile | `DELETE /api/argus/profiles/Standard` | `409` `The default profile cannot be deleted. Make another profile the default first.` | holdout |
| AC-60 | a second profile | `PUT /api/argus/profiles/{name}/default` then `DELETE /api/argus/profiles/{old default}` | `204`, then `204`; exactly one profile is default | holdout |
| AC-61 | a run started with a profile `Quick` of `mode` `cheap`, `passages_per_field` 3, `batch_size` 2, `send_below_score` 0.6, `model` `m-1`, `ocr` `always` | `GET /api/runs/{run}` | the new key `params.settings` holds only the overrides the profile sets, on top of the mode preset: `mode` `cheap`, `evidence_max_chunks` 3, `extraction_group_size` 2, `confidence_review_threshold` 0.6, `llm_model` `m-1`, `vision_fallback_enabled` true; `ocr` `off` gives false and with `auto` the key is absent | holdout |
| AC-62 | a run with profile `cost_limit_usd` 1.0 whose `estimated_cost_usd` reaches 1.0 (checked before each new item; items already running finish) | the run goes on | its status becomes `cancelled` and `params.stop_reason` is `Cost limit reached` | unit |
| AC-63 | a flow whose step 3 `PATCH /flows/{id}` sent `{"settings": {"profile": "Quick", "overrides": {"passages_per_field": 5}}}` (`FlowSettings` gains `profile: str \| None` and `overrides`; `mode`, `evidence_passages` and `batch` stay for old clients and the profile's keys win when both are set); the profile's value is 3 | the run starts and `GET /api/runs/{run}` | `params.settings_profile` is `Quick (changed)`, and `Quick` when `overrides` holds nothing that differs from the profile | holdout |
| AC-64 | `#/argus/settings` routed with 3 profiles | the page loads | the list shows 3 names with `Default · used by 4 runs` on the default (runs whose `params.settings_profile` starts with that name); the editor shows the sections `READING`, `FINDING AND EXTRACTING`, `CHECKING`, `LIMITS` holding exactly the settings of AC-55 and buttons `Duplicate`, `Make default`, `Save` | holdout |
| AC-65 | the editor of AC-64 | a value is changed and `Save` is clicked | one `PUT /api/argus/profiles/{name}` with `{"settings": {...all 8 keys}}` answering `200` with the profile (a name cannot be changed by `PUT`) | holdout |
| AC-66 | step 3 routed with 3 profiles | the page loads | a `PROFILE` select shows the default; choosing another changes the `Settings` rows below; the text `Saved in Extraction settings. Changes here apply to this run only.` shows | holdout |
| AC-67 | the Overview table | a run has no `settings_profile` | its `SETTINGS` cell reads `Standard` | holdout |
| AC-68 | a finished run of 30 values (a value is one results row: company, field, period) of which 21 have a value, `confidence` of at least the profile's `send_below_score`, are grounded and carry no review reason (`verifier_disagrees` or any other), each with an open review item; 6 have a value and fail one of those; 3 have no value; `model/ArgusAssistText.json` is `{"output": {"message": "Most values are clean."}}` | `POST /api/argus/runs/{run}/review` as an analyst | `202`; `GET /api/argus/runs/{run}/review` then answers `status` `done` within 30 s with `clean` 21, `look_at` 6, `not_reported` 3 and `summary` `Most values are clean.` | holdout |
| AC-69 | the review of AC-68 | `GET` | `look_at_items` has 6 entries each `{company, field, value, why, item_key}`, ordered by `confidence` ascending; `why` is the item's reason label of AC-10; `clean_items` has 21 entries `{item_key, context_etag}` | holdout |
| AC-70 | a run whose review was never started | `GET /api/argus/runs/{run}/review` | `200` with `status` `none` | holdout |
| AC-71 | a viewer; an unknown run id | `POST` the review | `403`; `404` | holdout |
| AC-72 | `#/argus/<flow>/review` routed with AC-69's answer | the page loads | tiles `CLEAN 21`, `LOOK AT 6`, `NOT REPORTED 3`; a summary box; a table `6 to look at` with columns `COMPANY`, `FIELD`, `VALUE`, `WHY` and a `Review →` link per row to that item | holdout |
| AC-73 | the page of AC-72 as an analyst | `Approve the 21 clean values` is clicked and the dialog `Approve 21 values without opening them?` confirmed | `POST /api/extraction/items/bulk-accept` is sent with exactly the 21 `clean_items` entries (in chunks of at most 200) and no other | holdout |
| AC-74 | a run whose profile has `run_review` true | the run ends | the review of AC-68 exists without a `POST`; with `run_review` false it has `status` `none` | holdout |
| AC-75 | step 5 of a run | the page loads | the header shows `Open the run review` linking to `#/argus/<flow>/review` | holdout |
| AC-76 | `POST /api/argus/flows/from-desk` with `{"chat_id": 7, "fields": [{"field_id": "f1", "name": "Total capex", "description": "Group capex", "type": "number", "unit": "EUR m"}, ... 4 fields]}` for Alice's chat 7 titled `Green capex share` | called as an analyst | `201` with `flow_id`; the flow's `started_from` is `Research Desk`; a released schema named `Green capex share`, version 1, holds those 4 fields and is the flow's `schema_choice` | holdout |
| AC-77 | the same call as a viewer; with a chat id that does not exist; with `fields` empty | called | `403`; `404`; `422`; a chat owned by another user answers `404` | holdout |
| AC-78 | step 3 of that flow | the page loads | a banner `FROM RESEARCH DESK` and `Started from the chat "Green capex share". 4 fields were taken over from that answer.` with the link `Back to the chat` to `#/argus/desk/7`; the field table lists the 4 fields | holdout |
| AC-79 | `#/argus/desk?flow=f9` | the page loads | the Desk start page loads as before (the parameter is ignored by this spec) | holdout |
| AC-80 | the running app with the demo pack | the evaluator walks Overview, the five steps, Detail, source, walkthrough, ledger, settings and run review at 1440 px and 390 px | each page matches its canvas screen in structure and wording, except the items of decisions 2 to 4; nothing overflows horizontally at 390 px | evaluator |
| AC-81 | `GET /api/argus/flows/{id}`, `GET /api/argus/flows/{id}/progress`, `GET /api/runs/{run}` and `GET /api/review/runs/{run}/items/{key}/context` | called as on `main` `74f33a7` | every key those responses have on `74f33a7` is still present with the same type | holdout |
| AC-82 | `ARP_STANDINS_DIR` set with no `model/ArgusAssistText.json` | `POST .../assist` with `{"step": 1}` on a flow with a problem row; then a run with `run_review` true ends | `200` with `message` equal to `template`; the run review ends `status` `done` with `summary` equal to its template | holdout |

Must not change: the Results table and its keys, the review dock and decisions without a note (AC-37); the per-value
walkthrough (AC-47); the response keys of AC-81; the Research Desk pages and routes except the tab row above them
(AC-2); `Start new extraction` keeps creating one flow per click (AC-3).

Supersedes: showcase-argus-fixes AC-76 (`3 Schema` tile line) and AC-107 (`5 Results` link): both read the new
step names from AC-4 and AC-5.
