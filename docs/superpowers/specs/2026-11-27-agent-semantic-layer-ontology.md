# Agent Semantic Layer and Operational Ontology

**Summary.** A deterministic, zero-LLM semantic layer (ontology, metric catalog with enforced aggregation rules, trust tiers, entity resolver and 9 read primitives) exposed as `/api/semantic/*`, which replaces Code Mode's 3 legacy sandbox tools. Ask, the Plan lane, gates, governed actions and the UI badges follow in later specs (see `## Deferred to follow-up specs`).

Slug: `agent-semantic-layer-ontology`

Status: **Draft (cut to Slices 1–4 on 28 Nov 2026; Ask, Plan lane, gates, governed actions and UI deferred, see `## Deferred to follow-up specs`)** — decisions D1–D13 aligned on 27 Nov 2026 (`/grill-me`), amended with D14–D17 (`am-semantic-layer-starter` & Target Agent Model), and patched for all 12 spec-critic findings (`C1`–`C4`, `H1`–`H5`, `M1`–`M3`); ready for owner sign-off.
Revised 28 Nov 2026 (split out of PR #61): added **D18 package placement** so the new code fits the v2 layer rules enforced by `.github/scripts/arch_guard.py --strict`, corrected slice risk labels to the steward table (`risk:low` / `risk:normal` / `risk:high`; there is no `risk:medium`), and added AC-34 to AC-36. Second revision the same day: all 15 findings of a fresh `spec-critic` pass worked in (exact fixtures and messages, one outcome per row, rows that need startup settings moved to a named stack variant or `unit`, slice order fixed); new rows AC-37 to AC-58. Paths re-checked against `origin/main` `7ea6293`. Third revision the same day: 17 further findings worked in (fixed portfolio ids and aggregation defaults, a stored source for every built-in metric, tier markers, the sandbox secret on `restart-api`, Ask keeps `AskRouting`, exact engagement-note body and outcomes, new rows AC-59 to AC-65). Fourth revision the same day: cut to Slices 1–4 (old Slices 5–8 moved to `## Deferred to follow-up specs`), added AC-66 (`/api/capabilities` after the sandbox cutover), AC-67 (explore golden set on the new ids) and AC-68 (WACI equals `compute_waci`), moved AC-60 into Slice 4, aligned AC-24 with `.github/arch_domain_baseline.json`, and re-checked paths against `origin/main` `9212f50`. Fifth revision the same day: 27 findings of a fresh `spec-critic` pass worked in (climate facts read from PortfolioStore data points, `data_sources.is_proxy` dropped, one port list, routes mounted in the slice that builds them, sandbox secret optional on the sandbox side, rows on the Postgres test field `t_capex`, new rows AC-60b and AC-69 to AC-74). Sixth revision, 29 Nov 2026 (during the build): AC-66 lists the plan ids sorted by id, the order `/api/capabilities` returns them in.
Checked against `origin/main` `7efe148` (post-refactoring: Decision Studio, Index Builder, Superset BI, Financials/TNFD presets, and Stewardship Policy Studio/ZEN removed; Alembic baseline, `arp.core.auth`, `JsonDocumentRepo`, stateless `arp worker`, and acyclic package boundaries in place).
Reference: `am-semantic-layer-starter` (Google Drive: `Antigravity/am-semantic-layer-starter`).
Context: `docs/AGENTIC_ARCHITECTURE.md` (target architecture). Follow-up spec: `2026-11-28-hardened-execution-sandbox.md` (builds on Slices 1 and 4 of this spec). Related: `2026-11-28-presentation-agent.md` (see *Relation to other specs*).

Risk: this spec PR is `risk:low`. The build is **Size L**, delivered as 4 ordered PR slices (see `## Slices`); each slice names its own risk label and acceptance rows.

---

## Decisions for the owner

| # | Decision | Recommended (agreed) | If not |
|---|---|---|---|
| D1 | **Target agent surfaces**: Serve all three Agent screen modes (**Ask**, **Explore / Code Mode**, **Plan**) from one shared semantic layer and operational ontology. | Yes | Separate prompt catalogs per agent; Ask and Explore continue to drift from Plan. |
| D2 | **v1 domain spine**: Cover ARP's core investment & ESG spine across its live workspaces — **Companies** (UUID + identifier schemes), **Holdings & Portfolios** (incl. climate analytics), **Fact Ledger** (extracted, provider, XBRL-linked, transition plan/alignment/barriers), **R&D Lab** (Emerging Themes, Theme Dossiers, Taxonomies, Theme Research Notes, 3-layer Company Exposure, EXIOBASE Value Chain), and streamlined **Stewardship** (engagements, objectives, commitments, alerts/vote-ledger feeds, worklist) — with Neo4j (`company_graph`) and EXIOBASE (`value_chain`) optional when configured. | Yes | Narrower v1 excludes R&D Lab or Stewardship; broader v1 drags in RFP/Desk internals before the core spine is proven. |
| D3 | **Source of truth (hybrid)**: Core ontology (entity types, relationship edges, aggregation policies, trust tiers, capability/gate contracts) lives in typed Python/Pydantic modules (`backend/arp/platform/semantic/`, see D18); dynamic domain items (`fields`, `field_definitions`, `provider_metric_codes`, ratified `taxonomies`, `dossiers`, `portfolios`) are introspected live from Postgres/stores, with an optional Postgres overlay table (`semantic_metric_overlays`) for custom synonyms and aggregation annotations. | Yes | Pure YAML/code drifts behind live DB schemas; DB-first UI authoring adds schema-management overhead before the model stabilizes. |
| D4 | **Execution architecture (federated virtual layer)**: Compile semantic queries directly into parameterized Postgres SQLAlchemy queries plus read-only adapters for optional Neo4j (`company_graph`), EXIOBASE (`value_chain`), and `TaxonomyStore`/`Dossier` stores. No new required database, zero sync lag. | Yes | Materialized Postgres graph duplicates state and risks stale edges; required Neo4j increases deployment footprint. |
| D5 | **Epistemic / trust-floor policy**: Default to **accepted facts** (`published`, `approved`, `edited`, `auto_accepted`, verified `provider`, `xbrl`). Lower tiers (`pending_review`, `held`, `estimated_proxy`, `simulated`) require explicit opt-in via `trust_floor` / `include_*` query flags. Every response carries a structured `ProvenanceEnvelope` (coverage counts/weights by status, `conflicting_sources_count`, `simulated_count`/`simulated_note`, `licences`, `as_of`). | Yes | Published-only default hides newly auto-accepted/provider facts; unfiltered default risks leaking unreviewed or simulated values into answers. |
| D6 | **Code Mode & Ask interface**: Replace the nested-LLM sandbox read tools (`portfolio_exposure`, `smart_search`) and single-purpose `transition_plan` wrapper with **typed, zero-LLM semantic read primitives** (`search_metrics`, `describe_ontology`, `resolve_entities`, `query_facts`, `aggregate_holdings`, `traverse_relations`, `query_themes`, `query_stewardship`, `query_operations`). Route `Ask` through the same semantic layer while preserving `POST /api/ask` response compatibility. | Yes | Keeping nested LLM calls inside `codemode` tools doubles latency/cost, hides intermediate logic, and prevents deterministic composition. |
| D7 | **Metric math enforcement**: Every metric declares an `AggregationPolicy` (`sum`, `mv_weighted_avg`, `evic_weighted`, `ratio_of_sums`, `latest`, `non_additive`), `canonical_unit`, and cross-metric relations (`part_of`, `sum_of`, `ratio_of`, `le_of`, `alias_of`, `xbrl_equivalent`). The semantic query engine **rejects invalid aggregations** (HTTP 422 / typed tool error) and always returns denominator/coverage accounting alongside aggregated figures. | Yes | Advisory-only metadata lets generated JS or LLM query specs average ratios, sum intensities, or silently drop uncovered holdings. |
| D8 | **Entity resolution discipline**: Separate **resolution** from **execution**. `resolve_entities` handles free-text names, aliases, and identifiers and returns structured `exact` / `ambiguous` / `not_found` candidates. Analytical primitives (`query_facts`, `aggregate_holdings`, `traverse_relations`, `query_themes`, `query_stewardship`) accept only canonical `company_id` UUIDs or typed exact identifiers (`ISIN:...`, `LEI:...`, `CIK:...`, `UNIVERSE:...`, `PERMID:...`) and explicitly report any unmapped cross-store keys. | Yes | Inline fuzzy matching in analytical calls risks silently attributing data to the wrong issuer. |
| D9 | *(deferred, see `## Deferred to follow-up specs`)* **Plan-lane capability ontology & enforcement**: Upgrade `arp/orchestration/capabilities.py` so every capability declares typed `consumes`/`produces` artifact kinds, `trust_contract`, `gate`, and preconditions. `plan_check.py` deterministically rejects hard contract violations (unreleased schema, unratified taxonomy, invalid artifact wiring, exploratory leakage) and performs live Postgres readiness checks (warning or requiring prerequisite steps only when documents or identifiers are actually missing). | Yes | Prose-only planner rules degrade as capabilities grow; strict in-script prerequisites force redundant discovery/identity runs even when data already exists. |
| D10 | *(deferred, see `## Deferred to follow-up specs`)* **R&D Lab onboarding**: Model R&D Lab artifacts (`ThemeDossier`, `EmergingThemeCandidate`, `Taxonomy`, `BusinessActivity`, `ThemeResearchNote`, 3-layer `CompanyThemeExposure`, `ValueChainSector`) as first-class ontology entities/edges, **and** onboard 4 R&D Lab Plan-lane capabilities (`emerging_themes_scan`, `taxonomy_research`, `dossier_research`, `value_chain_shock`) alongside the 6 upgraded existing Plan capabilities (`universe_build`, `document_discovery`, `extraction`, `xbrl_facts`, `identity_resolution`, `report_render`). | Yes | Leaving R&D Lab outside the Plan lane limits agents to post-taxonomy execution (`universe_build` onward) and disconnects theme discovery/research from extraction and reporting. |
| D11 | *(deferred, see `## Deferred to follow-up specs`)* **First-class human gates**: Represent human-in-the-loop checkpoints in the Capability Ontology via `GateKind` (`review_queue`, `taxonomy_ratification`, `dossier_source_approval`, `candidate_promotion`). `plan_worker.scan()` pauses at any active gate, surfaces a direct action/deep-link card in the Agent screen stream, and auto-resumes once the person ratifies/approves/promotes. | Yes | Terminal propose-only steps fracture end-to-end research workflows across multiple manual plans. |
| D12 | **Context & progressive disclosure**: Keep a compact core ontology skeleton (~1–2k tokens: entity classes, edges, trust tiers, capability contracts) always in the prompt. Resolve concrete metrics, schemas, taxonomies, dossiers, universes, and companies via **deterministic pre-retrieval** (for single-shot `Ask` and `Plan`) and **zero-LLM discovery primitives** (`search_metrics`, `describe_ontology`, `resolve_entities`) in `Explore / Code Mode`. | Yes | Full catalog injection fails as schemas/companies scale; multi-turn discovery loops inflate latency and cost for routine questions. |
| D13 | **API & UI observability**: Expose read-only `GET /api/semantic/ontology`, `GET /api/semantic/metrics`, and upgraded `GET /api/capabilities`. Display trust-floor, coverage, and simulated/conflict provenance badges on Agent screen answers (`Ask`, `Explore`, `Board`) and add a read-only **Ontology & Metrics** inspector view in Data Hub. Core ontology edits go through git/PR; dynamic fields and taxonomies continue to be authored in their existing screens. | Yes | Headless-only hides metric definitions from analysts verifying numbers; building a full ontology editor in v1 delays agent value. |
| D14 | **OpenAPI-driven SDK & allowlist (`tags=["agent-semantic"]`)**: Tag every agent-callable semantic FastAPI endpoint with `tags=["agent-semantic"]` and an explicit `operation_id`, and generate both `ALLOWED_AGENT_PATHS` and the `codemode` TypeScript declarations directly from FastAPI's OpenAPI schema (inspired by `am-semantic-layer-starter/tools/generate_sdk.py`). | Yes | Hand-maintained sandbox stub lists drift from HTTP route schemas and allowlists. |
| D15 | **Entitlements & MNPI compliance guardrails**: Extend `Principal` (`arp/core/auth.py`) with optional `entitled_sources: list[str] | None` (vendor seat-license filter over `DataSource.slug`; `None` = unrestricted in dev/single-owner mode) and `wall_id: str | None`, and add an optional `is_restricted: bool` flag on `companies` (MNPI restricted list). Enforce both inside `arp.platform.semantic.query_engine` and governed actions (never only at router edges). | Yes | Unentitled vendor data or restricted-issuer write actions could leak through cross-domain semantic queries or agent flows. |
| D16 | **Stateless FastAPI & hardened sandbox control channel**: Move sandbox execution tokens (`agent/sandbox.py` `_EXECUTIONS`) into a short-lived Postgres table (`sandbox_executions`) with atomic call-count/breach updates so FastAPI scales statelessly across multiple workers (matching PR 7 `arp worker`). Require a shared secret (`ARP_SANDBOX_SHARED_SECRET` / `X-Sandbox-Secret`) on `sandbox/server.mjs` `/check` and `/execute` whenever the variable is set; FastAPI in `local` auth refuses to start without it. | Yes | In-memory tokens return HTTP 401 across multi-worker FastAPI replicas; unauthenticated `sandbox/` relies solely on network locality. |
| D17 | *(deferred, see `## Deferred to follow-up specs`)* **Uniform `ActionReceipt` + audit log for governed ontology actions**: Standardize governed propose-only / write-back ontology actions (e.g., Plan-lane or StewardIQ propose endpoints) on `ActionReceipt(action_log_id, status: COMMITTED | PENDING_APPROVAL | BLOCKED_COMPLIANCE, approval_ticket_id, message)` backed by an append-only `ontology_action_logs` Postgres table. Code Mode (`sandbox/`) remains strictly read-only (`D4` holds). | Yes | Ad-hoc action return shapes fragment audit logging and compliance-block handling across Stewardship and R&D Lab. |
| D18 | **Package placement in the v2 modular monolith**: No new top-level package under `backend/arp/`. (a) Pure contracts and the engine (`ontology`, `trust`, `metrics`, `ports`, `registry`, `query_engine`, `retrieval`, `actions`, `openapi_sdk`) live in **`backend/arp/platform/semantic/`** and import only `arp.platform.*` and `arp.core.*`. (b) Every store adapter lives in the bounded context that owns the data: **`arp/domains/data_hub/semantic/`** (companies, identifiers, facts, holdings, metric introspection, operations, entity resolver), **`arp/domains/transition/semantic.py`** (transition plan, alignment and barrier facts), **`arp/domains/rd_lab/semantic.py`** (themes, taxonomies, notes, exposures, optional Neo4j and EXIOBASE), **`arp/domains/stewardiq/semantic.py`** (engagements, commitments, votes, worklist); each is exported from that domain's `public.py`. (c) `arp/runtime/container.py::wire()` registers the adapters into the platform registry, the same pattern as `platform.hooks.register_extraction_runner`. (d) Consumers stay where they are today: `arp/ask.py`, `arp/agent/` (new `arp/agent/ask_compiler.py`), `arp/orchestration/`, and routers under `arp/api/routers/`. (e) The `ontology_action_logs` repository is `arp/db/ontology_action_log.py`. | Yes (AC-24, AC-34, AC-35, AC-36) | A new top-level `arp/semantic/` is classed as *legacy* by `arch_guard.py`, so nothing checks its imports; it would add a 6th cross-domain hub next to the 63 unchecked legacy edges instead of moving code into domains. |

---

## Why

ARP enforces two non-negotiable rules: **the LLM plans while deterministic code computes**, and **every number and citation is programmatically verified**. Today, however, agent steering and data access across the three Agent screen modes suffer from four concrete gaps:

1. **Nested LLMs inside read tools.** In `backend/arp/agent/sandbox.py`, two of the three sandbox capabilities (`portfolio_exposure` → `qa_agent.answer_question`, `smart_search` → `smart_search.smart_search`) call *another LLM* just to parse a natural-language string into a filter. Generated Code Mode scripts cannot reliably inspect metrics, join across domains, or compose deterministic queries.
2. **Siloed metric and entity contracts.** The same domain concepts live under separate schemas and lookup rules:
   - `db/fields.py` (`fields`, `field_definitions`, `provider_metric_codes`, `CheckConfig`),
   - `portfolio/qa_agent.py` (hardcodes `build_climate_schema().fields` and dumps the entire company directory into `_SYSTEM_PROMPT`),
   - `portfolio/datapoint_mapping.py` (defines its own `_SOURCE_PRIORITY`),
   - `ask.py` (matches companies via `_key()` string folding and only covers `transition_plan`, `portfolio`, `smart_search`),
   - `db/stewardship_keys.py` (`stw_companies` string keys vs. `companies.id` UUID),
   - `company_graph.py` (Neo4j `Company.issuer_key`),
   - `themes/dossiers.py` & `themes/research.py` (R&D Lab dossiers/notes invisible to agents),
   - `research/value_chain/model.py` (EXIOBASE sector flows invisible to agents).
3. **No server-enforced metric math across domains.** Nothing stops an exploration script or ad-hoc query from summing percentages, averaging WACI unweighted, or silently mixing `pending_review` / `simulated` values with `approved` facts.
4. **Prose-steered Plan orchestration.** `orchestration/plan_planner.py` encodes composition rules in prose (`SYSTEM`), and `orchestration/plan_check.py` only validates AST syntax and literal Pydantic types. Only 6 of ARP's core workflows are in `CATALOG` (`universe_build`, `document_discovery`, `extraction`, `xbrl_facts`, `identity_resolution`, `report_render`); R&D Lab's `Spot → Define → Research` steps and non-review human gates (ratification, source-plan approval, candidate promotion) are not modeled.

---

## What exists today (`origin/main` `7efe148`, paths re-checked against `9212f50`)

| Piece | Location | Role in this spec |
|---|---|---|
| Core auth & grants | `backend/arp/core/auth.py` (`Principal`, `holdings_reader`, `snapshot_reader`) | Enforced inside semantic query primitives (`aggregate_holdings`, etc.) |
| Company & Fact foundation | `backend/arp/db/models.py`, `db/fields.py`, `db/company_view.py` | Primary Postgres source for Companies, Identifiers, Fields, Observations, `CompanyFact`, `BarrierFact` |
| Published facts & holdings | `backend/arp/storage/postgres_models.py` (`PublishedFactModel`, `HoldingModel`, `SecurityModel`, `Stw*Model`, `Vote*Model`) | Queried by federated Postgres adapters |
| Stewardship key bridge | `backend/arp/db/stewardship_keys.py` | Reused/extended by the canonical entity resolver |
| Portfolio aggregation & climate | `backend/arp/portfolio/aggregation.py`, `datapoint_mapping.py`, `climate/` | Wrapped by `aggregate_holdings` with strict aggregation policies and coverage reporting |
| R&D Lab stores & models | `backend/arp/themes/dossiers.py`, `themes/research.py`, `emerging_themes/`, `storage/taxonomy_store.py`, `company_graph.py`, `research/value_chain/model.py`, `research/standards_mapping/` | Modeled as ontology entities/edges and read/plan adapters |
| Output catalog | `backend/arp/catalog.py` | Artifact lineage aligned with `ArtifactKind` |
| Capability catalog & planner | `backend/arp/orchestration/capabilities.py`, `plan_api.py`, `plan_check.py`, `plan_planner.py`, `plan_steps.py`, `plan_worker.py`, `plan_models.py` | Upgraded with typed artifact I/O, trust contracts, live readiness checks, R&D Lab steps, and `GateKind` |
| Agent sandbox & Ask | `backend/arp/agent/sandbox.py`, `agent/explorations.py`, `ask.py`, `api/routers/sandbox_tools.py`, `api/routers/capabilities.py` | Wired to zero-LLM semantic primitives and progressive discovery |
| Workspaces & UI | `frontend/src/lib/processes.ts`, Agent screen, Data Hub | Provenance badges, gate action cards, read-only Ontology & Metrics inspector |

---

## Goals

- **G1. One semantic truth for Explore and `/api/semantic`.** Entities, metrics, aggregation rules and trust floors are defined once in `backend/arp/platform/semantic/` (adapters in the owning domains, D18) and consumed by Code Mode and the `/api/semantic/*` routes. Ask and the Plan lane adopt it in the follow-up specs.
- **G2. Zero-LLM deterministic read primitives in Code Mode.** Every `codemode.*` method runs deterministic code over ARP's stores (never an inner LLM call), with exact TypeScript types generated from the catalog.
- **G3. Unbreakable epistemic & math guardrails.** Agents default to accepted facts, cannot trigger invalid server-side aggregations (e.g., summing a ratio or intensity), and always receive coverage, conflict, simulated, and licence metadata.
- **G4. Canonical identity with explicit ambiguity.** Company/entity resolution is explicit (`resolve_entities`); analytical queries take canonical IDs or typed exact identifiers and never silently drop or conflate unmapped keys.
- *(deferred)* **G5. End-to-end R&D Lab + Argus + Reporting planning with unified gates.** Plan scripts can chain R&D Lab (`emerging_themes_scan`, `taxonomy_research`, `dossier_research`, `value_chain_shock`) into `universe_build`, `identity_resolution`, `document_discovery`, `extraction`, `xbrl_facts`, and `report_render`, pausing/resuming cleanly at any `GateKind`.
- *(deferred)* **G6. Semantic validation before human approval.** `plan_check.py` catches invalid artifact wiring, unreleased schemas, unratified taxonomies, exploratory leakage, and live data-readiness gaps before a draft plan reaches the owner.
- **G7. Acyclic, clean architecture.** `arp.platform.semantic` imports only `arp.platform.*` and `arp.core.*`; domain adapters import other domains only through `arp.domains.<x>.public`; `arch_guard.py --strict` stays at 0 violations and `C901 <= 15` holds. No new top-level package under `backend/arp/` (D18).

## Non-goals

- Adopting an OWL, RDF, SPARQL, or triple-store inference engine.
- Requiring Neo4j or EXIOBASE as hard runtime dependencies (both remain optional adapters that degrade gracefully when unconfigured).
- Building a UI editor to author/edit ontology classes or custom metric overlays in v1.
- Migrating internal extraction agents (`extractor_agent.py`, `verifier_agent.py`), Research Desk (`research_desk/`), or RFP (`rfp/`) to the semantic layer in v1.
- Auto-ratifying taxonomies, auto-promoting emerging themes, auto-approving dossier source plans, or allowing `codemode` to execute writes/runs.

## Anti-goals

- **No silent inference.** Every derived metric or cross-store edge must have an explicit, inspectable deterministic rule and provenance trail.
- **No exploratory-to-official leakage.** `agent_explorations` outputs remain `exploratory` and can never satisfy a Plan-lane capability's `consumes` contract or enter `company_facts` / `published_facts`. In this spec that holds because no slice adds a write path from `agent_explorations`; the `consumes` check itself comes with `plan-lane-ontology`.
- **No silent company conflation.** A fuzzy or ambiguous company name must never silently resolve to a single UUID inside an analytical query.
- **No hidden simulated or unreviewed data.** Simulated (`arp showcase load`) or `pending_review`/`held`/`estimated_proxy` values must never be included without explicit opt-in and an explicit provenance flag in the response.
- **No circular imports and no upward imports.** `arp.platform.semantic` never imports domains, legacy packages, `arp.runtime` or entrypoints; it reaches stores only through adapters registered at `wire()`.

---

## Design

### Target Agent Model, Security & FastAPI Runtime Architecture

ARP implements **bounded, glass-box agency** across four execution lanes with strictly escalating privilege and decreasing autonomy:

| Lane | LLM Responsibility | Execution Runtime | Side Effects | Authority Boundary |
|---|---|---|---|---|
| **1. Ask** | Single-shot structured translation into 1 semantic primitive (fed by deterministic pre-retrieval) | Stateless FastAPI → `arp.platform.semantic.query_engine` | None (read-only) | Caller's `Principal` (role, `holdings_reader`, `entitled_sources`, `wall_id`) |
| **2. Explore (Code Mode)** | Bounded async JS against typed zero-LLM `codemode.*` primitives | Ephemeral `workerd` V8 isolate (`sandbox/`) calling back to FastAPI `/api/sandbox/tools/{cap_id}` | None (stores `exploratory` result only) | Short-lived Postgres-backed execution token bound to caller's `Principal`; never feeds official runs |
| **3. Plan** | Restricted-AST Python plan script chaining typed `Capability` steps | Statically + readiness-checked in `plan_check.py`; executed asynchronously by **`arp worker`** | Starts durable, leased runs | Human **Approve** before start + pause/resume at every `GateKind` |
| **4. Domain & Standing Agents** | Fixed LangGraph / structured micro-flows (Extractor/Verifier, Taxonomy Researcher, Calibration, Desk, Board) | `arp worker` (leader-elected via `pg_try_advisory_lock`) | **Propose only** | Human review / ratification / four-eyes gates; governed actions emit `ActionReceipt` |

**Relation to the existing FastAPI + Worker + Sandbox topology (`origin/main` `7efe148`):**

```text
React SPA ──(HTTPS + Bearer Principal)──► Stateless FastAPI Control Plane (arp.api.main)
                                            • /api/semantic/* (tags=["agent-semantic"], explicit operation_id)
                                            • /api/ask, /api/agent/*, /api/plans/*, /api/capabilities
                                            • /api/sandbox/tools/{cap_id} (atomic Postgres token check)
                                              │                             ▲
                                              ▼                             │ (RPC -> HTTP)
                                    arp.platform.semantic            sandbox/ Sidecar (Node + workerd)
                                      • ontology, trust, metrics       • X-Sandbox-Secret auth (D16)
                                      • ports, query_engine            • env={}, globalOutbound=DENY
                                      • actions (ActionReceipt)        • 30s / 512MB / 50-call / 256KB caps
                                      • openapi_sdk (D14)
                                      • adapters from arp.domains.*
                                        (resolver, facts, holdings…)
                                              │
                         ┌────────────────────┴────────────────────┐
                         ▼                                         ▼
              System of Record (Postgres + pgvector,      Dedicated Execution Plane (arp worker)
              optional Neo4j, optional EXIOBASE)          • plan_worker.scan() + unified GateKind
                                                          • Long-running pipelines & standing schedulers
```

**Security invariants enforced across all lanes:**
1. **Stateless execution tokens & race-free call log (D16):** Replace the process-local `_EXECUTIONS` dict in `arp/agent/sandbox.py` with two short-lived Postgres tables: `sandbox_executions(token_sha256 text pk, principal_json jsonb, capabilities text[], expires_at timestamptz, call_count int not null default 0, breach text, released_at timestamptz, created_at timestamptz)` and an append-only child table `sandbox_execution_calls(id bigserial pk, token_sha256 text fk, capability_id text, args jsonb, result_bytes int, created_at timestamptz)`. `reserve_call()` atomically increments `call_count` via `UPDATE ... WHERE call_count < 50 AND released_at IS NULL AND expires_at > now() RETURNING call_count` and inserts a child row (avoiding `Promise.all` JSONB write races). Token TTL is capped at `ARP_SANDBOX_TOKEN_SECONDS <= 120` (default `60`), and `release()` always marks `released_at = now()` inside a `finally:` block.
2. **Authenticated sandbox control channel (D16):** When `ARP_SANDBOX_SHARED_SECRET` is set, `sandbox/server.mjs` requires a constant-time matching `X-Sandbox-Secret` header on every `POST /check` and `POST /execute` (HTTP 401 otherwise); when it is unset, the sandbox behaves as today, so `backend/arp/agent/golden.py`, `docker-compose.yml` and the `signin-headers-containers` rows keep working. FastAPI reads the same variable into `Settings.sandbox_shared_secret` and sends it as `X-Sandbox-Secret` on every call to `Settings.sandbox_url`. FastAPI refuses to start when `ARP_AUTH_MODE=local` and `ARP_SANDBOX_SHARED_SECRET` is unset (`ARP_SANDBOX_URL` always has a value, default `http://127.0.0.1:8790`, so there is no separate "configured" case), exiting non-zero with `ARP_SANDBOX_SHARED_SECRET must be set when ARP_AUTH_MODE=local`. `sandbox/` stays bound to the internal network only.
3. **Defense-in-depth entitlements & MNPI barriers (D15):** Enforce `Principal.roles` (`holdings_reader`), `Principal.entitled_sources` (vendor seat-license filter over `DataSource.slug`), and `companies.is_restricted` (MNPI barrier) inside `arp.platform.semantic.query_engine` and `arp.platform.semantic.actions`, never solely at router edges.
4. **Prompt-injection containment:** Untrusted external document text never enters Ask/Explore/Plan system instructions. Code Mode receives typed JSON only and has zero write capabilities; promoting an exploration into a Plan requires a human click (`Accept` → `Turn into a plan…`) plus a second human `Approve` after `plan_check.py`.
5. **Zero raw SQL/Cypher generation:** Agents pass typed Pydantic specs only; `arp.platform.semantic` compiles parameterized SQLAlchemy / Cypher queries with allowlisted `field_id`, `group_by`, `relations`, bounded `depth <= 3`, statement timeouts, and row caps.

### Package placement (D18)

`arch_guard.py` classifies every module by its second path segment: `api`/`cli`/`worker` are entrypoints, then `runtime`, `domains.<x>`, `platform`, `core`, and everything else is *legacy*. A new top-level `arp/semantic/` would be legacy, which the guard does not constrain. The semantic layer is therefore split by what each part needs to import:

```
backend/arp/platform/semantic/          # imports arp.platform.* and arp.core.* only
  __init__.py
  ontology.py          # EntityKind, RelationKind, OntologySpec, compact_skeleton() (ArtifactKind, GateKind: deferred)
  trust.py             # TrustTier, TrustFloor, ProvenanceEnvelope, source-precedence cascade, licence & entitlement checks
  metrics.py           # AggregationPolicy, MetricRelation, MetricDef, MetricCatalog (merges built-ins + MetricSource port)
  ports.py             # Protocols: MetricSource, EntityResolver, FactSource, HoldingsSource, TransitionSource,
                       #   ThemeSource, RelationSource, StewardshipSource, OperationsSource (ActionLog: deferred)
  registry.py          # register_semantic_adapters(...) / adapters(); RuntimeError if wire() did not run
  query_engine.py      # query_facts, aggregate_holdings, traverse_relations, query_themes, query_stewardship,
                       #   query_operations: policy checks, Principal/entitlement/MNPI filters, provenance, then port calls
  retrieval.py         # (deferred, semantic-ask) Deterministic pre-retrieval (BM25 + alias match) over ports, for single-shot Ask & Plan context
  actions.py           # (deferred, governed-gates-and-actions) ActionStatus, ActionReceipt, MNPI compliance check; persists via the ActionLog port (D17)
  openapi_sdk.py       # OpenAPI dict with tags=["agent-semantic"] -> ALLOWED_AGENT_PATHS + codemode TS stubs (D14)

backend/arp/domains/data_hub/semantic/  # may import legacy arp.db, arp.storage, arp.portfolio, arp.normalise, arp.catalog
  __init__.py
  resolver.py          # resolve_entities(), bridge_company_keys() (UUID <-> ISIN/LEI/CIK/UNIVERSE/stw/Neo4j keys)
  metric_source.py     # fields + field_definitions + provider_metric_codes + presets + semantic_metric_overlays
  facts.py             # companies, company_identifiers, company_facts, published_facts, PortfolioStore data points
  holdings.py          # portfolios, holdings, securities, climate aggregations (honors holdings_reader grant)
  operations.py        # Data Hub open issues, output catalog, feed health (replaces LLM-based smart_search)
backend/arp/domains/transition/semantic.py   # transition plan, alignment and barrier facts (FactSource)
backend/arp/domains/rd_lab/semantic.py       # ThemeDossier, EmergingThemeCandidate, TaxonomyStore, ThemeResearchNote,
                                             #   3-layer exposure; optional Neo4j company_graph (SUPPLIES_TO) and
                                             #   EXIOBASE value_chain (FLOWS_TO) as RelationSource
backend/arp/domains/stewardiq/semantic.py    # stw_companies, stw_engagements, stw_objectives, stw_commitments,
                                             #   vote_meetings/items, worklist
backend/arp/db/ontology_action_log.py        # (deferred) ActionLog repository for the append-only ontology_action_logs table
backend/arp/agent/ask_compiler.py            # (deferred, semantic-ask) Single-shot Ask -> semantic query plan -> execution + AskResponse adapter
```

Each domain exports its adapter from `arp/domains/<x>/public.py`. `arp/runtime/container.py::wire()` (already called by `arp.api.main`, `arp.worker.main` and `arp.cli`) builds the adapters from those facades and calls `arp.platform.semantic.registry.register_semantic_adapters(...)`. Calling the engine before `wire()` raises `RuntimeError`, like `platform.hooks.get_extraction_runner()`.

Once PR #66 lands, `arch_guard.py` maps every legacy package to a domain or to the shared kernel (`LEGACY_DOMAINS`). A domain adapter may then import shared packages (`arp.db`, `arp.storage`, `arp.normalise`, `arp.schemas`, …) and the legacy packages of its own domain only; for example `metric_source.py` reads `presets/` (argus) through `arp.domains.argus.public`. A domain adapter that needs another domain's data (for example `stewardiq` adapters resolving company keys) calls `arp.domains.data_hub.public`, never `arp.domains.data_hub.semantic.*`.

Import direction: `arp.core` ← `arp.platform.semantic` ← (`arp.domains.<x>.semantic` + legacy consumers `arp.ask`, `arp.agent`, `arp.orchestration`) ← `arp.runtime` ← entrypoints (`arp.api`, `arp.cli`, `arp.worker`). `openapi_sdk.py` takes the OpenAPI JSON dict from its caller, so the platform never imports `arp.api`.

Moving the existing consumers (`arp/agent`, `arp/orchestration`, `arp/ask.py`) into a domain is out of scope; this spec only avoids adding new legacy packages.

---

### Phase 1. Core Ontology, Trust Model & Hybrid Metric Catalog

#### 1.1 Operational Ontology (`arp/platform/semantic/ontology.py`)

A frozen, serializable `OntologySpec` defines the canonical domain graph across ARP's live workspaces:

| EntityKind | Canonical Key | Backing Store | Workspace(s) |
|---|---|---|---|
| `Company` | `company_uuid` (UUID) | `companies` + `company_identifiers` | All |
| `Sector` | `(scheme, code)` (`GICS`/`NACE`/`ISIC`/`NAICS`) | `companies`, `IssuerSectorStore` (`issuer_sectors.json`, read through `arp.domains.data_hub.public`; not a Postgres table), `research/standards_mapping/crosswalk.py` | All |
| `Security` | `security_id` | `securities` + `security_resolutions` | Data Hub, Transition Intel |
| `Portfolio` | `portfolio_id` | `portfolios` | Transition Intel |
| `Holding` | `(portfolio_id, security_id, as_of_date)` | `holdings` | Transition Intel |
| `Fact` | `fact_id` (`company_facts.id` / `published_facts.fact_id`) | `company_facts`, `published_facts`, `field_observations` | Argus, Data Hub, Transition Intel |
| `Document` | `doc_id` | `documents`, `value_citations` | Argus, Data Hub |
| `TransitionBarrier` | `(sector, jurisdiction, criterion_id)` | `barrier_facts`, `barrier_choices` | Transition Intel |
| `ThemeDossier` | `dossier_id` | `themes/dossiers.py` (`runs_dir/_dossiers/` — requires shared volume in multi-worker setups until migrated to `JsonDocumentRepo`) | R&D Lab |
| `EmergingThemeCandidate` | `(run_id, theme_id)` | `emerging_themes` runs | R&D Lab |
| `Taxonomy` | `(taxonomy_id, version)` | `TaxonomyStore` (`AppDocument` / Postgres) | R&D Lab |
| `BusinessActivity` | `(taxonomy_id, version, activity_id)` | `Taxonomy.theme.activities` | R&D Lab |
| `ThemeResearchNote` | `(dossier_id, round)` | `themes/research.py` (`runs_dir/_dossiers/research/`) | R&D Lab |
| `ValueChainSector` | `(region, sector_code)` | EXIOBASE (`research/value_chain/model.py`, optional) | R&D Lab |
| `Engagement` | `engagement_id` | `stw_engagements`, `stw_objectives`, `stw_commitments` | StewardIQ |
| `VoteMeeting` | `meeting_id` | `vote_meetings`, `vote_items`, `vote_decisions` | StewardIQ |
| `Run` | `run_id` | `runs` | All |

First-class typed, bitemporal relationships (`RelationKind`):

| Relation | From → To | Backing Store | Optional? |
|---|---|---|---|
| `HELD_IN` | `Security` → `Portfolio` (`as_of_date`, `weight`, `market_value_eur`) | `holdings` | No |
| `ISSUES` | `Company` → `Security` | `security_resolutions` + `company_identifiers` | No |
| `HAS_FACT` | `Company` → `Fact` (`period_end`, `basis`, `status`, `valid_from/to`) | `company_facts` / `published_facts` | No |
| `CITES` | `Fact` → `Document` (`page`, `quote`, `grounded`) | `value_citations` | No |
| `EXPOSED_TO_THEME` | `Company` → `Taxonomy` / `BusinessActivity` (`layer`: direct / supply_chain / io_indirect, `exposure_tier`, `revenue_share`) | Theme runs + 3-layer exposure | No |
| `SUPPLIES_TO` | `Company` → `Company` (`revenue_share`, `effective_date`, `published_at`) | Neo4j (`company_graph.py`) | Yes (`ARP_NEO4J_URI`) |
| `FLOWS_TO` | `ValueChainSector` → `ValueChainSector` (`upstream`/`downstream` Leontief/Ghosh coefficients) | EXIOBASE (`research/value_chain/model.py`) | Yes (`ARP_VALUE_CHAIN_DIR`) |
| `IN_SECTOR` | `Company` → `Sector` (`GICS`/`NACE`/`ISIC`/`NAICS` via `research/standards_mapping/crosswalk.py`) | `companies` + `IssuerSectorStore` (`issuer_sectors.json`) + crosswalk | No |
| `SUBJECT_TO_BARRIER` | `Company` → `TransitionBarrier` (via sector × jurisdiction) | `barrier_facts` | No |
| `ORIGINATED_FROM` | `ThemeDossier` → `EmergingThemeCandidate` | `Dossier` | No |
| `DEFINED_BY` | `ThemeDossier` → `Taxonomy` | `Dossier` | No |
| `HAS_RESEARCH_NOTE` | `ThemeDossier` → `ThemeResearchNote` (approved rounds) | `themes/research.py` | No |
| `HAS_ENGAGEMENT` | `Company` → `Engagement` (`status`, `milestone_stage`, `escalation_stage`, `commitments`) | `stw_engagements` via `stewardship_keys` | No |
| `HAS_VOTE_MEETING` | `Company` → `VoteMeeting` (`meeting_date`, `items`, `decisions`) | `vote_meetings` via `stewardship_keys` | No |

Every optional relation returns `available: false` with a structured `unavailable_reason` (`neo4j_not_configured` for `SUPPLIES_TO`, `value_chain_not_built` for `FLOWS_TO`) (never a 500 or fabricated empty edge set) when its backing store is not configured.

#### 1.2 Epistemic & Trust Model (`arp/platform/semantic/trust.py`)

Unified trust tiers ordered from highest to lowest authority:

1. `published` — formally published via `published_facts` (approver-gated)
2. `approved` — reviewer-approved or edited in `company_facts` (`FactStatus.APPROVED`, `FactStatus.EDITED`)
3. `auto_accepted` — passed grounding & checks above threshold (`FactStatus.AUTO_ACCEPTED`)
4. `xbrl` — filer-tagged SEC/ESEF XBRL fact (`SourceKind.XBRL`)
5. `provider` — ingested commercial/internal feed (`SourceKind.PROVIDER`, `internal_api`, excluding simulated)
6. `pending_review` — awaiting human review (`FactStatus.PENDING_REVIEW`)
7. `held` — held by check/routing (`FactStatus.HELD`)
8. `estimated_proxy` — sector/model proxy (`estimated_proxy`)
9. `simulated` — demo/showcase data (`simulated`)
10. `exploratory` — Code Mode exploration output (never eligible for Fact queries or Plan inputs)

How a stored row gets its tier (checked in this order, first match wins):

| Tier | Stored marker |
|---|---|
| `simulated` | a PortfolioStore data point with source `simulated` (what `arp showcase load` writes today), or a `field_observations` row whose `data_sources.slug = 'simulated'` |
| `estimated_proxy` | a PortfolioStore data point with source `estimated_proxy` |
| `published` | an active `published_facts` row |
| `approved` | `company_facts.status` in (`approved`, `edited`) |
| `auto_accepted` | `company_facts.status = 'auto_accepted'` |
| `pending_review` | `company_facts.status = 'pending_review'` |
| `held` | `company_facts.status = 'held'` |
| `xbrl` | a `field_observations` row with no `company_facts` row and `source_kind = 'xbrl'` |
| `provider` | a `field_observations` row with no `company_facts` row and `source_kind = 'provider'`; a PortfolioStore data point with source `internal_api` or `catalogue` |
| `exploratory` | `agent_explorations` results only (never read by `query_facts`) |

A `field_observations` row with no `company_facts` row and `source_kind` `extraction` or `manual` has no tier and is never returned. PortfolioStore data points with source `extracted` get tier `auto_accepted`.

**Climate data points.** The fields of the code-defined data-point schemas (`sch_climate_core_v1` and the showcase `simulated_esg` schema) are not in Postgres `fields`; today they live as PortfolioStore data points and `arp/portfolio/datapoint_mapping.py` picks one per company and field with `_SOURCE_PRIORITY = {"internal_api": 0, "extracted": 1, "catalogue": 2, "estimated_proxy": 3, "simulated": 4}`. `FactSource` reads those fields from the same data points through the same selection (it calls `datapoint_mapping`, never a copy of it), then applies the tier mapping above and the caller's `trust_floor`. So `query_facts` and `aggregate_holdings` see the same climate numbers as `compute_waci` (AC-68).

Default query parameter: `trust_floor: Literal["published", "accepted", "include_unreviewed", "include_proxies", "include_simulated"] = "accepted"`:
- `"published"`: tier 1 only.
- `"accepted"` **(default)**: tiers 1–5 (`published`, `approved`, `edited`, `auto_accepted`, `xbrl`, verified `provider`).
- `"include_unreviewed"`: tiers 1–6 (adds `pending_review`).
- `"include_proxies"`: tiers 1–8 (adds `held`, `estimated_proxy`).
- `"include_simulated"`: tiers 1–9 (adds `simulated`).

**Multi-store fact precedence & conflict rule:**
When multiple stores hold eligible rows for the same `(company_uuid, field_id, period_end, basis)` at or before `as_of`:
1. Filter rows to the caller's `trust_floor` and `Principal.entitled_sources`.
2. Higher `TrustTier` wins, with one explicit exception: when `trust_floor != "published"` and an `approved`/`edited` row in `company_facts` has a strictly newer `valid_from` than the active `published_facts` row, the newer `approved`/`edited` row wins and appends `"unpublished_newer_fact"` to `ProvenanceEnvelope.warnings`.
3. Within the same tier, the latest `valid_from` / `observed_at` wins.
4. When two distinct eligible sources (e.g., `xbrl` vs. `provider`, or `extracted` vs. `provider`) disagree beyond the field's `cross_source_tolerance` (default `0.01` relative), the winning value is returned and `ProvenanceEnvelope.conflicting_sources_count` is incremented.

Every analytical response includes a mandatory `ProvenanceEnvelope`:
```python
class ProvenanceEnvelope(BaseModel):
    trust_floor: str
    as_of: str | None
    coverage_by_tier: dict[str, int]           # entity count per trust tier
    missing_count: int                         # entities with no eligible value
    covered_weight_pct: float | None = None    # for portfolio aggregations
    unresolved_weight_pct: float | None = None # holdings whose security/company failed resolution
    unmapped_keys: list[str] = []              # cross-store keys that could not bridge to companies.id
    conflicting_sources_count: int = 0
    simulated_count: int = 0
    simulated_note: str = ""                   # non-empty whenever simulated_count > 0
    licences: list[str] = []                   # e.g. ["internal_only"], ["redistributable"]
    filtered_unentitled_sources: list[str] = [] # vendor sources omitted due to Principal.entitled_sources (D15)
    restricted_issuers: list[str] = []         # canonical UUIDs currently flagged is_restricted (MNPI, D15)
    warnings: list[str] = []
```

**Entitlements & MNPI compliance model (D15):**
- `Principal` (`arp/core/auth.py`) gains two optional, backwards-compatible fields (populated from `config/users.json` in `local` mode; `None` in `dev` mode = unrestricted so local developer workflows keep working):
  - `entitled_sources: list[str] | None = None` — allowlist of `DataSource.slug` values (e.g., `["msci", "iss", "reported", "xbrl"]`). When set, `query_facts` and `aggregate_holdings` omit provider facts whose `DataSource.slug` is not in `entitled_sources` and record omitted slugs in `ProvenanceEnvelope.filtered_unentitled_sources`.
  - `wall_id: str | None = None` — optional information-barrier wall label (e.g., `"PUBLIC_EQUITY"`).
- `companies` table gains `is_restricted: bool` (default `false`, Alembic migration), set only by migration or SQL in this spec; the `approver`-only endpoint `PATCH /api/companies/{company_id}/restricted` (audited in `ontology_action_logs`) comes with `governed-gates-and-actions`. No agent and no `analyst` can write it.
  - **Reads:** `is_restricted=True` does **not** block public-filing or portfolio-risk reads (`query_facts`, `aggregate_holdings`, `query_stewardship`, `query_themes`); it is surfaced on `resolve_entities` and listed in `ProvenanceEnvelope.restricted_issuers`.
  - **Governed writes:** Any governed ontology write-back action (`actions.py`) targeting a restricted company is refused with `ActionStatus.BLOCKED_COMPLIANCE` and logged.
  - **Plans:** Public-filing runs (`extraction`, `xbrl_facts`, `document_discovery`) on a universe containing restricted companies are permitted with a `readiness_warning` naming the restricted issuers.

#### 1.3 Hybrid Metric Catalog (`arp/platform/semantic/metrics.py`, DB layers via `arp/domains/data_hub/semantic/metric_source.py`)

The catalog merges three layers deterministically at read time, on every request (no cache in v1):
1. **Built-in core metrics (code-first)**: Portfolio metrics (`market_value_eur`, `portfolio_weight_pct`, `holding_count`), Climate/PCAF metrics (`waci`, `scope1_emissions`, `scope2_emissions`, `scope3_emissions`, `financed_emissions_pcaf`, `carbon_intensity`), Transition Plan summary metrics (`tp_walk_share_pct`, `tp_indicators_disclosed`, `tp_walk_count`, `tp_talk_count`, `tp_confidence_pct`), Transition Alignment CapEx metrics (`aligned_capex_eur` `sum`, `total_capex_eur` `sum`, `aligned_capex_share` = `ratio_of_sums(aligned_capex_eur, total_capex_eur)`), R&D Lab exposure metrics (`theme_revenue_share`, `theme_indirect_exposure`), and Stewardship counts (`open_engagements`, `open_commitments`).
   Stored source of each built-in metric (facts are read per Phase 1.2 from `field_observations` / `company_facts` / `published_facts` under the named `field_id`):

   | Built-in metric | Source |
   |---|---|
   | `market_value_eur`, `portfolio_weight_pct`, `holding_count` | `holdings.market_value_eur` / its share of the portfolio total / row count, per snapshot |
   | `scope1_emissions`, `scope2_emissions`, `scope3_emissions` | `field_id` `climate_scope1_tco2e`, `climate_scope2_tco2e`, `climate_scope3_tco2e` (`sch_climate_core_v1`) |
   | `carbon_intensity` | `field_id` `climate_carbon_intensity` |
   | `waci` | `mv_weighted_avg` of `climate_carbon_intensity` over the holdings |
   | `financed_emissions_pcaf` | `arp/portfolio/climate/` PCAF over `climate_scope1_tco2e` and `climate_evic_eur_m` |
   | `aligned_capex_eur`, `total_capex_eur` | new `field_id`s `tp_aligned_capex_eur`, `tp_total_capex_eur` (`currency_amount`, EUR) in a new released schema `sch_transition_capex_v1` that the Slice 1 migration seeds |
   | `tp_*` | the newest transition-plan assessment run per company (as `ask.py` reads it today) |
   | `theme_revenue_share`, `theme_indirect_exposure` | the 3-layer exposure of the newest completed theme universe run |
   | `open_engagements`, `open_commitments` | `stw_engagements` / `stw_commitments` rows with an open status |

2. **Live DB introspection**: Reads all non-retired rows from `fields` + latest released `field_definitions` + `provider_metric_codes` + preset definitions (`presets/`). Automatically infers default `AggregationPolicy` from `FieldDataType` (`currency_amount` → `sum`, `number` → `non_additive`, `percentage` → `non_additive` unless a `ratio_of` numerator/denominator is declared, `boolean`/`enum`/`string`/`date` → `non_additive`), and ingests `CheckConfig` relations (`part_of`, `sum_of`, `le_of`, `ratio_of`) and `xbrl_tags` into `MetricRelation` edges.
3. **Optional Postgres overlay table (`semantic_metric_overlays`, Alembic migration)**: Allows overriding or enriching any `field_id` with `aggregation_policy`, `numerator_field_id`, `denominator_field_id`, `synonyms: list[str]`, `domain`, and `description_override` without mutating immutable `field_definitions` content hashes.

Supported `AggregationPolicy` values (with mandatory unit/FX canonicalization):
- `sum` — additive across entities (e.g., `market_value_eur`, absolute Scope 1 tCO2e). Operates **exclusively on `canonical_value` in one `canonical_unit`** (converting currencies via `arp/normalise/fx.py` where rates exist; rows lacking a convertible `canonical_unit` are excluded into `missing_count` with a warning in `ProvenanceEnvelope.warnings` rather than summed across mixed currencies).
- `mv_weighted_avg` — market-value weighted average over covered holdings (e.g., WACI, transition walk share).
- `evic_weighted` — PCAF attribution factor (`market_value / EVIC * emissions`), delegating directly to `arp/portfolio/climate/` PCAF calculations in matching EUR currency rather than re-implementing attribution math.
- `ratio_of_sums` — requires declared `(numerator_field_id, denominator_field_id)` sharing a single `canonical_unit` (after FX normalization); computes `sum(num_canonical) / sum(denom_canonical)` strictly over entities with valid values for **both** numerator and denominator (e.g., portfolio green CapEx share = `sum(green_capex_eur) / sum(total_capex_eur)`).
- `latest` — point-in-time single-entity lookup only; cannot be summed/averaged across companies.
- `count` / `count_distinct` — entity/item counts.
- `non_additive` — cannot be aggregated numerically across entities (e.g., ratings, boolean flags, un-weighted percentages without a ratio/weight rule); server rejects any numeric aggregation with HTTP 422 / `InvalidAggregationError` naming the allowed operations.

---

`registry.adapters()` returns the registered domain read adapters, keyed by port name, from this one list: `MetricSource`, `EntityResolver`, `FactSource`, `HoldingsSource`, `TransitionSource`, `ThemeSource`, `RelationSource`, `StewardshipSource`, `OperationsSource`. Each slice registers the ports it builds: after Slice 1 only `MetricSource`; Slice 2 adds `EntityResolver`, `FactSource`, `HoldingsSource`, `TransitionSource`, `StewardshipSource`, `OperationsSource`; Slice 3 adds `ThemeSource` and `RelationSource`. The `ActionLog` port is deferred with governed actions.

### Phase 2. Entity Resolver & Federated Semantic Query Engine

#### 2.1 Canonical Entity Resolution (`arp/domains/data_hub/semantic/resolver.py`, behind the `EntityResolver` port)

`resolve_entities(query, kind="company", limit=10)`:
- Supports `kind` in `("company", "portfolio", "taxonomy", "dossier", "sector")`.
- For `company`:
  1. Exact typed identifier lookup (`UUID`, `ISIN:...`, `LEI:...`, `CIK:...`, `TICKER:...`, `PERMID:...`, `UNIVERSE:...`) against active rows in `company_identifiers` (and `companies.id`).
  2. Normalized exact name match (Unicode NFKD case-folded) against `companies.name` (and bridged `stw_companies.name` / `securities`).
  3. Substring / trigram / alias candidate search returning `status: "ambiguous"` with up to `limit` ranked candidates (`company_uuid`, `name`, `country`, `sector`, `is_restricted`, `identifiers`, `match_reason`).
- Cross-store bridge helper `bridge_company_keys(session, company_uuids)`:
  - Maps each `company_uuid` to its active `UNIVERSE`, `ISIN`, `LEI`, `CIK`, `PERMID` keys so adapters can join `holdings`/`security_resolutions`, `stw_companies` (via `db/stewardship_keys.py` rules), Neo4j `Company.issuer_key`, and theme run results deterministically.
  - Any target-store record whose key cannot bridge to a `company_uuid` is recorded in `ProvenanceEnvelope.unmapped_keys` (never silently dropped).

All analytical primitives (`query_facts`, `aggregate_holdings`, `traverse_relations`, `query_themes`, `query_stewardship`) accept only:
- `company_ids: list[str]` where each entry is a valid canonical UUID or an explicit typed identifier (`ISIN:...`, `LEI:...`, `CIK:...`, `UNIVERSE:...`, `PERMID:...`). Passing a bare free-text company name fails closed with `422 UnresolvedEntityReference("Pass a canonical company UUID or typed ID (e.g. ISIN:...); call resolve_entities first.")`.

#### 2.2 Semantic Query Primitives (`arp/platform/semantic/query_engine.py`)

Every primitive is **deterministic, zero-LLM, read-only**, honors `Principal` (checking `holdings_reader` grant on portfolio/holdings queries when `auth_mode == "local"`, and filtering provider metrics by `Principal.entitled_sources`), and returns typed Pydantic JSON models with a `ProvenanceEnvelope`:

| Primitive (`operation_id` / `codemode.*`) | Explicit OpenAPI Path (`tags=["agent-semantic"]`) | Purpose | Key Parameters |
|---|---|---|---|
| `describe_ontology` | `POST /api/semantic/query/describe-ontology` | Compact entity, edge, and trust-tier schema | `entity_kind?` |
| `search_metrics` | `POST /api/semantic/query/search-metrics` | Search metrics by keyword, domain, alias, or XBRL tag; returns units, aggregation policy, and related metrics | `query?`, `domain?`, `field_ids?`, `limit=25` |
| `resolve_entities` | `POST /api/semantic/query/resolve-entities` | Resolve free-text names/identifiers to canonical IDs or ambiguity candidates (incl. `is_restricted`) | `query`, `kind="company"`, `limit=10` |
| `query_facts` | `POST /api/semantic/query/facts` | Read company facts (extracted, provider, transition plan, transition barriers) with trust floor, vendor entitlement filter, bitemporal `as_of`, and citations | `company_ids?`, `field_ids`, `period_end?`, `as_of?`, `trust_floor="accepted"`, `include_citations=False`, `limit=500` |
| `aggregate_holdings` | `POST /api/semantic/query/aggregate-holdings` | Deterministic portfolio exposure & metric aggregation with strict `AggregationPolicy` enforcement and coverage/weight reporting | `portfolio_ids?`, `metric_id`, `aggregation?`, `group_by?`, `filters?`, `as_of?`, `date_range?`, `trust_floor="accepted"` |
| `traverse_relations` | `POST /api/semantic/query/traverse-relations` | Multi-hop ontology traversal across Postgres, optional Neo4j (`SUPPLIES_TO`), and optional EXIOBASE (`FLOWS_TO`) (`depth <= 3`) | `start_kind`, `start_ids`, `relations`, `depth=1`, `as_of?`, `trust_floor="accepted"` |
| `query_themes` | `POST /api/semantic/query/themes` | Query R&D Lab: Theme Dossiers, Emerging Theme candidates, ratified Taxonomies/activities, approved Theme Research Notes, and 3-layer company exposures | `dossier_id?`, `taxonomy_id?`, `company_ids?`, `include_notes=False`, `include_exposures=True`, `min_tier?`, `trust_floor="accepted"` |
| `query_stewardship` | `POST /api/semantic/query/stewardship` | Query StewardIQ engagements, objectives, commitments, vote meetings/decisions, and worklist/alerts | `company_ids?`, `status?`, `theme?`, `include_commitments=True`, `include_votes=False` |
| `query_operations` | `POST /api/semantic/query/operations` | Deterministic Data Hub query over open issues, output catalog (`catalog.py`), and feed freshness (zero-LLM replacement for `smart_search`) | `target: "issues"|"outputs"|"feeds"`, `filters?`, `contains?` |

`field_ids` (and `metric_id`) accept both stored `field_id`s and built-in metric ids; a built-in id is mapped to its stored source through the Phase 1.3 table (so `scope1_emissions` reads `climate_scope1_tco2e`). An id that is neither returns HTTP 422 `unknown field or metric: <id>`.

`aggregate_holdings` returns `{value: float | null, numerator_count: int | null, denominator_count: int | null, groups: list[{key, value, provenance}] | null, provenance: ProvenanceEnvelope}`; `numerator_count`/`denominator_count` are set only for `ratio_of_sums`, `groups` only with `group_by`.

Defaults for `aggregate_holdings`: an omitted `portfolio_ids` means every portfolio the principal can read (all of them in `dev` mode); an omitted `as_of` means each portfolio's latest holdings snapshot. A fact used for a holding is the one Phase 1.2 picks for the holding's company with the latest `period_end` on or before the snapshot date.

All results enforce the existing sandbox size/time bounds (max 256 KB per exploration result, 50 capability calls, 30s isolate timeout).

---

### Phase 3. Sandbox (Code Mode), OpenAPI SDK & Ask Integration

#### 3.1 Sandbox, Stateless Tokens & OpenAPI-Driven Stubs (`backend/arp/agent/sandbox.py`, `agent/tool_router.py`, `explorations.py`, `arp/platform/semantic/openapi_sdk.py`, `sandbox/server.mjs`)

- **OpenAPI single source of truth (D14):** The 9 explicit routes in `api/routers/semantic.py` (table above, each with `tags=["agent-semantic"]` and explicit `operation_id`, never a wildcard path) dispatch to the exact same `query_engine` handlers that `sandbox_tools.py` calls by `operation_id`. `arp/platform/semantic/openapi_sdk.py` compiles `app.openapi()` filtered to `tag="agent-semantic"` into:
  1. `ALLOWED_AGENT_PATHS` (and allowed `operation_id`s enforced by `sandbox_tools.py`), and
  2. the `codemode` TypeScript declarations (`explorations.declarations()`), preserving docstrings, units, `AggregationPolicy`, and `trust_floor` JSDoc notes — replacing manual stub maintenance.
- **Postgres-backed stateless execution tokens & race-free call log (D16):** Replace the in-memory `_EXECUTIONS` dict in `arp/agent/sandbox.py` with `sandbox_executions` + child table `sandbox_execution_calls` (see Security invariant #1). `reserve_call()` atomically increments `call_count` and inserts a child call row (updating `result_bytes` on that row ID after execution), preventing JSONB races under `Promise.all(...)`. Token TTL is `ARP_SANDBOX_TOKEN_SECONDS` (default `60`, `Settings` field `le=120`: a value above 120 fails settings validation at startup, it is never clamped); `release()` sets `released_at` in `finally:`; expired/released rows are pruned opportunistically on `mint_token()`. `arp/agent/tool_router.py` keeps today's responses: HTTP 401 `Missing, invalid or expired execution token` for a missing, released or expired token, HTTP 429 `sandbox.CALL_LIMIT_ERROR` (`capability call limit 50 exceeded`) for call 51.
- **Authenticated sandbox control channel (D16):** as Security invariant #2. `backend/scripts/e2e_stack.sh up` generates a random `ARP_SANDBOX_SHARED_SECRET` per run, writes it to `$state/sandbox_secret` and passes it to both the API and `sandbox/server.mjs`; `restart-api` exports that file's value when `ARP_SANDBOX_SHARED_SECRET` is unset, so a restart with `ARP_AUTH_MODE=local` starts and still reaches the sandbox (Slice 4).
- Replace the 3 legacy `lane="sandbox"` entries in `CATALOG` (`transition_plan`, `portfolio_exposure`, `smart_search`) with the 9 zero-LLM semantic primitives above.
- `explorations.SYSTEM` injects `ontology.compact_skeleton()` (~1.2k tokens) so the Code Mode generator sees every entity, edge, trust tier, and primitive contract upfront without needing full metric or company dumps.
- `sandbox_tools.py` passes `execution.principal` into every primitive; `422` validation errors (such as invalid aggregation or bare company name) return actionable messages to the isolate so JS code or retry sees the exact rule violated.
- **Zero nested LLM calls** inside `sandbox.call_capability`: every sandbox execution makes at most 1 LLM call (generating the exploration code) + 0 LLM calls during execution.

#### 3.2 Ask (`backend/arp/ask.py`, `arp/agent/ask_compiler.py`)

> *(deferred, see `## Deferred to follow-up specs`)* Kept as draft design for the follow-up spec; no slice of this spec builds it.

- **Progressive pre-retrieval (zero LLM)**: Given a plain-language question (and thread history), `retrieval.pre_retrieve(question)` runs deterministic BM25 + alias matching over:
  - `MetricCatalog` (top 15 matching metrics with units & valid aggregations),
  - `resolve_entities` (candidate companies, portfolios, taxonomies, dossiers mentioned in the question),
  - Data Hub operations keywords.
- **Routing stays as it is**: the existing `AskRouting` call keeps choosing the tool; its options gain `"semantic"`. Only when it returns `semantic` does Ask make the call below, so a semantic answer costs 2 model calls and every legacy answer is unchanged.
- **Single-shot LLM semantic query plan**: One structured `LLMClient.complete_structured` call (response model `SemanticQueryPlan`, so `ARP_STANDINS_DIR/model/SemanticQueryPlan.json` answers it in tests) selects one semantic primitive call (or returns `resolvable=False` with a concrete `clarification_needed` if ambiguous — e.g., multiple companies matched — or out of scope). The model never sees raw numbers and never emits numbers.
- **Deterministic execution + backwards-compatible `AskResponse`**:
  - Extend `Tool = Literal["portfolio", "smart_search", "transition_plan", "semantic", "none"]`.
  - Executes the compiled semantic primitive via `query_engine.py` and populates `AskResponse.semantic: SemanticAnswer | None` (rows/aggregates + `ProvenanceEnvelope`).
  - The legacy tools (`portfolio` from `qa_agent`, `smart_search`, `transition_plan`, `benchmark_sectors`) keep their code paths, cards (`QAAnswer` etc.) and `ask.<tool>` audit endpoints; they do not go through the semantic layer. `tool="semantic"` answers fill only `AskResponse.semantic` and audit as `ask.semantic`. Nothing in `agent-panel-code-mode` is superseded: its AC-68 to AC-72a (incl. AC-68b and AC-69b on the `AskRouting` prompt, and AC-70's unedited `test_api_ask.py`, `test_ask_tools.py`, `test_ask_transition_plan.py`) keep holding.
  - `answer_text` for `tool="semantic"` is a fixed template, never model text: for an aggregate `"<metric_id> = <value> (coverage <covered_weight_pct>%, trust floor <trust_floor>)"` with `value` as returned; for rows `"<primitive>: <n> row(s)"`; for `resolvable=False` the plan's `clarification_needed`.

---

### Phase 4. Capability, Workflow & Gate Ontology (Plan Lane)

> *(deferred, see `## Deferred to follow-up specs`)* Kept as draft design for the follow-up spec; no slice of this spec builds it.

#### 4.1 Upgraded `Capability` Contract (`backend/arp/orchestration/capabilities.py`)

Extend `Capability` (backwards-compatible with existing fields `id`, `summary`, `effect`, `lane`, `input_model`, `output_note`):

```python
ArtifactKind = Literal[
    "saved_universe", "emerging_candidates", "taxonomy_draft", "taxonomy_ratified",
    "dossier_research_note", "theme_universe", "identity_set", "document_set",
    "extraction_observations", "xbrl_facts", "value_chain_impact", "report",
]

GateKind = Literal[
    "review_queue",              # Argus extraction / theme classification review items
    "taxonomy_ratification",     # TaxonomyStore version status == RATIFIED
    "dossier_source_approval",   # ThemeResearchNote source plan approved (and note approved)
    "candidate_promotion",       # EmergingThemeCandidate promoted to ThemeDossier
]

@dataclass(frozen=True)
class Capability:
    id: str
    summary: str
    effect: Literal["read", "run"]
    lane: Literal["plan", "sandbox"]
    input_model: type[BaseModel]
    output_note: str
    workspace: Literal["argus", "rd_lab", "transition_intel", "stewardiq", "data_hub", "shared"]
    consumes: tuple[ArtifactKind, ...] = ()
    produces: ArtifactKind | None = None
    requires_trust: Literal["published", "accepted", "any"] = "accepted"
    gate: GateKind | None = None
    readiness_checks: tuple[str, ...] = ()   # e.g. ("released_schema", "documents_present", "identifiers_present")
    cost_class: Literal["free", "low", "medium", "high"] = "low"
```

#### 4.2 Plan-Lane Capabilities (6 upgraded + 4 R&D Lab onboarded)

| Capability ID | Workspace | Consumes | Produces | Gate | Readiness Checks |
|---|---|---|---|---|---|
| `emerging_themes_scan` *(new)* | `rd_lab` | `()` | `emerging_candidates` | `candidate_promotion` | `sources_configured` |
| `taxonomy_research` *(new)* | `rd_lab` | `("emerging_candidates",)` or `("taxonomy_ratified",)` | `taxonomy_draft` | `taxonomy_ratification` | `taxonomy_exists_if_ref` |
| `dossier_research` *(new)* | `rd_lab` | `("taxonomy_ratified",)` | `dossier_research_note` | `dossier_source_approval` | `dossier_exists` |
| `universe_build` | `rd_lab` | `("taxonomy_ratified", "saved_universe")` | `theme_universe` | `review_queue` | `ratified_taxonomy`, `saved_universe_exists` |
| `value_chain_shock` *(new)* | `rd_lab` | `("theme_universe",)` or explicit sectors | `value_chain_impact` | `None` (deterministic IO math) | `value_chain_built` |
| `identity_resolution` | `argus` | `("theme_universe",)` | `identity_set` | `review_queue` | — |
| `document_discovery` | `argus` | `("theme_universe",)` | `document_set` | `None` | — |
| `extraction` | `argus` | `("theme_universe", "document_set")` | `extraction_observations` | `review_queue` | `released_schema`, `documents_present_or_prior_discovery` |
| `xbrl_facts` | `argus` | `("theme_universe",)` | `xbrl_facts` | `None` | `identifiers_present_or_prior_identity` |
| `report_render` | `shared` | any completed run IDs | `report` | `None` | `template_exists_if_set` |

**Typed input models (`_Step` subclasses) & extended `Result` fields for the 4 new R&D Lab steps:**

```python
class EmergingThemesScan(_Step):
    query: str | None = None              # optional topic focus; None scans configured feeds
    lookback_days: int = 90

class TaxonomyResearch(_Step):
    taxonomy_id: str | None = None        # refresh existing taxonomy, or derive new from dossier_id
    dossier_id: str | None = None

class DossierResearch(_Step):
    dossier_id: str
    round_goal: str | None = None

class ValueChainShock(_Step):
    universe_run_id: str | None = None    # derive shocked sectors from a theme universe, OR specify sectors
    sectors: list[str] | None = None
    shock_pct: float = 10.0
```

- Extend the plan interpreter's `Result` object (`plan_interp.py`, both live execution and `dry_run()` placeholders) with optional typed attributes alongside `id`, `run_id`, and `companies`:
  - `taxonomy_id: str | None` and `taxonomy_version: int | None` (populated by `taxonomy_research` and `universe_build`),
  - `dossier_id: str | None` (populated by `emerging_themes_scan` after `candidate_promotion` clears, and by `dossier_research`),
  - `candidate_ids: list[str]` (populated by `emerging_themes_scan`).
- `POST /api/plan-templates/{name}/instantiate` preserves its existing `422 {"detail": "template has no universe_build source to replace"}` rule when a template contains no `universe_build` call.

#### 4.3 Semantic Checking & Live Readiness (`plan_check.py`)

`check_script()` gains a second deterministic phase `check_semantics(tree, dry_run_calls, readiness_ctx)` returning `(hard_errors, readiness_warnings)`:
- **Hard errors (reject draft, trigger planner retry)**:
  - Every hard error is one `line N: ...` string, the existing `check_script()` format, returned as the HTTP 422 `detail` of `PUT /api/plans/{id}` and printed by `arp plan check <file>`. Messages: `line N: schema <schema_id> is not released`; `line N: taxonomy <taxonomy_id> is not ratified`; `line N: <step>.<arg> expects <kind>, got <kind>`; `line N: exploration results cannot be plan inputs`; `line N: value_chain_shock needs the EXIOBASE value chain (ARP_VALUE_CHAIN_DIR)`; `line N: <k> of <n> companies have stored documents; add document_discovery before extraction`.
  - Calling a step with an unreleased `schema_id` (`FieldStatus != RELEASED`) or unratified `taxonomy_id` (when `universe_build` is called without a preceding `taxonomy_research` gate in the same script).
  - Artifact type mismatch (e.g., passing a `report` run ID into `extraction(universe_run_id=...)`).
  - Attempting to reference an exploration ID or exploratory data inside a plan step (enforcing anti-goal).
  - Calling `value_chain_shock` when EXIOBASE is not built (`ARP_VALUE_CHAIN_DIR` missing).
- **Live readiness checks (against Postgres via `readiness_ctx`)**:
  - Target company resolution for `universe_run_id` at draft time follows three deterministic cases:
    1. Literal existing `run_id` → inspect that run's stored companies in Postgres.
    2. Dynamic `Unknown` traced via `dry_run` `depends_on` to a `universe_build(source=...)` call in the same script → inspect the starting saved universe's companies in Postgres.
    3. Otherwise dynamic/unresolvable at draft time → skip the live document/identifier query and emit an informational warning (never a false-positive hard error).
  - If `extraction` is called without an earlier `document_discovery` in the script: checks Postgres `documents` for the resolved companies. If 0% have documents, emits a hard error prompting the planner to insert `document_discovery`; if partial coverage exists, emits a structured `readiness_warning` (e.g., `"14 of 40 companies have no stored documents; consider adding document_discovery"`).
  - If `xbrl_facts` is called without `identity_resolution`: checks `company_identifiers` for active `CIK`/`LEI` and, when some lack both, emits the `readiness_warning` `"<k> of <n> companies have no active CIK or LEI; consider adding identity_resolution"`.
  - If any resolved company is flagged `is_restricted=True`, emits the `readiness_warning` `"restricted issuers: <uuid>, <uuid>"` (UUIDs sorted, joined by `, `), without blocking public-filing extraction/XBRL.
  - Warnings are stored on `research_plans.readiness_warnings` (JSONB) and displayed on the draft approval card before the owner clicks Approve.

#### 4.4 Unified Human Gates & Post-Gate Refresh (`plan_models.py`, `plan_executor.py`, `plan_worker.py`)

- Add nullable columns to `research_plan_calls` (via Alembic migration):
  - `gate_kind: Text` (`review_queue` | `taxonomy_ratification` | `dossier_source_approval` | `candidate_promotion` | `NULL`)
  - `gate_ref: Text` (e.g., `run:<id>`, `taxonomy:<id>:v<n>`, `dossier:<id>:round:<r>`, `candidate:<run_id>:<theme_id>`)
  - `gate_url: Text` (in-app hash route deep-link, e.g., `#/review?run=<id>`, `#/taxonomy/<id>`, `#/themes/<dossier_id>`)
- Generalize `build_reviewed(run_store)` into `build_gate_checker(run_store, taxonomy_store, dossier_store)` which inspects the call's `gate_kind` and `gate_ref`:
  - `review_queue` (or `NULL` for legacy rows): open review items for `run_id` == 0 (existing behavior).
  - `taxonomy_ratification`: target taxonomy version status == `RATIFIED`.
  - `dossier_source_approval`: target dossier round's source plan (and note, when generated) is approved.
  - `candidate_promotion`: at least one candidate from the scan is promoted to an active `ThemeDossier` (or explicitly dismissed/continued by the owner).
- **Post-gate result refresh (`Step.refresh_after_gate`):** On resume in `plan_executor.py` (when `old["status"] == "awaiting_review"` and `gate_checker(row)` now returns `True`), invoke optional `step.refresh_after_gate(old)` before marking the call `done` so post-gate artifacts created during the human pause (e.g., the promoted `dossier_id` for `candidate_promotion`, or the ratified `taxonomy_version` for `taxonomy_ratification`) are written into `result` and visible to downstream steps in the script.
- `plan_worker.scan()` checks the waiting call's gate via `gate_checker(call)` and auto-resumes the plan as soon as the human completes the gate in the linked screen (or from the Agent stream's inline deep-link card).

#### 4.5 Progressive Context in `plan_planner.py`

Replace the static `planner_context(taxonomies, universes)` with `semantic_planner_context(brief, ...)` which injects:
1. Compact capability & gate ontology table (all 10 Plan capabilities with consumes/produces/gate/cost).
2. Deterministic pre-retrieval for `brief`: matching ratified & draft taxonomies, active theme dossiers, released extraction schemas (with field summaries), saved universes, and readiness flags (e.g., whether EXIOBASE / Neo4j are configured).

#### 4.6 Uniform Governed Action Receipts & Audit Trail (`arp/platform/semantic/actions.py`, D17)

Any governed propose-only / write-back ontology action (**never** exposed in `lane="sandbox"`, which remains strictly read-only) returns one uniform receipt and appends a row to `ontology_action_logs` (Postgres table, Alembic migration):

```python
class ActionStatus(StrEnum):
    COMMITTED = "COMMITTED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    BLOCKED_COMPLIANCE = "BLOCKED_COMPLIANCE"

class ActionReceipt(BaseModel):
    action_log_id: str
    status: ActionStatus
    approval_ticket_id: str | None = None
    gate_url: str | None = None
    message: str
```

- `ontology_action_logs(action_log_id text pk, action_name text, actor_user_id text, target_entity_kind text, target_entity_id text, payload jsonb, status text, approval_ticket_id text, created_at timestamptz)` is append-only (no `UPDATE`/`DELETE` paths).
- Every governed action targeting a `Company` checks `companies.is_restricted` first; when `is_restricted == True`, the action logs and returns `ActionReceipt(status=ActionStatus.BLOCKED_COMPLIANCE, ...)` without mutating state.
- **Concrete v1 HTTP endpoints (Slice 7):**
  - `PATCH /api/companies/{company_id}/restricted` (`require_role("approver")`, body `{"is_restricted": bool, "reason": str}`): sets/clears the MNPI restricted flag on `companies` and appends an `ontology_action_logs` entry.
  - `POST /api/semantic/actions/engagement-note` (`analyst`+): concrete StewardIQ governed propose-only action returning `ActionReceipt`, writing exactly one `ontology_action_logs` row per call. Body fields: `company_id` (required); `milestone_status` (required, `"MET" | "PARTIAL" | "NOT_MET"`); `engagement_id` (optional, default the company's only open `stw_engagements` row; with 0 or 2+ open engagements and none given → HTTP 422 `company has <n> open engagements; pass engagement_id`); `meeting_date` (optional, default today, ISO date); `note_summary` (optional, default `""`); `evidence_doc_uri` (optional, default `null`). Outcomes, checked in this order:
    - company `is_restricted` → `BLOCKED_COMPLIANCE`, no `stw_*` row written;
    - `milestone_status == "MET"` → `PENDING_APPROVAL`, no `stw_*` row written; `approval_ticket_id` equals the `action_log_id` of that log row. Approving it is out of scope here (no endpoint yet), so it stays pending;
    - otherwise → `COMMITTED`: one new `stw_activities` row (`engagement_id`, `occurred_at=meeting_date`, `type="meeting_note"`, `summary=note_summary`, `doc_ref=evidence_doc_uri`, `logged_by=<actor user id>`, `source="arp_agent"`); `approval_ticket_id=null`.

---

### Phase 5. API Surface & UI Observability

#### 5.1 New & Upgraded API Endpoints (`backend/arp/api/routers/semantic.py`, `capabilities.py`)

Mounted in **Slice 1**:
- `GET /api/semantic/ontology` (viewer+): Returns the full serialized `OntologySpec` — all 17 entity classes, 14 relationship edges (with `available: bool`: `SUPPLIES_TO` is available when `ARP_NEO4J_URI` is non-empty, `FLOWS_TO` when `ARP_VALUE_CHAIN_DIR` holds a built EXIOBASE model) and 10 trust tiers. Artifact kinds and gate kinds are not in the response until `plan-lane-ontology`.
- `GET /api/semantic/metrics` (viewer+): Queryable (`?domain=`, `?q=`, `?include_retired=false`) list of `MetricDef` entries — `field_id`, `name`, `domain`, `unit`, `canonical_unit`, `aggregation_policy`, `numerator_field_id`, `denominator_field_id`, `synonyms`, `xbrl_tags`, `relations`, `source_kind`.

Mounted in the slice that builds each primitive (Slice 2: describe-ontology, search-metrics, resolve-entities, facts, aggregate-holdings, stewardship, operations; Slice 3: traverse-relations, themes), each already tagged `agent-semantic`. Slice 4 then adds `openapi_sdk.py` and the sandbox cutover on top of the existing routes:
- **9 explicit `tags=["agent-semantic"]` query endpoints** (see Phase 2.2 table: `POST /api/semantic/query/describe-ontology`, `.../search-metrics`, `.../resolve-entities`, `.../facts`, `.../aggregate-holdings`, `.../traverse-relations`, `.../themes`, `.../stewardship`, `.../operations`; viewer+ / `holdings_reader` as applicable): Direct HTTP surface whose OpenAPI metadata is the single source of truth for `openapi_sdk.py` (`ALLOWED_AGENT_PATHS` + `codemode` TypeScript stubs, D14).

Mounted in **Slice 6 / Slice 7** *(deferred, see `## Deferred to follow-up specs`)*:
- `GET /api/capabilities` (viewer+, backwards-compatible extension): Keeps `id`, `summary`, `effect`, `lane`, `input_schema`, and adds `workspace`, `consumes`, `produces`, `requires_trust`, `gate`, `cost_class`.
- `PATCH /api/companies/{company_id}/restricted` (`approver`) and `POST /api/semantic/actions/engagement-note` (`analyst`+) (Phase 4.6).

#### 5.2 Frontend Observability (Slice 8)

> *(deferred, see `## Deferred to follow-up specs`)* Kept as draft design for the follow-up spec; no slice of this spec builds it.

1. **Agent Screen (`Ask`, `Explore`, `Board`)**:
   - Compact **Provenance bar / pill** on every semantic answer and exploration result showing: `trust_floor` (e.g., `Accepted facts`), coverage (`38/40 holdings · 96.4% weight`), and explicit amber badges whenever `simulated_count > 0`, `conflicting_sources_count > 0`, `filtered_unentitled_sources.length > 0`, `restricted_issuers.length > 0`, or `unmapped_keys.length > 0` (expandable drawer for details).
   - **Gate action card** in the Plan stream whenever a call is `awaiting_review`, rendering the `gate_kind` label and a direct button to open `gate_url` (Review Queue, Taxonomy Library ratification, Theme Dossier source-plan approval, or Emerging Themes promotion).
   - **Readiness warnings** rendered on Draft Plan approval cards prior to Approve.
2. **Data Hub Inspector (`#/library` → "Ontology & Metrics" sub-tab)**:
   - Read-only searchable table of all metrics (domain, canonical unit, aggregation policy, XBRL/provider mappings, cross-metric relations) and an entity-relationship overview table showing live store availability (Postgres, Neo4j, EXIOBASE) and the capability/gate catalog.

---

## Supersedes

This spec replaces the 3 legacy sandbox tools (`portfolio_exposure`, `smart_search`, `transition_plan`) with the 9 deterministic zero-LLM semantic primitives and expands the Plan lane with 4 R&D Lab capabilities. The following rows from `2026-11-21-agent-panel-code-mode.md` are retired in the same holdout change as Slice 4 / Slice 6:

| Old row (`agent-panel-code-mode`) | Replaced by |
|---|---|
| `AC-11`, `AC-12` (`GET /api/capabilities` legacy sandbox/plan IDs and counts) | `AC-66` |
| `AC-13` (`smart_search` sandbox-only negative check in `arp plan check`) | `AC-60` (`query_facts` as the sandbox-only check) |
| `AC-16` (planner prompt lists no sandbox tool) | `AC-60b` |
| `AC-42` (50-call limit via a legacy tool) | `AC-73` (same limit via `codemode.resolve_entities`) |
| `AC-47` (expired token on a legacy tool route) | `AC-74` |
| `AC-51` (`explore.jsonl` golden cases naming legacy sandbox capabilities) | `AC-67` (same command, its 4 cases renamed to the new ids) |

In-repo unit/integration tests updated in Slice 4 to match the new 9 sandbox capabilities: `backend/tests/test_capabilities.py`, `backend/tests/test_sandbox_tools.py`, `backend/tests/test_agent_explorations_pg.py`, `backend/tests/test_agent_golden.py`, and the cases in `backend/tests/golden/explore.jsonl`. Ask keeps its own legacy tool code paths, so `POST /api/ask` is unchanged by Slice 4.

---

## Deferred to follow-up specs

Cut on 28 Nov 2026 to keep this spec buildable. The items below are **not owed** by this spec: no PR for it may claim their rows, and the test-writer writes no hidden tests for them. They become their own specs, built after Slice 4 here:

- **`semantic-ask`**: Phase 3.2 (old Slice 5). Until it lands, Ask keeps today's tools unchanged.
- **`plan-lane-ontology`**: Phase 4.1 to 4.5, the `GET /api/capabilities` field extension of Phase 5.1, and the R&D Lab plan steps (old Slice 6).
- **`governed-gates-and-actions`**: Phase 4.4 gates, Phase 4.6 governed actions, `PATCH /api/companies/{id}/restricted` (old Slice 7). `companies.is_restricted` still lands in Slice 1, so `resolve_entities` and `ProvenanceEnvelope.restricted_issuers` read it; until that spec, it is set only by migration or SQL.
- **`semantic-ui-and-golden`**: Phase 5.2 and `arp golden-set semantic` (old Slice 8).

Draft rows kept for those specs (not reviewed further):

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| draft AC-15 | Stand-ins: `AskRouting` returns `tool="semantic"`; `SemanticQueryPlan` selects `aggregate_holdings` with `portfolio_ids=["p1"]`, `metric_id="waci"` for "What is our WACI?" | `POST /api/ask` | HTTP 200; `tool="semantic"`; `semantic.value=150.0`; `semantic.provenance.covered_weight_pct=90.0`; `answer_text="waci = 150.0 (coverage 90.0%, trust floor accepted)"`; `portfolio=null` | holdout |
| draft AC-40 | Stand-in `AskRouting` returns `tool="transition_plan"` for "Does company A have a transition plan?"; A has a transition-plan run | `POST /api/ask` | HTTP 200; `tool="transition_plan"`; `transition_plan` populated; `semantic=null`; `calls.jsonl` has no `SemanticQueryPlan` line for this ask | holdout |
| draft AC-41 | Stand-ins: `AskRouting` returns `tool="semantic"`; `SemanticQueryPlan` selects `query_stewardship` for company B for "Which engagements are open with company B?" | `POST /api/ask` | HTTP 200; `tool="semantic"`; `semantic.rows` has 1 entry (B's open engagement); `answer_text="query_stewardship: 1 row(s)"` | holdout |
| draft AC-16 | Stack default | `GET /api/capabilities` | HTTP 200; 19 entries: the 9 sandbox primitives sorted by id (`aggregate_holdings`, `describe_ontology`, `query_facts`, `query_operations`, `query_stewardship`, `query_themes`, `resolve_entities`, `search_metrics`, `traverse_relations`), each with `workspace="shared"`, `consumes=[]`, `produces=null`, `requires_trust="accepted"`, `gate=null`, `cost_class="free"`; then the 10 plan capabilities in the order of the Phase 4.2 table with that table's `workspace`, `consumes`, `produces` and `gate`; every entry has `input_schema` | holdout |
| draft AC-17 | Draft plan; script line 1 calls `extraction(schema_id="<draft schema>", ...)` | `PUT /api/plans/{id}` `{"script": "<script>"}` | HTTP 422; `detail` contains `line 1: schema <draft schema> is not released` | holdout |
| draft AC-18 | Draft plan; script calls `extraction` on a literal universe run id whose 3 companies have no stored documents, no `document_discovery` before it | `PUT /api/plans/{id}` `{"script": "<script>"}` | HTTP 422; `detail` contains `0 of 3 companies have stored documents; add document_discovery before extraction` | holdout |
| draft AC-42 | Draft plan; script line 2 passes a `report_render` result's `run_id` as `extraction(universe_run_id=...)` | `PUT /api/plans/{id}` `{"script": "<script>"}` | HTTP 422; `detail` contains `line 2: extraction.universe_run_id expects theme_universe, got report` | holdout |
| draft AC-43 | Draft plan; script calls `extraction` on a literal universe run id with 40 companies, 26 of them with stored documents | `PUT /api/plans/{id}` `{"script": "<script>"}` | HTTP 200; `readiness_warnings` = `["14 of 40 companies have no stored documents; consider adding document_discovery"]` | holdout |
| draft AC-52 | `ARP_VALUE_CHAIN_DIR` unset; script line 1 calls `value_chain_shock(sectors=["C20"])` | `arp plan check <file>` | Exits 1; prints `line 1: value_chain_shock needs the EXIOBASE value chain (ARP_VALUE_CHAIN_DIR)` | unit |
| draft AC-53 | Test EXIOBASE fixture built under `ARP_VALUE_CHAIN_DIR` | Run a plan with `value_chain_shock(sectors=["C20"], shock_pct=10)` | The call's run has artifact kind `value_chain_impact` and `status="done"` | unit |
| draft AC-61 | Draft plan; script line 1 calls `universe_build(taxonomy_id="<draft taxonomy>", ...)` with no `taxonomy_research` before it | `PUT /api/plans/{id}` `{"script": "<script>"}` | HTTP 422; `detail` contains `line 1: taxonomy <draft taxonomy> is not ratified` | holdout |
| draft AC-62 | Draft plan; script calls `xbrl_facts` on a literal universe run id with 10 companies, 4 of them without an active `CIK` or `LEI` | `PUT /api/plans/{id}` `{"script": "<script>"}` | HTTP 200; `readiness_warnings` = `["4 of 10 companies have no active CIK or LEI; consider adding identity_resolution"]` | holdout |
| draft AC-19 | Plan `taxonomy_research` → `universe_build`; stand-in taxonomy researcher | `plan_worker.scan()` once after the first step finishes | `taxonomy_research` call has `status="awaiting_review"`, `gate_kind="taxonomy_ratification"`, `gate_url="#/taxonomy/<id>"`; `universe_build` has no call row | unit |
| draft AC-20 | Plan `dossier_research` → `report_render`; stand-in dossier researcher | `plan_worker.scan()` once after the first step finishes | `dossier_research` call has `status="awaiting_review"`, `gate_kind="dossier_source_approval"`, `gate_url="#/themes/<dossier_id>"` | unit |
| draft AC-30 | Stack restarted with `ARP_AUTH_MODE=local ARP_USERS_FILE=<fixture>`; company A | `PATCH /api/companies/{A}/restricted` `{"is_restricted": true}` as `analyst` | HTTP 403 | holdout |
| draft AC-33 | Stack default; company A unrestricted with one open engagement | `POST /api/semantic/actions/engagement-note` `{"company_id": "<A>", "milestone_status": "MET"}` | HTTP 200; `status="PENDING_APPROVAL"`; `approval_ticket_id` equals `action_log_id` (non-empty); `ontology_action_logs` gained exactly 1 row; no `stw_*` row changed | holdout |
| draft AC-44 | AC-19 plan paused; the taxonomy is then ratified as version 2 | `plan_worker.scan()` twice | The `taxonomy_research` call's `result.taxonomy_version=2` and `status="done"`; the `universe_build` call reaches `status="done"` | unit |
| draft AC-47 | Stack default; company A marked restricted by `PATCH /api/companies/{A}/restricted` (dev user is `approver`) | `POST /api/semantic/query/resolve-entities` `{"query": "<A's ISIN>"}` | `status="exact"`; the candidate has `is_restricted=true` | holdout |
| draft AC-48 | Same as AC-47 | `POST /api/semantic/query/facts` for company A | HTTP 200; `provenance.restricted_issuers=["<A's UUID>"]` | holdout |
| draft AC-49 | Same as AC-47, with an open engagement for A | `POST /api/semantic/actions/engagement-note` `{"company_id": "<A>", "milestone_status": "MET"}` | HTTP 200; `status="BLOCKED_COMPLIANCE"`; `ontology_action_logs` gained exactly 1 row; no `stw_*` row changed | holdout |
| draft AC-51 | Plan `emerging_themes_scan` → `dossier_research`; stand-in scan returning 2 candidates | `plan_worker.scan()` once after the scan finishes; then promote candidate 1 to a dossier and scan again | First: scan call `status="awaiting_review"`, `gate_kind="candidate_promotion"`, `result.candidate_ids` has 2 ids. Second: scan call `status="done"`, `result.dossier_id` = the promoted dossier | unit |
| draft AC-59 | Stack default; company A unrestricted with one open engagement E | `POST /api/semantic/actions/engagement-note` `{"company_id": "<A>", "milestone_status": "PARTIAL", "note_summary": "n1"}` | HTTP 200; `status="COMMITTED"`; `approval_ticket_id=null`; exactly 1 new `stw_activities` row with `engagement_id=E`, `type="meeting_note"`, `summary="n1"`, `source="arp_agent"`; `ontology_action_logs` gained exactly 1 row | holdout |
| draft AC-63 | Draft plan; script calls `document_discovery` on a literal universe run id whose companies include restricted companies R1 and R2 | `PUT /api/plans/{id}` `{"script": "<script>"}` | HTTP 200; `readiness_warnings` contains `restricted issuers: <R1>, <R2>` (UUIDs sorted) | unit |
| draft AC-64 | AC-20 plan paused; the dossier round's source plan and note are then approved | `plan_worker.scan()` twice | The `dossier_research` call has `status="done"`; the `report_render` call reaches `status="done"` | unit |
| draft AC-21 | Agent screen with a semantic Ask answer containing simulated values and a Plan paused at `taxonomy_ratification` | Open the Agent screen | Provenance pill shows trust floor, coverage and an amber `Simulated` badge; the Plan stream shows a gate card whose link opens `#/taxonomy/<id>` | evaluator |
| draft AC-22 | Data Hub (`#/library`) | Open the "Ontology & Metrics" sub-tab | A searchable metric table (unit, aggregation policy, relations) and an entity/edge table with Neo4j/EXIOBASE availability indicators | evaluator |
| draft AC-23 | `backend/tests/golden/semantic.jsonl` with 30 cases (10 Ask, 10 Explore, 10 Plan), each `{id, lane, question, expected}`; a case passes when the chosen primitive and metric equal `expected` with no `InvalidAggregationError`, and for Plan when `check_semantics` returns no hard error within 2 attempts | `arp golden-set semantic --cases backend/tests/golden/semantic.jsonl --min-pass 27` with the live model | Exits 0 | golden |

- **draft AC-25 (`holdout`)**: An exploration result (`agent_explorations`) stays `exploratory` until accepted; a plan script naming an exploration id fails `PUT /api/plans/{id}` with `line N: exploration results cannot be plan inputs` (preserves `agent-panel-code-mode` AC-45, AC-52).
- **draft AC-27 (`holdout`)**: `review_queue` pause/resume for `universe_build` and `extraction` keeps `agent-panel-code-mode`'s rows on it passing unchanged. A legacy `research_plan_calls` row with `status="awaiting_review"`, `gate_kind IS NULL` and 0 open review items for its run is marked `status="done"` by one `plan_worker.scan()`; with 1 open review item it stays `awaiting_review`.
- **draft AC-58 (`holdout`)**: `POST /api/plan-templates/{name}/instantiate` on a template with no `universe_build` call returns HTTP 422 with `detail` = `template has no universe_build source to replace`.

Draft slices:

| # | Slice | Scope | Risk | AC Rows |
|---|---|---|---|---|
| draft 5 | **Progressive Pre-Retrieval & Semantic Ask** | `arp/platform/semantic/retrieval.py`, `arp/agent/ask_compiler.py`, extend `Tool` with `"semantic"`, wire `ask.py` & `POST /api/ask` (backwards-compatible `AskResponse` + `semantic` payload) | `risk:normal` | AC-15, AC-40, AC-41 |
| draft 6 | **Capability Ontology, Live Readiness & R&D Lab Plan Steps** | Alembic migration for `research_plans.readiness_warnings`, enrich `capabilities.py` & `GET /api/capabilities`, typed `_Step` models & extended `Result` in `plan_interp.py`, 3-case live readiness validation in `plan_check.py`, progressive planner context in `plan_planner.py`, 4 R&D Lab adapters in `plan_steps.py` | `risk:high` | AC-16, AC-17, AC-18, AC-25, AC-42, AC-43, AC-52, AC-53, AC-58, AC-61, AC-62 |
| draft 7 | **Unified Human Gates (`GateKind`) & Governed Action Receipts** | Alembic migration for `research_plan_calls.{gate_kind,gate_ref,gate_url}` and `ontology_action_logs`; generalized `gate_checker` + `refresh_after_gate` in `plan_worker.py`/`plan_executor.py`; `arp/platform/semantic/actions.py`, `PATCH /api/companies/{id}/restricted`, `POST /api/semantic/actions/engagement-note` | `risk:high` | AC-19, AC-20, AC-27, AC-30, AC-33, AC-44, AC-47, AC-48, AC-49, AC-51, AC-59, AC-63, AC-64 |
| draft 8 | **UI Observability & Semantic Golden Eval** | Agent provenance badges (trust floor, coverage, simulated/conflict/unentitled/restricted) + gate action cards + readiness warnings, Data Hub "Ontology & Metrics" inspector tab, `arp golden-set semantic` | `risk:normal` (frontend logic, golden set) | AC-21, AC-22, AC-23 |

---

## Relation to other specs

- **`2026-11-28-hardened-execution-sandbox.md`** builds on this spec: it needs Slice 1 (ontology, metric catalog) and Slice 4 (`openapi_sdk.py`, `sandbox_executions`). It extends `arp/platform/semantic/openapi_sdk.py` with the Python SDK.
- **`2026-11-28-presentation-agent.md` (PR #64)** is the `VisualStoryliner` of `docs/AGENTIC_ARCHITECTURE.md`. Two touch points: (1) its D3 gathers data through the legacy read tools `portfolio_exposure`, `transition_plan` and `smart_search`, which Slice 4 of this spec retires from the sandbox; once Slice 4 is merged, the Presentation Agent reads through `aggregate_holdings`, `query_facts` and `query_operations` instead. (2) Its D8 and Slice 6 here both change `report_render` in `orchestration/capabilities.py` and `plan_steps.py`; whichever merges second rebases onto the other. Neither spec blocks the other's approval.

---

## Acceptance

Stack variants. `holdout` and `evaluator` rows run against `backend/scripts/e2e_stack.sh up` (dev auth, Neo4j on, `ARP_STANDINS_DIR` set). A row that needs another startup setting names it as "stack restarted with `<VARS> bash backend/scripts/e2e_stack.sh restart-api`"; `restart-api` restarts only the API with the caller's environment and re-exports the sandbox secret that `up` wrote to `$state/sandbox_secret` (Slice 4), so local-auth restarts still start and reach the sandbox. `up` also runs `arp portfolio seed-demo` (4 demo portfolios), so every portfolio row below names `"portfolio_ids": ["p1"]`. The users fixture for local auth (`ARP_USERS_FILE`) defines tokens `viewer-a` (viewer, `entitled_sources=["msci","reported"]`), `viewer-b` (viewer, `entitled_sources=["reported"]`), `holder` (viewer + `holdings_reader`), `analyst` and `approver`.

Shared fixtures. `t_capex` is the Postgres test field of AC-2 (`currency_amount`, EUR). Postgres facts are seeded as a `field_observations` row (`source_kind="provider"` unless a status is named) plus, where a status is named, a `company_facts` row with that `status`, `period_end` 2025-12-31 and `basis` `""`, under the `field_id` that the Phase 1.3 source table gives for the metric; a source name (`msci`, `reported`) is the `data_sources.slug`. **P1**: portfolio `portfolio_id="p1"` with one snapshot (`as_of_date` 2026-06-30): H1 (company A, MV 60 EUR, `climate_carbon_intensity` 100), H2 (company B, MV 30 EUR, `climate_carbon_intensity` 250), both seeded as PortfolioStore data points with source `internal_api` (tier `provider`), H3 (MV 10 EUR, security that does not resolve to a company). **C1**: companies A and B with `approved` `tp_aligned_capex_eur`/`tp_total_capex_eur` of 30/100 and 10/60 EUR; portfolio `p_c1` holds A and B.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Clean Postgres with `arp db upgrade` applied; stack default (`ARP_NEO4J_URI` non-empty, `ARP_VALUE_CHAIN_DIR` unset) | `GET /api/semantic/ontology` | HTTP 200; 17 `EntityKind` entries (incl. `Sector`), 14 `RelationKind` entries, the 10 `TrustTier` values in the order of Phase 1.2; `SUPPLIES_TO.available=true`, `FLOWS_TO.available=false`; no `artifact_kinds` or `gate_kinds` key | holdout |
| AC-2 | Released schema with field `t_capex` (`currency_amount`, `xbrl_tags=["ifrs:CapitalExpenditure"]`) and `t_flag` (`boolean`); provider metric code `msci_waci` registered | `GET /api/semantic/metrics` | HTTP 200; contains built-ins `market_value_eur` (`sum`), `waci` (`mv_weighted_avg`), `financed_emissions_pcaf` (`evic_weighted`), `aligned_capex_share` (`ratio_of_sums`), `open_engagements` (`count`); `t_capex` has `aggregation_policy="sum"` and `xbrl_tags=["ifrs:CapitalExpenditure"]`; `t_flag` has `"non_additive"`; `msci_waci` is listed | holdout |
| AC-3 | `semantic_metric_overlays` row sets `synonyms=["capital spend"]` and `aggregation_policy="latest"` for `t_capex` | `GET /api/semantic/metrics?q=capital%20spend` | HTTP 200; returns `t_capex` with `aggregation_policy="latest"` and `synonyms=["capital spend"]`; the `field_definitions` row of `t_capex` is byte-identical to its state before the overlay | unit |
| AC-4 | Companies "Alpha Energy AG" and "Alpha Energy Holdings" | `POST /api/semantic/query/resolve-entities` `{"query": "Alpha Energy", "kind": "company"}` | HTTP 200; `status="ambiguous"`; `candidates` has exactly the 2 company UUIDs, each with `is_restricted` and `identifiers` | holdout |
| AC-5 | Same companies as AC-4 | `POST /api/agent/explorations` with stand-in code `return await codemode.query_facts({company_ids: ["Alpha Energy"], field_ids: ["scope1_emissions"]})` | `status="failed"`; `error` contains `Pass a canonical company UUID or typed ID (e.g. ISIN:...); call resolve_entities first.` | holdout |
| AC-6 | Company A with an `approved` `t_capex` = 100 and a newer `pending_review` observation = 250 | `POST /api/semantic/query/facts` `{"company_ids": ["<A>"], "field_ids": ["t_capex"]}` | HTTP 200; one row, `value=100`, `tier="approved"`; `provenance.simulated_count=0` | holdout |
| AC-7 | Portfolio P1 | `POST /api/semantic/query/aggregate-holdings` `{"portfolio_ids": ["p1"], "metric_id": "waci", "aggregation": "sum"}` | HTTP 422; `detail` = `aggregation 'sum' not allowed for waci; allowed: mv_weighted_avg` | holdout |
| AC-8 | Portfolio P1 | `POST /api/semantic/query/aggregate-holdings` `{"portfolio_ids": ["p1"], "metric_id": "waci"}` | HTTP 200; `value=150.0`; `provenance.covered_weight_pct=90.0`, `provenance.missing_count=1`, `provenance.unresolved_weight_pct=10.0` | holdout |
| AC-9 | Fixture C1 (portfolio `p_c1`) | `POST /api/semantic/query/aggregate-holdings` `{"portfolio_ids": ["p_c1"], "metric_id": "aligned_capex_share"}` | HTTP 200; `value=0.25` (not the mean 0.2333 of per-company shares); `numerator_count=2`, `denominator_count=2` | holdout |
| AC-10 | Stack restarted with `ARP_AUTH_MODE=local ARP_USERS_FILE=<fixture>`; portfolio P1 | `POST /api/semantic/query/aggregate-holdings` `{"portfolio_ids": ["p1"], "metric_id": "waci"}` as `viewer-a`, then as `holder` | `viewer-a`: HTTP 403; `holder`: HTTP 200 | holdout |
| AC-11 | Stack restarted with `ARP_NEO4J_URI=` (empty) and `ARP_VALUE_CHAIN_DIR` unset | `POST /api/semantic/query/traverse-relations` with `relations=["SUPPLIES_TO","FLOWS_TO"]` | HTTP 200; `relations.SUPPLIES_TO` = `{"available": false, "unavailable_reason": "neo4j_not_configured", "edges": []}`; `relations.FLOWS_TO` = `{"available": false, "unavailable_reason": "value_chain_not_built", "edges": []}` | holdout |
| AC-12 | Stack default (Neo4j on); `Company A -[:SUPPLIES_TO]-> Company B` seeded; one open `stw_engagements` row for B | `POST /api/semantic/query/traverse-relations` from A's UUID, then `POST /api/semantic/query/stewardship` with the returned UUID | The first returns one `SUPPLIES_TO` edge whose target is B's UUID; the second returns B's open engagement | holdout |
| AC-13 | Active dossier linked to an Emerging Theme candidate and to a ratified taxonomy with 3 activities, 1 approved research note with 2 citations, and a completed `universe_build` run with 2 exposed companies whose `taxonomy_id` equals the dossier's (the newest such run is the one read) | `POST /api/semantic/query/themes` `{"dossier_id": "<id>", "include_notes": true, "include_exposures": true}` | HTTP 200; `activities` has 3 entries; `notes` has 1 entry with 2 `citations`; `exposures` has 2 entries, each with keys `direct`, `supply_chain`, `io_indirect`; `provenance` present | holdout |
| AC-14 | Stand-in exploration script calling `resolve_entities`, `aggregate_holdings`, `query_stewardship` | `POST /api/agent/explorations` | `status="done"`; `tool_calls` lists exactly those 3 capability ids; `$ARP_STANDINS_DIR/calls.jsonl` has exactly 1 `kind="model"` entry for the exploration (the code generation) | holdout |
| AC-24 | Any slice merged | `python3 .github/scripts/arch_guard.py --strict` and `cd backend && ruff check .` | Both exit 0: 0 layer violations, 0 module/package cycles, no cross-domain edge beyond `.github/arch_domain_baseline.json` (the file does not grow), 0 `C901` violations | unit |
| AC-28 | FastAPI app with the 9 `agent-semantic` routes plus one extra route `/api/x` without that tag | `openapi_sdk.build_artifacts(app.openapi())`, which returns `{"allowed_paths": list[str], "declarations": str}` | `allowed_paths` is exactly the 9 paths of the Phase 2.2 table; `declarations` contains one `<operation_id>(args: <RequestModel>): Promise<<ResponseModel>>` line per route (e.g. `query_facts(args: QueryFactsRequest): Promise<QueryFactsResponse>`); neither contains `/api/x` or its operation id | unit |
| AC-29 | Stack restarted with `ARP_AUTH_MODE=local ARP_USERS_FILE=<fixture>`; company A has `t_capex` observations with `source_kind="provider"` from `msci` (period_end 2024-12-31) and from `reported` (period_end 2025-12-31) | `POST /api/semantic/query/facts` `{"company_ids": ["<A>"], "field_ids": ["t_capex"]}` as `viewer-a`, then as `viewer-b` | `viewer-a`: 2 rows (one per period), `provenance.filtered_unentitled_sources=[]`; `viewer-b`: 1 row (2025-12-31, `reported`), `provenance.filtered_unentitled_sources=["msci"]` | holdout |
| AC-31 | Two FastAPI app instances in one test process sharing one Postgres DSN | Instance A mints a token; instance B serves 51 `POST /api/sandbox/tools/resolve_entities` calls with it, then one more after `release()` | Calls 1–50: HTTP 200, `sandbox_executions.call_count=50` and 50 `sandbox_execution_calls` rows; call 51: HTTP 429; the call after `release()`: HTTP 401 | unit |
| AC-32 | The test starts its own `node sandbox/server.mjs` with `ARP_SANDBOX_PORT=8791 ARP_SANDBOX_SHARED_SECRET=s3` | `POST http://127.0.0.1:8791/execute` without header, with `X-Sandbox-Secret: wrong`, with `X-Sandbox-Secret: s3` | HTTP 401, 401, 200 | holdout |
| AC-34 | Any slice merged | `ls backend/arp` | No `semantic`, `mcp` or `agent_presentation` entry | unit |
| AC-35 | Slice 1 merged | In `backend/`: `python3 -c "import arp.runtime.container as c; c.wire(); from arp.platform.semantic import registry; print({k: type(v).__module__ for k, v in registry.adapters().items()})"` | Exits 0; every printed module name starts with `arp.domains.`; no key is `ActionLog` | unit |
| AC-36 | Slice 1 merged, `wire()` not called | `arp.platform.semantic.registry.adapters()` in a fresh interpreter | Raises `RuntimeError` whose message contains `call arp.runtime.container.wire() at startup` | unit |
| AC-37 | Company B with only a `pending_review` `t_capex` = 250 | `POST /api/semantic/query/facts` `{"company_ids": ["<B>"], "field_ids": ["t_capex"]}` with default `trust_floor`, then with `trust_floor="include_unreviewed"` | Default: 0 rows, `provenance.missing_count=1`; `include_unreviewed`: one row, `value=250`, `tier="pending_review"` | holdout |
| AC-38 | Company C with only a PortfolioStore data point `climate_scope1_tco2e` = 999 with source `simulated` | `POST /api/semantic/query/facts` `{"company_ids": ["<C>"], "field_ids": ["scope1_emissions"]}` with default `trust_floor`, then with `trust_floor="include_simulated"` | Default: 0 rows, `simulated_count=0`; `include_simulated`: `value=999`, `tier="simulated"`, `provenance.simulated_count=1`, `provenance.simulated_note` non-empty | holdout |
| AC-39 | Stack default (dev auth); portfolio P1 | `POST /api/semantic/query/aggregate-holdings` `{"portfolio_ids": ["p1"], "metric_id": "waci"}` with no token | HTTP 200 | holdout |
| AC-45 | Exploration whose stand-in code calls `fetch("https://example.com")` | `POST /api/agent/explorations` | `status="failed"`; `error` contains `network access is not allowed`; `tool_calls=[]` | holdout |
| AC-46 | Stack default (dev auth); company A as in AC-29 (`t_capex` from `msci` 2024-12-31 and `reported` 2025-12-31) | `POST /api/semantic/query/facts` `{"company_ids": ["<A>"], "field_ids": ["t_capex"]}` with no token | 2 rows; `provenance.filtered_unentitled_sources=[]` | holdout |
| AC-50 | `ARP_AUTH_MODE=local`, `ARP_SANDBOX_SHARED_SECRET` unset | Start the API (`uvicorn arp.api.main:app`) | Exits non-zero; stderr contains `ARP_SANDBOX_SHARED_SECRET must be set when ARP_AUTH_MODE=local` | unit |
| AC-54 | Company A: active `published_facts` `t_capex` = 100 (valid_from 2026-01-01) and an `approved` `company_facts` value 110 (valid_from 2026-03-01) | `POST /api/semantic/query/facts` `{"company_ids": ["<A>"], "field_ids": ["t_capex"]}` with default `trust_floor` | `value=110`; `provenance.warnings` contains `unpublished_newer_fact` | holdout |
| AC-55 | Company A: `t_capex` observation with `source_kind="xbrl"` = 100 and one with `source_kind="provider"` = 103 for the same period, no `company_facts` row | `POST /api/semantic/query/facts` `{"company_ids": ["<A>"], "field_ids": ["t_capex"]}` | `value=100` (xbrl tier wins); `provenance.conflicting_sources_count=1` | holdout |
| AC-56 | Portfolio `p_fx` holding A (`t_capex` = 100 EUR) and B (`t_capex` = 50 XYZ, no FX rate for XYZ) | `POST /api/semantic/query/aggregate-holdings` `{"portfolio_ids": ["p_fx"], "metric_id": "t_capex"}` | `value=100.0`; `provenance.missing_count=1`; `provenance.warnings` contains `no_fx_rate:XYZ` | holdout |
| AC-57 | Field `t_flag` (`non_additive`); portfolio P1 | `POST /api/semantic/query/aggregate-holdings` `{"portfolio_ids": ["p1"], "metric_id": "t_flag", "aggregation": "mv_weighted_avg"}` | HTTP 422; `detail` = `aggregation 'mv_weighted_avg' not allowed for t_flag; allowed: latest, count, count_distinct` | holdout |
| AC-60 | Script line 1 calls `query_facts(field_ids=["x"])` | `arp plan check s.py` | Exits 1; prints `line 1: call to query_facts not allowed` (a sandbox primitive is not a plan step) | unit |
| AC-60b | Slice 4 merged | Read `arp.orchestration.plan_planner.SYSTEM` | It contains none of `def aggregate_holdings(`, `def describe_ontology(`, `def query_facts(`, `def query_operations(`, `def query_stewardship(`, `def query_themes(`, `def resolve_entities(`, `def search_metrics(`, `def traverse_relations(` | unit |
| AC-65 | `ARP_SANDBOX_TOKEN_SECONDS=121` | `arp.config.Settings()` | Raises `pydantic.ValidationError` naming `sandbox_token_seconds` | unit |
| AC-66 | Slice 4 merged | `GET /api/capabilities` | HTTP 200; ids in this order: `aggregate_holdings`, `describe_ontology`, `query_facts`, `query_operations`, `query_stewardship`, `query_themes`, `resolve_entities`, `search_metrics`, `traverse_relations` (each `lane: "sandbox"`, `effect: "read"`), then `document_discovery`, `extraction`, `identity_resolution`, `report_render`, `universe_build`, `xbrl_facts` (each `lane: "plan"`, `effect: "run"`, as today; sorted by id like the sandbox ids) | holdout |
| AC-67 | `backend/tests/golden/explore.jsonl` with its 4 cases, `expected_capabilities` renamed to the new ids | `cd backend && arp agent golden --cases tests/golden/explore.jsonl --min-pass 3` with the live model | Exits 0 | golden |
| AC-68 | Portfolio P1 | `POST /api/semantic/query/aggregate-holdings` `{"portfolio_ids": ["p1"], "metric_id": "waci"}`, and `arp.portfolio.climate.metrics.compute_waci(..., portfolio_filter=["p1"])` on the same snapshot | The two values are equal within `1e-9` (the semantic layer must not grow a second WACI formula) | unit |
| AC-69 | Company D with only a PortfolioStore data point `climate_scope1_tco2e` = 50 with source `estimated_proxy` | `POST /api/semantic/query/facts` `{"company_ids": ["<D>"], "field_ids": ["scope1_emissions"]}` with default `trust_floor`, then with `trust_floor="include_proxies"` | Default: 0 rows, `provenance.missing_count=1`; `include_proxies`: one row, `value=50`, `tier="estimated_proxy"` | holdout |
| AC-70 | A `stw_companies` row with key `nobridge_1` and no ISIN, LEI or identifier that resolves to a company, with one open engagement | `POST /api/semantic/query/stewardship` `{"status": "open"}` | HTTP 200; `provenance.unmapped_keys=["nobridge_1"]`; the engagement is not attributed to any `company_id` | holdout |
| AC-71 | Stack default (dev auth; `e2e_stack.sh up` set `ARP_SANDBOX_SHARED_SECRET` for API and sandbox) | `POST /api/agent/explorations` with stand-in code `return await codemode.describe_ontology({})` | `status="done"`; `tool_calls` = `["describe_ontology"]` | holdout |
| AC-73 | Exploration whose stand-in code calls `codemode.resolve_entities({query: "x"})` 51 times in sequence | `POST /api/agent/explorations` | `status="failed"`; `error` contains `capability call limit 50 exceeded`; `tool_calls` has 50 entries | holdout |
| AC-74 | `ARP_SANDBOX_TOKEN_SECONDS=1`; a token minted by `sandbox.mint_token()` | 2 s later, `POST /api/sandbox/tools/resolve_entities` with it | HTTP 401; `detail` = `Missing, invalid or expired execution token` | unit |

**Must not change (regression rows):**
- **AC-72 (`unit`)**: After Slice 4, `git diff origin/main -- backend/tests/test_api_ask.py backend/tests/test_ask_tools.py backend/tests/test_ask_transition_plan.py` is empty and those tests pass; `agent-panel-code-mode` AC-68 to AC-72a keep holding (Ask is unchanged by this spec).
- **AC-26 (`holdout`)**: An exploration whose code prints `JSON.stringify(Object.keys(globalThis.env ?? {}))` returns `[]`; `sandbox/sandbox.capnp` keeps `globalOutbound = "deny"`; the 30 s isolate timeout still ends a `while(true){}` exploration with `status="timeout"`.

---

## Slices

| # | Slice | Scope | Risk | AC Rows |
|---|---|---|---|---|
| 1 | **Core Ontology, Trust, Entitlements & Metric Catalog** | `arp/platform/semantic/{ontology,trust,metrics,ports,registry}.py` (no `ArtifactKind`, `GateKind`, `ActionLog`, `actions.py` or `retrieval.py`), `arp/domains/data_hub/semantic/metric_source.py`, `wire()` registration of `MetricSource`, `Principal.entitled_sources`/`wall_id`, Alembic migration for `semantic_metric_overlays` + `companies.is_restricted` + seeded schema `sch_transition_capex_v1`, `api/routers/semantic.py` (`GET /api/semantic/{ontology,metrics}`), unit tests + arch/C901 check | `risk:high` (Alembic migration, `Principal`) | AC-1, AC-2, AC-3, AC-24, AC-34, AC-35, AC-36 |
| 2 | **Entity Resolver & Federated Postgres/Stewardship/Portfolio Engine** | `arp/platform/semantic/query_engine.py`, `arp/domains/data_hub/semantic/{resolver,facts,holdings,operations}.py` (facts incl. PortfolioStore data points), `arp/domains/transition/semantic.py`, `arp/domains/stewardiq/semantic.py`, strict `AggregationPolicy` (incl. FX canonicalization), `Principal` grant & vendor-entitlement filtering; mounts `POST /api/semantic/query/{describe-ontology,search-metrics,resolve-entities,facts,aggregate-holdings,stewardship,operations}` | `risk:high` (portfolio-weight maths, permissions) | AC-4, AC-6, AC-7, AC-8, AC-9, AC-10, AC-24, AC-29, AC-37, AC-38, AC-39, AC-46, AC-54, AC-55, AC-56, AC-57, AC-68, AC-69, AC-70 |
| 3 | **R&D Lab & Optional Graph Adapters** | `arp/domains/rd_lab/semantic.py` (Theme Dossiers, Emerging Themes, Taxonomies, Research Notes, 3-layer exposure, optional Neo4j `SUPPLIES_TO` & EXIOBASE `FLOWS_TO`); mounts `POST /api/semantic/query/{traverse-relations,themes}` | `risk:normal` | AC-11, AC-12, AC-13, AC-24 |
| 4 | **OpenAPI SDK & Code Mode Sandbox Cutover** | `arp/platform/semantic/openapi_sdk.py` over the 9 existing `agent-semantic` routes (`ALLOWED_AGENT_PATHS` + TS stubs), Alembic migration for `sandbox_executions` + `sandbox_execution_calls`, Postgres-backed atomic tokens in `sandbox.py`/`tool_router.py`, `X-Sandbox-Secret` in `sandbox/server.mjs` and `Settings.sandbox_shared_secret` (and `e2e_stack.sh` generating the secret for API and sandbox), replace legacy 3 sandbox tools + update superseded tests | `risk:high` | AC-5, AC-14, AC-24, AC-26, AC-28, AC-31, AC-32, AC-45, AC-50, AC-60, AC-60b, AC-65, AC-66, AC-67, AC-71, AC-72, AC-73, AC-74 |
