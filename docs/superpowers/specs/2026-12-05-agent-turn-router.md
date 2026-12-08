# Agent layer, part 2: one turn endpoint with context and a router

Status: Approved 2026-12-05 (self-approved after three spec-critic rounds, owner rule of 2026-11-28).
Slug: `agent-turn-router`
Risk: `risk:normal` (no migration, no auth change, no money path).
Size: 1 slice, one PR. Needs `agent-catalog-python-code-mode` slice 1 merged (the catalog) and slice 2 merged
(Python-only explorations).
Design: artifact "Einheitliches Agenten-Layer" (https://claude.ai/artifact/6VSMJszqJymuJYWmK1gXBT), slice 3 of 9.
Basis: handoff decision D1 (one transparent router), owner decisions 2026-12-05 (Berlin): typed reads are the
router's first choice; code mode, Explore, Quant Loop stay on.

## Why

Today a question goes to one of seven places, chosen by the screen the user is on, and the workspace ask boxes send
no context. This spec adds one endpoint that takes a question plus what the user is looking at (workspace, company,
run, taxonomy, document) and routes it: a typed read when one answers it, Python code for new analysis, Research
Desk for document questions, a plan draft when new data must be produced, or a Refine edit of the open document.
Screens are not changed here; design slice 6 moves them onto this endpoint and retires `/api/ask`.

## What exists today (main after `agent-catalog-python-code-mode`)

- `arp/platform/agent/catalog.py`: `Capability(id, summary, domain, effect, lane: sandbox|plan, input_model,
  output_note)`, `register`, `catalog()`; filled in `wire()`. 10 sandbox reads, 6 plan steps.
- Semantic reads: functions in `arp/platform/semantic/query_engine.py`, served by `POST /api/semantic/query/<name>`
  with `_run` mapping `SemanticAccessError` → 403, `InvalidAggregationError`/`UnresolvedEntityReference`/
  `UnknownMetricError`/`SemanticQueryError` → 422, `UnknownEntityError` → 404 (detail = the exception text).
- `/api/ask` (`arp/api/routers/ask.py::answer`): one `complete_structured` call through `get_llm_client()`.
  `arp/ask.py::newest_transition_plan(run_store, principal, company)` returns `(TransitionPlanCard | None,
  answer_text)`.
- Explore: `arp/agent/explorations.py::explore(store, settings, question, principal, …)`, awaited by
  `POST /api/agent/explorations`. Plans: `orchestration/plan_planner.draft_plan(...)` (output model `PlanScript`),
  `PlanRejected`. Desk: `POST /api/desk/chats` (role `analyst`), `PUT /api/desk/chats/{id}/scope`
  (`kind: company`, `ref` = a `company_id` from `GET /api/desk/companies`, else 422 `Unknown company: <ref>`),
  `POST /api/desk/chats/{id}/turns` (202). Refine: `POST /api/refine/{kind}/{doc_id}/turns` (202; viewers 403
  `Viewers cannot change documents.`; busy document 409).
- `JsonDocumentRepo(dsn, namespace)` stores JSON documents in `app_documents`.
- Stand-ins: `ARP_STANDINS_DIR/model/<OutputModel>.json` holds `{"output": X}` (or a list of those);
  exploration code comes from `explore.json` `{"<question>": [{"code": C}]}`; every model call is appended to
  `calls.jsonl` with `system` and `prompt`.

## Decisions

- **D1 Capability handlers and a router lane.** `Capability` gains `handler: Callable[[BaseModel, Principal],
  dict] | None` (`None` for plan steps) and `lane` gains `"router"` (callable by the router, never by sandbox
  tokens or the SDK). `wire()` sets each semantic read's handler to call exactly what its
  `POST /api/semantic/query/<name>` endpoint calls, with the same extra arguments (settings flags for
  `describe_ontology`, the registry's `RelationSource`/`ThemeSource`, `ThemeSource.query_theme_graph`), passing
  the principal only where the endpoint does; the result is `model_dump(mode="json")`. `GET /api/capabilities` lists router-lane entries after the plan lane, by id;
  `CapabilityOut.lane` enum becomes `sandbox|plan|router`; OpenAPI and `gen:api` regenerated.
- **D2 Transition plan read.** `wire()` registers `query_transition_plan`: domain `transition`, effect `read`,
  lane `router`, input `{company: str (1–200 chars)}`, handler calling `arp/ask.py::newest_transition_plan`
  unchanged (no file moves) with the store from `arp.storage.factories.get_run_store()` on each call. Result: the card's fields at top level plus `answer_text`; with no card,
  `{"answer_text": <text>}`.
- **D3 Endpoint.** `POST /api/agent/turns` and `GET /api/agent/turns/{turn_id}` on the existing `agent.router`
  (mounted with `authorize`: a viewer's POST is 403 before any routing, as on `POST /api/agent/explorations`). Body (unknown keys → 422):
  `question` (1–1000 chars), `context` {`workspace`: `home`|`argus`|`rd_lab`|`transition`|`stewardiq`|`data_hub`,
  optional `company_id`, `run_id`, `taxonomy_id`, `document` {`kind`: `deck`|`rfp`|`storyline`, `id`}},
  optional `thread_id`, optional `trust_floor` (the five `TrustFloor` values; default `accepted`).
  `arp/agent/router.py` (legacy, SHARED) holds only `TurnRouting`, prompt building, the read dispatch over
  `catalog()` and storage. The `code`, `documents`, `plan` and `edit` dispatch lives in
  `arp/api/routers/agent.py` (it may import the desk, refine and plans routers' helpers).
- **D4 Routing call.** One `complete_structured` through `get_llm_client()` with output model `TurnRouting
  {route: "read"|"code"|"documents"|"plan"|"edit", capability: str|None = None, args: dict|None = None,
  standalone_question: str, reason: str}`. The system prompt contains the line
  `Routes: read, code, documents, plan` (with `, edit` appended only when `context.document` is set), the
  instruction to prefer `read` when one capability answers the question, and one line per catalog capability with
  effect `read` and lane `sandbox` or `router`: `<id>: <summary> <input JSON schema>`. The prompt contains the
  question, the line `Context: ` + `json.dumps(context.model_dump(exclude_none=True))` (default separators) and the thread history. A model error (exception from `complete_structured`) →
  HTTP 502 `{"detail": "router model failed"}`, nothing stored.
- **D5 Routes.** Response, HTTP 200 for every routed turn: `{turn_id, thread_id, route, capability, question,
  standalone_question, reason, status: "done"|"running"|"draft"|"failed", result, error, exploration_id,
  desk_chat_id, desk_turn_id, plan_id, refine_turn_id}`, unused fields `null`. `capability` = the routing's
  value on `read` turns, `null` on other routes. Types: `desk_chat_id`, `desk_turn_id`, `refine_turn_id`:
  `int | null`; `exploration_id`, `plan_id`: `str | null`. `context.company_id` is passed as `company_ids` for reads
  after D7's translation, and unchanged as the desk scope `ref`.
  - `read`: `capability` unknown, `null`, or not effect `read` with lane `sandbox`/`router` → `failed`, `error`
    = `<capability> is not a read capability` (`None` printed as `None`). `args: null` counts as `{}`. Before
    validation code adds, when the input model has the field, `args` lack it and the context value is set:
    `company_ids` = `[context.company_id]`, `taxonomy_id` = `context.taxonomy_id`; and always `trust_floor` = the
    turn's when the input model has it. Validation error →
    `failed`, `error` = `<capability>: <dotted field path>: <message>` of the first error. The handler runs as the
    caller; the exceptions `_run` maps become `failed` with `error` = the exception text. Success → `done`,
    `result` = the handler's dict.
  - `code`: `explore(..., question=standalone_question)` (Python, single turn), awaited; `exploration_id` set;
    `result` = the exploration's `result`; `done` when the exploration is `done`, else `failed` with its `error`.
    `NotConfigured` from `explore` is re-raised, as in `POST /api/agent/explorations`. Any other `RuntimeError` →
    `failed`, `error` = `no code was written for this question: <exception text>`, `exploration_id` `null`.
  - `documents`: no `context.company_id` → `failed`, `error` = `documents needs context.company_id`. Otherwise
    creates a desk chat (title = first 80 chars of the standalone question), sets scope
    `[{kind: "company", ref: company_id}]`, starts a `quick` turn with the standalone question, all as the caller
    with the same checks the desk endpoints run (their dependencies included). Any non-2xx on these steps → `failed`, `error` = its detail (a chat
    already created stays). Success → `running`, `desk_chat_id`, `desk_turn_id` set.
  - `plan`: `draft_plan` with the standalone question as brief, as `POST /api/plans` calls it → `draft`,
    `plan_id` set; `PlanRejected` → `failed`, `error` = its message.
  - `edit`: no `context.document` → `failed`, `error` = `edit needs context.document`. Otherwise call
    `await refine.post_turn(...)` with `RefineTurnIn(message=question)`, `kind=_kind(document.kind)`,
    `user=await _editor(caller)`, `doc_id=_doc(document.id, kind)` and the reporting and run stores; its `_check_doc`, busy (409) and scheduling
    steps run as on the endpoint. Any `HTTPException` (from these helpers too) → `failed`, `error` = its detail.
    Success → `running`, `refine_turn_id` set.
- **D6 Storage and threads.** Each routed turn is stored with `JsonDocumentRepo(dsn, "agent_turn")`, key =
  `turn_id` (UUID4), payload = the response plus `asked_by`, `context`, `created_at`. Without `thread_id` the turn
  starts a thread (`thread_id` = `turn_id`). The thread's turn ids are kept in order in
  `JsonDocumentRepo(dsn, "agent_thread")`, key = `thread_id`, payload `{asked_by, turn_ids: [...]}`, appended with
  `update`. A thread exists for a caller when that document exists and `asked_by` = the caller's `user_id`; any
  other `thread_id` → HTTP 404 `{"detail": "thread not found"}`. The routing prompt includes the thread's last 5 turns as lines
  `Q: <question> -> <route>: <standalone_question>`. `GET /api/agent/turns/{turn_id}` returns the stored response
  unchanged (not refreshed); unknown id or another user's turn → 404 `{"detail": "turn not found"}`.
  `agent_asks` and `/api/ask` are not touched.

- **D7 Company id translation (amendment 2026-12-06, after agent-panel review).** Argus pages hold Argus's own
  company id (the universe `company_id`, e.g. `RWE`), which the read capabilities reject. Before a read fills
  `company_ids` from `context.company_id` (D5), the router translates that value once: a canonical UUID or a typed
  id (`SCHEME:value`, the semantic layer's `_TYPED_ID`) stays as it is; any other value is looked up as a
  `UNIVERSE` alias with `arp.db.companies.company_for(session, universe_id=<value>)` and, when that names a
  company, replaced by `str(<its UUID>)`; when it names none, the value stays as it is (the capability then refuses
  it as today). `company_ids` the model put in `args` are not translated. The desk scope `ref`, the stored
  `context` and the response are unchanged.

## Rows of earlier specs changed

`2026-12-05-agent-catalog-python-code-mode.md` AC-1: 17 entries, lane `router` entries last (by id); its AC-5:
prints `17`. `2026-11-27-agent-semantic-layer-ontology.md` AC-66: ids in this order: `aggregate_holdings`, `describe_ontology`,
`query_facts`, `query_operations`, `query_stewardship`, `query_theme_graph`, `query_themes`, `resolve_entities`,
`search_metrics`, `traverse_relations` (lane `sandbox`), then `document_discovery`, `extraction`,
`identity_resolution`, `report_render`, `universe_build`, `xbrl_facts` (lane `plan`), then `query_transition_plan`
(lane `router`).
The test-writer updates those hidden tests in the same change.

## Out of scope

Frontend, retiring `/api/ask`, agent register and run trace, declarative plans, STRATA capabilities, skills.

## Acceptance

"Stand-in M = X" means `model/M.json` holds `{"output": X}`. Unless a row says otherwise the caller is the
unauthenticated dev-mode user of the e2e stack (all roles and grants), `context` is `{"workspace": "home"}`, and
every TurnRouting stand-in `output` also holds `"standalone_question": "s", "reason": "r"`.

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | app started | `GET /api/capabilities` | 17 entries; `query_transition_plan` is last, with lane `router`, effect `read`, domain `transition` | holdout |
| AC-2 | P = a seeded portfolio; TurnRouting = `{route: "read", capability: "aggregate_holdings", args: {portfolio_ids: [P], metric_id: "market_value_eur"}}` | `POST /api/agent/turns` `{"question": "How big is P?", "context": {"workspace": "home"}}` | HTTP 200; `route` `read`; `capability` `aggregate_holdings`; `status` `done`; `result` equals the body of `POST /api/semantic/query/aggregate-holdings` `{"portfolio_ids": [P], "metric_id": "market_value_eur"}` | holdout |
| AC-3 | C = a seeded company id; TurnRouting = `{route: "read", capability: "query_facts", args: {field_ids: ["scope1_emissions"]}}` | `POST /api/agent/turns` with `context` `{"workspace": "argus", "company_id": C}` | `result` equals `POST /api/semantic/query/facts` `{"company_ids": [C], "field_ids": ["scope1_emissions"]}` | holdout |
| AC-4 | as AC-3 | same, plus `"trust_floor": "published"` | `result` equals `/facts` with the same body plus `"trust_floor": "published"` | holdout |
| AC-5 | TurnRouting = `{route: "read", capability: "universe_build", args: {}}` | `POST /api/agent/turns` | `status` `failed`; `error` `universe_build is not a read capability` | holdout |
| AC-6 | TurnRouting = `{route: "read", capability: null}` | same | `status` `failed`; `error` `None is not a read capability` | holdout |
| AC-7 | TurnRouting = `{route: "read", capability: "aggregate_holdings", args: {}}` | same | `status` `failed`; `error` starts with `aggregate_holdings: metric_id:` | holdout |
| AC-8 | caller `t_analyst1` (no `holdings_reader`); routing as AC-2 | same | `status` `failed`; `error` equals the `detail` that `/aggregate-holdings` returns to `t_analyst1` for the same body | holdout |
| AC-9 | R = random token; TurnRouting = `{route: "read", capability: "query_transition_plan", args: {company: "zzz-R"}}` | same | `status` `done`; `result` = `{"answer_text": "No completed transition plan assessment includes zzz-R."}` | holdout |
| AC-10 | `arp.storage.factories.get_run_store` monkeypatched to a `RunStore` holding one completed `transition_plan` run with company `Acme` (fixture as in `tests/test_ask_transition_plan.py`) | the `query_transition_plan` handler with `{company: "Acme"}` | returns a dict with `company` `Acme`, `run_id` of that run, and `answer_text` starting `Acme: newest transition plan assessment` | unit |
| AC-11 | stand-in code `RESULT = {"n": 1}` for question `s`; TurnRouting = `{route: "code"}` | `POST /api/agent/turns` | `route` `code`; `status` `done`; `GET /api/agent/explorations/{exploration_id}` has `result` `{"n": 1}` | holdout |
| AC-12 | C = a `company_id` from `GET /api/desk/companies` with `reports` ≥ 1; TurnRouting = `{route: "documents"}` | `POST /api/agent/turns` with `context.company_id` = C | `status` `running`; `GET /api/desk/chats/{desk_chat_id}` scope has one item with `kind` `company`, `ref` C; `GET /api/desk/turns/{desk_turn_id}` → 200 | holdout |
| AC-13 | TurnRouting = `{route: "documents"}` | `POST /api/agent/turns` without `company_id` | `status` `failed`; `error` `documents needs context.company_id`; `desk_chat_id` `null` | holdout |
| AC-14 | caller `t_viewer1` | `POST /api/agent/turns` | HTTP 403; no `TurnRouting` entry added to `calls.jsonl` | holdout |
| AC-15 | TurnRouting = `{route: "plan"}`; stand-in PlanScript = a script the checker accepts (as in the existing plan holdouts) | `POST /api/agent/turns` | `status` `draft`; `GET /api/plans/{plan_id}` shows status `draft` | holdout |
| AC-16 | TurnRouting = `{route: "plan"}`; stand-in PlanScript = `{"script": "x = ("}` | same | `status` `failed`; `plan_id` `null`; `error` non-empty | holdout |
| AC-17 | no `context.document` | `POST /api/agent/turns` (any routing) | the `TurnRouting` entry in `calls.jsonl` has `system` containing the line `Routes: read, code, documents, plan` and not `Routes: read, code, documents, plan, edit` | holdout |
| AC-18 | `context.document` = `{kind: "deck", id: D}` | same | that `system` contains the line `Routes: read, code, documents, plan, edit` | holdout |
| AC-19 | D = an existing deck; caller `t_analyst1`; TurnRouting = `{route: "edit"}` | `POST /api/agent/turns` with `context.document` = `{kind: "deck", id: D}` | `status` `running`; `GET /api/refine/turns/{refine_turn_id}` → 200 | holdout |
| AC-20 | as AC-19, but D = an id no deck has | same | `status` `failed`; `error` equals the detail `POST /api/refine/deck/{D}/turns` returns to `t_analyst1` | holdout |
| AC-21 | TurnRouting = `{route: "edit"}` | `POST /api/agent/turns` without `context.document` | `status` `failed`; `error` `edit needs context.document` | holdout |
| AC-22 | a turn T posted by `t_analyst1` | `GET /api/agent/turns/{T.turn_id}` by `t_analyst1` | HTTP 200; body equals T's POST response | holdout |
| AC-23 | as AC-22 | same by `t_viewer1` | HTTP 404 `{"detail": "turn not found"}` | holdout |
| AC-24 | a turn T with question `first R` (R random) | `POST /api/agent/turns` with `thread_id` = T.thread_id | response `thread_id` = T.thread_id; the new `TurnRouting` entry's `prompt` in `calls.jsonl` contains `Q: first R ->` | holdout |
| AC-25 | — | `POST /api/agent/turns` with `thread_id` = a random UUID | HTTP 404 `{"detail": "thread not found"}` | holdout |
| AC-26 | no `model/TurnRouting.json` in the stand-ins | `POST /api/agent/turns` | HTTP 502 `{"detail": "router model failed"}` | holdout |
| AC-27 | — | `POST /api/agent/turns` with `question` of 1001 chars; with `context.workspace` `x`; with `trust_floor` `x` | each HTTP 422 | holdout |
| AC-27a | TurnRouting = `{route: "read", capability: "query_facts", args: {field_ids: ["scope1_emissions"]}}` | `POST /api/agent/turns` without `context.company_id` | `status` `done`; `result` equals `/facts` `{"field_ids": ["scope1_emissions"]}` | holdout |
| AC-27b | TurnRouting = `{route: "code"}`; no stand-in code for `s` | `POST /api/agent/turns` | `status` `failed`; `error` starts with `no code was written for this question:`; `exploration_id` `null` | holdout |
| AC-27c | any routing | `POST /api/agent/turns` | the `TurnRouting` `system` has a line starting `query_facts: ` and one starting `query_transition_plan: `, and no line starting `universe_build: ` | holdout |
| AC-27d | — | `POST /api/agent/turns` with an extra body key `foo` | HTTP 422 | holdout |
| AC-27e | a thread of 6 turns with questions `q1 R` … `q6 R` | a 7th turn in that thread | its `TurnRouting` `prompt` contains `Q: q2 R ->` to `Q: q6 R ->` and not `Q: q1 R ->` | holdout |
| AC-27g | — | `POST /api/agent/turns` with `context` `{"workspace": "argus", "company_id": "C-R"}` (R random), question `qR` | the `TurnRouting` `prompt` in `calls.jsonl` contains `qR` and contains `"company_id": "C-R"` | holdout |
| AC-27f | — | `GET /api/agent/turns/<random UUID>` | HTTP 404 `{"detail": "turn not found"}` | holdout |
| AC-28 | merged | `cd backend && python scripts/export_openapi.py && cd ../frontend && npm run gen:api && git diff --exit-code` | exits 0 | unit |

Must not change:

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-29 | merged | `cd backend && python3 -m pytest tests/test_api_ask.py tests/test_agent_asks_pg.py tests/test_ask_transition_plan.py` (Postgres set) | exits 0 with the same test count as before this PR | unit |
| AC-30 | a turn was posted | `GET /api/agent/ask-threads` | same list as before the turn | holdout |
| AC-31 | stand-in code `RESULT = am_sdk.query_transition_plan(company="x")` for question `q31` | `POST /api/agent/explorations` `{"question": "q31"}` | `status` `failed`; `error` contains `query_transition_plan` | holdout |
| AC-32 | merged | `python3 .github/scripts/arch_guard.py --strict` | exits 0; `.github/arch_allowlist.json` unchanged | holdout |
| AC-33 | a company U registered with the `UNIVERSE` alias `RWE` (holdout: `POST /api/argus/flows`, then `POST /api/argus/flows/{id}/companies/upload` with CSV `company_id,name,isin` / `RWE,RWE AG,<an ISIN no other test uses>`; U = `id` of `GET /api/companies/UNIVERSE:RWE`, which answers 200 before the When step); TurnRouting = `{route: "read", capability: "query_facts", args: {field_ids: ["scope1_emissions"]}}` | `POST /api/agent/turns` with `context` `{"workspace": "argus", "company_id": "RWE"}` | `status` `done`; `result` equals `POST /api/semantic/query/facts` `{"company_ids": ["<U>"], "field_ids": ["scope1_emissions"]}` | holdout |
| AC-34 | no company has the `UNIVERSE` alias `NOPE`; same TurnRouting | `context.company_id` `NOPE` | `status` `failed`; `error` contains `Pass a canonical company UUID or typed ID` | holdout |
| AC-35 | as AC-33, TurnRouting `{route: "documents"}` | `context.company_id` `RWE` | the created desk chat's scope is `[{kind: "company", ref: "RWE"}]` (unchanged) | unit |
| AC-36 | as AC-33 | the turn is stored | the `app_documents` row of kind `agent_turn`, key `turn_id`, has `payload.context.company_id` = `RWE` | unit |
| AC-37 | as AC-33, TurnRouting args `{field_ids: [...], company_ids: ["RWE"]}` | the turn runs | `status` `failed` with the same refusal as AC-34 (model-written ids are not translated) | unit |
