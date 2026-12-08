# Agent layer, part 7: the AgentPanel (Ask ARP on agent turns)

Status: Approved 2026-12-06 (self-approved after three spec-critic rounds, owner rule of 2026-11-28).
Slug: `agent-panel`
Risk: `risk:normal` (frontend only, no backend change).
Size: 1 slice, one PR.
Design: artifact "Einheitliches Agenten-Layer" (https://claude.ai/artifact/6VSMJszqJymuJYWmK1gXBT), slice 6 of 9.
Basis: owner 2026-12-05 21:48 (Berlin): typed reads are the router's default path; 2026-12-06 01:05: the document
chat waits for the AgentPanel.

## Why

The "Ask ARP" panel pinned beside Argus, R&D Lab and the workspace hubs (`PinnedAsk`) sends only the typed text to
`POST /api/agent/asks`, which knows four tools and no page context, so most workspace questions end at "none". The
agent turn router (`POST /api/agent/turns`) takes the page's context (workspace, company, run, taxonomy), can
route to any read capability, to code, to a plan draft or to the Research Desk, and says which route it took and
why. The panel should use it and show that choice.

## Who uses it

Analysts on the six pages that pin Ask ARP today; viewers read it but cannot ask (as now).

## What exists today (v2 main 5e549ee)

- `frontend/src/components/PinnedAsk.tsx` (`PinnedAsk({about, canAsk, suggestions, prefill})`, CSS
  `pinnedAsk.css`, classes `ask-panel*`): posts `{question, thread_id?}` to `/api/agent/asks`, shows each
  `AgentAsk` with `AskCard`, an "Open thread" link `#/agent/ask/<thread_id>`, suggestion buttons, an error line.
  Used by `pages/ArgusStart.tsx`, `pages/ArgusResults.tsx`, `pages/ArgusDetail.tsx`, `pages/ArgusLedger.tsx`,
  `pages/ProcessHub.tsx` and `components/RdLabHead.tsx::WithAsk`. Tests: `frontend/tests/PinnedAsk.test.tsx`,
  `frontend/tests/workspaceOrb.test.ts` (source pins).
- `POST /api/agent/turns` (`AgentTurnRequest {question, context: {workspace, company_id?, run_id?, taxonomy_id?,
  document?}, thread_id?, trust_floor?, skill?}`) answers `AgentTurn {turn_id, thread_id, route, capability,
  question, standalone_question, reason, status (done|running|draft|failed), result, error, exploration_id,
  desk_chat_id, desk_turn_id, plan_id, refine_turn_id}`; `GET /api/agent/turns/{turn_id}`; `GET /api/agent/skills`.
  A `documents` turn answers `running` with `desk_chat_id`; a `plan` turn `draft` with `plan_id`; a `code` turn
  `done` or `failed` with `exploration_id`.
- Hash routes: `#/agent/exploration/<id>`, `#/agent/<plan_id>`, `#/argus/desk/<chat_id>`.

## Decisions

- **D1 Same component, new call.** `PinnedAsk` keeps its name, file, header ("Ask ARP", "about <about>"), layout
  and CSS. It gains a required prop `context` (the `TurnContext` of the generated API types) and posts
  `{question, context}` (plus `thread_id` after the first answer) to `POST /api/agent/turns` through the typed
  client. It no longer calls `/api/agent/asks`; that endpoint and the Agent screen's Ask mode stay as they are.
- **D2 Context per page.** Only ids the page already holds; a field the page does not hold is left out.

| Page | `context` |
|------|-----------|
| `ArgusStart` | `{workspace: "argus"}` |
| `ArgusResults` | `{workspace: "argus", run_id}` (the run it shows) |
| `ArgusDetail` | `{workspace: "argus", run_id, company_id}` (the row's run and company) |
| `ArgusLedger` | `{workspace: "argus", company_id}` (the ledger's company id) |
| `ProcessHub` | `{workspace: <hub id mapped>}` (`lib/processes.ts` ids): `stewardiq` → `stewardiq`, `argus` → `argus`, `transitionIntel` → `transition`, `rdLab` → `rd_lab`, `dataHub` → `data_hub` |
| `WithAsk` (R&D Lab pages) | `{workspace: "rd_lab"}` (no R&D Lab page passes a `taxonomy_id` in this slice) |

- **D3 How an answer shows.** One card per turn, newest at the bottom, the question above it (`p.ask-question`):
  - `read`, `done`: when `result.answer_text` is a string, that text. Otherwise, when `result` has a key whose value
    is a list that is empty or holds only objects, the first such key (in key order) as a table: its first 10 items, columns the first 6
    keys of the first item, a cell showing a scalar as text and anything else as `…`, and a line `+N more` when the
    list has more than 10 items. Otherwise the top-level scalar keys of `result` as a `<dl>`. An empty list shows
    `No rows.`
  - `code`: `done` shows `Explored with code.` and a link `Open exploration` to `#/agent/exploration/<exploration_id>`;
    `failed` shows the error and the same link when `exploration_id` is set.
  - `plan`, `draft`: `A plan was drafted for your approval.` and a link `Review plan` to `#/agent/<plan_id>`.
  - `documents`, `running`: `Reading the documents in the Research Desk.` and a link `Open in Research Desk` to
    `#/argus/desk/<desk_chat_id>`. The panel does not poll.
  - any route, `failed`: the turn's `error` in an element with role `alert`.
  - an HTTP error (no turn): the existing error line (`askErrorText`), as today.
- **D4 Why this route.** Under each card a `<details>` with summary `Why this answer` holding three lines:
  `Route: <route>`, `Capability: <capability>` (only when set) and `Reason: <reason>`, plus `Read as: <standalone_question>`
  when it differs from the question.
- **D5 Skill picker.** When `GET /api/agent/skills` returns at least one skill, a `<select>` labelled `Skill` above
  the question box: first option `No skill` (sends no `skill`), then one option per skill showing its `id` (in the order
  the endpoint returns them); the chosen skill's `id` is sent as `skill`. A failed skills request shows no picker; when `canAsk` is false the
  select is not rendered.
- **D6 Removed.** The "Open thread" link (there is no turn-thread page yet) and the `AskCard` rendering inside the
  panel. `AskCard` stays for the Agent screen.
- **D7 Tests.** `frontend/tests/PinnedAsk.test.tsx` is rewritten for turns (every changed or removed test listed in
  the PR description); the `workspaceOrb.test.ts` source pins that name `PinnedAsk` are updated only where the
  call site gains `context`.

## Non-goals

- Backend changes; a turn-thread page; polling a running turn; the `edit` route (the panel sends no document).
- Agent names from the agent register (spec `agent-register`), and model-call traces.
- New styling: the panel keeps today's look (graphite design, both themes).

## Acceptance

Checked with the model stand-in (`ARP_STANDINS_DIR`, `model/TurnRouting.json` `{"output": X}`) where a row names a
routing X; X always carries `standalone_question` and `reason`.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | an analyst on Argus Start (`#/argus`) | they type `Which feeds are stale?` and press `Ask` | the browser sends `POST /api/agent/turns` with body `{"question":"Which feeds are stale?","context":{"workspace":"argus"}}`; no request goes to `/api/agent/asks` | holdout |
| AC-2 | `ArgusLedger` rendered for company id C with a mocked ledger response | an analyst asks any question | the request's `context` is `{"workspace":"argus","company_id":"C"}` | unit |
| AC-3 | routing X = read `query_transition_plan` `{"company":"Acme"}`; an analyst on Argus Start, one answered turn in the panel with `thread_id` T | they ask a second question | the second request carries `"thread_id": "T"` | holdout |
| AC-4 | routing X = read `query_operations` `{"target":"feeds"}`, the stack's seeded demo portfolio (`arp portfolio seed-demo`) | an analyst asks on Argus Start | when the turn's `result` has a non-empty list of objects under its first list key L: a table whose header cells are the first 6 keys of `result[L][0]` (fewer if it has fewer) and min(10, len(result[L])) body rows; when that list is empty: `No rows.` | holdout |
| AC-5 | routing X = read `query_transition_plan` `{"company":"Acme"}` | an analyst asks on Argus Start | the card shows the result's `answer_text` as text; no `<table>` in the card | holdout |
| AC-6 | a mocked turn `{route: "plan", status: "draft", plan_id: "p1", ...}` | the card renders | `A plan was drafted for your approval.` and a link `Review plan` with href `#/agent/p1` | unit |
| AC-7 | a mocked turn `{route: "documents", status: "running", desk_chat_id: 7, ...}` | the card renders | `Reading the documents in the Research Desk.` and a link `Open in Research Desk` with href `#/argus/desk/7` | unit |
| AC-8 | routing X = `documents` on Argus Start (no company) | an analyst asks | an element with role `alert` in the card reads `documents needs context.company_id` | holdout |
| AC-9 | routing X = read `query_transition_plan` `{"company":"Acme"}`, `reason` `R1`, `standalone_question` equal to the question | an analyst asks on Argus Start, then opens `Why this answer` | it shows `Route: read`, `Capability: query_transition_plan` and `Reason: R1`, and no `Read as:` line | holdout |
| AC-22 | as AC-9 but `standalone_question` `Acme plan?` and the question `And theirs?` | the analyst opens `Why this answer` | it shows `Read as: Acme plan?` | holdout |
| AC-10 | `GET /api/agent/skills` returns the three skills | an analyst opens Argus Start | a `Skill` select whose options read, in order, `No skill`, `disclosure-pipeline`, `engagement-dossier`, `theme-deep-dive` | holdout |
| AC-11 | the `Skill` select set to `theme-deep-dive` | an analyst asks | the request body carries `"skill": "theme-deep-dive"` | holdout |
| AC-12 | `No skill` selected | an analyst asks | the request body has no `skill` key | holdout |
| AC-13 | a viewer on Argus Start | the page loads | the question box is disabled; no suggestion buttons (as today); no `Skill` select | holdout |
| AC-14 | `POST /api/agent/turns` answers 500 | an analyst asks `Q?` | the question `Q?` shows in `p.ask-question`; an element with role `alert`; the box stays enabled | unit |
| AC-15 | a read result `{"rows": [12 objects with 8 keys each]}` | the card renders | 10 body rows, 6 columns, a line `+2 more` | unit |
| AC-16 | a read result `{"count": 3, "as_of": "2026-12-01"}` | the card renders | a `<dl>` with `count` 3 and `as_of` 2026-12-01 | unit |
| AC-17 | a read result `{"rows": []}` | the card renders | `No rows.` | unit |
| AC-18 | routing X = `code`, stand-in `model/PythonExplorationCode.json` with code that assigns a value to `RESULT`, sandbox up (`e2e_stack.sh up`) | an analyst asks | the card shows `Explored with code.` and a link `Open exploration` with href `#/agent/exploration/<exploration_id>` | evaluator |
| AC-19 | light and dark theme at 1440 px and 390 px, on `#/argus`, an Argus results page and an item detail (panel opened with the page's ask action), `#/argus/ledger/<company_id>`, the StewardIQ hub and the R&D Lab Taxonomy Library | an evaluator looks at the panel after one answered read turn | the panel keeps today's look and width; no text overflows the card | evaluator |

Must not change:

| ID    | Given | When | Then (observable, exact) | Checked by |
|-------|-------|------|--------------------------|------------|
| AC-20 | stand-in `model/AskRouting.json` `{"output": {"tool": "none", "standalone_question": "Hello?"}}`; the Agent screen, Ask mode | an analyst asks `Hello?` there | the browser posts to `/api/agent/asks`; no request goes to `/api/agent/turns` | holdout |
| AC-23 | as AC-20 | the answer arrives | the Agent screen's ask thread shows the response's `answer_text` | holdout |
| AC-21 | an analyst on Argus Start | the page loads | the panel header reads `Ask ARP` and `about Argus`; suggestion buttons `Which extracted values are blocked by a data check?`, `Which Argus runs failed?`, `Which outputs have not been used yet?`, in that order | holdout |
| AC-24 | `ArgusResults` rendered with run id R, panel opened | an analyst asks | the request's `context` is `{"workspace":"argus","run_id":"R"}` | unit |
| AC-25 | `ArgusDetail` rendered for a row with run id R and company id C, panel opened | an analyst asks | the request's `context` is `{"workspace":"argus","run_id":"R","company_id":"C"}` | unit |
| AC-26 | `ProcessHub` for the hub `transitionIntel`, then `rdLab`, then `dataHub` | an analyst asks on each | `context.workspace` is `transition`, then `rd_lab`, then `data_hub` | unit |
| AC-27 | a page using `WithAsk` | an analyst asks | the request's `context` is `{"workspace":"rd_lab"}` | unit |
| AC-28 | `GET /api/agent/skills` answers 500 | the panel renders for an analyst | no `Skill` select; the question box is enabled | unit |
| AC-30 | a mocked turn `{route: "code", status: "failed", error: "E1", exploration_id: "x1", ...}` | the card renders | `E1` in an element with role `alert` and a link `Open exploration` with href `#/agent/exploration/x1` | unit |
| AC-31 | a read result `{"rows": [{"a": 1, "b": {"x": 1}, "c": [1]}]}` | the card renders | the body row's cells read `1`, `…`, `…` | unit |
| AC-29 | one answered turn in the panel | the card renders | the panel has no `Open thread` link | unit |
