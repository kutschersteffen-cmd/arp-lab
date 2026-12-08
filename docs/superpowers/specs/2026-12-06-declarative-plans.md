# Agent layer, part 4: declarative plan steps instead of plan scripts

Status: Approved 2026-12-06 (self-approved after four spec-critic rounds, owner rule of 2026-11-28; format chosen by the owner 06:52 Berlin).
Slug: `declarative-plans`
Risk: `risk:high` (changes the stored plan format and retires accepted rows of earlier specs; no DDL).
Size: 2 slices, one PR each. Needs the worker move (v2 PR #277, main feb9c91).
Design: artifact "Einheitliches Agenten-Layer" (https://claude.ai/artifact/6VSMJszqJymuJYWmK1gXBT), slice 5 of 9,
handoff decision D3. Owner decision 2026-12-06 06:52 (Berlin): JSON steps. Python code mode (Explore, Quant Loop,
the router's `code` route) is not touched by this spec and stays on (owner, 06:53).

## Why

A plan is a restricted Python script today. Checking and running it takes a tree-walking interpreter
(`plan_interp.py`, 246 lines), a checker (`plan_check.py`, 91 lines) and AST surgery for templates
(`plan_store.with_source`). Every planner golden case is a straight chain of steps. A plan as a JSON list of
catalog plan steps, each argument a literal or a reference to an earlier step, says the same thing, is checked by
Pydantic and runs in a plain loop.

## Who uses it

Analysts who draft, edit, approve and re-plan research plans on the Agent screen or through `/api/plans`, the
router's `plan` route, skills with the `plan` route, and the plan worker.

## What exists today (v2 main feb9c91)

- Plan steps = catalog lane `plan` (`plan_api.steps()`): `universe_build`, `document_discovery`, `extraction`,
  `xbrl_facts`, `report_render`, `identity_resolution`; inputs in `orchestration/step_inputs.py`.
- `plan_planner.draft_plan` / `replan_plan`: model output `PlanScript {script}`, two attempts, `PlanRejected`.
- `plan_store`: `create`, `update_script`, `replan` call `_checked_dry_run(script, previous, first_seq, check)`
  (= `check_script` + `dry_run`); the dry run is stored as `dry_run` (`[{seq, kind, params, depends_on}]`).
  A re-planned plan reads kept results as `previous[i]`; `kept_calls` gives `previous` and `first_seq`.
  Templates: `save_template`, `instantiate(name, source)` via `with_source`.
- `plan_executor._run` binds each step to `call(kind, seq=..., **params)` and calls `run_script`.
- API `arp/api/routers/plans.py`: `POST /api/plans`, `PUT /api/plans/{id}` (`script` or `budget_usd`), approve,
  replan, run, cancel, `POST /api/plans/{id}/template`, `GET` and instantiate templates. Plans carry `script`,
  `dry_run`, `previous_scripts`.
- CLI `arp plan check <file>`, `arp plan dry-run <target>`, `draft`, `seed-demo`, `golden`.
- Agent screen: "Script" tab (read-only lines), plan card "Script" with Edit / "Save script", Diff tab against
  `previous_scripts`, empty-state copy "a planner writes a short script that chains ARP's runs".

## Decisions

- **D1 Plan format.** A plan is JSON `{"steps": [Step, ...]}` with 1–20 steps. `Step` = `{"id": str, "kind": str,
  "args": {field: Value}}`, no other keys. `id` matches `^[a-z][a-z0-9_]{0,19}$` and is unique within the plan and
  the kept steps (D4). `kind` is a plan step. `Value` is any JSON value; an object is special when its keys are exactly
  `{ref}`, or `companies_of` plus optional `exposure` and `included`. A `ref` may also stand as a list element and
  resolves in place to one string; `companies_of` may stand only as a whole argument value:
  - `{"ref": "<id>.run_id"}` or `{"ref": "<id>.id"}`: that field of an earlier step's result;
  - `{"companies_of": "<id>", "exposure": [..], "included": true|false}` (`exposure` and `included` optional,
    `exposure` values `pure_play|significant|minor|none`): the ids of that step's result companies that match,
    in result order.
  A referenced `<id>` must be a step earlier in the list.
- **D2 Checks and errors.** `orchestration/plan_spec.py` parses and checks a plan and returns error lines, all of
  them, in step order: `plan is not valid JSON`, `plan has <n> steps, max 20`, `plan has no steps`,
  `step <i>: bad id <id>` (i = 1-based position), `duplicate step id <id>`, `step <id>: unknown kind <kind>`,
  `plan is not {"steps": [...]}` (top level not an object or no `steps` list),
  `step <i>: <pydantic message>` (a step that is not `{id: str, kind: str, args: object}`, extra keys forbidden),
  `step <id>: unknown ref <ref>` (also for a later step's id), `step <id>: bad ref <ref>` (a field other than
  `run_id`/`id`), `step <id>: bad exposure <value>`, `step <id>: <field>: companies_of must be the whole value`, `step <id>: <field>: <pydantic message>` (each
  step's `args` validated against its `step_inputs` model with refs replaced by placeholders, as the dry run does
  today), plus the caller's `check` lines (e.g. the saved-universe check). The dry run is computed without running
  anything: one entry per step, `seq` from `first_seq`, `kind`, `id`, `params` = `args` with each ref shown as
  `"<from step <seq>>"` in place and each `companies_of` as `["<from step <seq>>"]`, `depends_on` = the seq of the
  step's first ref or `companies_of` in args order (an int, or `null` when none, as today).
- **D3 Storage and API.** No migration. The `script` column and every `script` field (plans, templates,
  `previous_scripts`, `PUT /api/plans/{id}` body) hold the plan JSON, stored as `json.dumps(plan, indent=2)`.
  Names of fields, endpoints and CLI commands do not change.
- **D4 Re-plan.** Done calls are always a prefix of seqs (a plan stops at its first failure). The model writes only
  the new steps; `PlanStore.replan` builds the new plan as the old plan's steps whose `dry_run` seq has a done call
  (copied unchanged, in order) followed by the new steps, so seqs run 1..n again and new steps may ref kept ids.
  The executor already reuses a done call with the same seq, kind and params, so kept steps never run again;
  `kept_calls`, `first_seq` and `previous` are gone. Editing a re-planned plan's JSON so a kept step's args change
  makes that step run again. Each `previous_scripts` entry written by a re-plan also records `kept: k` (the number
  of kept steps). An edit (`PUT` with `script`) deletes every stored call except, on a re-planned plan, the done
  calls with seq ≤ the newest entry's `kept`; a never re-planned plan loses all its calls on edit, as today. The
  re-plan prompt lists kept steps as `- <id>: step <seq> <kind> <params>
  run_id=<run_id> companies=<n>`; the model's steps may not reuse their ids (`duplicate step id <id>`).
- **D5 Planner.** `PlanScript` becomes `PlanSteps {steps: list[{id: str, kind: str, args: dict}]}` (stand-in file
  `model/PlanSteps.json`) with no length, pattern or uniqueness constraints: D2 alone checks counts, ids and kinds, so
  its error lines reach the model's retry and the API's 422. The system prompt describes D1 with one example chain and no longer mentions Python.
  Two attempts and `PlanRejected` stay; the second attempt gets the first one's error lines as today.
- **D6 Executor.** `_run` walks the steps in order, resolves refs and `companies_of` from the stored results of
  this plan's calls, and calls `call(kind, seq=..., **params)` exactly as today. Review gates, cancel, budget,
  resume and the lease are unchanged. No interpreter and no extra thread.
- **D7 Templates.** `instantiate(name, source)` replaces `args.source` of every `universe_build` step with
  `source`; a template with no `universe_build` step → ValueError `template has no universe_build source to replace`
  (HTTP 422, the message agent-panel-code-mode AC-22 already expects).
- **D8 Retired format.** A stored plan or template whose `script` is not D1 JSON can still be read and listed.
  Editing it with a budget only still works. Editing its steps sends new JSON. Approve, run, resume, re-plan,
  save-as-template and instantiate answer HTTP 409 `{"detail": "plan uses the retired script format; draft it
  again"}` (CLI `approve`, `run`, `resume`, `replan`: exit 1, same text, status unchanged). The retired-format check runs
  before any status check. A retired plan that is already `running` or `awaiting_review` is set `failed` by
  `plan_worker.scan` on its next pass, without waiting for a review, with that error, and no call starts. The CLI
  checks the format before calling the executor. Plan errors from D2 raise `PlanRejected`/`ValueError` as
  today (API 422); there is no 400 class for them any more. `arp plan seed-demo` seeds D1 plans.
- **D9 Removed.** `plan_interp.py` (with `PlanScriptError`, `StepLimitExceeded`), `plan_check.py`, `with_source`,
  `BUILTINS`, the `previous` name, the step and op limits (20 steps replace them).
- **D10 Screen (slice 2).** Agent screen copy, every "script" string: tab `Steps` (was `Script`), card heading
  `Steps`, edit field label `Steps`, button `Save steps`, aria labels `Plan steps` / `Plan steps, read-only`,
  stage placeholders "An exploration has no steps, changes or audit trail: its code and tool calls are in the
  stream." and "The selected plan's steps, changes and audit trail show here.", Diff caption `Steps version <a>
  against version <b>`, aria `Steps diff, version <a> to <b>`, "No re-plan yet, so there are no earlier steps to
  compare.", empty state "…a planner drafts a short list of steps that chains ARP's runs; nothing runs until you
  approve it." Tabs, Edit and Diff still show the JSON text; `depends_on` display is unchanged.

## Slices

1. Backend and CLI: D1–D9, planner golden set on the new format, every row below except AC-20 and AC-21.
2. Frontend: D10, AC-20, AC-21.

## Rows of earlier specs changed

Rule: every accepted row of an earlier spec whose Given, When or stand-in posts, seeds or expects a plan script
now uses the D1 JSON with the same steps and expects the same outcome. Every `PlanScript` in an earlier row (stand-in
file, the `name` in `calls.jsonl`, "the `PlanScript` prompt/system", showcase-themes-fixes's "the planner call"
definition) reads `PlanSteps`. Known rows: research-orchestrator-replan-design AC-1 (plans seeded as D1 JSON, P2;
with a Python script the D8 detail wins); showcase-themes-fixes AC-3–AC-7; research-orchestrator-design AC-11, AC-12, AC-15–AC-19, AC-33 ("the steps
text"), AC-36 (cases pass when the plan passes D2 and its dry run has the kinds in order);
research-orchestrator-replan-design AC-2–AC-14 (AC-6: the new plan refs the kept step's id `u` and its dry-run
entry shows `"<from step 1>"`; AC-8: the new calls are seq 2 and 3 as before); agent-panel-code-mode AC-14, AC-62b, AC-73c; agent-research-examples AC-29b; showcase-themes-fixes AC-1, AC-2, AC-8;
agent-turn-router AC-15, AC-16 (AC-16's stand-in becomes `{"steps": []}`, rejected with `plan has no steps`);
agent-skills AC-10–AC-12, AC-23.

Rows whose Then changes: agent-panel-code-mode AC-13 (Then: detail contains `step <id>: unknown kind smart_search`),
agent-panel-code-mode AC-16 (Then: the `PlanSteps` system prompt contains `identity_resolution` and its input JSON
schema), agent-panel-code-mode AC-29b (the tab is `Steps`, line numbers as before);
agent-screen-fixes AC-13 (clicks the `Steps` tab); agent-research-examples AC-32 (tabs read `Board`, `Steps`,
`Diff`, `Audit`, …).

Retired (the feature is gone): research-orchestrator-design AC-1–AC-10 (Python checker, step limit 500, branching
over per-company values), research-orchestrator-replan-design AC-16 (assigning `previous`),
agent-panel-code-mode AC-10, AC-52, AC-53 (Python checker rules), agent-panel-code-mode AC-22c (a non-literal
template source cannot occur), agent-research-examples AC-20 (Python checker message), agent-research-examples AC-18 and AC-27 (step kind
`transition_plan_assessment` is not in v2's plan lane), security-errors-ssrf AC-55's
`PlanScriptError` and `StepLimitExceeded` entries (classes removed; `test_api_error_handlers.py` drops those two
cases). Rescoped "no test edited" rows
(research-orchestrator-design AC-37, research-orchestrator-replan-design AC-20): they hold under the test rule in
"Must not change" below.

## Out of scope

Loops and branches in plans, a visual step editor, migrating stored Python-script plans (D8), any change to
Python code mode.

## Acceptance

Stand-ins: `PlanSteps X` means `model/PlanSteps.json` = `{"output": X}`. S = a saved universe file name and
T = a taxonomy id, set up as in agent-turn-router AC-15's holdout fixture. `P2` =
`{"steps": [{"id": "u", "kind": "universe_build", "args": {"taxonomy_id": T, "source": S}}, {"id": "d", "kind":
"document_discovery", "args": {"universe_run_id": {"ref": "u.run_id"}}}]}`.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | PlanSteps P2 | `POST /api/plans` `{"brief": "b"}` | HTTP 200; `status` `draft`; `dry_run` kinds `universe_build`, `document_discovery` with seq 1, 2 | holdout |
| AC-2 | as AC-1 | same | `dry_run[1].params.universe_run_id` = `"<from step 1>"`; `dry_run[1].depends_on` = `1`; `dry_run[1].id` = `d` | holdout |
| AC-3 | as AC-1 | same | `json.loads(script)` equals P2 | holdout |
| AC-4 | PlanSteps P2 with `d`'s ref changed to `x.run_id`, both attempts | `POST /api/plans` | HTTP 422; detail contains `step d: unknown ref x.run_id` | holdout |
| AC-5 | PlanSteps P2 with the two steps swapped, both attempts | `POST /api/plans` | HTTP 422; detail contains `step d: unknown ref u.run_id` | holdout |
| AC-6 | PlanSteps P2 with `d.args.foo` = 1, both attempts | `POST /api/plans` | HTTP 422; detail contains `step d: foo: ` | holdout |
| AC-7 | PlanSteps P2 with `d.kind` = `query_facts`, both attempts | `POST /api/plans` | HTTP 422; detail contains `step d: unknown kind query_facts` | holdout |
| AC-8 | PlanSteps P2 with both ids `u` (and the ref `u.run_id`), both attempts | `POST /api/plans` | HTTP 422; detail contains `duplicate step id u` | holdout |
| AC-9 | PlanSteps with 21 `universe_build` steps (ids `s1`…`s21`, args as `u`), both attempts | `POST /api/plans` | HTTP 422; detail contains `plan has 21 steps, max 20` | holdout |
| AC-10 | PlanSteps P2 | `POST /api/plans` | the `PlanSteps` `system` in `calls.jsonl` contains `"steps"` and `"ref"` and does not contain `Python` | holdout |
| AC-11 | a draft plan from AC-1 | `PUT /api/plans/{id}` `{"script": json.dumps(<P2 with d.args.doc_types = ["annual_report"]>)}` | HTTP 200; `GET` `dry_run[1].params.doc_types` = `["annual_report"]`; `status` `draft` | holdout |
| AC-12 | a draft plan from AC-1 | `PUT /api/plans/{id}` `{"script": "u = universe_build(taxonomy_id=\"t\", source=\"s\")"}` | HTTP 422; detail contains `plan is not valid JSON` | holdout |
| AC-13 | a plan from AC-1, approved, saved as template `tpl` (`POST /api/plans/{id}/template` `{"name": "tpl"}`); S2 = a second saved universe | `POST /api/plan-templates/tpl/instantiate` `{"source": S2}` | HTTP 200; the new plan's `json.loads(script).steps[0].args.source` = S2; `steps[1]` unchanged | holdout |
| AC-14 | a plan row with status `draft` whose `script` is a Python script, inserted directly | `POST /api/plans/{id}/approve` | HTTP 409 `{"detail": "plan uses the retired script format; draft it again"}` | unit |
| AC-15 | same row | `GET /api/plans/{id}` | HTTP 200; `script` is the stored text | unit |
| AC-16 | stub steps: `u` returns `run_id` `r_1` and companies `a` (significant, included), `b` (minor, included), `c` (significant, not included); plan `u`, then `e` `extraction` with `universe_run_id` ref `u.run_id`, `schema_id` `s`, `companies` `{"companies_of": "u", "exposure": ["significant"], "included": true}`; approved | `arp plan run <id>` | call seq 2 stored params `{"universe_run_id": "r_1", "schema_id": "s", "companies": ["a"]}`; plan `done` | unit |
| AC-17 | a failed plan: seq 1 `u` done (`r_1`), seq 2 failed; model returns `{"steps": [{"id": "d", "kind": "document_discovery", "args": {"universe_run_id": {"ref": "u.run_id"}}}]}` | `POST /api/plans/{id}/replan` | `GET`: `version` 2, `status` `draft`, `dry_run` two entries: seq 1 `u` `universe_build`, seq 2 `d` `document_discovery` with `depends_on` `1` | unit |
| AC-18 | the AC-17 plan approved, stub steps | `arp plan run <id>` | the stub sees `document_discovery` with `universe_run_id` `r_1`; no new call for seq 1; plan `done` | unit |
| AC-19 | the AC-17 failed plan | the re-plan model call | its prompt contains `- u: step 1 universe_build` and `run_id=r_1`, and not `previous[` | unit |
| AC-20 | e2e stack, a plan from AC-1 selected on the Agent screen | look at the tabs and the plan card | a tab named `Steps`, a card heading `Steps`, no element whose text is `Script` | evaluator |
| AC-21 | same, click Edit | look at the form | a button `Save steps`, a field labelled `Steps`, no element whose text is `Script` | evaluator |
| AC-16a | stub steps; plan `e` `extraction` with `universe_run_id` `"r_1"` (a literal) and `schema_id` `s` (returns `run_id` `r_2`), then `r` `report_render` with `source_ids` `[{"ref": "e.run_id"}]`; approved | `arp plan run <id>` | call seq 2 stored `params.source_ids` = `["r_2"]` | unit |
| AC-14a | the AC-14 row | `POST /api/plans/{id}/replan`, `POST /api/plans/{id}/run`, `POST /api/plans/{id}/template` `{"name": "t"}` | each HTTP 409 with the D8 detail | unit |
| AC-14b | the AC-14 row | `PUT /api/plans/{id}` `{"budget_usd": 3}` | HTTP 200; `budget_usd` 3 | unit |
| AC-14c | the AC-14 row set to `running` | `arp plan worker --once` | plan `failed`, `error` the D8 detail; no call stored | unit |
| AC-14d | the AC-14 row set to `awaiting_review` with one call `awaiting_review`, not reviewed | `arp plan worker --once` | plan `failed`, `error` the D8 detail | unit |
| AC-14e | a template row whose `script` is a Python script, inserted directly | instantiate it with `{"source": S}` | HTTP 409 with the D8 detail | unit |
| AC-14f | the AC-14 row set to `approved` | `arp plan run <id>` | exit 1; stdout contains `plan uses the retired script format; draft it again`; status still `approved` | unit |
| AC-13a | a template whose plan has no `universe_build` step | instantiate it with source S | HTTP 422 `{"detail": "template has no universe_build source to replace"}` | unit |
| AC-13b | empty database | `arp plan seed-demo` | every seeded plan's `json.loads(script)` has a `steps` list | unit |
| AC-17a | the AC-17 plan as re-planned (draft, call seq 1 done) | `PUT /api/plans/{id}` with its script plus a third step | the seq 1 call is still stored, `done`, run id `r_1` | unit |
| AC-17b | a never re-planned failed plan with a done call at seq 1 | `PUT /api/plans/{id}` with a changed script | no calls stored | unit |
| AC-21a | e2e stack, a plan re-planned once selected | open the Diff tab | caption `Steps version 1 against version 2` | evaluator |
| AC-21b | e2e stack, Agent screen with no thread selected | look at the empty state | contains `a planner drafts a short list of steps` | evaluator |
| AC-22 | merged | `ls backend/arp/orchestration/plan_interp.py backend/arp/orchestration/plan_check.py` | both missing | unit |
| AC-23 | a file holding P2 | `arp plan check <file>` | exit 0; stdout `ok` | unit |
| AC-24 | a file holding P2 with an unknown ref | `arp plan check <file>` | exit 1; stdout contains `step d: unknown ref` | unit |
| AC-25 | `tests/golden/plans/plans.jsonl` unchanged (6 cases); run by the implementer by hand with the real model, output pasted in the PR | `arp plan golden --cases tests/golden/plans/plans.jsonl --min-pass 5` | exit 0 | golden |
| AC-26 | e2e stack (`backend/scripts/e2e_stack.sh up`), S and T as above, an accepted exploration E; PlanSteps P2 | `POST /api/agent/explorations/{E}/plan` | HTTP 200; `status` `draft` | holdout |
| AC-27 | merged | `python3 .github/scripts/arch_guard.py --strict` | exits 0; allowlist unchanged | unit |
| AC-28 | stand-in code `RESULT = 1` for question `q28` | `POST /api/agent/explorations` `{"question": "q28"}` | `status` `done`, `result` `1` (code mode unchanged) | holdout |

Must not change: approve, run, cancel, resume, review gates and budgets. In the existing plan tests (`tests/test_plan_*`,
`test_agent_turns_pg`, `test_agent_board*`, `test_showcase_themes_plan*`, `test_agent_inbox_pg`,
`test_presentations_api_pg`, e2e `test_agent_board`, `test_agent_turn_into_plan`) the tests of those behaviours pass
with only their plan fixtures rewritten to D1 JSON (same steps) and no assertion changed. Assertions on checker
error text, re-plan `dry_run` seqs, the re-plan prompt's kept-step lines and the `Script` tab label are rewritten to
D2, D4 and D10; `test_plan_script.py` and the interpreter/checker tests
are deleted with D9. The PR lists every edited test. Python code mode (AC-28).
