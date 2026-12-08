# ARP Target Agentic Architecture

Status: **Approved architectural target** (aligned with owner via `/grill-me` on 27–28 Nov 2026; grounded in `origin/main` `6108449` and companion specs `2026-11-27-agent-semantic-layer-ontology.md` and `2026-11-28-hardened-execution-sandbox.md`).

Revised 28 Nov 2026 (split out of PR #61): added §2a *Package placement*, so the target fits the v2 layer rules in `.github/scripts/arch_guard.py`; refreshed the roadmap against `origin/main` `7ea6293`; linked the Presentation Agent spec. This document is the target picture; what gets built is decided by the two specs, each approved on its own.

---

## 1. Core Architectural Philosophy

ARP is an institutional investment-research, transition-intelligence, R&D, and stewardship platform. Its agent architecture is built around **five non-negotiable laws**:

1. **The LLM plans and synthesizes; deterministic code computes.** Agents never invent, interpolate, or re-type financial/ESG figures. Every number comes from Postgres, EXIOBASE, XBRL, or deterministic code executed in a hardened sandbox and bound to the UI/report by immutable `artifact_id`.
2. **Every citation and derivation is programmatically verified.** Source quotes are re-verified against raw document text (`arp/grounding.py`); extractions use an independent verifier on a deliberately different model; semantic aggregations enforce strict per-metric math (`AggregationPolicy`).
3. **Zero ambient authority & strict write gates.** Untrusted code runs with zero secrets and zero network stack. Agents cannot self-ratify taxonomies, self-approve plans, or mutate restricted (MNPI) issuers. Every state-changing path routes through explicit human `GateKind` approvals or uniform `ActionReceipt` proposals.
4. **Explicit, governed memory only.** No opaque auto-learned vector memory. Cross-session context comes solely from versioned, reviewed ARP records (published/accepted facts, ratified taxonomies, approved theme research notes, accepted explorations, saved plan templates, and explicit thread history).
5. **Glass-box modularity.** Narrow, stateless atomic specialist agents + progressive-disclosure Skills + acyclic Python packages that pass `arch_guard.py --strict` (`arp.platform.semantic` imports only `arp.platform` and `arp.core`) + immutable Postgres audit trails.

---

## 2. Six-Layer Reference Topology

Target deployment: **Self-hosted Linux VM / Docker host (or Kubernetes nodes)** running stateless FastAPI replicas, a leader-elected `arp worker`, Postgres (+ pgvector), optional Neo4j/EXIOBASE, and **gVisor (`runsc`)** execution sandboxes.

```text
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│  CLIENTS & EDGE                                                                          │
│  • React/Vite SPA (openapi-fetch + TanStack Query, Agent Screen, Data Hub, Workspaces)   │
│  • External AI Clients (Claude Desktop, IDEs, Analyst Tools) ──► Authenticated MCP Server│
└───────────────────────────────────────┬──────────────────────────────────────────────────┘
                                        │ HTTPS + Bearer Principal (Role, Grants, Entitlements)
                                        ▼
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│  LAYER 1: STATELESS FASTAPI CONTROL PLANE (arp.api.main)                                 │
│  Middlewares: TrustedHost -> RequestSizeLimit -> CORS -> GZip | Auth: Principal + Grants │
│  • /api/semantic/{ontology,metrics,query/*}  (tags=["agent-semantic"], explicit op_ids)  │
│  • /api/ask, /api/agent/*, /api/plans/*, /api/capabilities, /api/semantic/actions/*      │
│  • /api/sandbox/tools/{op_id}  (atomic Postgres token validation: sandbox_executions)    │
└───────────────┬───────────────────────────────────────────────────────────▲──────────────┘
                │                                                           │ HTTP + Bearer
                ▼                                                           │ Execution Token
┌─────────────────────────────────────────────────────────┐   ┌─────────────┴──────────────┐
│  LAYER 2: SEMANTIC LAYER & OPERATIONAL ONTOLOGY         │   │  HOST TOOL PROXY           │
│  (arp/platform/semantic + adapters in arp/domains/*)    │   │  (tiny trusted sidecar)    │
│  • Ontology (17 Entities, 14 Edges, 10 TrustTiers)      │   │  • Holds short-lived token │
│  • Hybrid MetricCatalog + strict AggregationPolicy      │   │  • Enforces ALLOWED_PATHS  │
│  • Canonical Entity Resolver (UUID <-> store keys)      │   │  • Strips secrets & caps   │
│  • Federated Query Engine (Postgres, Neo4j, EXIOBASE)   │   │  • Logs OTel + call metrics│
│  • Entitlements, MNPI barriers, ActionReceipt + Audit   │   └─────────────▲──────────────┘
│  • OpenAPI -> Code Mode SDKs (codemode TS + am_sdk.py)  │                 │ HTTP/1.1 over
└───────────────┬─────────────────────────────────────────┘                 │ Unix Sockets
                │                                                           │ (/run/arp-sock)
                ▼                                             ┌─────────────┴──────────────┐
┌─────────────────────────────────────────────────────────┐   │  LAYER 5: HARDENED DUAL-   │
│  LAYER 3: ORCHESTRATION + ATOMIC SPECIALISTS + SKILLS   │   │  TIER EXECUTION SANDBOX    │
│  • Deterministic Outer Orchestrator:                    │   │  Runtime: gVisor (runsc)   │
│    Plan Worker (arp worker) + LangGraph + GateKind      │   │  Flags: --network=none,    │
│  • 7 Atomic Specialist Agents (narrow I/O, model tier)  │   │  --read-only, cap-drop=ALL │
│  • Governed Agent Skills (skills/<id>/SKILL.md)         │   │  • Tier A: JS (workerd V8) │
│  • Bounded Multi-Turn Loop (max 4 turns, artifact_id    │   │    sub-50ms semantic glue  │
│    + <= 16 KB summary passback)                         │   │  • Tier B: Python Quant    │
│  • Inbound MCP / Tool Gateway (for external feeds/APIs) │   │    (numpy/pandas/scipy)    │
└───────────────┬─────────────────────────────────────────┘   └────────────────────────────┘
                │
                ▼
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│  LAYER 6: SYSTEM OF RECORD, EXECUTION PLANE & OBSERVABILITY                              │
│  • Postgres (+ pgvector): facts, runs, plans, sandbox_executions, artifacts, audit logs  │
│  • Dedicated `arp worker` (pg_try_advisory_lock): long LLM runs, plan_worker, schedulers │
│  • Optional Neo4j (SUPPLIES_TO) & EXIOBASE (FLOWS_TO) — lazy optional extras             │
│  • OpenTelemetry (OTLP, .[telemetry]) -> Grafana Tempo / Langfuse + Golden Eval CI       │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

## 2a. Package placement

v2 is a modular monolith. `arch_guard.py --strict` classifies a module by the second segment of its path (`arp.<segment>`): `api`, `cli` and `worker` are entrypoints; then `runtime`; `domains.<x>` (5 bounded contexts); `platform`; `core`. Every other top-level package is *legacy*, and the guard does not constrain what legacy code imports. So the agent stack adds **no new top-level package**; each piece goes where its imports are checked:

| Piece | Home | Layer | Why there |
|---|---|---|---|
| Ontology, trust tiers, metric catalog, ports, query engine, retrieval, `ActionReceipt`, OpenAPI SDK generator | `arp/platform/semantic/` | platform | Pure contracts and dispatch; imports only `arp.platform` and `arp.core`. |
| Store adapters (facts, holdings, resolver, metric introspection, operations) | `arp/domains/data_hub/semantic/` | domain | Data Hub owns companies, identifiers, published facts and portfolios. |
| Transition plan, alignment and barrier facts adapter | `arp/domains/transition/semantic.py` | domain | Owned by Transition. |
| Themes, taxonomies, notes, exposures, optional Neo4j and EXIOBASE adapter | `arp/domains/rd_lab/semantic.py` | domain | Owned by R&D Lab. |
| Engagements, commitments, votes, worklist adapter | `arp/domains/stewardiq/semantic.py` | domain | Owned by StewardIQ. |
| Adapter registration | `arp/runtime/container.py::wire()` | runtime | Same pattern as `platform.hooks.register_extraction_runner`; API, worker and CLI already call `wire()`. |
| Ask compiler, multi-turn quant loop, runtime skills registry and `SKILL.md` playbooks, Presentation Agent | `arp/agent/` (`ask_compiler.py`, `quant_loop.py`, `skills/`, `presentation/`) | legacy (existing package) | Extends the existing agent package instead of adding new top-level ones. Moving `arp/agent` and `arp/orchestration` into a domain is a separate refactor. |
| Outbound MCP server | `arp/api/mcp/` (`arp mcp serve` in `arp/cli/`) | entrypoint | A second protocol front over the same `/api/semantic/*` operations. |
| Inbound tool and MCP gateway | `arp/platform/tool_gateway.py` (with `net_safety.py` moved to `arp/core/`) | platform | Shared infrastructure for every domain that calls external APIs. |
| OpenTelemetry helpers | `arp/platform/telemetry.py` | platform | Cross-cutting, no domain knowledge. |

---

## 3. Orchestration Layer: Deterministic Backbone + Bounded Specialist Loops

Production agent systems fail when free-form LLM loops control durable workflows, money/cost budgets, or writes. ARP splits orchestration cleanly into **two tiers**:

### Outer Orchestration (Deterministic, Durable, Human-Gated)
- **Owned by:** `arp worker` (`plan_worker.scan()`, `plan_executor.py`, `plan_spec.py`) and explicit LangGraph state machines (`extraction/field_graph.py`, `research/match_graph.py`).
- **Guarantees:**
  - Every multi-step workflow is a checked, restricted-AST script or explicit graph persisted in Postgres with per-run advisory leases and idempotent launch keys (`plan:<id>:v<v>:<seq>:a<attempt>`).
  - Hard budget caps (`budget_usd`), cooperative cancellation, and checkpointed resume across restarts.
  - First-class human gates (`GateKind`: `review_queue`, `taxonomy_ratification`, `dossier_source_approval`, `candidate_promotion`) with `refresh_after_gate` hooks.
  - All inter-step handoffs are typed Pydantic artifacts (`ArtifactKind`), never untrusted prose.

### Inner Analytical Loop (Bounded Multi-Turn Code Execution)
- **Owned by:** `QuantCodeAnalyst` (Explore / analytical sessions), strictly **read-only**.
- **Cycle:** `Reason (with Skill + Ontology Skeleton) → Generate Code (JS or Python) → Execute in gVisor Sandbox → Call Semantic Layer via Unix-Socket Tool Proxy → Persist Full Result as Immutable Artifact → Return Compact Summary/Error (<= 16 KB) to Agent → Refine or Finish`.
- **Hard ceilings:** `max_turns = 4` (configurable up to 5), `25` calls/turn and `50` calls/session, `$0.50` default session LLM cap, `wall_timeout = 30s` (JS) / `60s` (Python quant), `max_memory = 512 MB` (JS) / `1024 MB` (Python RSS), `max_artifact_bytes = 2 MB` (stored) with `<= 16 KB` summary passed back to the LLM.
- **Numeric integrity:** UI tables, Vega-Lite charts on Agent Board, and PowerPoint/PDF decks bind directly to the stored `artifact_id` via JSON Pointer. The LLM writes narrative framing and caveats around the artifact (checked against artifact numbers); it never re-types tables of numbers.

---

## 4. Specialist Atomic Agents Catalog

Rather than monolithic workspace "god agents", ARP decomposes intelligence into **seven stateless, cognitive-role specialists**. Each specialist declares a fixed Pydantic input/output contract, a dedicated model tier, a static capability allowlist, and an independent golden-set evaluation suite.

| Atomic Specialist | Responsibility | Model Tier | Allowed Execution / Tools | Write Authority | Evaluation Gate |
|---|---|---|---|---|---|
| **`QueryRouterAgent`** | Single-shot Ask routing: plain-language question + pre-retrieved catalog → 1 semantic primitive | `fast` | Semantic read primitives (1 call, zero sandbox) | None | `arp golden-set semantic --lane ask` |
| **`QuantCodeAnalyst`** | Multi-hop analysis, portfolio/climate attribution, scenario/shock math, custom cohort comparisons | `reasoning` | Dual-tier gVisor sandbox (`workerd` JS + Python quant) over `tags=["agent-semantic"]` SDKs | None (`exploratory` artifacts only) | `arp golden-set semantic --lane explore` |
| **`PlanArchitectAgent`** | Translates research briefs or accepted explorations into multi-step Plan JSON (steps referencing earlier results) | `reasoning` | None during drafting; output gated by `plan_spec` + live Postgres readiness | Draft Plan only (requires human Approve) | `arp golden-set semantic --lane plan` |
| **`Extractor` + `IndependentVerifier` + `Adjudicator`** | Disclosure data-point extraction with blind/cross-model verification and programmatic grounding | `primary` + **distinct `verifier` model** | Retrieval (`BM25` + hybrid embeddings), XBRL tagged-first, `grounding.py` | Observations + Review Items only | `arp golden-set precision` & `retrieval` |
| **`ThemeResearcher`** | R&D Lab source discovery, taxonomy derivation/merge, grounded theme research notes, Advocate/Opposing/Adjudicator matching debate | `reasoning` + `fast` | Governed web/authority fetch (`net_safety.py`), `TaxonomyStore`, `grounding.py` | Drafts / Proposals only (ratification & source-plan gated) | Theme precision scorecard & taxonomy eval |
| **`StewardshipDrafter`** | StewardIQ engagement dossiers, outreach letters, talking points, case-study drafts | `reasoning` | Semantic read primitives + approved company facts/commitments | Propose-only (`ActionReceipt(PENDING_APPROVAL)`) | Grounding + tone/policy checks |
| **`VisualStoryliner`** (spec: `2026-11-28-presentation-agent.md`, PR #64) | House-deck storylines, Vega-Lite charts, Mermaid diagrams, and Agent Board blocks | `reasoning` | Read thread/run/artifact data only; server-side `vl-convert` + numeric check (`Not in ARP data`) | Draft deck / Board block versions | Design checks + numeric grounding check |

---

## 5. Governed Agent Skills Architecture

Skills separate **institutional analytical methodology** (which evolves frequently with research standards and client mandates) from **platform code and security controls** (which change deliberately through engineering PRs).

### Design Principles for ARP Skills
1. **Declarative, version-controlled playbooks:** Skills live in git under `backend/arp/agent/skills/<skill_id>/SKILL.md` (`schema: arp_skill_v1`, distinct from developer coding-assistant skills), reviewed via PR like code.
2. **Progressive disclosure (zero context bloat, max 1 active skill):**
   - At turn 0, an agent receives only a compact skill index (`id`, `description`, `triggers` — ~30 tokens per skill).
   - At most **1 active skill** is loaded per turn (explicit `skill_id` wins, else top deterministic trigger/BM25 match above threshold, else `None`).
3. **Strict non-escalation security invariant:** A Skill **never grants new tools, entitlements, or write permissions**. Every skill declares `required_capabilities` and `required_metrics`, validated in CI against `CATALOG` and `MetricCatalog`. At runtime, effective capabilities are always the **intersection**:
   `effective_caps = specialist.allowed_caps ∩ principal.allowed_caps ∩ skill.required_capabilities` (if not a subset, the skill is refused rather than escalating privilege).
4. **Epistemic floor enforcement:** A Skill may *raise* the `trust_floor` (e.g., `"published"` for external client reports) but can never *lower* it below the caller's or workflow's policy.

### Skill Schema (`SKILL.md` YAML Frontmatter)
```yaml
---
schema: arp_skill_v1
id: pcaf-climate-attribution
version: 1
workspace: transition_intel
target_agents: [QuantCodeAnalyst, VisualStoryliner]
sandbox_tier: python_quant          # none | js_workerd | python_quant
min_trust_floor: accepted           # published | accepted
required_capabilities: [resolve_entities, aggregate_holdings, query_facts]
required_metrics: [market_value_eur, waci, financed_emissions_pcaf]
output_contract:
  artifact_kind: analysis_table
  mandatory_caveats: [covered_weight_pct, unresolved_weight_pct, simulated_note]
triggers: ["PCAF", "financed emissions", "WACI attribution", "carbon attribution"]
---
# Methodology, edge cases, FX checks, denominator rules, and code recipe...
```

### Starter ARP Skill Catalog (Across All 5 Workspaces)
- **Transition Intel:** `pcaf-climate-attribution`, `transition-walk-vs-talk-audit`, `monthly-alert-triage`
- **R&D Lab:** `theme-deep-dive-plan` (`Spot → Define → Research → Find Companies`), `value-chain-shock-modeling` (EXIOBASE + Neo4j tier-1)
- **Argus:** `disclosure-extraction-pipeline` (readiness-checked `identity → discovery → extraction → xbrl`), `xbrl-extraction-reconciliation`
- **StewardIQ:** `engagement-pre-meeting-dossier`, `stewardship-case-study-draft`
- **Shared Reporting:** `ic-committee-pack-storyline` (live-artifact-bound tables & Vega-Lite charts)

---

## 6. Controlled Tools, OpenAPI SDKs & MCP Edge Architecture

ARP avoids two common anti-patterns: (a) bloated JSON-RPC tool-calling loops inside high-volume analytical code, and (b) unmediated agent connections to external MCP servers with raw API keys.

1. **Internal perimeter — OpenAPI-generated Code Mode SDKs (`tags=["agent-semantic"]`):**
   - FastAPI's OpenAPI schema is the single source of truth.
   - `arp/platform/semantic/openapi_sdk.py` compiles all `tags=["agent-semantic"]` routes into:
     - `ALLOWED_AGENT_PATHS` (enforced by both Host Tool Proxy and FastAPI `sandbox_tools.py`),
     - `codemode` TypeScript declarations for `sandbox-js` (`workerd`), and
     - typed Python client (`am_sdk.py`) for `sandbox-py` (Python quant sandbox).
2. **Outbound edge — Authenticated ARP MCP Server (thin facade over `/api/semantic/*`):**
   - Exposes ARP's read-only semantic primitives (and optional propose-only `ActionReceipt` tools) via standard MCP (Streamable HTTP + OAuth/Bearer `Principal`) so external AI clients (Claude Desktop, Cursor, internal analyst copilots) get the exact same entitlements, `TrustFloor`, MNPI flags, and audit logging.
3. **Inbound edge — Governed External Tool / MCP Gateway:**
   - External third-party data/SaaS tools (Refinitiv/LSEG, FactSet, SEC EDGAR, EUR-Lex, CRM, Google Drive) are **never** called directly from sandboxes or LLM prompts.
   - They sit behind a single backend gateway enforcing secret injection outside agent context, `net_safety.py` (moving to `arp/core/net_safety.py`) + egress firewall allowlists, rate limits, schema validation, and source-load provenance logging.

---

## 7. Security Threat Model & Defense-in-Depth Matrix

| Threat (OWASP Agentic / Institutional Finance) | ARP Structural Control |
|---|---|
| **Indirect prompt injection** (hostile instructions inside corporate PDFs / crawled IR pages / news) | Document text is isolated to extraction/desk micro-flows; Code Mode receives structured JSON only; zero write tools in sandbox; double human air-gap (`Accept` + `Approve`) before any Plan runs. |
| **Untrusted code escape / container breakout** | Ephemeral **gVisor (`runsc`)** containers (`--read-only`, `--cap-drop=ALL`, `no-new-privileges`, `pids_limit`, cgroup RAM/CPU limits, non-root UID, OCI-swappable to Kata/Firecracker). |
| **Data exfiltration (network, DNS, WebRTC, SSRF)** | Execution containers run with **`--network=none`** (no TCP/IP stack at all), talking only over a mounted Unix domain socket to the Host Tool Proxy; browser mini-apps run script-less (`sandbox=""`) and Mermaid diagrams run in CSP-locked iframes. |
| **Credential theft & confused-deputy escalation** | Zero secrets/env vars inside sandboxes; Host Tool Proxy holds short-lived (`<= 120s`) Postgres-backed execution token bound to caller's `Principal`; `arp.platform.semantic` enforces `holdings_reader`, `entitled_sources`, and `companies.is_restricted` on every call. |
| **Privilege escalation via Skills or MCP** | Skills are declarative markdown validated in CI; runtime capabilities are strictly intersected (`specialist ∩ principal ∩ skill`); outbound MCP requires real `Principal` auth; inbound MCP gateway isolates all external secrets. |
| **SQL / Cypher injection** | Agents never author SQL or Cypher; `arp.platform.semantic` compiles Pydantic specs to bound parameters with allowlisted fields/relations and `depth <= 3`. |
| **Runaway cost / DoS / infinite loops** | Per-execution wall clock (`30s`/`60s`), `50`-call atomic Postgres ceiling, `max_turns = 4`, `budget_usd` per Plan, `MAX_PARALLEL` sandbox concurrency cap, and per-user API rate limits. |
| **Silent numeric or epistemic corruption** | Strict server-side `AggregationPolicy` + FX canonicalization; default `accepted` trust floor; mandatory `ProvenanceEnvelope`; immutable `artifact_id` binding so LLM prose cannot alter displayed figures. |

---

## 8. Observability, Auditability & 3-Layer Evaluation Harness

1. **Compliance Source of Truth — Immutable Postgres Audit Ledger:**
   - Every Ask, Exploration turn (`sandbox_executions` + `sandbox_execution_calls`), Artifact (`agent_artifacts`), Plan step (`research_plan_calls`), Gate decision, and Governed Action (`ontology_action_logs`) is recorded with `trace_id`, `principal`, `agent_name`, `skill_id`/`version`, `model_id`, `tokens_in/out`, `cost_usd`, and timestamp.
2. **Operational Telemetry — OpenTelemetry (OTLP):**
   - Standard OTel spans across `orchestrator.step` → `agent.turn` → `llm.complete_structured` → `sandbox.exec` → `tool_proxy.call` → `semantic.query` → `db.query`, exportable to Grafana Tempo, Jaeger, or self-hosted Langfuse with zero vendor lock-in.
3. **3-Layer Evaluation Harness:**
   - **Layer A (Deterministic PR CI):** Stand-in unit & holdout tests (`ARP_STANDINS_DIR`), `arch_guard.py --strict` layer and cycle checks, `C901 <= 15`, Skill schema/capability linter.
   - **Layer B (Automated Security Red-Team Suite):** Automated sandbox escape/egress/filesystem/memory/fork-bomb tests, prompt-injection fixtures, entitlement/MNPI negative tests, and multi-worker token race tests.
   - **Layer C (Per-Specialist Golden Benchmarks):** Live-model `arp golden-set <specialist>` regression thresholds run on prompt, skill, or model-version changes.

---

## 9. Master Integration Roadmap

Status as of `origin/main` `7ea6293`:

1. **Done:** refactor PRs #52, #53 and #54 are merged (Postgres JSONB stores, zero package cycles, `docs/` hygiene).
2. **Integrate the new StewardIQ module** (PR #63) → align on canonical `companies.id`, `arp.core.auth.Principal` and Alembic migrations. Needs its own spec before it is re-sliced.
3. **Semantic Layer & Operational Ontology** (`2026-11-27-agent-semantic-layer-ontology.md`, Slices 1–8) → unified entities, metrics, trust/entitlements, OpenAPI SDKs, Code Mode cutover, R&D Lab Plan steps, unified `GateKind`, and `ActionReceipt`.
4. **Hardened Dual-Tier Sandbox, Multi-Turn Loop, Skills & MCP Edge** (`2026-11-28-hardened-execution-sandbox.md`, Slices 1–7) → starts after Slices 1 and 4 of step 3.
5. **Presentation Agent** (`2026-11-28-presentation-agent.md`, PR #64) → independent of steps 3 and 4. Two coordination points: once Semantic Slice 4 retires the legacy sandbox read tools, the agent gathers data through `aggregate_holdings` / `query_facts` / `query_operations`; and Semantic Slice 6 and Presentation D8 both change `report_render`, so whichever merges second rebases.
