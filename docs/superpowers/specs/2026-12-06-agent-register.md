# Agent layer, part 6: the agent register

Status: Approved 2026-12-06 (self-approved after four spec-critic rounds, owner rule of 2026-11-28).
Slug: `agent-register`
Risk: `risk:normal` (no migration, no auth change, no money path, no model call).
Size: 1 slice, one PR.
Design: artifact "Einheitliches Agenten-Layer" (https://claude.ai/artifact/6VSMJszqJymuJYWmK1gXBT), slice 4 of 9.

## Why

ARP has seven places where a model decides what happens next (an "agent"), each written on its own: Ask ARP, the
agent turn router, Explore, the Quant Loop, the plan drafter, Present and the Research Desk. Nobody can see in one
place which agents exist, which model each uses, which capabilities it may call and where a person has to approve
its output. The design put this register on the run trace; the run-trace tables (`ModelCall`, `VerificationCheck`)
are not on main, so v1 is the register alone, readable over HTTP. Linking each model call to an agent id waits for
the run-trace tables.

## Who uses it

The AgentPanel (design slice 6), which shows "who answered and what it may do"; reviewers and the tech team who
ask "what agents does ARP have?"; developers adding an agent, who add one entry.

## What exists today (v2 main 5e549ee)

- `arp/platform/agent/catalog.py`: `Capability`, `register()`, `catalog()`; `wire()` registers the capabilities
  from `arp/runtime/platform_capabilities.py`. `GET /api/capabilities` lists them.
- The seven model-driven entrypoints, each calling `complete_structured` on the client from
  `arp.api.deps.get_llm_client()` (model setting `llm_model`):

| Agent | Route(s) | Output model(s) | Code |
|-------|----------|-----------------|------|
| Ask ARP | `POST /api/ask`, `POST /api/agent/asks` | `AskRouting` | `arp/api/routers/ask.py::answer` |
| Turn router | `POST /api/agent/turns` | `TurnRouting` | `arp/api/routers/agent.py` |
| Explore | `POST /api/agent/explorations` (`max_turns` 1), `POST /api/agent/explorations/{exploration_id}/miniapp` | `PythonExplorationCode`, `MiniApp` | `arp/agent/explorations.py` |
| Quant Loop | `POST /api/agent/explorations` (`max_turns` > 1) | `QuantTurnAction` | `arp/agent/quant_loop.py` |
| Plan drafter | `POST /api/plans`, `POST /api/plans/{plan_id}/replan`, `POST /api/agent/explorations/{exploration_id}/plan` | `PlanSteps` | `arp/orchestration/plan_planner.py` |
| Present | `POST /api/agent/presentations` | `GatherPlan`, `Storyline` | `arp/agent/presentation/gather.py`, `arp/reporting/storyline.py` |
| Research Desk | `POST /api/desk/chats/{chat_id}/turns` | `DeskSubQuestions`, `DeskAnswer` | `arp/research_desk/turn.py` |

## Decisions

- **D1 `AgentSpec`.** A frozen dataclass in a new module `arp/platform/agent/agents.py`: `id` (str), `name` (str),
  `summary` (one sentence), `routes` (tuple of `"METHOD /path"` strings: the HTTP routes whose own handler makes
  one of the entry's model calls; an agent reached through another agent, such as Explore and the plan drafter
  through `POST /api/agent/turns`, is not listed again under that route), `model_setting` (name of a `Settings`
  field), `output_models` (tuple of class names), `capabilities` (tuple of catalog ids, or the lane selectors
  `lane:sandbox`, `lane:plan`, `reads`), `human_gate` (`"accept"`, `"approve"`, `"storyline_review"` or None).
  `register_agents(*specs)` adds them; an id already registered raises `ValueError("agent already registered:
  <id>")` and adds none of the call's specs. `agents()` returns them in registration order. Nothing reads them at
  import.
- **D2 The seven entries.** `arp/runtime/platform_agents.py` defines `PLATFORM_AGENTS`, registered by `wire()`
  after the capabilities, inside the same once-guard as the capability registration, so a second `wire()` is a
  no-op. Before `register_capabilities`, `wire()` checks every non-selector capability of
  `PLATFORM_AGENTS` against the ids in `arp.runtime.container`'s module-level `PLATFORM_CAPABILITIES` and raises
  before anything is registered; the once-guard `container._capabilities_registered` is set only after a
  successful registration. Values (`model_setting` is `llm_model` for all seven):

| id | name | routes | output_models | capabilities | human_gate |
|----|------|--------|---------------|--------------|------------|
| `ask_arp` | Ask ARP | `POST /api/ask`, `POST /api/agent/asks` | `AskRouting` | (none) | None |
| `explore` | Explore | `POST /api/agent/explorations`, `POST /api/agent/explorations/{exploration_id}/miniapp` | `PythonExplorationCode`, `MiniApp` | `lane:sandbox` | `accept` |
| `plan_drafter` | Plan drafter | `POST /api/plans`, `POST /api/plans/{plan_id}/replan`, `POST /api/agent/explorations/{exploration_id}/plan` | `PlanSteps` | `lane:plan` | `approve` |
| `present` | Present | `POST /api/agent/presentations` | `GatherPlan`, `Storyline` | `aggregate_holdings`, `query_facts`, `query_operations` | `storyline_review` |
| `quant_loop` | Quant Loop | `POST /api/agent/explorations` | `QuantTurnAction` | `lane:sandbox` | `accept` |
| `research_desk` | Research Desk | `POST /api/desk/chats/{chat_id}/turns` | `DeskSubQuestions`, `DeskAnswer` | (none) | None |
| `turn_router` | Agent turn router | `POST /api/agent/turns` | `TurnRouting` | `reads` | None |

  Each entry's `summary` is one sentence the builder writes (not checked word for word). That check raises `ValueError("agent <id>: unknown capability <cap>")` for the first entry (in D2
  order) naming an id that is not there (selectors are not checked).
- **D3 `GET /api/agents`.** In a new router `arp/api/routers/agents.py`, open to every signed-in role (it reads
  only code and settings). Response: a list sorted by `id`, each item `{id, name, summary, routes, model, output_models,
  capabilities, human_gate}`:
  - `model`: the value of the `Settings` field `model_setting` when the request is served;
  - `capabilities`: selectors expanded, then sorted by id with duplicates removed: `lane:sandbox` → the ids of the
    catalog's sandbox-lane entries, `lane:plan` → the plan-lane ids, `reads` → the ids of every entry the turn
    router may run (effect `read` with a `handler`); a plain id stays as it is.
  - `routes`, `output_models` as lists in the order of D2.
- **D4 No behaviour change.** No agent reads the register to decide anything in v1; prompts, routes and models stay
  as they are. The register is checked against the code by a unit test (D5), not by CI introspection.
- **D5 Drift test.** Each output model name has one home module: `AskRouting` in `arp.ask`, `TurnRouting` in
  `arp.agent.router`, `PythonExplorationCode` and `MiniApp` in `arp.agent.explorations`, `QuantTurnAction` in
  `arp.agent.quant_loop`, `PlanSteps` in `arp.orchestration.plan_planner`, `GatherPlan` in
  `arp.agent.presentation.gather`, `Storyline` in `arp.schemas.reporting`, `DeskSubQuestions` and `DeskAnswer` in
  `arp.research_desk.check`. A unit test asserts, for each entry, that each name imports from its home module as a
  pydantic model class, and that the name occurs as a whole word (regex `\bName\b`) in the source text of at
  least one of the entry's code files of the "What exists today" table (`path::func` means the whole file `path`).

## Non-goals

- Model-call or verification tracing, or an `agent_id` on stored turns, runs or model calls (waits for the
  run-trace tables owned by the architecture thread).
- Per-agent model settings (all seven keep `llm_model`).
- UI (AgentPanel is design slice 6).
- The agent board's block drawer (`POST /api/agent/boards/{thread_kind}/{thread_id}/draw`, `BoardBlockDraft`): it
  renders a block on a board and decides nothing about what runs next, so v1 does not register it.
- Registering the many extraction, reporting and theme helpers that call a model inside a pipeline step; they are
  steps, not agents.

## Acceptance

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | the app started | `GET /api/agents` | 200; 7 items with `id` in order `ask_arp, explore, plan_drafter, present, quant_loop, research_desk, turn_router` | holdout |
| AC-2 | the app started | `GET /api/agents` | each item has exactly the keys `id, name, summary, routes, model, output_models, capabilities, human_gate` | holdout |
| AC-3 | the app started | `GET /api/agents` | `name`, `routes`, `output_models` and `human_gate` of every item equal D2's table (lists in table order; None as JSON null) | holdout |
| AC-4 | `ARP_LLM_MODEL=M` exported when the API starts (`e2e_stack.sh restart-api`) | `GET /api/agents` | every item's `model` is M | holdout |
| AC-5 | the app started | `GET /api/agents` and `GET /api/capabilities` | `explore.capabilities` and `quant_loop.capabilities` each equal the sorted ids of the capabilities with `lane` `sandbox` | holdout |
| AC-6 | the app started | same two requests | `plan_drafter.capabilities` equals the sorted ids with `lane` `plan` | holdout |
| AC-7 | the app started | same two requests | `turn_router.capabilities` equals the sorted ids with `effect` `read` (every read in the catalog has a handler) | holdout |
| AC-8 | the app started | `GET /api/agents` | `present.capabilities` is `["aggregate_holdings","query_facts","query_operations"]`; `ask_arp.capabilities` and `research_desk.capabilities` are `[]` | holdout |
| AC-9 | the app started, a viewer principal | `GET /api/agents` | 200 | unit |
| AC-10 | an empty agent register with `explore` registered | `register_agents(<spec with id "explore">, <spec with id "x">)` | `ValueError` with message `agent already registered: explore`; `agents()` still holds only `explore` | unit |
| AC-11 | `arp.runtime.container.PLATFORM_CAPABILITIES` patched to omit `query_facts`, the once-guard reset, empty catalog and register | `wire()` | `ValueError` with message `agent present: unknown capability query_facts`; `agents()` is `[]`; `catalog()` is `[]` | unit |
| AC-15 | none | `wire()` called twice | no error; `agents()` has 7 entries | unit |
| AC-12 | none | the drift test of D5 | passes on the PR's head: every `output_models` name imports from its D5 home module as a pydantic `BaseModel` subclass and occurs as a whole word in at least one of that agent's code files | unit |

Must not change:

| ID    | Given | When | Then (observable, exact) | Checked by |
|-------|-------|------|--------------------------|------------|
| AC-13 | the app started | `GET /api/capabilities` | 200; the `sandbox` lane contains `aggregate_holdings, describe_ontology, query_facts, query_operations, query_stewardship, query_theme_graph, query_themes, resolve_entities, search_metrics, traverse_relations` (exactly these 10, or these 10 plus `search_sections`); the `plan` lane is exactly `document_discovery, extraction, identity_resolution, report_render, universe_build, xbrl_facts`; the `router` lane is exactly `query_transition_plan` | holdout |
| AC-14 | `ARP_STANDINS_DIR` set when the API starts (`e2e_stack.sh restart-api`), its `model/TurnRouting.json` = `{"output": X}` where X = `{"route": "read", "capability": "query_operations", "args": {"target": "feeds"}, "standalone_question": "feed status?", "reason": "query_operations answers it"}` | `POST /api/agent/turns` `{"question": "feed status?", "context": {"workspace": "data_hub"}}` | turn `status` `done`, `route` `read`, `capability` `query_operations` (as before) | holdout |
