# Agent layer, part 1: one capability catalog and Python-only code mode

Status: Approved by the thread on 2026-12-05 after four spec-critic rounds, under the owner's standing rule of
2026-11-28 23:37 Berlin (threads approve specs themselves once spec-critic findings are resolved); the owner
confirmed the plan and told the thread to start on 2026-12-05 22:44 Berlin.
Slug: `agent-catalog-python-code-mode`
Risk: `risk:normal` per slice (no migration, no auth change, no money path).
Size: 2 slices, one PR each, independent of each other.
Design: artifact "Einheitliches Agenten-Layer" (https://claude.ai/artifact/6VSMJszqJymuJYWmK1gXBT), slices 1 and 2
of 9. The turn endpoint and router (design slice 3) get their own spec after this one.
Basis: architecture handoff `arp-v2-review-handoff`, decision D1 and slice P3.1, handed to this work by the
simplification thread on 2026-12-05. Owner decisions on 2026-12-05 (Berlin): build the core plan; everything stays
switched on (code mode, Explore, Quant Loop, the Node sandbox backend).

## Why

Agents in ARPv2 call capabilities from a list in `arp/orchestration/capabilities.py`, a legacy package that domains
cannot add to. The coming router, STRATA data reads and skills all need one catalog that each layer fills at
startup. Code mode runs two languages: JavaScript in workerd and Python in Pyodide. Two languages double the
prompts, the SDKs and the attack surface, and workerd does not run in the bank. After this spec there is one catalog
in the platform layer, and code mode is Python only on both Pyodide backends (Deno, Node).

## What exists today (`origin/main` `8d7982e`)

- `arp/orchestration/capabilities.py`: `Capability(id, summary, effect: read|run, lane: plan|sandbox, input_model,
  output_note)`; `CATALOG` = 10 sandbox reads + 6 plan steps, whose input models (`UniverseBuild`,
  `DocumentDiscovery`, `Extraction`, `XbrlFacts`, `ReportRender`, `IdentityResolution`) live in that file. Read at
  import time by `plan_api.STEPS`, `agent/sandbox.SANDBOX_CAPABILITIES`, `GET /api/capabilities`.
- `GET /api/capabilities` returns `CapabilityOut{id, summary, effect: read|run, lane: plan|sandbox, input_schema}`.
- `wire()` (`arp/runtime/container.py`, idempotent) runs at import of `arp/api/main.py`, `arp/cli/__init__.py`,
  `arp/worker/main.py`.
- `query_engine.resolve_entities` raises `SemanticQueryError` for `kind` `taxonomy`/`dossier`; `ThemeSource` has
  only `query_themes` and `query_theme_graph`; resolver hits are `NameHit(id, name, exact, match_reason, company)`.
- Code mode: `ExplorationRequest.tier: Literal["js","python"] = "js"`, `QuantTurnAction.tier`; `sandbox/` runs JS
  in workerd (`host.js`, `deny.js`, `sandbox.capnp`, `check.mjs`, `relay.mjs` Tier A socket, `build` script with
  esbuild) and Python in Pyodide under Deno or Node (`ARP_SANDBOX_BACKEND`, default `deno`).
  `openapi_sdk.build_artifacts` returns `allowed_paths`, `declarations` (TypeScript `codemode`) and `am_sdk`.
  `backend/scripts/e2e_stack.sh` runs `npm run build`; `arp/agent/golden.py` explores with the default tier;
  `golden-set.yml` lists `arp/orchestration/capabilities.py` as a trigger path and runs
  `arp agent golden --cases tests/golden/explore.jsonl --min-pass 8` although the file holds 4 cases.

## Decisions

- **D1 Catalog in the platform layer.** New `arp/platform/agent/catalog.py`: `Capability(id, summary, domain,
  effect: "read"|"propose"|"run", lane: "sandbox"|"plan", input_model, output_note)`, `register(*caps)`,
  `catalog() -> list[Capability]`. `register` with an id already registered raises `ValueError` naming the id.
  `wire()` registers the 16 capabilities once per process (a module flag; a second `wire()` registers nothing).
  Readers call `catalog()` when they run, not at import: `plan_api.STEPS` becomes `plan_api.steps()` and
  `sandbox.SANDBOX_CAPABILITIES` becomes `sandbox.sandbox_capabilities()`, both reading `catalog()` on each call;
  their importers (`plan_interp`, `plan_check`, `plan_planner`, `tool_router`, `presentation/gather`, tests) switch
  to the functions. `catalog()` before `wire()` returns `[]`; `backend/tests/conftest.py` calls `wire()` once per
  session. Every changed test is listed in the PR.
  `domain` = `"platform"` for all 16. The six step input models move to a new
  `arp/orchestration/step_inputs.py`. `arp/orchestration/capabilities.py` is deleted. `effect="propose"` (a draft a
  person approves) is accepted by the type; no capability uses it yet.
- **D2 API.** `CapabilityOut` gains `domain: str`; its `effect` enum becomes `read|propose|run`; order unchanged
  (sandbox lane first, each lane by id). OpenAPI and `npm run gen:api` are regenerated in slice 1.
- **D3 R&D Lab resolver.** `ThemeSource` gains `find(kind: "taxonomy"|"dossier", query: str, limit: int) ->
  list[NameHit]` (`company=None`), implemented by `RdLabThemeSource`; `resolve_entities` uses it for those kinds.
  Candidates: one per `taxonomy_id`, matched on the name of its latest version (`TaxonomyStore.list_all()`),
  whatever its status; and dossiers of any status. A hit is exact when its id equals `query`
  or its case-folded name equals the case-folded `query` (`match_reason` `id` or `name`); other hits contain the
  case-folded `query` in the name (`match_reason` `name_contains`). `EntityCandidate.kind` = the requested kind.
- **D4 Python-only code mode.** `ExplorationRequest.tier: Literal["python"] = "python"`;
  `QuantTurnAction.tier: Literal["python"] | None`. Removed: workerd and everything only it needs (`host.js`,
  `deny.js`, `sandbox.capnp`, `check.mjs`, the `build` script, npm dependencies `workerd`, `@cloudflare/codemode`,
  `acorn`, `esbuild`, the workerd lines of `sandbox/Dockerfile`, the Tier A socket path in `relay.mjs`, the JS
  prompt `SYSTEM` and JS path in `explorations.py`/`quant_loop.py`, `declarations` in `openapi_sdk`).
  `sandbox/server.mjs` `/check` and `/execute` require `tier` = `"python"`; anything else answers
  `{status: "failed", error: "tier must be \"python\""}` (`/check`: `{ok: false, error: …}`), checked before any
  backend: after the `X-Sandbox-Secret` check (a wrong secret still answers 401) and before the busy (429)
  check, with HTTP 200. `ARP_SANDBOX_WALL_MS` and `ARP_SANDBOX_MEMORY_MB` (workerd only) are removed. Kept: `backends/deno.mjs`, `backends/node.mjs`, `py/`, the `sandbox-node` CI job, `ARP_SANDBOX_BACKEND`
  (default `deno`); code `backends/deno.mjs` imports from `backends/local.mjs` may move. Also changed:
  `e2e_stack.sh` and `arp/agent/golden.py` drop `npm run build`; `golden.py` explores in Python and starts the
  proxy with `ARP_SANDBOX_BACKEND=node` after `node sandbox/py/fetch_pyodide.mjs` (the golden job has Node, not
  Deno); `golden-set.yml` names `arp/platform/agent/` instead of `arp/orchestration/capabilities.py` in its `paths:`
  filter and its `git diff` list, and runs `--min-pass 3`. `Turn.tier` (stored turns) stays `js|python` so explorations
  stored before slice 2 still read; only the request and action models narrow. JS-only tests are removed and each is
  listed in the PR.

## Rows of earlier specs retired by slice 2

Rule: every acceptance row of an earlier spec whose Given or When sends JavaScript to the sandbox (directly or as
exploration code), uses `codemode`, checks `declarations`/`codemode.d.ts`, `deny.js`/`host.js`, or sets a
workerd-only setting (`ARP_SANDBOX_WORKERD`, `ARP_SANDBOX_WALL_MS`, `ARP_SANDBOX_MEMORY_MB`) is retired by slice 2.
The same behaviours stay covered for Python by the Python rows of `2026-11-28-hardened-execution-sandbox.md`
(AC-27, AC-29 to AC-32, AC-35, AC-54, AC-61, AC-66 to AC-78, AC-94) and by AC-13 to AC-28 here. Rows this
covers include: agent-panel-code-mode AC-39 to AC-45c, AC-67, AC-80, AC-81; agent-research-examples AC-3 to AC-9,
AC-17; agent-semantic-layer-ontology AC-5, AC-45, AC-71, AC-73, the `declarations` part of AC-28;
signin-headers-containers AC-53 to AC-59, AC-61, AC-62, AC-67, AC-73, AC-74; hardened-execution-sandbox AC-2,
AC-7, AC-28, AC-33, AC-53, AC-64, AC-65, the `codemode.d.ts` part of AC-4, the JS runs of AC-87 and AC-91, and AC-42
(re-checked for a Python execution's token). The test-writer retires the matching hidden tests in the same change and
lists them in its PR.

## Slices

1. **Catalog** (D1, D2, D3).
2. **Python-only code mode** (D4).

## Out of scope

Turn endpoint and router, `query_transition_plan`, agent register and trace, declarative plans, agent panel,
STRATA capabilities, skills, MCP.

## Acceptance

Stand-ins live in `ARP_STANDINS_DIR`. "Stand-in code C for question Q" means `explore.json` holds
`{"Q": [{"code": C}]}`; "stand-in QuantTurnAction = [A1, A2]" means `model/QuantTurnAction.json` holds
`[{"output": A1}, {"output": A2}]`.

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | slice 1 merged, app started | `GET /api/capabilities` | HTTP 200; 16 entries; lane `sandbox` entries first, then lane `plan`, each group sorted by id | holdout |
| AC-2 | same | same | `aggregate_holdings`, `describe_ontology`, `query_facts`, `query_operations`, `query_stewardship`, `query_theme_graph`, `query_themes`, `resolve_entities`, `search_metrics`, `traverse_relations` each have lane `sandbox`, effect `read`, domain `platform` | holdout |
| AC-3 | same | same | `document_discovery`, `extraction`, `identity_resolution`, `report_render`, `universe_build`, `xbrl_facts` each have lane `plan`, effect `run`, domain `platform` | holdout |
| AC-4 | slice 1 merged | `cd backend && python -c "import arp.orchestration.capabilities"` | exits non-zero; stderr contains `ModuleNotFoundError` | holdout |
| AC-5 | slice 1 merged | in one Python process: `from arp.runtime.container import wire; wire(); wire()`, then `len(arp.platform.agent.catalog.catalog())` | no error; prints `16` | holdout |
| AC-6 | `wire()` ran | `catalog.register(Capability(id="query_facts", …))` | raises `ValueError` whose message contains `query_facts` | holdout |
| AC-7 | slice 1 merged | OpenAPI schema of `GET /api/capabilities` | `CapabilityOut.effect` enum is `["read", "propose", "run"]`; `CapabilityOut` has required `domain` of type string | unit |
| AC-8 | any slice merged | `python3 .github/scripts/arch_guard.py --strict` | exits 0; `.github/arch_allowlist.json` unchanged | holdout |
| AC-9 | R = a random token made by the test; a taxonomy with id T and name `Electrolysers R` | `POST /api/semantic/query/resolve-entities` `{"query": "<lower-cased Electrolysers R>", "kind": "taxonomy"}` | HTTP 200; `status` `exact`; one candidate: `id` T, `kind` `taxonomy`, `name` `Electrolysers R`, `match_reason` `name` | holdout |
| AC-10 | taxonomies `R storage` and `R transport` (R random) | `resolve-entities` `{"query": "R", "kind": "taxonomy"}` | HTTP 200; `status` `ambiguous`; 2 candidates, each `match_reason` `name_contains` | holdout |
| AC-11 | no taxonomy or dossier name contains `zzz-none` | `resolve-entities` `{"query": "zzz-none", "kind": "dossier"}` | HTTP 200; `status` `not_found`; `candidates` `[]` | holdout |
| AC-12 | a dossier with id X | `resolve-entities` `{"query": "<X>", "kind": "dossier"}` | HTTP 200; `status` `exact`; candidate `id` X, `match_reason` `id` | holdout |
| AC-12a | taxonomy T: version 1 named `Old R`, version 2 named `New R` (R random) | `resolve-entities` `{"query": "old r", "kind": "taxonomy"}`, then `{"query": "new r", …}` | first `status` `not_found`; second `status` `exact` with `id` T | holdout |
| AC-12b | a dossier named `Shelved R` in a non-active status | `resolve-entities` `{"query": "shelved r", "kind": "dossier"}` | HTTP 200; `status` `exact` | holdout |
| AC-12c | a fresh Python process, `wire()` not called | `import arp.platform.agent.catalog as c; print(len(c.catalog()))` | prints `0` | unit |
| AC-13 | slice 2 merged | `POST /api/agent/explorations` `{"question": "q", "tier": "js"}` | HTTP 422 | holdout |
| AC-14 | slice 2 merged, `ARP_SANDBOX_BACKEND=deno`; stand-in code `RESULT = {"n": 1}` for question `q1` | `POST /api/agent/explorations` `{"question": "q1"}` | HTTP 200; `status` `done`; `result` `{"n": 1}` | holdout |
| AC-15 | same; stand-in code `RESULT = am_sdk.universe_build()` for `q2` | `POST /api/agent/explorations` `{"question": "q2"}` | HTTP 200; `status` `failed`; `error` contains `universe_build` | holdout |
| AC-16 | same; stand-in code calling `am_sdk.describe_ontology()` 51 times in a loop for `q3` | `POST /api/agent/explorations` `{"question": "q3"}` | HTTP 200; `status` `failed`; `error` contains `capability call limit 50 exceeded` | holdout |
| AC-17 | slice 2 merged; stand-in QuantTurnAction = [`{"action": "run_code", "code": "RESULT = 1"}`, `{"action": "finish", "final_artifact_id": "<turn 1 artifact>"}`] as the existing multi-turn holdout fixtures build it | `POST /api/agent/explorations` `{"question": "q4", "max_turns": 2}` | HTTP 200; `status` `done`; `turns[0].tier` `python` | holdout |
| AC-18 | slice 2 merged | `from arp.agent import quant_loop, explorations`; read `quant_loop.QUANT_SYSTEM` and `explorations.PYTHON_SYSTEM` | neither contains `codemode` or `JavaScript`; `explorations` has no attribute `SYSTEM` | unit |
| AC-19 | slice 2 merged, app started | `openapi_sdk.artifacts()` | keys are exactly `allowed_paths` and `am_sdk` | holdout |
| AC-20 | slice 2 merged, CI job `Sandbox (node backend)`: `ARP_SANDBOX_BACKEND=node`, no `deno` on `PATH` | same as AC-14 | same result as AC-14 | unit |
| AC-21 | slice 2 merged | list `sandbox/` | `host.js`, `deny.js`, `sandbox.capnp`, `check.mjs` do not exist; `backends/deno.mjs`, `backends/node.mjs`, `py/runner.mjs`, `py/no_net.py` exist | holdout |
| AC-22 | slice 2 merged | read `sandbox/package.json` and `sandbox/Dockerfile` | `package.json` has no dependency `workerd`, `@cloudflare/codemode`, `acorn` or `esbuild` and no `build` script; `Dockerfile` does not contain `workerd` | holdout |
| AC-23 | slice 2 merged, e2e stack up | `POST <sandbox>/execute` with header `X-Sandbox-Secret` = the secret `e2e_stack.sh` wrote, body `{"code": "RESULT = 1", "token": "t", "capabilities": []}` (no tier) | HTTP 200; JSON `status` `failed`, `error` `tier must be "python"` | holdout |
| AC-23a | slice 2 merged, e2e stack up | `POST <sandbox>/check` with the secret header, body `{"code": "RESULT = 1", "tier": "js"}` | HTTP 200; `{"ok": false, "error": "tier must be \"python\""}` | holdout |
| AC-23b | same | `POST <sandbox>/execute` with `X-Sandbox-Secret: wrong`, body with `"tier": "js"` | HTTP 401 | holdout |
| AC-24 | slice 2 merged | `bash backend/scripts/e2e_stack.sh up`, then `down` | `up` exits 0 and prints `ARP_E2E_URL=`; `down` exits 0 | holdout |

Must not change:

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-25 | any slice merged | `cd backend && python3 -m pytest tests/test_plan_executor_pg.py tests/test_api_ask.py tests/test_agent_asks_pg.py` (Postgres set) | exits 0 with the same test count as on `8d7982e` | unit |
| AC-26 | slice 2 merged | Python probes of `2026-11-28-hardened-execution-sandbox.md` AC-27, AC-29, AC-30, AC-35, AC-61 (Deno) and AC-66 to AC-78, AC-94 (Node) | same results as written there | holdout |
| AC-27 | slice 2 merged, real model | `cd backend && arp agent golden --cases tests/golden/explore.jsonl --min-pass 3` | exits 0 | golden |
| AC-28 | an exploration stored before slice 2 with `turns[0].tier` `js` | `GET /api/agent/explorations/{id}` | HTTP 200; `turns[0].tier` `js` | holdout |
