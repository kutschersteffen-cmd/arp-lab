# Transition Intelligence Platform — Research Workbench & Scorecard Specification

Status: Approved 2026-11-28; amended and approved 2026-11-28 (StewardIQ dependency now PR #71, not #63); amendment 2 (D27–D30, D1/D10 readings, AC-94) approved 2026-11-28 under the owner's spec-critic release
Slug: `transition-intel-workbench`
Base commit: `7ea6293`
Risk: this spec PR is docs only. Slices 1 and 2 are `risk:high` (migration and auth; CI rule); slices 3–6 are `risk:normal` (see `## Slices`).
Size: six PR slices, each with `Spec: transition-intel-workbench` and a `Rows:` line (see `## Slices`)

---

## 0. Summary, goals and non-goals

**What and for whom.** Transition Intel becomes a project-scoped workbench for transition analysts: they
research and ratify barrier ratings, sector pathways and plan indicators (agents only propose), audit each
company's indicators and decarbonisation levers against those ratified inputs, score companies bottom-up
with a configurable scorecard, and hand the ratified letter ratings to StewardIQ and the composed schemas
to Argus.

Goals (each has rows in `## Acceptance`):

- G1. Project-scoped store: projects, overlays on the bundled barrier matrix, pathways and indicators, each
  edit `proposed` until an `approver` ratifies it, with an audit trail.
- G2. Research agents that draft only from approved sources, with verbatim-grounded quotes, never
  auto-ratifying; a document viewer endpoint.
- G3. A deterministic bottom-up scorecard engine (four rule types, three normalisations, missing-data
  policies, group caps, company gates, rating scales) and versioned ratification.
- G4. Evidence and action-barrier audit per company.
- G5. Assessments: ranked table, four-eyes overrides, CSV export.
- G6. Handoffs: live ratified grades into the StewardIQ worklist, cohorts into a StewardIQ programme, and
  composed schemas published as Argus presets.
- G7. The seven-screen workspace UI (slices 4–6).

Non-goals (anti-goals):

- N1. No agent writes a ratified value. No code path sets `status = ratified` without an `approver` request.
- N2. The bundled data (`arp/transition_barrier/data`, `arp/transition_data`, `arp/transition_plan/data`)
  and the existing `/api/transition-barrier/*` responses do not change; overlays live per project.
- N3. No new top-level package under `arp/`; no cross-domain import outside `arp.domains.<x>.public`.
- N4. No Nature/TNFD indicator content in this spec. The project registry accepts `theme = "nature_tnfd"`,
  but such a project starts with zero indicators; the TNFD indicator list needs its own spec.
- N5. StewardIQ's programme model is not extended: engagement asks are stored on the transition handoff
  record, not on programme members.

---

## 1. Architecture & Workflow Overview

Transition Intel is redesigned into a **7-screen specialist research, assessment, and scorecard workbench** (with **Risk Monitoring** retained under **More ▾**) that ships with **Climate Transition (ACT / IEA)** as its flagship project and generalizes identically to additional **thematic projects** (*Nature & Biodiversity / TNFD*, *Circular Economy*, etc.).

Analysts do not treat feasibility matrices, sector pathways, or plan indicators as read-only reference tables:
- They **search authoritative sources** (IEA, IRENA, EUR-Lex, Federal Register, ACT Initiative, SBTi, IMO, GCCA, SBTN, TNFD, or uploaded PDFs) directly inside the workbench and read them in an integrated **side-panel Doc/PDF Viewer**.
- Dedicated **Research Agents** assist in drafting **Regulatory & Transition Barriers**, **Sector Pathways & Benchmarks**, and **Plan Indicators & Rules** — strictly following ARP's **Propose, never apply** principle (`✎ Proposed` → `Ratified`).
- Analysts can enter **their own assessments** directly, updating the live feasibility matrix and sector pathways with full audit history and immediate propagation downstream.
- Company performance is audited at the **indicator** and **decarbonisation action/lever vs. sector tech barrier** level, scored bottom-up via a composable **Indicator Scorecard Builder**, and handed off as live ratings, StewardIQ engagement programmes, CSV exports, and production **Argus Preset Schemas**.

```mermaid
flowchart LR
    S1["1. Plan Analysis<br/>Overview + Per-Company Pages"] <--> S4["4. Evidence & Action-Barriers<br/>Indicators vs. Argus · Actions × Tech Barriers"]
    S2["2. Policies & Pathways<br/>Full-Window Research Agents + PDF Viewer"] --> S1
    S2 --> S4
    S3["3. Plan Indicators<br/>64 Walk/Talk + Rules + Research Agent"] --> S4
    S3 --> S7["7. Extraction Schemas<br/>Full Argus Preset Schema Studio"]
    S2 -. "Metrics, redlines & policy checks" .-> S7
    S7 -- "Publish Argus Preset & Run" --> S4
    S4 --> S5["5. Scorecard<br/>Indicator Rules → Groups → Normalisation → Rating Scale"]
    S5 --> S6["6. Assessments & Rankings<br/>Letter Ratings · Overrides · StewardIQ & CSV"]
```

### Workspace Row (`frontend/src/lib/processes.ts`)

Inside `#/transitionIntel` and all child routes, the 44px workspace row renders in exact workflow order:

1. **Plan Analysis** (`#/transition/plans` — default opening view; drills into `#/transition/company/<ref>?tab=<dimension>`)
2. **Policies & Pathways** (`#/transition/pathways` — Barriers Matrix & Sector Pathways; clicking any cell or sector opens a **full-window workbench** with side **Doc/PDF Viewer**)
3. **Plan Indicators** (`#/transition/indicators` — Walk/Talk indicators & validation rules + Research Agent + side **Doc/PDF Viewer**)
4. **Evidence & Action-Barriers** (`#/transition/evidence` — Indicators vs. Argus Extractions + Decarbonisation Actions/Levers vs. Sector Tech Barriers + side **Doc/PDF Viewer**)
5. **Scorecard** (`#/transition/scorecard` — bottom-up indicator-level scorecard builder)
6. **Assessments & Rankings** (`#/transition/assessments` — live letter ratings, rankings, four-eyes overrides, CSV & StewardIQ handoffs)
7. **Extraction Schemas** (`#/transition/schemas` — full `DataPointSchema` builder & Argus Preset publisher)
8. **More ▾**: **Risk Monitoring** (`#/portfolio-monitoring`)

### Existing Workspace Quirks Resolved in Scope

1. Move `PortfolioRiskMonitoringTool` export into `frontend/src/features/transition/index.ts` alongside the seven specialist screens.
2. Route step 3 of *Climate transition review* in `frontend/src/lib/processes.ts` to `#/transition/plans` so `ProcessBar` no longer drops on the retired `#/transitionPlan` redirect.
3. Pass `activity` (feeds + `lastMonthlyRun`) into `cardView` and add `transition_barrier_derivation` (`arp.transition_barrier.RUN_TYPE`) to `transitionIntel.runTypes` next to `transition_barrier_refresh`. (The earlier draft also named a `transition_research` run type; no such run type exists, and research drafts in this spec are synchronous requests, not runs.)

---

## 2. Screen-by-Screen Specification

### Screen 1: Plan Analysis & Dedicated Company Transition Pages (`#/transition/plans` & `#/transition/company/<ref>`)

**Landing Matrix (`#/transition/plans`)**
- Portfolio/sector overview table with live stat tiles (*In-Scope Issuers*, *Avg Walk vs. Talk*, *Active Redline Breaches*, *Avg Preset Coverage*) and filters (Sector, Redline Breached, Talk-Heavy Gap, Search).
- Every issuer row exposes clickable dimension cells:
  - **Walk / Talk** (`Walk % · Talk %` segmented bar)
  - **Capex vs. Ratified Pathway** (actual % vs. live Screen 2 ratified benchmark & gap in pp)
  - **Redlines, Flags & Live Barriers** (redline status, consistency flag count, live Screen 2 barrier rating)
  - **Tech-Barrier Abatement Risk** (% of promised 2030 abatement resting on `L`/`M` tech barriers)
  - **Coverage** (percentage + 4-preset coverage rail: `64-Ind`, `Capex`, `Actions`, `KPIs`)
- **Direct Navigation**: Clicking a company name opens the **Company Transition Detail Page** (`#/transition/company/<ref>`); clicking any specific dimension cell opens that company page **directly on that dimension's tab**.

**Dedicated Company Transition Page (`#/transition/company/<ref>`)**
- Full-page, single-company deep dive with breadcrumb `← Back to Plan Analysis`, company switcher, and **5 Dimension Tabs**:
  1. **Walk / Talk**: Full breakdown across `target`, `governance`, `strategy`, `tracking` indicators showing company answers vs. expert guidelines and walk/talk balance.
  2. **Capex & Pathway**: Company RY / RY+1 low-carbon capex share and R&D tests compared side-by-side against the live ratified sector ACT/IEA pathway benchmark, plus delivery KPI trajectory bars.
  3. **Redlines, Flags & Barriers**: Each applicable sector redline check (`PASS` / `BREACHED`), every raised consistency flag with cited facts, internal carbon price vs. IEA WEO 2024 scenario price, and regional barrier exposure.
  4. **Actions × Tech Barriers**: Complete list of the company's decarbonisation levers/actions matched against regional technology & regulatory barrier ratings, with capex allocation & abatement-at-risk metrics.
  5. **Coverage & Extraction**: Preset-by-preset coverage status (`transition_plan_indicators`, `sch_transition_capex`, `sch_transition_plan_actions`, `sch_transition_delivery_kpis`), missing fields, and 1-click **"Extract Missing in Argus →"**.
- Toggleable **Side-Panel Doc/PDF Viewer** opens the exact company filing page directly beside the analysis whenever a cited figure is clicked.

---

### Screen 2: Policies, Barriers & Sector Pathways (`#/transition/pathways`)

Maintains the two-mode overview (**Regulatory & Transition Barriers** matrix and **Sector Pathways & Benchmarks** table), upgraded with **Full-Window Focus Workbenches + Integrated Doc/PDF Viewer**:

- **Full-Window Focus Mode (No Cramped Bottom Panels)**: Clicking any `(criterion, region)` cell in the Feasibility Matrix OR clicking any **Sector** in Sector Pathways transitions the entire viewport into a dedicated **Full-Window Research & Drafting Workbench** (`← Back to Feasibility Matrix` / `← Back to Sector Pathways`).
- **2-Column Full-Window Layout**:
  - **Main Column (~58%)**:
    1. **Research Agent & Authoritative Sources**: Search authoritative legal/methodology registries (`build_web_search_client`, EUR-Lex/ELI, IEA, IRENA, ACT, SBTi, GCCA, IMO, EUDR, SBTN) or attach local PDFs; rank candidates by `authority_score %`; approve trusted sources; run verbatim-grounded extraction (`extract_one_field`); invoke the dedicated **Barrier Research Agent** or **Pathway Research Agent** to draft a grounded `✎ Proposed` update.
    2. **Interactive Analyst Assessment / Benchmark Editor**: Analyst directly edits feasibility rating (`H`/`M`/`L`), confidence, evidence narrative, quantitative facts, rationale (for Barriers) OR capex %, R&D tests, redlines, delivery KPIs, scenario prices (for Sector Pathways). Saving marks the cell/pathway `✎ Proposed`; **Ratify** commits it to the live matrix/pathways and propagates immediately across Screens 1, 4, 5, and 6.
    3. **Audit History**: Immutable trail (`Bundled` → `Agent Draft` → `Analyst Proposal` → `Ratified`).
  - **Side Panel (~42% — Interactive Doc/PDF Viewer)**:
    - Stays pinned beside the research & drafting pane (collapsible on narrow screens).
    - Lets the analyst switch between any proposed/approved source document or uploaded PDF, step through pages (`Prev / Next`, page jump), view formatted excerpts/tables with highlighted cited passages (`cite-highlight`), search within the document, and click **"Extract Highlighted Passage"** straight into the assessment form.

---

### Screen 3: Plan Indicators & Rules (`#/transition/indicators`)

Dedicated workbench for configuring transition plan assessment indicators (starting with the **64 Colesanti Senni et al. Walk/Talk indicators** for Climate Transition, or theme-specific indicators for Nature/TNFD and custom projects):

- **Overview Table**: Filter by category (`target`, `governance`, `strategy`, `tracking`), classification (`walk` / `talk`), rule presence (`requires`, `numeric/series`), or status (`Bundled` / `✎ Proposed` / `Ratified` / `Custom`, see D20), plus **+ Add Indicator**.
- **Full-Window Indicator Workbench + Doc/PDF Viewer** (on clicking any indicator or **+ Add Indicator**):
  - **Indicator Definition Editor**: Identifier (e.g., `A_ambition_4`), category, `walk` vs. `talk` classification, data type (`boolean`, `percentage`, `number`, `currency_amount`, `enum`), question wording, and expert-centric extraction guideline.
  - **Additional Rules Editor**:
    - `RequiresRule`: Parent indicator prerequisite (e.g., `tp_a_ambition_4` requires `tp_a_ambition_3 == YES`).
    - `ThresholdRule` / `SeriesRule`: Quantitative verification against numeric helper fields (e.g., 3-year YoY emissions series check for `A_progress_67`).
    - `Cross-Check / Consistency Rule`: Links indicator answer to Capex/Redline facts.
  - **Dedicated Indicator Research Agent + Side Doc/PDF Viewer**: Searches authoritative transition-plan disclosure standards (TPT Disclosure Framework, GFANZ, ACT Core/Sector, CSRD ESRS E1, SBTi, TNFD LEAP) with live document inspection in the right panel to draft new indicator wording, guidelines, seed keywords, or validation rules (`✎ Proposed` → `Ratified`).
  - **Sync to Extraction Schemas**: Ratified indicator edits sync to Screen 7's Argus Preset Schema.

---

### Screen 4: Evidence & Action-Barrier Audit (`#/transition/evidence`)

Dedicated cross-audit screen connecting **Argus extracted data**, **Plan Indicators**, and **Sector Tech & Policy Barriers**:

- **Company & Sector Selector Bar** at top, with toggleable **Side-Panel Doc/PDF Viewer** (renders the company's Transition Plan / Annual Report page alongside sector barrier source documents).
- **Section A · Decarbonisation Actions / Levers vs. Sector Tech Barriers**:
  - Detailed table of every decarbonisation action/lever extracted from the company's transition plan (`sch_transition_plan_actions`), showing:
    - **Action / Lever & ACT Core Code** (e.g., *DRI-H2 blast furnace conversion · ACT B02*, *Brevik CCUS capture hub*, *ReFuelEU 6% SAF uplift*)
    - **Status & Timeframe** (`Completed` / `FID Approved` / `Commissioning` / `Pilot` / `Delayed` · target year)
    - **Operating Region** (`EU` / `US` / `CN`)
    - **Promised Abatement Share** (% of company's 2030 reduction target / MtCO₂e)
    - **Capex Allocated vs. Needed** (funding ratio & gap)
    - **Matched Sector Tech & Policy Barriers** (pulled live from Screen 2, explicitly separating **Tech Barrier** vs. **Regulatory Barrier** vs. **Demand Barrier** with `H`/`M`/`L` ratings)
    - **Tech-Barrier Feasibility Verdict**: Classifies each lever as **Credible / Executable** (`Tech H` + funded), **Tech-Barrier Dependent** (`Tech M` or `L`), or **Unfunded / Delayed**, and computes **% of Promised Abatement Dependent on `L`/`M` Tech Barriers**.
- **Section B · Plan Indicators vs. Argus Extracted Information**:
  - Row-by-row comparison of every active indicator against Argus's extracted answer (`YES` / `NO` / numeric value + unit), Review & Grounding status (`Approved`, `Auto-accepted`, `✎ Review Queue`, `Missing`), Rule Check result, and verbatim Evidence quote with clickable page link opening directly in the **Side-Panel Doc/PDF Viewer**.

---

### Screen 5: Bottom-Up Scorecard Builder (`#/transition/scorecard`)

Builds transparent company scores and letter ratings **bottom-up from individual indicators**:

1. **Layer 1 · Indicator-Level Scoring Rules** (organized inside Scorecard Groups):
   - **`yes_no` (`1 / 0`)**: e.g., `YES → 1.0`, `NO → 0.0` (`N/A` is missing data, handled by the indicator's Missing-Data Policy, D6)
   - **`scale` (Individual Threshold Scale using `< / <= / = / >= / >`)**: Multi-band numeric ladder (e.g., Low-Carbon Capex / Pathway Ratio: `>= 100% → 5`, `>= 80% → 4`, `>= 60% → 3`, `>= 40% → 2`, `>= 20% → 1`, `< 20% → 0`)
   - **`conditional` (`IF ... AND/OR ... THEN ... ELSE ...`)**: Stored as a structured, safe JSON AST (no arbitrary `eval`) combining indicator values, barriers, or funding
   - **`enum` (Category Scale)**: Maps discrete extracted enums (e.g., Action Status `Completed=1.0`, `FID Approved=0.8`, `Pilot=0.4`, `Delayed=0.1`)
   - Per-indicator **Weight** within its group + **Missing-Data Policy** (`Score 0`, `Re-weight group`, `Exclude`).
2. **Layer 2 · Groupings & Within-Group Normalisation**:
   - Named **Scorecard Groups** (e.g., *G1: Targets & Ambition*, *G2: Capex vs. Ratified Pathway*, *G3: Decarb Levers vs. Tech Barriers*, *G4: Delivery & Tracking*, *G5: Governance & Policy*).
   - Per-group **Within-Group Normalisation**: `Pct of Max Possible (0–100)` | `Peer Min-Max (0–100)` | `Raw Weighted Sum`.
   - Per-group **Group Weight (%)** toward composite score (validated to `100%`) + optional **Group Conditional Cap** (e.g., *IF `abatement_on_L_or_M_tech > 50%` THEN cap Group G3 at `45 / 100`*).
3. **Layer 3 · Company-Level Conditional Functions & Rating Scale**:
   - Post-aggregation conditional gates: redline rating cap, consistency flag penalty, walk-vs-talk divergence tag, low-coverage provisional qualifier.
   - **Configurable Rating Scale**: *Asset Manager 7-Band Letter Scale* (`AAA`, `AA`, `A`, `BBB`, `BB`, `B`, `CCC`), *House 5-Band Grade Scale* (`A+`, `A`, `B`, `C`, `D`), or custom editable bands.
4. **Live Bottom-Up Calculation Trace**:
   - Pick any company to inspect **every indicator's raw Argus value → rule output → within-group normalised score → group weighted contribution → conditional adjustments → final score & Letter Rating**, alongside the live universe rating distribution.

---

### Screen 6: Assessments & Rankings (`#/transition/assessments`)

Executes the ratified **Scorecard** across the selected universe/portfolio/sector:
- **Ranked Company Table**: Rank, Company, Composite Score, **Letter Rating**, Group Sub-scores (`G1..G5`), Tech-Barrier Abatement Exposure %, Triggered Conditional Rules, Coverage %, and Override status (`✎ Override Proposed` / `Ratified`).
- **Company Scorecard & Four-Eyes Override Modal**: Full indicator-by-indicator trace + propose/ratify manual rating override with mandatory rationale and evidence link.
- **Downstream Handoffs**:
  - **Publish Live Ratings → StewardIQ Workbench**: Feeds live ratified ratings into `backend/arp/stewardship/worklist.py` (taking precedence over simulated `transition_grade`, with `Live · Ratified` provenance; adds project columns for additional thematic projects).
  - **Push Selected Cohort → StewardIQ Programme**: Creates/appends a StewardIQ programme (`POST /api/stewardship/programmes` + `/members`) with engagement asks derived from specific failed indicators & tech-barrier gaps.
  - **Export CSV / Committee Pack**: Structured CSV export or handoff into `#/reporting`.

---

### Screen 7: Extraction Schemas — Argus Preset Schema Studio (`#/transition/schemas`)

Composes production-ready **`DataPointSchema`** definitions matching every field of `backend/arp/schemas/datapoints.py` so a specialist can hand a complete **Preset Schema** directly to Argus:

- **Schema Header Metadata**: `schema_id`, `name`, `description`, `version`, `release_flag` (Draft vs. Released), **Register as Argus Preset** toggle (surfaces directly in Argus Step 3 `GET /api/extraction/presets`).
- **Auto-Composed Building Blocks** (pulled from Screens 2, 3, and 5): Pathway Capex & R&D, Sector Redlines, Delivery KPIs, Plan Actions/Levers, Policy/Barrier Assumptions, Walk/Talk Indicators, and Scorecard-required inputs — plus **+ Add Custom Field**.
- **Full Per-Field Argus Specification Editor**:
  - Core: `field_id`, `name`, `description`, `data_type` (`number`, `currency_amount`, `percentage`, `boolean`, `enum`, `string`, `date`), `unit`, `allowed_values`, `required`
  - Retrieval & Document Routing: `extraction_instructions`, `seed_keywords`, `source_doc_types`, `document_routing.sections`, `document_routing.fallback`, `xbrl_tags`
  - Applicability Rules: `applicability_rules.sector_codes` (ISIC Rev.4 prefixes), `countries` (ISO-2), `regimes` (`CSRD`, `SEC`, `ISSB`)
  - Validation (`check_config`): `min_value`, `max_value`, `non_negative`, `part_of`, `sum_of`, `ratio_of`, `prior_change_max`, `cross_source_tolerance`
  - Governance & Logic: `auto_accept_min`, `high_risk`, `status` (`draft` / `released`), `effective_from`, `planned_field_id`, `rules` (`RequiresRule`, `ThresholdRule`, `SeriesRule`), and `derived_rule` (`all_of` / `any_of` / `min_true`)
- **Live Schema Validation & Argus Handover**: Validates all `DataPointSchema` Pydantic invariants live; **Save to Schema Registry** (`POST /api/extraction/schemas`), **Publish as Argus Preset**, or **Save & Launch Argus Extraction Flow** (`POST /api/argus/flows`).

---

## 3. Dedicated Research Agent Architecture & Safety Guarantees

All three research agents (**Barrier Research Agent**, **Pathway Research Agent**, **Indicator Research Agent**) share a single grounded pipeline built on existing ARP primitives (`arp/discovery/site_finder.py`, `arp/transition_barrier/refresh/eurlex.py`, `arp/transition_barrier/extraction.py`, `arp/themes/research.py`):

1. **No Unapproved Web Sources**: Drafting agents may only cite sources explicitly approved by the analyst (or already in the ratified registry / uploaded PDFs).
2. **Verbatim Quote Verification**: Every extracted number or legal threshold passes through `transition_barrier/extraction.py`'s quote-grounding check; ungrounded extractions are rejected or flagged.
3. **Propose, Never Apply**: No agent can mutate a ratified rating, benchmark, or indicator directly. Every draft lands in `proposed` status (`✎ Proposed`) until reviewed and ratified.
4. **Full Audit Trail**: Every cell, benchmark, and indicator tracks `origin` (`bundled` | `agent_draft` | `analyst_assessment`), `previous_value`, `approved_sources`, `rationale`, `proposed_by`, and `ratified_by`.

---

## 4. Backend Data Model & API Surface

### Core Persistence (`backend/arp/domains/transition/` — PostgreSQL + JSONB)

All tables are added in one Alembic migration under `backend/migrations` (slice 1) and declared in the
canonical ORM `arp/db/postgres_models.py`. Every table carries `project_id`.

1. `assessment_projects` (multi-theme project registry: `climate_transition`, `nature_tnfd`, custom themes)
2. `research_sessions` (source discovery candidates, approved sources, uploaded PDFs, verbatim-grounded extractions, and agent drafts for Barriers, Pathways, and Indicators)
3. `project_barrier_criteria` & `barrier_cell_assessments` (live feasibility matrix overlays & custom criteria)
4. `project_benchmarks` (live sector pathway, redline, KPI & scenario price overlays)
5. `project_indicators` (customized/extended Walk/Talk indicators + `RequiresRule` / numeric / consistency rules)
6. `scorecards` (versioned bottom-up scorecards: `indicator_rules_jsonb`, `groups_jsonb`, `conditional_functions_jsonb`, `rating_scale_jsonb`, `status` = `draft` | `ratified`)
7. `assessment_snapshots`, `assessment_issuer_scores`, `assessment_handoffs`
8. `custom_argus_presets` (published schemas; the preset provider hook of §4 reads this table)
9. `company_inputs` (analyst-entered indicator values, levers and company facts, D21)

### Key API Endpoints (`backend/arp/api/routers/transition_projects.py`)

`...` stands for `/api/transition-projects/{project_id}`. Reads need any signed-in user; `PUT`/`POST`
edits, uploads and drafts need role `analyst`; every `.../ratify` needs role `approver`
(`arp.core.auth.ROLE_RANK`) and returns 403 `Requires role 'approver' or higher` otherwise.

- **Projects & Plan Analysis**: `GET/POST /api/transition-projects`, `GET .../analysis`, `GET .../companies/{ref}/detail`
- **Research Agents & Doc Viewer**:
  - `POST .../research/sessions`, `POST .../research/sessions/{session_id}/sources/{source_id}/approve` (D29)
  - `POST .../research/search`, `POST .../research/upload`, `GET .../research/documents/{doc_id}` (PDF/document stream for side-panel viewer)
  - `POST .../research/extract`, `POST .../research/draft-barrier`, `POST .../research/draft-benchmark`, `POST .../research/draft-indicator`
- **Interactive Barriers, Pathways & Indicators**:
  - `GET .../barriers/matrix`, `POST .../barriers/criteria`, `PUT .../barriers/cells/{code}/{region}`, `POST .../barriers/cells/{code}/{region}/ratify`, `GET .../barriers/cells/{code}/{region}/history`
  - `GET .../pathways`, `PUT .../pathways/{sector}`, `POST .../pathways/{sector}/ratify`
  - `GET/POST/PUT .../indicators`, `POST .../indicators/{id}/ratify`
- **Evidence & Action-Barrier Audit**: `GET .../companies/{ref}/evidence-audit`
- **Analyst inputs**: `PUT .../companies/{ref}/inputs` (D21)
- **Bottom-Up Scorecard Engine**: `GET/POST .../scorecards`, `GET .../scorecards/{id}`, `POST .../scorecards/{id}/versions` (new draft version), `PUT .../scorecards/{id}/versions/{v}` (edit a draft), `POST .../scorecards/preview`, `POST .../scorecards/{id}/versions/{v}/ratify`
- **Assessments**: `POST/GET .../assessments`, `GET .../assessments/{assessment_id}`, `POST .../assessments/{assessment_id}/overrides`, `POST .../assessments/{assessment_id}/overrides/{override_id}/ratify`, `GET .../assessments/{assessment_id}/export.csv`
- **Handoffs & Argus Presets**: `POST .../assessments/{assessment_id}/handoff/stewardship-grades`, `POST .../assessments/{assessment_id}/handoff/stewardship-programme`, `GET .../handoffs/{handoff_id}`, `GET .../schemas/compose`, `POST .../schemas/publish-preset`

### Domain placement and `public.py` boundaries

All new backend code lives in the existing `transition` bounded context, not in a new top-level package:

| Module | Holds |
| --- | --- |
| `arp/domains/transition/projects.py` | project registry, lazy creation of `climate_transition` |
| `arp/domains/transition/overlays.py` | barrier cells, criteria, pathways, indicators: propose, ratify, history |
| `arp/domains/transition/research.py` | source search, uploads, grounded extraction, the three drafting agents |
| `arp/domains/transition/scorecard/` | rule evaluation, normalisation, gates, rating scales (pure functions, no I/O) |
| `arp/domains/transition/assessments.py` | assessment runs, overrides, CSV, evidence and action-barrier audit |
| `arp/domains/transition/handoffs.py` | StewardIQ grade feed and programme handoff, Argus preset publishing |
| `arp/domains/transition/public.py` | the only module other code imports (below) |

The router `arp/api/routers/transition_projects.py` imports only `arp.domains.transition.public` (and
`arp.core`, `arp.api` helpers). Domain modules may import the legacy transition packages
(`arp.transition_barrier`, `arp.transition_data`, `arp.transition_plan`, `arp.schemas`, `arp.presets`) as
the layer DAG allows, but never `arp.stewardship`, `arp.argus`, `arp.extraction` or `arp.rfp` directly:
those belong to other contexts and are reached only through their `public.py`.

New exports of `arp/domains/transition/public.py` (added to the existing list):
`create_project`, `list_projects`, `ScorecardDefinition`, `evaluate_scorecard`, `ratified_grades`
(`project_id -> {issuer_id: (grade_letter, scorecard_version)}`), `published_presets`
(`-> list[DataPointSchema]`).

### Dependencies on StewardIQ and Argus

Dependencies point one way: **transition → stewardiq.public** and **transition → argus.public**. Neither
StewardIQ nor Argus imports `arp.domains.transition`; that would form a domain cycle, which
`arch_guard.py --strict` rejects. Where data must flow back (the worklist reads live grades, the preset
list shows published schemas), the reading side asks a provider registered in `arp/platform/hooks.py`,
and `arp/runtime/container.py::wire()` registers transition's function there, the same way
`register_extraction_runner` works today.

| Need | Call | Status on `main` (`7ea6293`) |
| --- | --- | --- |
| Push a cohort into a programme | `stewardiq.public.ProgrammeLog` (create programme, add members) | exported today |
| Live grades in the worklist | new hook `register_transition_grade_provider(fn)` / `get_transition_grade_provider()`; `arp/stewardship/worklist.py` calls it when building rows | new in slice 3 |
| Validate a composed schema | `arp.schemas.datapoints.DataPointSchema` (shared schema package, not a domain) | exists |
| Save and release a schema | new `argus.public.save_schema(schema)` and `argus.public.release_schema(schema_id, version)`, thin re-exports of the schema registry used by `/api/extraction/schemas` | new in slice 3 |
| Show published presets | new hook `register_preset_provider(fn)`; `GET /api/extraction/presets` appends the provider's schemas after `PRESETS` | new in slice 3 |
| Launch an extraction flow | `POST /api/argus/flows` from the frontend; the backend does not call Argus flows | exists |

**StewardIQ slicing (`stewardiq-slicing-design`, PR #71).** PR #63 is not merged; StewardIQ moves into
`arp/domains/stewardiq/` in 13 slices. Programme membership stays in `ProgrammeLog` (its F06 row), so the
programme handoff (D15) is unchanged. StewardIQ slice 3 splits the stewardship router and moves code into
`arp/domains/stewardiq/`, so the worklist module this spec's slice 3 hooks may move. Therefore this spec's
slice 3 starts only after StewardIQ slice 3 is merged; it then adds the grade-provider call to the worklist
wherever that slice put it, and imports StewardIQ only through `arp.domains.stewardiq.public`
(`ProgrammeLog` must stay exported there). If a later StewardIQ slice renames either name, it keeps a
`public.py` export under the old name until this spec's slice 3 is merged. Slices 1, 2, 4 and 5 do not
depend on the StewardIQ slices.

---

## 5. Design System Compliance (`DESIGN.md`)

- **The One Signal Rule**: Signal amber (`#e0b25a`) marks *only* items awaiting a person (`✎ Proposed` agent drafts, unratified matrix/pathway/indicator edits, draft scorecards, and unratified analyst overrides).
- **Evidence Paper**: Quoted source passages render in `Source Serif 4` on `#f5f2ea` paper with highlighted cited spans (`--paper-mark`).
- **Provenance Is Not Status**: Live ratified ratings, agent drafts, analyst overrides, and simulated/sample figures are always distinctly marked; coverage % is never hidden.
- **Pixel Mark Language & Flat Cards**: Square status dots (`0px`), segmented 8px bars (2px gaps), flat `#0b0c0f` panels with 1px hairlines.

---


## 6. Decisions the builder follows

These close what the screens above leave open. Each is pinned by a row in `## Acceptance`.

- **D1 Projects.** `GET /api/transition-projects` creates, if it is missing, and always returns the project `project_id = "climate_transition"`, `theme = "climate_transition"`, with the 64 indicators of
  `arp/transition_plan/indicators.py` as `status = "bundled"`. Repeating the GET never creates a second one.
  The indicator id in every URL and body is the preset `field_id` (`tp_a_ambition_4`); the bundled
  `identifier` (`A_ambition_4`) is returned as a separate field. `theme` is one of `climate_transition`,
  `nature_tnfd`, `custom`; a project POSTed with `theme = "climate_transition"` gets the same bundled matrix, pathways and 64 indicators;
  a `nature_tnfd` or `custom` project starts with zero indicators (N4).
- **D2 Overlay status.** An overlay (barrier cell, criterion, pathway, indicator) is `bundled`, `proposed` or
  `ratified`. `PUT` creates or replaces the one open proposal; it never changes the live value. Ratify makes
  the proposal live. `GET .../barriers/matrix` returns, per cell, the live `rating` (ratified overlay, else
  bundled, where *bundled* means `current_scores()` of `arp/transition_barrier` at read time, i.e. the JSON
  plus any derivation runs) and `proposed` (the open proposal or `null`). Region path segments are the `Region` values of
  `arp/schemas/transition_barrier.py` (`European Union`, `United States`, `China`), URL-encoded.
- **D3 Barrier types.** Bundled `category` maps to the barrier type shown on Screens 1 and 4:
  `Technology` → Tech, `Regulation` → Regulatory, `Demand & Economics` → Demand.
- **D4 History.** Each overlay change appends one immutable entry with `origin` (`bundled` | `agent_draft` |
  `analyst_assessment` | `ratified`), `previous_value`, `value`, `approved_sources`, `rationale`, `by`, `at`.
  The bundled value is entry 0.
- **D5 Conditional rules** are a JSON AST: nodes `{"op": <op>, "args": [...]}` with `op` in `and`, `or`,
  `not`, `gt`, `gte`, `eq`, `lte`, `lt`, `if` (`args` = condition, then, else); leaves `{"ref": "<indicator_id>"}`
  or `{"const": <number|string|bool>}`. Any other key or op, or depth over 8, is rejected with 422.
- **D6 Missing data.** Per indicator: `score_0` scores it 0 and keeps it in the group's maximum; `reweight`
  drops it from the group's sum and maximum; `exclude` gives the company no score for that whole group, and
  the composite re-scales the remaining group weights to 100%. An indicator is missing when Argus has no
  accepted value or the value is `N/A`.
- **D7 Normalisation.** `pct_of_max` = weighted sum / weighted maximum × 100. `peer_min_max` =
  (x − min) / (max − min) × 100 over the companies in the same assessment run; if max = min every company
  gets 50.0. `raw_weighted_sum` is the weighted sum unscaled. Responses round scores with Python
  `round(x, 1)`; bands and caps compare unrounded values.
- **D8 Rating scales.** Defaults, lower bound inclusive:
  7-band `AAA ≥ 85`, `AA ≥ 70`, `A ≥ 55`, `BBB ≥ 40`, `BB ≥ 25`, `B ≥ 10`, `CCC` below;
  5-band `A+ ≥ 80`, `A ≥ 60`, `B ≥ 40`, `C ≥ 20`, `D` below. Every band carries a `stewardiq_grade` from the
  worklist's `A`–`F` (`arp/stewardship/worklist.py::GRADES`). Defaults: `AAA→A, AA→B, A→B, BBB→C, BB→D,
  B→E, CCC→F`; `A+→A, A→B, B→C, C→D, D→E`. A custom scale missing a `stewardiq_grade` on any band is 422.
- **D9 Group weights** must sum to exactly 100 (after rounding to 2 decimals) or the scorecard is 422 with
  detail `group weights sum to <n>, must be 100`.
- **D10 Versions.** A scorecard version is `draft` until ratified; a ratified version cannot change (409
  `scorecard version <v> is ratified`); saving a change to it creates version `v + 1` as `draft`.
  `POST .../assessments` takes an empty body `{}` and uses the highest ratified version of the project's
  most recently ratified scorecard and returns 409 `no ratified scorecard` if none.
- **D11 Ranking.** Composite descending, ties by company name ascending; `rank` is the 1-based position.
- **D12 Four-eyes** applies to rating overrides only: the ratifier must differ from the proposer, else 403
  `four-eyes: the proposer cannot ratify their own override`. Overlays and scorecards need role `approver`
  but may be ratified by their proposer (the owner works alone).
- **D13 Lever verdicts** (Screen 4): `unfunded_delayed` if status is `Delayed` or
  `capex_allocated / capex_needed < 1.0` (no `capex_needed` → not unfunded); else `tech_barrier_dependent` if
  the matched Tech barrier for the lever's region is `M` or `L`; else `credible` if it is `H`; else
  `no_barrier_match`. `abatement_on_l_or_m_tech_pct` = sum of `promised_abatement_share` of levers whose
  matched Tech barrier is `M` or `L`, divided by the sum over all levers, × 100, rounded to 1 decimal;
  `null` when the company has no levers.
- **D14 Live grades.** After `handoff/stewardship-grades`, the worklist row of each handed-off issuer shows
  `transition_grade.value` = the band's `stewardiq_grade`, `simulated = false` and a new field
  `provenance = "live_ratified"`. Issuers not handed off keep today's value and `simulated`, with
  `provenance = "observed"` (or `"simulated"` when `simulated` is true). A later handoff for the same issuer
  replaces the earlier one.
- **D15 Programme handoff.** Body `{"issuer_ids": [...], "programme_id": <id>}` or `{"issuer_ids": [...],
  "programme_name": <name>}`. It adds the issuers as `proposed` members through `ProgrammeLog` (the
  programme's own confirm step is unchanged). The handoff record stores the asks: one per indicator that
  scored 0 and one per lever with verdict `tech_barrier_dependent` or `unfunded_delayed` (N5).
- **D16 CSV.** Header: `rank,issuer_ref,company,composite_score,letter_rating`, then one column per group id
  in scorecard order, then `abatement_on_l_or_m_tech_pct,coverage_pct,override_status`. One row per
  company, in rank order.
- **D17 Published presets** keep their `schema_id`; publishing an id that is already a bundled preset
  (`PRESETS` in `arp/presets/registry.py`) is 409 `preset id <id> is bundled`.

- **D18 Company gates** (Layer 3), each on by default, applied after the composite in this order:
  (a) any sector redline `BREACHED` caps the letter at `BB` (7-band) or `C` (5-band); (b) each raised
  consistency flag subtracts 5 points from the composite, at most 20, floor 0; (c) |walk % − talk %| > 30
  adds tag `walk_talk_divergence`; (d) coverage below 50% sets `provisional: true`. A custom scale names its
  own cap band (`redline_cap_band`).
- **D19 Group cap** format: `{"when": <D5 AST>, "cap": <number>}`. In a scorecard AST, `ref` may name an
  indicator id or one of the computed fields `abatement_on_l_or_m_tech_pct`, `coverage_pct`.
- **D20 UI status labels.** `bundled` → Bundled; `proposed` → ✎ Proposed; `ratified` over a bundled entry →
  Ratified; `ratified` with no bundled entry (analyst-added) → Custom.
- **D21 Company inputs.** `PUT .../companies/{ref}/inputs` (role `analyst`) with
  `{"company": str, "sector": str, "region": "European Union"|"United States"|"China",
  "indicators": {<field_id>: value}, "levers": [{"name", "status", "region", "promised_abatement_share",
  "capex_allocated", "capex_needed", "criterion_code"?}], "redlines_breached": int, "consistency_flags": int,
  "walk_pct": num, "talk_pct": num, "coverage_pct": num}`. Analyst inputs take precedence over Argus
  accepted values per field and are recorded with `origin = "analyst_assessment"`. The project's companies
  are those with inputs or Argus values. Lever region: `EU`, `US`, `CN` in the UI map to the three `Region`
  values. A lever's matched Tech barrier is the live rating of its `criterion_code` in the lever's region;
  without a `criterion_code`, the lowest-rated `Technology` criterion of the company's sector in that region
  (`L` < `M` < `H`). `{ref}` is the StewardIQ `issuer_id`. Company inputs are live on save: they are not
  overlays and are not subject to propose/ratify (G1 covers overlays only).
- **D22 Preview wire format.** Request `{"scorecard": <definition>, "values": {<company_ref>: {<id>: value}}}`
  where `<definition>` = `{"groups": [{"id", "weight", "normalisation", "cap"?, "indicators": [{"id",
  "weight", "missing_policy", "rule"}]}], "rating_scale": "7_band"|"5_band"|{"bands": [...]}}` and `rule` is
  one of `{"type": "yes_no"}`, `{"type": "scale", "bands": [{"op", "value", "score"}]}`,
  `{"type": "enum", "map": {...}}`, `{"type": "conditional", "ast": <D5>}`; optional `"gates":
  {"redline_cap": bool, "flag_penalty": bool, "divergence_tag": bool, "provisional": bool}` (default all
  true). `values.<ref>` may also carry the D21 company fields (`redlines_breached`, `consistency_flags`,
  `walk_pct`, `talk_pct`, `coverage_pct`) and `abatement_on_l_or_m_tech_pct` under those names; any not
  given are read from the company's stored inputs and audit. Response
  `{"companies": {<ref>: {"groups": {<id>: {"score", "indicators": {<id>: {"output"}}}}, "composite",
  "letter_rating", "stewardiq_grade", "tags", "provisional"}}}`. Assessments return the same per-company
  object plus `rank`, `issuer_ref`, `company`, `override_status`.
- **D23 Request bodies.** Barrier cell `PUT`: `{"rating": "H"|"M"|"L", "confidence", "evidence",
  "rationale"}`. Pathway `PUT`: `{"low_carbon_capex_pct", "rd_tests", "redlines", "delivery_kpis",
  "scenario_prices"}` (all optional). Indicator `PUT`/`POST`: `{"category", "classification", "data_type",
  "question", "guideline", "rules": [RequiresRule|ThresholdRule|SeriesRule]}` using `arp/schemas/rules.py`.
  Criterion `POST`: `{"code", "sector", "category", "criterion", "pillar"}`; the matrix lists it in
  `criteria[]` as that object plus `status`. The pathway path segment is the sector name of
  `arp/transition_data/benchmarks.py` (e.g. `Power & Utilities`), URL-encoded; `low_carbon_capex_pct` is the
  pathway's `capex.value`. Draft endpoints: `{"session_id", "source_ids": [...], "target": {...}}`. Override `POST`:
  `{"issuer_ref", "letter_rating", "rationale", "evidence_url"}`.
- **D24 Published presets** in `GET /api/extraction/presets` appear as
  `{"preset_id": <schema_id>, "name", "field_count"}` after the bundled ones; `GET /presets/{id}` and
  `POST /presets/{id}/install` serve them through the same provider.
- **D25 Test sign-in.** Slice 1 changes `arp/api/auth.py::current_user` so that a request carrying a
  `Bearer` token is looked up in `users_file` even in `auth_mode = "dev"`; a request without one keeps
  today's loopback sign-in as `dev` (approver). In dev mode an unknown token, or a missing `users_file`,
  falls back to the loopback sign-in as before (no 401, no 500); in `local` mode both stay as today. `backend/scripts/e2e_stack.sh` starts the API with
  `ARP_USERS_FILE=config/users.e2e.json`, which maps tokens `t_analyst1`, `t_approver1`, `t_approver2` to
  users `analyst1` (`analyst`), `approver1`, `approver2` (`approver`). These test-only tokens are committed with
  `# gitleaks:allow` on each line. This is why slice 1 is `risk:high`
  on two counts (migration, auth).
- **D26 Live grades, more.** When the worklist's `transition_grade` is `null` and the issuer has no live
  grade, it stays `null`. Across projects, the most recent handoff wins. Slice 3 regenerates the OpenAPI
  file and the frontend API types for the new `provenance` field (`scripts/export_openapi.py`,
  `npm run gen:api`).
- **D27 Drafting agents' model call.** Slice 2 adds a Pydantic model named exactly `TransitionResearchDraft`
  = `{"values": {<field>: value}, "quotes": {<field>: "<verbatim quote>"}}`. Each of the three drafting
  agents makes exactly one model call with that output model. Per agent:
  barrier: `target` = `{"criterion_code", "region"}`, `values` keys = the D23 cell fields (`rating` in
  `H`/`M`/`L`, `confidence`, `evidence`, `rationale`); benchmark: `target` = `{"sector"}`, `values` keys = the
  D23 pathway fields; indicator: `target` = `{"field_id"}`, `values` keys = the D23 indicator fields. Every
  key in `values` needs a quote in `quotes`; a key without one counts as ungrounded. In tests the stand-in
  model (`arp/standins.py`) answers it: the test writes `model/TransitionResearchDraft.json` into
  `ARP_STANDINS_DIR` itself, in the stand-in format `{"output": {"values": {...}, "quotes": {...}}}` (or a
  list of such entries, answered in call order). Slice 2 commits no fixture for it.
- **D28 Grounding.** A quote is grounded when `arp.grounding.is_grounded(quote, source_text)` is true with
  `settings.grounding_fuzzy_threshold`, against the text of any approved source of the session. AC-38's
  stand-in quote shares no sentence with the source.
- **D29 Research sessions and sources.** `POST .../research/sessions` → 201 `{"session_id"}`.
  `POST .../research/sessions/{session_id}/sources/{source_id}/approve` (role `analyst`) → 200. A `source_id`
  is a search result's `source_id` or an upload's `doc_id`. Search: `POST .../research/search`
  `{"session_id", "query"}` → 200 `{"results": [{"source_id", "title", "url", "snippet", "authority_score"}]}`.
  Upload: `POST .../research/upload`, multipart, field `file`, optional form field `session_id` → 201
  `{"doc_id"}`. Source text is the extracted text for a PDF. A URL source's text is fetched once, on approve,
  through `arp/standins.py` `fetch_text` in tests (a `fetch.json` entry for the result's `url`); a fetch that
  returns nothing makes approve return 422 `source text unavailable: <source_id>`.
- **D30 Draft response.** 200 `{"value": {<grounded fields>}, "ungrounded": [<field>], "proposal": <overlay or
  null>}`. With at least one grounded field, `proposal` is the new `proposed` overlay with `origin`
  `agent_draft`; with none, `proposal` is `null` and nothing is stored. For draft-barrier, `proposal` is
  `null` unless `rating` is grounded; for the other agents any grounded field is enough. Ungrounded fields
  are left out of the stored overlay.

## 7. Slices

Slices 1 and 2 are `risk:high` (slice 1: migration and auth; slice 2: CI rule for the golden set); 3–6 are
`risk:normal`. Six pull requests, each with `Spec: transition-intel-workbench` and a `Rows:` line listing exactly its rows.

1. **Domain store, overlays, inputs and scorecard engine** (`risk:high`: Alembic migration and the D25
   auth change). Tables, project registry, overlay propose/ratify/history for criteria, cells, pathways and
   indicators, company inputs, scorecard store, versions and pure evaluator, `POST .../scorecards/preview`,
   the e2e users file. Rows: AC-1 to AC-36, AC-80 to AC-82, AC-90 to AC-94.
2. **Research agents and document stream** (`risk:high`). Search, upload, document stream, grounded
   extraction, the three drafting agents, the drafting golden set: CLI `arp transition-intel draft-golden --min-precision <x>`, cases as JSONL in
  `tests/golden/transition_intel/` (one line per case: target, approved source text, expected values), and a
  `.github/scripts/ci_changes.py` + workflow rule running it on PRs touching `arp/domains/transition/research.py`
  (so slice 2 touches `.github/**` and is `risk:high`). Rows: AC-37 to AC-45.
3. **Evidence audit, assessments and handoffs** (`risk:normal`; waits for StewardIQ slice 3, see §4).
   Evidence and action-barrier audit, assessments, overrides, CSV, both StewardIQ handoffs, the two platform
   hooks, the `argus.public` exports, schema compose and preset publishing, API contract regeneration.
   Rows: AC-46 to AC-63, AC-83, AC-84, AC-86 to AC-89.
4. **Workspace shell, Screens 1 and 2** (`risk:normal`). Rows: AC-64 to AC-71, AC-85.
5. **Screens 3 and 4** (`risk:normal`). Rows: AC-72 to AC-75.
6. **Screens 5, 6 and 7** (`risk:normal`). Rows: AC-76 to AC-79.

Order: slice 1 first. Slice 2 and slice 4 may start once 1 is merged; slice 3 once 2 and StewardIQ slice 3
(`stewardiq-slicing-design`) are merged; slice 5 once 3 is merged (Screen 4 reads the audit endpoint); slice 6 once 3 and 4 are merged.

### Left to the builder

Internal JSONB layout of fields that no row and no D-item names; the drafting agents' prompt wording;
layout within each screen beyond what the rows and `DESIGN.md` fix; which search registries are queried
first.

## Acceptance

Fixtures: the e2e stack (`backend/scripts/e2e_stack.sh up`) with its demo seed and `config/users.e2e.json`
(D25). "As analyst1" means `Authorization: Bearer t_analyst1`, likewise `approver1`, `approver2`; in the UI,
"signed in as analyst1" means `localStorage["arp.token"] = "t_analyst1"` before loading the page. Project
`climate_transition` (D1). Cell `PWR-T1` / `European Union` has bundled rating `H` and no derivation run.
Company state is set with `PUT .../companies/{ref}/inputs` (D21); a row's "company with …" means those
inputs. Preview rows send the D22 body.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Any database after `arp db upgrade` | `GET /api/transition-projects` twice | both responses contain exactly one project with `project_id` `climate_transition`, `theme` `climate_transition` | holdout |
| AC-2 | AC-1 done | `GET .../indicators` of `climate_transition` | 64 items, every `status` `bundled` | holdout |
| AC-90 | AC-1 done | `GET .../indicators` of `climate_transition` | the item with id `tp_a_ambition_4` has `identifier` `A_ambition_4` | holdout |
| AC-3 | As analyst1 | `POST /api/transition-projects` `{"name": "Nature pilot", "theme": "nature_tnfd"}` | 201 with a new `project_id` | holdout |
| AC-4 | AC-3 done | `GET .../indicators` of that project | `[]` | holdout |
| AC-5 | As analyst1 | `POST /api/transition-projects` with `theme` `water` | 422 | holdout |
| AC-94 | As analyst1 | `POST /api/transition-projects` `{"name": "CT2", "theme": "climate_transition"}`, then `GET .../indicators` of it | 64 items, every `status` `bundled` | holdout |
| AC-6 | As analyst1 | `PUT .../barriers/cells/PWR-T1/European%20Union` `{"rating": "L", "rationale": "x"}`, then `GET .../barriers/matrix` | that cell: `rating` `H`, `proposed.rating` `L` | holdout |
| AC-7 | AC-6 done, as analyst1 | `POST .../barriers/cells/PWR-T1/European%20Union/ratify` | 403 `Requires role 'approver' or higher` | holdout |
| AC-8 | AC-6 done, as approver1 | ratify the cell, then `GET .../barriers/matrix` | that cell: `rating` `L`, `proposed` `null` | holdout |
| AC-9 | AC-8 done | `GET .../barriers/cells/PWR-T1/European%20Union/history` | 3 entries, `origin` in order `bundled`, `analyst_assessment`, `ratified`; entry 2 has `previous_value.rating` `H`, `value.rating` `L` | holdout |
| AC-10 | AC-8 done in `climate_transition` | `GET /api/transition-barrier/matrix` (existing endpoint) | `cells["PWR-T1"]["European Union"].rating` is `H` | holdout |
| AC-11 | As analyst1 | `POST .../barriers/criteria` with a new Technology criterion `PWR-T9` for `Power & Utilities`, then `GET .../barriers/matrix` | `PWR-T9` is in `criteria` with `status` `proposed` | holdout |
| AC-12 | As analyst1 | `PUT .../pathways/Power%20%26%20Utilities` `{"low_carbon_capex_pct": 40}` | 200; in `GET .../pathways` that sector's `low_carbon_capex_pct` equals its value before the PUT, and `proposed.low_carbon_capex_pct` is `40` | holdout |
| AC-13 | AC-12 done, as analyst1 | ratify the pathway | 403 `Requires role 'approver' or higher` | holdout |
| AC-14 | AC-12 done, as approver1 | ratify, then `GET .../pathways` | `low_carbon_capex_pct` `40`, `status` `ratified` | holdout |
| AC-15 | As analyst1 | `PUT .../indicators/tp_a_ambition_4` with a `RequiresRule` on `tp_nonexistent` | 422, detail contains `tp_nonexistent` | holdout |
| AC-16 | A proposed indicator edit, as analyst1 | ratify it | 403 `Requires role 'approver' or higher` | holdout |
| AC-17 | Group G1, two `yes_no` indicators, weight 1 each, `pct_of_max` | preview with `YES`, `NO` | G1 `score` `50.0` | holdout |
| AC-18 | One `scale` indicator, bands `>=100→5, >=80→4, >=60→3, >=40→2, >=20→1, <20→0`, `pct_of_max` | preview with `85` | indicator `output` `4` | holdout |
| AC-19 | AC-18 setup | preview with `85` | group `score` `80.0` | holdout |
| AC-20 | One `enum` indicator `Completed=1.0, FID Approved=0.8, Pilot=0.4, Delayed=0.1`, `pct_of_max` | preview with `Delayed` | group `score` `10.0` | holdout |
| AC-21 | `conditional` rule `if(gt(ref a, 50), const 1, const 0)` | preview with `a` = `60`, and separately `a` = `40` | `output` `1` and `0` respectively | holdout |
| AC-22 | A `conditional` AST with a node key `"eval"` | `POST .../scorecards` | 422 | holdout |
| AC-23 | A `conditional` AST nested 9 deep | `POST .../scorecards` | 422 | holdout |
| AC-24 | Two indicators, weight 1, max 1 each; one scores 1.0, one missing; `score_0` | preview | group `score` `50.0` | holdout |
| AC-25 | AC-24 with `reweight` | preview | group `score` `100.0` | holdout |
| AC-26 | G1 (weight 60, score 80), G2 (weight 40) whose only indicator is missing with `exclude` | preview | G2 `score` `null`, `composite` `80.0` | holdout |
| AC-27 | Three companies, raw sums 2, 4, 6, `peer_min_max` | preview | group scores `0.0`, `50.0`, `100.0` | holdout |
| AC-28 | Three companies, equal raw sums, `peer_min_max` | preview | group score `50.0` for each | holdout |
| AC-29 | Group weights 60 and 35 | `POST .../scorecards` | 422 `group weights sum to 95, must be 100` | holdout |
| AC-30 | G3 cap `{"when": gt(ref abatement_on_l_or_m_tech_pct, 50), "cap": 45}`, G3 uncapped `70.0`, input `60` | preview | G3 `score` `45.0` | holdout |
| AC-31 | Default 7-band scale, no gates triggered | preview with composites `85.0`, `84.9`, `9.9` | `letter_rating` `AAA`, `AA`, `CCC` | holdout |
| AC-32 | Default 5-band scale, no gates triggered | preview with composites `80.0`, `19.9` | `letter_rating` `A+`, `D` | holdout |
| AC-33 | Custom scale with one band lacking `stewardiq_grade` | `POST .../scorecards` | 422 | holdout |
| AC-34 | 7-band, composite `90.0`, `redlines_breached` 1 | preview | `letter_rating` `BB` | holdout |
| AC-35 | Composite `60.0`, `consistency_flags` 5 | preview | `composite` `40.0` | holdout |
| AC-36 | `coverage_pct` 40 | preview | `provisional` `true` | holdout |
| AC-91 | `walk_pct` 20, `talk_pct` 60 | preview | `tags` contains `walk_talk_divergence` | holdout |
| AC-37 | Research session with approved sources `S1` only, as analyst1 | `POST .../research/draft-barrier` with `source_ids` `["S2"]` | 422 `source not approved: S2` | holdout |
| AC-38 | Stand-in model returns a quote that is not in the approved document | draft-barrier | 200; the field is listed under `ungrounded` and absent from `value` | unit |
| AC-39 | Draft-barrier for `PWR-T1`/EU succeeds | `GET .../barriers/matrix` | cell `rating` unchanged; `proposed.origin` `agent_draft` | holdout |
| AC-40 | Draft-benchmark for `Power & Utilities` succeeds | `GET .../pathways` | live values unchanged; `proposed.origin` `agent_draft` | holdout |
| AC-41 | Draft-indicator for `tp_a_ambition_4` succeeds | `GET .../indicators` | live item unchanged; `proposed.origin` `agent_draft` | holdout |
| AC-42 | A PDF uploaded via `POST .../research/upload` | `GET .../research/documents/{doc_id}` | 200, `content-type: application/pdf`, body bytes equal the upload | holdout |
| AC-43 | No such document | `GET .../research/documents/doc_missing` | 404 | holdout |
| AC-44 | A `.txt` file | `POST .../research/upload` | 415 | holdout |
| AC-45 | Drafting golden cases in `tests/golden/transition_intel/` | `arp transition-intel draft-golden --min-precision 0.9` | exits 0 | golden |
| AC-46 | `PWR-T2` ratified `L` in `China`; a `Power & Utilities` company with funded levers 40% (`criterion_code` `PWR-T1`, `European Union`, bundled `H`), 35% (`PWR-T2`, `United States`, bundled `M`), 25% (`PWR-T2`, `China`, `L`) | `GET .../companies/{ref}/evidence-audit` | `abatement_on_l_or_m_tech_pct` `60.0` | holdout |
| AC-47 | AC-46 company | evidence-audit | verdicts in lever order `credible`, `tech_barrier_dependent`, `tech_barrier_dependent` | holdout |
| AC-48 | Lever with Tech `H`, `capex_allocated` 80, `capex_needed` 100 | evidence-audit | verdict `unfunded_delayed` | holdout |
| AC-49 | Lever with status `Delayed`, Tech `M` | evidence-audit | verdict `unfunded_delayed` | holdout |
| AC-50 | Company with no levers | evidence-audit | `abatement_on_l_or_m_tech_pct` `null` | holdout |
| AC-51 | No ratified scorecard in the project | `POST .../assessments` | 409 `no ratified scorecard` | holdout |
| AC-52 | Scorecard version 1 ratified, as analyst1 | `PUT .../scorecards/{id}/versions/1` | 409 `scorecard version 1 is ratified` | holdout |
| AC-53 | AC-52 setup | `POST .../scorecards/{id}/versions`, then `GET .../scorecards/{id}` | versions `1` `ratified` and `2` `draft` | holdout |
| AC-54 | Draft scorecard version, as analyst1 | `POST .../scorecards/{id}/versions/1/ratify` | 403 `Requires role 'approver' or higher` | holdout |
| AC-55 | Ratified scorecard; companies "Beta AG" and "Alpha SA" at `70.0`, "Gamma" at `90.0` | `POST .../assessments` | `rank` Gamma 1, Alpha SA 2, Beta AG 3 | holdout |
| AC-56 | Override proposed by approver1 | approver1 ratifies it | 403 `four-eyes: the proposer cannot ratify their own override` | holdout |
| AC-57 | Override to `BBB` proposed by analyst1 | approver2 ratifies, then `GET .../assessments/{id}` | the company's `letter_rating` `BBB` | holdout |
| AC-58 | AC-57 done | `GET .../assessments/{id}` | the company's `override_status` `ratified` | holdout |
| AC-59 | Assessment with groups G1, G2 | `GET .../assessments/{id}/export.csv` | line 1 exactly `rank,issuer_ref,company,composite_score,letter_rating,G1,G2,abatement_on_l_or_m_tech_pct,coverage_pct,override_status`; then one line per company in rank order | holdout |
| AC-60 | The first issuer of `GET /api/stewardship/worklist` (demo seed), given inputs and rated `AA` (7-band) in a ratified assessment | `POST .../handoff/stewardship-grades`, then `GET /api/stewardship/worklist` | its `transition_grade`: `value` `B`, `simulated` `false`, `provenance` `live_ratified` | holdout |
| AC-61 | 3 worklist issuers, `programme_name` `Transition laggards` | `POST .../handoff/stewardship-programme`, then `GET /api/stewardship/programmes/{id}` | name `Transition laggards`, exactly those 3 members, each `status` `proposed` | holdout |
| AC-62 | AC-61 done; one member had 2 indicators scoring 0 and 1 `unfunded_delayed` lever | `GET .../handoffs/{handoff_id}` | that member has exactly 3 asks | holdout |
| AC-63 | Indicator `tp_custom_1` (boolean) added and ratified | `GET .../schemas/compose` | the schema has a field with `field_id` `tp_custom_1` | holdout |
| AC-64 | Transition Intel workspace open | look at the workspace row | tabs in order: Plan Analysis, Policies & Pathways, Plan Indicators, Evidence & Action-Barriers, Scorecard, Assessments & Rankings, Extraction Schemas, then `More ▾` | evaluator |
| AC-65 | Transition Intel workspace open | open `More ▾` | it holds Risk Monitoring, linking `#/portfolio-monitoring` | evaluator |
| AC-66 | Climate transition review process bar | click step 3 | URL `#/transition/plans`, Plan Analysis renders | evaluator |
| AC-67 | Plan Analysis with an issuer that has inputs | click its Capex vs. Ratified Pathway cell | URL `#/transition/company/<ref>?tab=capex`, Capex & Pathway tab active (tab keys: `walk-talk`, `capex`, `redlines`, `actions`, `coverage`) | evaluator |
| AC-68 | Policies & Pathways, cell `PWR-T1`/European Union, signed in as analyst1 | open the cell, set `L`, save | the cell shows an amber `✎ Proposed` mark and still `H` | evaluator |
| AC-69 | AC-68 done, signed in as approver1 | ratify the cell | the matrix cell shows `L` | evaluator |
| AC-70 | AC-69 done; the AC-46 company | open its company page, Redlines tab | the EU barrier rating for `PWR-T1` shows `L` | evaluator |
| AC-71 | Workbench of a cell with an approved PDF source | click a cited figure | the side viewer opens on the cited page with the passage highlighted | evaluator |
| AC-72 | Plan Indicators, as analyst1 | add `tp_custom_1` (boolean, walk), save | the overview lists it as `✎ Proposed` | evaluator |
| AC-73 | AC-72 ratified by approver1 | look at the overview | `tp_custom_1` shows `Custom` | evaluator |
| AC-74 | Evidence screen for the AC-46 company | open Section A | three verdict labels and `60.0%` dependent on L/M tech barriers | evaluator |
| AC-75 | Evidence screen, Section B, a row with a quote | click its page link | the side viewer opens on that page | evaluator |
| AC-76 | Scorecard Builder, the AC-55 company Gamma | open the calculation trace | the final letter shown equals Gamma's `letter_rating` from `POST .../scorecards/preview` | evaluator |
| AC-77 | Assessments & Rankings with a ratified run | click Publish Live Ratings → StewardIQ, then open the StewardIQ worklist | those issuers' grade carries the mark `Live · Ratified` | evaluator |
| AC-78 | Extraction Schemas, a field with `derived_rule` on a number field | look at the editor | inline error `derived_rule needs a boolean field`; Publish is disabled | evaluator |
| AC-79 | Extraction Schemas, valid schema | click Save & Launch Argus Extraction Flow | Argus opens on a new flow using that `schema_id` | evaluator |
| AC-80 | Must not change: bundled data | slice 1 merged | `arp transition-barrier golden` exits 0, and no file under `arp/transition_barrier/data`, `arp/transition_data`, `arp/transition_plan/data` changed | unit |
| AC-81 | Must not change: layering | every slice | `.github/scripts/arch_guard.py --strict` exits 0 with the empty allowlist | unit |
| AC-82 | Must not change: dev sign-in | `auth_mode` `dev`, loopback request without `Authorization` | `GET /api/me` returns `user_id` `dev`, `role` `approver` | holdout |
| AC-83 | Must not change: issuer never handed off | `GET /api/stewardship/worklist` | its `transition_grade` `value` and `simulated` equal the pre-slice-3 values; `provenance` `observed` or `simulated` (or the grade is `null` as before) | holdout |
| AC-84 | Must not change: bundled presets | `GET /api/extraction/presets` | lists `sch_green_lowcarbon`, `sch_eu_taxonomy`, `transition_plan_indicators`, `sch_transition_capex`, `sch_transition_plan_actions`, `sch_transition_delivery_kpis` first, in `PRESETS` order | holdout |
| AC-85 | Must not change: Risk Monitoring | open `#/portfolio-monitoring` | Holdings Intake and Monitoring & Alerts sub-tabs render as before | evaluator |
| AC-86 | A composed schema with `derived_rule` on a `number` field | `POST .../schemas/publish-preset` | 422, detail contains `derived_rule needs a boolean field` | holdout |
| AC-87 | Valid composed schema `sch_ti_custom_1` published | `GET /api/extraction/presets` | contains `{"preset_id": "sch_ti_custom_1", ...}` | holdout |
| AC-88 | AC-87 done | `GET /api/extraction/presets/sch_ti_custom_1` | equals the published schema | holdout |
| AC-89 | Publishing with `schema_id` `sch_green_lowcarbon` | `POST .../schemas/publish-preset` | 409 `preset id sch_green_lowcarbon is bundled` | holdout |
| AC-92 | Must not change: dev mode, loopback, `Authorization: Bearer t_unknown` | `GET /api/me` | 200, `user_id` `dev`, `role` `approver` | holdout |
| AC-93 | Must not change: dev mode, `users_file` points to a missing file, loopback without a token | `GET /api/me` | 200, `user_id` `dev` | unit |

Must not change: AC-10, AC-80 to AC-85, AC-92, AC-93.
