# Agent layer, part 3: skills v1

Status: Approved 2026-12-06 (self-approved after three spec-critic rounds, owner rule of 2026-11-28).
Slug: `agent-skills`
Risk: `risk:normal` (no migration, no auth change, no money path).
Size: 1 slice, one PR. Needs `agent-turn-router` merged (v2 main b1be67a has it).
Design: artifact "Einheitliches Agenten-Layer" (https://claude.ai/artifact/6VSMJszqJymuJYWmK1gXBT), slice 8 of 9.
Basis: owner decision 2026-12-05 22:46 (Berlin): skills yes, MCP later.

## Why

A turn today can use every read capability and every plan step. Recurring research jobs (a theme deep dive, a
disclosure pipeline, an engagement dossier) need the same instructions each time and should only touch the
capabilities they are meant for. A skill is a reviewed text file that gives the router those instructions and
narrows what a turn may do: what runs is what the caller's role allows, intersected with what the skill lists.

## Who uses it

Analysts asking through `POST /api/agent/turns` with a skill picked, and developers adding a skill by adding one
file. The AgentPanel (design slice 6) will offer the skill picker; this spec adds only the API.

## What exists today (v2 main b1be67a)

- `arp/platform/agent/catalog.py`: `Capability(id, summary, domain, effect, lane, input_model, output_note,
  handler)`, `catalog()`. `wire()` registers 17: 10 lane `sandbox` reads, 6 lane `plan` runs
  (`document_discovery`, `extraction`, `identity_resolution`, `report_render`, `universe_build`, `xbrl_facts`),
  1 lane `router` read (`query_transition_plan`).
- `arp/agent/router.py`: `TurnRouting`, `system_prompt(has_document)`, `user_prompt`, `run_read`, `TurnStore`.
  `arp/api/routers/agent.py`: `AgentTurnRequest`, `AgentTurn`, `POST/GET /api/agent/turns`, route dispatch
  (`_code`, `_documents`, `_plan`, `_edit`). `_plan` calls `draft_plan(question, llm, store, plans._context(),
  check=plans._check_sources)`.
- `arp/orchestration/plan_planner.py::draft_plan(brief, llm, store, context, check)`: `check` gets the dry-run
  steps (`[{seq, kind, params, depends_on}]`, `kind` = the plan step name, which equals the plan-lane capability
  id) and returns error lines; any error rejects that attempt; two failed attempts raise `PlanRejected`.
- PyYAML is not a core dependency.

## Decisions

- **D1 Skill file.** One folder per skill: `backend/arp/agent/skills/<id>/SKILL.md`, shipped as package data
  (`[tool.setuptools.package-data]` `"arp.agent.skills" = ["*/SKILL.md"]`). The loader is
  `arp/agent/skills/__init__.py` (a regular package; there is no `arp/agent/skills.py`). `<id>` matches
  `^[a-z][a-z0-9-]{1,39}$`. The file starts with a front matter block between two lines `---`, one `key: value`
  per line, no YAML library: `name` (= the folder name), `description` (1–200 chars), `routes` (comma-separated,
  each one of `read`, `documents`, `plan`; at least one), `capabilities` (comma-separated catalog ids, at least
  one). After the closing `---` comes the body: the instructions, 1–4000 chars after stripping whitespace.
  `code` and `edit` are not skill routes in v1 (code mode would need sandbox tokens scoped per skill).
- **D2 Loading and checks.** `arp/agent/skills/__init__.py` holds `Skill(id, description, routes, capabilities,
  instructions)`, `load_skills(folder: Path = SKILLS_DIR) -> list[Skill]` (validates and returns, keeps nothing), a module-level
  list with `set_skills(list[Skill])`, and `skills()` returning that list. `wire()` calls
  `set_skills(load_skills())` once per process, after the capabilities are registered. Nothing in `arp.agent`
  imports `arp.runtime`. It reads every `SKILL.md` under the skills folder, sorted by id, and raises
  `ValueError` with the message `skill <file path>: <problem>` for the first problem found, `<problem>` being
  exactly one of: `no front matter` (no opening or closing `---` line), `bad line <n>` (a front-matter line without `: `, n counted
  from 1 at the file's first line), `missing field <field>` (absent or empty), `description is <n> chars, max 200`,
  `bad id <folder>`, `name <name> does not match folder
  <folder>`, `unknown route <route>`, `unknown capability <id>`, `capability <id> is not a read or plan step`
  (allowed: effect `read` with lane `sandbox`/`router`, or effect `run` with lane `plan`), `body is empty`,
  `body is <n> chars, max 4000`. Unknown front-matter keys are ignored.
  An app with a bad skill therefore does not start. `skills()` returns the loaded list (empty before `wire()`).
- **D3 List endpoint.** `GET /api/agent/skills` on the existing `agent.router` (so any signed-in role) returns
  `[{id, description, routes, capabilities}]` sorted by id, `routes` and `capabilities` in file order. OpenAPI and
  `gen:api` regenerated.
- **D4 Turn with a skill.** `AgentTurnRequest` gains optional `skill` (string). A `skill` not in `skills()` →
  HTTP 404 `{"detail": "skill not found"}` before the routing call (no `TurnRouting` entry in `calls.jsonl`, nothing
  stored). With a skill, the routing system prompt changes in three ways only: the routes line lists the skill's
  routes in the order `read, documents, plan` (plus `, edit` never), the capability lines list only the skill's
  read capabilities, and `\n\nSkill <id>:\n<instructions>` is appended at the end. Without
  `skill` the prompt is unchanged byte for byte.
- **D5 Enforcement.** After routing, with a skill:
  - a route not in the skill's `routes` → `failed`, `error` = `route <route> is not allowed by skill <id>`;
  - `read` with a capability not in the skill's `capabilities` → `failed`, `error` = `<capability> is not allowed
    by skill <id>` (`None` printed as `None`), checked before the existing read checks;
  - `plan`: `draft_plan` gets as `context` the existing `plans._context()` text followed by
    `\n\nSkill <id>:\n<instructions>`; its `check` returns `plans._check_sources(steps)` plus one line
    `step <kind> is not allowed by skill <id>` per step whose `kind` is not in the skill's `capabilities`. A plan
    rejected twice fails as today (`failed`, `error` = the `PlanRejected` message).
  - `documents` runs as today.
  The caller's role checks inside each handler and endpoint stay as they are; a skill never adds a capability.
- **D6 Stored turn.** `AgentTurn` gains `skill: str | None = None` (the request's value); turns stored before this change
  return `skill` `null`. `GET /api/agent/turns/{id}`
  returns it. Thread history lines are unchanged.
- **D7 Three skills ship.**
  - `theme-deep-dive`: routes `read`; capabilities `query_themes`, `query_theme_graph`, `traverse_relations`,
    `query_facts`, `aggregate_holdings`, `resolve_entities`. Instructions: answer one question about a theme's
    companies, value chain and holdings exposure with one read; name the theme in the arguments.
  - `disclosure-pipeline`: routes `plan`; capabilities `universe_build`, `document_discovery`, `extraction`,
    `identity_resolution`. Instructions: draft a plan that builds or reuses a saved universe, finds its
    companies' documents and extracts the asked fields; no report rendering.
  - `engagement-dossier`: routes `read`, `documents`; capabilities `query_stewardship`, `query_facts`,
    `query_transition_plan`, `resolve_entities`. Instructions: gather what is known about one company for an
    engagement: stewardship record, key facts, newest transition plan assessment; send questions about what its
    reports say to `documents`.
  The wording of the instructions is the builder's, within these lines and the 4000-char limit.

## Rows of earlier specs changed

None. `agent-turn-router` rows hold for turns without `skill`.

## Out of scope

Choosing a skill automatically (the router picks no skill), skills on the `code` and `edit` routes, per-agent
permissions (agent register, design slice 4), a skill picker in the UI (slice 6), MCP, editing skills through the
API.

## Acceptance

As in `agent-turn-router`: `TurnRouting = {...}` is the `output` of `model/TurnRouting.json`, and every such
`output` also holds `"standalone_question": "s", "reason": "r"`. Stand-in PlanScript `X` means
`model/PlanScript.json` = `{"output": {"script": X}}`.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | stack default | `GET /api/agent/skills` as `t_analyst1` | HTTP 200; ids in order `disclosure-pipeline`, `engagement-dossier`, `theme-deep-dive` | holdout |
| AC-2 | stack default | `GET /api/agent/skills` | `engagement-dossier` has `routes` `["read", "documents"]` and `capabilities` `["query_stewardship", "query_facts", "query_transition_plan", "resolve_entities"]` | holdout |
| AC-2a | stack default | `GET /api/agent/skills` | `theme-deep-dive` has `routes` `["read"]` and `capabilities` `["query_themes", "query_theme_graph", "traverse_relations", "query_facts", "aggregate_holdings", "resolve_entities"]` | holdout |
| AC-2b | stack default | `GET /api/agent/skills` | `disclosure-pipeline` has `routes` `["plan"]` and `capabilities` `["universe_build", "document_discovery", "extraction", "identity_resolution"]` | holdout |
| AC-3 | stack default | `GET /api/agent/skills` as `t_viewer1` | HTTP 200, same body as AC-1's | holdout |
| AC-4 | — | `POST /api/agent/turns` with `skill` `nope` | HTTP 404 `{"detail": "skill not found"}`; no `TurnRouting` entry added to `calls.jsonl` | holdout |
| AC-5 | any routing | `POST /api/agent/turns` with `skill` `engagement-dossier` | the `TurnRouting` `system` contains the line `Routes: read, documents`, a line starting `query_stewardship: `, no line starting `query_themes: `, contains `\n\nSkill engagement-dossier:\n`, and the text after that marker is non-empty and is the end of `system` | holdout |
| AC-6 | any routing | `POST /api/agent/turns` without `skill` and without `context.document` | the `TurnRouting` `system` contains the line `Routes: read, code, documents, plan`, a line starting `query_themes: ` and one starting `query_transition_plan: `, and no line starting `Skill ` | holdout |
| AC-7 | TurnRouting = `{route: "code"}` | `POST /api/agent/turns` with `skill` `engagement-dossier` | `status` `failed`; `error` `route code is not allowed by skill engagement-dossier`; `exploration_id` `null`; `skill` `engagement-dossier` | holdout |
| AC-8 | TurnRouting = `{route: "read", capability: "query_themes", args: {}}` | `POST /api/agent/turns` with `skill` `engagement-dossier` | `status` `failed`; `error` `query_themes is not allowed by skill engagement-dossier` | holdout |
| AC-9 | C = a seeded company id; TurnRouting = `{route: "read", capability: "query_facts", args: {field_ids: ["scope1_emissions"]}}` | `POST /api/agent/turns` with `skill` `engagement-dossier`, `context.company_id` C | `status` `done`; `result` equals `POST /api/semantic/query/facts` `{"company_ids": [C], "field_ids": ["scope1_emissions"]}` | holdout |
| AC-10 | TurnRouting = `{route: "plan"}`; stand-in PlanScript `r = report_render(source_ids=["x"])` | `POST /api/agent/turns` with `skill` `disclosure-pipeline` | `status` `failed`; `plan_id` `null`; `error` contains `step report_render is not allowed by skill disclosure-pipeline` | holdout |
| AC-11 | TurnRouting = `{route: "plan"}`; S = a saved universe and T = a taxonomy id, set up as in agent-turn-router AC-15's holdout fixture; stand-in PlanScript script `u = universe_build(taxonomy_id=T, source=S)` then `d = document_discovery(universe_run_id=u.run_id)` | `POST /api/agent/turns` with `skill` `disclosure-pipeline` | `status` `draft`; `GET /api/plans/{plan_id}` shows status `draft` | holdout |
| AC-12 | TurnRouting = `{route: "plan"}`; stand-in PlanScript as AC-11 | `POST /api/agent/turns` with `skill` `disclosure-pipeline` | the `PlanScript` `prompt` in `calls.jsonl` contains `Skill disclosure-pipeline:` | holdout |
| AC-12a | TurnRouting = `{route: "documents"}` | `POST /api/agent/turns` with `skill` `engagement-dossier`, no `context.company_id` | `status` `failed`; `error` `documents needs context.company_id` | holdout |
| AC-13 | a turn T posted with `skill` `theme-deep-dive` | `GET /api/agent/turns/{T.turn_id}` | `skill` `theme-deep-dive` | holdout |
| AC-14 | a turn posted without `skill` | its POST response | `skill` `null` | holdout |
| AC-15 | a skills folder with one `SKILL.md` naming capability `no_such_cap` | `load_skills()` after `wire()` | raises `ValueError` whose message starts `skill ` and ends `: unknown capability no_such_cap` | unit |
| AC-16 | folder `abc` whose `SKILL.md` has `name: xyz` | `load_skills()` | message ends `: name xyz does not match folder abc` | unit |
| AC-17 | a `SKILL.md` with `routes: read, code` | `load_skills()` | message ends `: unknown route code` | unit |
| AC-18 | the catalog monkeypatched (not `register()`) to also hold `p_x` (effect `propose`, lane `plan`); skill A lists `universe_build`, skill B lists `p_x` | `load_skills()` on A alone, then on B alone | A loads; B's message ends `: capability p_x is not a read or plan step` | unit |
| AC-19 | a `SKILL.md` with a 4001-char body | `load_skills()` | message ends `: body is 4001 chars, max 4000` | unit |
| AC-19a | a `SKILL.md` with a 201-char description | `load_skills()` | message ends `: description is 201 chars, max 200` | unit |
| AC-20 | the shipped skills | `wire()` then `skills()` | 3 skills; every body 1–4000 chars | unit |
| AC-21 | merged | `python3 .github/scripts/arch_guard.py --strict` | exits 0; `.github/arch_allowlist.json` unchanged | unit |
| AC-22 | stack default | `GET /api/capabilities` | HTTP 200; 17 entries | holdout |
| AC-23 | stand-in PlanScript as AC-10 | `POST /api/plans` `{"brief": "b"}` | `status` `draft`; the `PlanScript` `prompt` in `calls.jsonl` contains no `Skill ` | holdout |

Must not change: turns without `skill` (AC-6, AC-14, and every `agent-turn-router` row), `GET /api/capabilities`
(AC-22), `POST /api/plans` (AC-23).
