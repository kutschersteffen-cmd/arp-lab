# Presentation Agent: conversational house-deck authoring on the Agent screen

Slug: presentation-agent

Risk: this spec PR is `risk:low`. The build is size L, delivered as 5 slices (see the Slices section); each slice names its own risk label.

Status: **approved by the owner on 28 Nov 2026** (button in the spec session, head 2db43ce; rev 2, decisions D1 to D11 as recommended).

Source: `/grill-me` session (28 Nov 2026). The owner asked for an in-app Presentation Agent built exclusively on top of
ARP's house-deck presentation architecture (`backend/arp/reporting/`). Builds on approved specs
`2026-11-21-agent-panel-code-mode` (the Agent screen, stage, inbox, and Plan/Explore lanes), `2026-11-22-agent-board`
(the Board tab and shared Vega/Mermaid drawing rules), and `2026-11-15-deck-design-system-design` /
`2026-11-18-house-deck-*` (typed `Visual` component slides, Vega-Lite charts, Mermaid flowcharts, and image slides).

Related: PR #61, now split into #67 (`docs/AGENTIC_ARCHITECTURE.md`), #68 (semantic layer spec) and #70 (sandbox spec),
none merged yet. #67 names a `VisualStoryliner` specialist ("house-deck storylines, Vega-Lite charts, Mermaid diagrams,
and Agent Board blocks; read thread/run/artifact data only; write authority: draft deck / Board block versions"). This
spec is that specialist's first version and keeps its limits: read only, no sandbox, writes only the report it owns.
Binding deck numbers to an immutable `artifact_id` (#67, principle 1) needs #68's semantic layer and is a non-goal here
(NG6); until then the grounding source is `request.datasets` + `request.qualitative_notes`, checked by `lint_deck` and
`check_figures` as today.

Coordination with the #67/#68/#70 specs (no hard dependency either way):
- D3's read tools `portfolio_exposure`, `transition_plan`, `smart_search` are today's capabilities. Once #68 slice 4
  retires them from the catalog, gathering reads through #68's primitives (`aggregate_holdings`, `query_facts`,
  `query_operations`) instead; row AC-4b then names those ids. Whichever lands second makes that switch.
- D8 and #68 slice 6 both change `report_render` in `capabilities.py` / `plan_steps.py`; the PR that merges second rebases.
- #70 slice 3 `agent_artifacts` may later become another **Turn into a deck…** source; not part of this spec.

## Decisions for the owner

Approving this spec accepts D1 to D11 as recommended. Each decision maps to acceptance rows below.

| # | Decision | Recommended | If not |
|---|---|---|---|
| D1 | **Home on the existing Agent screen.** A new `Present` composer mode on [`Agent.tsx`](../../../frontend/src/pages/Agent.tsx) (today `Mode = "Ask" \| "Plan" \| "Explore"` in `frontend/src/lib/agent.ts`, plus Refine threads), showing the storyline and live house deck on the right-hand stage. | Yes (AC-1, AC-2, AC-22) | A separate top-level page, splitting history and inbox across two screens. |
| D2 | **`ReportingService` is the only rendering core.** Every Present thread is one `house_deck` report in `ReportingStore` and runs `create_and_plan` → `STORYLINE_READY` → `approve_storyline` → `render_from_plan`, so `ReportBuilder.tsx`, `output.pdf`, `output.pptx` and `rerun` keep working on it. The only core change is two optional keyword arguments on `create_and_plan` (slice 1). | Yes (AC-3, AC-12) | A free-form loop writing `Deck` JSON slide by slide, duplicating `fill_slide`, `fit`, `layout_flows` and `visual_qa`. |
| D3 | **Grounded data only; no heavy runs.** Sources are completed runs (`run_refs`), uploaded datasets and images, a source thread (`Ask` answer, accepted `Exploration` result, `Plan` step outputs, that thread's `AgentBoard` blocks), and at most 4 read-only capability calls (`portfolio_exposure`, `transition_plan`, `smart_search`). A Present thread never starts a run of any other capability. | Yes (AC-4, AC-4b, AC-4c, AC-5) | Let the agent start extraction or universe runs mid-chat, with hidden spend and long waits. |
| D4 | **Mandatory storyline gate.** Creation stops at `storyline_ready` with an inbox item `Review storyline`; only the person's **Approve & Build** (the existing `POST /api/reports/{id}/storyline/approve`) builds slides. | Yes (AC-7, AC-8, AC-8b) | Build right after the brief; wastes slide-fill and QA tokens whenever the angle is off. |
| D5 | **Visual-aware deck ops.** `backend/arp/refine/deck_ops.py` learns ops on modern `SlideContent.visual` slides (all 10 `Visual` types) next to its legacy `layout`/`variant`/`slots` ops. Present and the existing Refine deck threads share them. | Yes (AC-13 to AC-15b, AC-18, AC-28 to AC-28c) | Keep `deck_ops.py` legacy-only, so no deck built by `build_house_deck` can be edited by chat. |
| D6 | **Flag, don't block, unbacked numbers.** Schema, Mermaid and chart errors reject an op (`not_changed`); a number not in the report's data is accepted but listed in `check_figures` and as a `number_not_in_source` lint finding. | Yes (AC-16, AC-17) | Reject every edit with a derived figure (blocks "show the combined 2-year delta"). |
| D7 | **Undo per turn, explicit re-render.** Every mutating turn stores `before`/`after` in `refine_turns` (existing table, one running turn per document via `uq_refine_turns_running`); a deck edit refreshes the HTML preview at once and sets `deck_edited_since_render`; PDF/PPTX/PNGs are rebuilt only by the existing `POST /api/reports/{id}/render`. | Yes (AC-10, AC-10b, AC-11, AC-19, AC-19b) | Re-run Chromium PDF + PPTX + PNG on every wording tweak (10 to 20 s per edit). |
| D8 | **Plan's `report_render` step hands off to Present.** `ReportRender` in `capabilities.py` gains optional `title`, `goal`, `qualitative_notes`, `profile`, `purpose`, `detail`, `theme`; `plan_steps.py` passes them on and marks the report as a Present thread; answered `Ask`, accepted `Exploration` and completed `Plan` threads get **Turn into a deck…**. | Yes (AC-20, AC-20b, AC-21) | Keep `report_render` hardcoded to `"Research plan report"` with empty notes. |
| D9 | **Code placement: `backend/arp/agent/presentation/`.** The only new backend code is a sub-package of the existing `arp.agent` package (source gathering + the create route's service), as in the architecture doc (#67, §2a); no new top-level package. It may import `arp.reporting`, `arp.agent_board`, `arp.orchestration`, `arp.schemas`, `arp.storage`, `arp.db`, `arp.core`; only `arp.api` and `arp.cli` import it. `arch_guard` groups it with `arp.agent`, and `arp.agent_board.store` imports `arp.agent.models` today (a re-export of `arp.db.agent_models.AgentExploration`), so slice 1 first points those two imports at `arp.db.agent_models`; otherwise reading Board blocks would be an `arp.agent` ↔ `arp.agent_board` package cycle. | Yes (AC-26) | A top-level `arp/agent_presentation/` (another unowned legacy package), or a sixth bounded context in `arp/domains/` (changes `DOMAINS`, an architecture decision of its own). |
| D10 | **No new tables.** Storyline turns are a third Refine kind (`refine_turns.kind = "storyline"`, `doc_id = report_id`, next to `rfp` and `deck`), using the existing `/api/refine/{kind}/{doc_id}/turns` and `/undo` routes, lock, reaper and undo. Provenance is a new optional `ReportManifest.presentation` field (JSON, no migration). | Yes (AC-9, AC-10, AC-11, AC-24, AC-27) | Two new tables `agent_presentations` + `agent_presentation_turns` with an Alembic migration: duplicates `refine/turns.py` and makes slice 1 `risk:high`. |
| D11 | **Only accepted explorations seed a deck.** `source.kind = "exploration"` needs `accepted_at` set; otherwise 422. No "import as exploratory" path. | Yes (AC-6) | Allow unaccepted explorations with an `exploratory` label in `source_line`; needs a confirmation step and a label rule per visual type. |

## Why

ARP already has a deterministic house-deck engine (`backend/arp/reporting/`): 10 typed `Visual` primitives, Vega-Lite
charts, Mermaid + ELKjs flowcharts, image slides, `.pptx` template frames, light/dark themes, writing and grounding lint,
a fit ladder, visual QA, and PDF/PPTX export.

Three gaps stop a person from **building a presentation with an agent inside ARP**:

1. **Creation is form-only.** A house deck needs `ReportBuilder.tsx` (upload datasets, paste notes, pick run IDs). No
   agent helps scope the deck, pull ARP data and draft the storyline.
2. **Refine chat only edits legacy slides.** `refine/agent.py` + `deck_ops.py` work on a built deck only (`NO_DECK`
   otherwise) and only on `layout`/`variant`/`slots`; they cannot edit `SlideContent.visual`, add slides or change theme.
3. **Plan mode's `report_render` is a stub.** `plan_steps.py` hardcodes `title="Research plan report"` and
   `qualitative_notes=""`.

## What exists today (checked on `main` `7ea6293`)

| Piece | Where | Used by this spec |
|---|---|---|
| House-deck schemas (`ReportRequest`, `DeckSettings`, `LayoutInstructions.theme`, `Storyline`, `StorylineSlide`, `Deck`, `SlideContent.visual`, `Finding` with 0-based `slide` and `stage ∈ data, lint, fit, qa`, `ReportManifest.deck_edited_since_render`) | `backend/arp/schemas/reporting.py`, `schemas/visuals.py` | Reused; one new optional manifest field (D10) |
| Pipeline (`create_and_plan`, `approve_storyline`, `render_from_plan`, `build_house_deck`, `render_house_outputs`, `low_resolution`), lint `RULES` (incl. `exclamation`, `number_not_in_source`) | `backend/arp/reporting/service.py`, `house_pipeline.py`, `storyline.py`, `lint.py`, `design_checks.py`, `flow_layout.py` | Core (D2) |
| Report routes: `POST /api/reports`, `GET/PUT …/storyline`, `POST …/storyline/approve`, `GET …/deck`, `GET …/deck/html`, `GET …/findings`, `POST …/render`, `GET …/download?file=`, `POST /api/reports/datasets/upload`, `POST /api/reports/images` | `backend/arp/api/routers/reporting.py` | Reused as they are |
| Refine turns: `refine_turns` table (`kind`, `doc_id`, `before`, `after`, `result`, `undone_at`, index `uq_refine_turns_running`), `start_turn`/`reap_stale_turns`/`undo_last`, `RefineOp`/`RefineOps`, routes `POST /api/refine/{kind}/{doc_id}/turns` (202, 409 `"A change is already running on this document."`), `GET /api/refine/turns/{turn_id}`, `POST /api/refine/{kind}/{doc_id}/undo`, `GET /api/refine/threads`, `GET /api/refine/documents`; `KINDS = ("rfp", "deck")`; `RefineNotChanged(id, reason)` | `backend/arp/db/models.py`, `refine/turns.py`, `refine/undo.py`, `refine/agent.py`, `refine/deck_ops.py`, `api/routers/refine.py` | New kind `storyline` (D10); Visual ops (D5) |
| Agent inbox `GET /api/agent/inbox` (`InboxRow.kind ∈ plan_approval, step_review, exploration`) | `backend/arp/api/routers/agent.py` | New kind `storyline_review` |
| Read capabilities `portfolio_exposure`, `transition_plan`, `smart_search` and `call_capability`; `ReportRender(source_ids, template_id)`; `_report_step` | `backend/arp/orchestration/capabilities.py`, `agent/sandbox.py`, `orchestration/plan_steps.py` | Gathering (D3), enrichment (D8) |
| Explorations (`agent_explorations.id` UUID, `accepted_at`), asks, Board blocks (`agent_board_blocks.thread_kind ∈ plan, exploration`, `kind ∈ note, table, chart, flow`, `source` JSONB) | `backend/arp/db/agent_models.py`, `orchestration/ask_store.py`, `agent_board/store.py` | Seed sources (D3, D11) |
| Roles `viewer < analyst < approver` | `backend/arp/core/auth.py` (`ROLE_RANK`) | Auth of the new routes |
| Test stand-ins: with `ARP_STANDINS_DIR` set, a model call whose output model is `X` is answered from `model/X.json` and logged to `calls.jsonl` | `backend/arp/standins.py` | Makes the model-driven rows deterministic |

## Goals

- G1. One `Present` lane on `Agent.tsx` covers brief → sources → storyline revision → approval → build → slide edits → export.
- G2. No second rendering engine: every Present deck is a standard `house_deck` report (D2).
- G3. Every figure the agent brings in lands in `request.datasets` or `request.qualitative_notes` with its source named, so `lint_deck` and `check_figures` check the whole deck.
- G4. Chat edits work on the 10 `Visual` types, plus slide add/move/delete and theme.
- G5. One running turn per document, undo for every storyline and deck turn, instant HTML preview, explicit re-render.
- G6. Handoff from `Ask`, accepted `Exploration`, `Plan` and their Board blocks into `Present`.

## Non-goals

- NG1. Drag-and-drop canvas editing of slide coordinates.
- NG2. Multi-user concurrent editing or slide comments.
- NG3. Starting any capability run other than the three reads from a Present turn (D3).
- NG4. Google Slides or Keynote export.
- NG5. Replacing `ReportBuilder.tsx`; it keeps working and opens Present reports.
- NG6. `artifact_id` binding of deck numbers (#67/#68); per-stage build progress (the build stays the existing synchronous `approve` call).

## Anti-goals

- A1. A number not found in the report's data is never accepted silently: it is listed in `check_figures` and `findings.json` (AC-17).
- A2. A turn never overwrites `storyline.json` or `deck.json` without its `before` stored for undo (AC-10, AC-10b, AC-28).
- A3. An unaccepted exploration never becomes deck data (AC-6).
- A4. A brief never reaches `build_house_deck` without the approve call (AC-7).

## Design

### Flow

```mermaid
flowchart LR
    UI["Agent.tsx Present mode + stage"] -->|POST /api/agent/presentations| P["agent.presentation (gather + create)"]
    P --> SVC["ReportingService.create_and_plan (house_deck)"]
    UI -->|POST /api/refine/storyline/ID/turns| R["refine (kind storyline / deck)"]
    UI -->|POST /api/reports/ID/storyline/approve| SVC
    UI -->|POST /api/refine/deck/ID/turns| R
    UI -->|POST /api/reports/ID/render| SVC
    R --> STORE["ReportingStore reports/ID/"]
    SVC --> STORE
```

### Slice 1: provenance, create route, gathering

- `ReportManifest.presentation: PresentationOrigin | None = None`, with
  `PresentationOrigin(created_by: str, source_kind: Literal["brief", "ask", "exploration", "plan"], source_id: str | None)`.
  `None` on every report not made by this spec, so `ReportBuilder.tsx` reports are unchanged.
- `ReportingService.create_and_plan(request, llm, *, report_id: str | None = None, presentation: PresentationOrigin | None = None)`:
  the two new keyword arguments only seed the `ReportManifest` it builds (same id; `presentation` kept on every later
  save). Callers that pass neither behave exactly as today.
- `POST /api/agent/presentations` (new router `backend/arp/api/routers/presentations.py`, same auth and CSRF as
  `/api/refine`: role `analyst` or higher; a `viewer` gets 403 `"Viewers cannot change documents."`). Body `PresentationIn`:
  `prompt: str` (1 to 4000 characters), optional `profile`, `purpose`, `detail`, `max_slides` (the `DeckSettings`
  literals and bounds), `theme` (`light`/`dark`), `template_id`, `run_refs: list[RunRef]`, `datasets: list[QuantitativeDataset]`
  (inline, as `POST /api/reports/datasets/upload` returns them and `POST /api/reports` takes them), `images: list[ReportImageIn]`
  (staged via `POST /api/reports/images`, as in `ReportRequest.images`),
  `source: {kind: "ask" | "exploration" | "plan", id: str} | None`.
  Source checks run before anything is stored. `ask`: `id` is an ask thread id; a thread with no answered ask counts as not found.
  `exploration`: `id` is an `agent_explorations.id` (UUID); a non-UUID or unknown id counts as not found. `plan`: a plan id.
  Not found → 404 `"Source thread not found"`; exploration with `accepted_at` null → 422
  `"Only an accepted exploration can seed a deck"`.
  Response 202 `{"report_id": "<id>"}`. Before answering, the route saves a manifest with that id, `title`, `output_format: house_deck`,
  `status: "pending"` and `presentation` set (`created_by` = the caller's `user_id`); gathering, then `create_and_plan(request, llm, report_id=<id>, presentation=…)`, run in the
  background via `schedule_llm_run` (its `create_fn` makes one RunStore run of type `presentation`, as Refine makes a `refine`
  run) and end in `storyline_ready`, or `failed` with `error` set.
- Gathering (`backend/arp/agent/presentation/gather.py`) builds the `ReportRequest`. Every dataset it adds has
  `dataset_id` and `name` both set to the id named below:
  `title` = the prompt's first line cut to 80 characters; `goal` = the prompt; `layout.output_format = house_deck`;
  `layout.theme` and `deck` from the body; `run_refs` from the body (loaded by `create_and_plan` as today); then, in this order:
  - `ask` source: the newest answered ask's answer text, appended to `qualitative_notes` under the line `Source: ask <thread id>`.
  - `exploration` source: a result with a `rows` list of 1 or more dicts becomes dataset `exploration_<id>` with those
    rows; any other result is appended as JSON text under `Source: exploration <id>`.
  - `plan` source: each step's `result_ref` of the form `run:<id>` becomes a `RunRef`.
  - Board blocks of that `plan`/`exploration` thread, in `position` order (kinds as in `agent_board/checks.py` `KINDS`):
    `table` with `rows` → dataset `board_<block_id>`, each row a dict keyed by `columns`; `table` with `live` → the line
    `Source: board <block_id> (live table, not imported)`; `chart` whose `source.data.values` is a non-empty list →
    dataset `board_<block_id>` with those rows; `note`, `flow`, `diagram`, `tiles`, `checklist` → the block's `source`
    as text (a string as is, anything else as JSON) under `Source: board <block_id>`.
  - Then one model call with output model `GatherPlan` (`reads: list[{capability_id, args}]`) may name read calls;
    only ids in `portfolio_exposure`, `transition_plan`, `smart_search` are run, and only the first 4 of those, through
    `arp.agent.sandbox.call_capability`. An answer with a `rows` list of 1 or more dicts becomes dataset
    `<capability_id>_<n>` (n counts from 1 per capability); any other answer is text under `Source: <capability_id> <n>`.
- `GET /api/agent/presentations`: every report with `presentation` set, newest `created_at` first:
  `[{report_id, title, status, source_kind, source_id, has_deck, deck_edited_since_render, input_tokens, output_tokens, updated_at}]`.
- `GET /api/agent/presentations/{report_id}` (the Sources view):
  `{"run_refs": [...], "datasets": [{"dataset_id", "name", "rows": <row count>}], "notes": "<qualitative_notes>", "images": ["<name>", ...], "theme": "light" | "dark"}`;
  404 `"Report not found"` for an unknown id or a report without `presentation`.
- `GET /api/agent/inbox` adds one row per Present report in `storyline_ready` whose `presentation.source_kind` is not
  `plan` (a plan's report already has its `step_review` row; one gate, one row):
  `{"kind": "storyline_review", "report_id": "<id>", "title": "Review storyline: <title>", "href": "#/agent/presentation/<id>", "plan_id": null, "seq": null, "exploration_id": null}`
  (`InboxRow` gains `report_id: str | None`, `null` on the other kinds).
- `GET /api/refine/threads` and `GET /api/refine/documents` leave out reports with `presentation` set, so a Present
  report shows once in the rail, as a Present thread.
- `ReportingService.rerun` does not copy `presentation`: a re-run made from `ReportBuilder.tsx` is a ReportBuilder report.

### Slice 2: Visual deck ops

Deck turns keep `POST /api/refine/deck/{id}/turns`; the model still answers `RefineOps`. `RefineOp.op` gains
`set_subheading`, `set_kicker`, `set_source_line`, `set_speaker_notes`, `set_type_step`, `set_theme`,
`set_cover_image`, `replace_visual`, `add_slide`, `set_chart_kind`, `set_emphasis`, `set_flow_mermaid`, and `RefineOp`
gains the fields `visual: dict | None`, `kind: str | None`, `mermaid: str | None`, `index: int | None`,
`after: int | None`, `theme: Literal["light", "dark"] | None`, `name: str | None`, `type_step: int | None`.
The existing `set_headline`, `move_slide` and `delete_slide` are reused unchanged on visual slides. `slide` is 1-based
as today. An op that fails is listed in `not_changed` in the existing shape `{"id": <slide or null>, "reason": "<message>"}`
and changes nothing; the turn's other ops still apply.

- Slide level: `set_subheading`, `set_kicker`, `set_source_line`, `set_speaker_notes` (`slide`, `text`);
  `set_type_step(slide, type_step)` with `type_step` in `-1..2`; `delete_slide` on the only slide is refused with
  `"A deck needs at least one slide"`. Report level: `set_theme(theme)` writes `request.layout.theme`;
  `set_cover_image(name)` writes `request.deck.cover_image` (a registered image name, or null).
- Visual level: `replace_visual(slide, visual)` validated against `arp.schemas.visuals.Visual` (Pydantic limits, chart
  dataset and columns exist, Mermaid parses, image names registered); `add_slide(after, text, visual)` with `text` as
  the headline (`after = 0` inserts first); `set_chart_kind(slide, kind)` with `kind` from `Chart.kind`, refused when the
  chart's Vega-Lite spec fails to build for that kind; `set_emphasis(slide, index)` on `kpi_row`, `points`,
  `next_steps`, `flow`, `image`, `index` 0-based into `tiles` / `points` / `actions` / `steps` / `points`; for `flow` it
  stores that step's `id` in `emphasis`; refused when `index` is out of range; `set_flow_mermaid(slide, mermaid)` validated by
  `parse_mermaid`, then `layout_flows` for that slide.
- `apply_deck_ops(deck, ops, datasets, findings_text, *, request: ReportRequest | None = None)` keeps its signature
  and return value; with `request` given it applies `set_theme`/`set_cover_image` to it in place (without `request`
  those two ops go to `not_changed`). The turn's `before`/`after` stay `deck.model_dump()`; only a turn with a
  `set_theme` or `set_cover_image` op adds the key `"_request": {"theme": …, "cover_image": …}` to both, and undo
  restores it when present. Turns stored before this change undo as today.
- After the ops: `layout_flows` if a flow changed, `lint_deck`, `design_checks.check_slides`, `low_resolution`;
  `findings.json` rewritten; unbacked numbers in `check_figures` (D6; the existing lint rule `number_not_in_source`
  also lists them); `deck.json` saved; `deck_edited_since_render = true`. No PDF/PPTX work in the turn (D7).

### Slice 3: storyline turns

`KINDS = ("rfp", "deck", "storyline")`. For `storyline` the document check is: the report exists (else 404
`"Report not found"`), it has a storyline and `status == "storyline_ready"` (else 409
`"This report has no storyline waiting for review."`). The model answers output model `StorylineOps`
(`reply`, `ops`) with these ops, applied to `storyline.json` and validated against `Storyline` (and `storyline._errors`)
before saving: `set_meta(title?, subtitle?, answer?)`, `set_settings(profile?, purpose?, detail?, max_slides?, theme?)`
(writes `request.json`), `add_slide(at, headline, purpose, visual?, chart_kind?, section?)`,
`update_slide(slide, …same fields)`, `move_slide(slide, to)`, `delete_slide(slide)`, `add_section(at, title)`,
`update_section(index, title)`, `delete_section(index)`, `set_closing(actions)`. A failing op goes to `not_changed`
(`{"id", "reason"}`). `before`/`after` hold the whole storyline plus `request.deck` and `request.layout.theme`; undo
restores them. The `LLMUsage` of every storyline and deck turn on a Present report is added to
`manifest.input_tokens`/`output_tokens`.

### Slice 4: Plan handoff and Turn into a deck

`ReportRender` gains `title: str = "Research plan report"`, `goal: str = ""`, `qualitative_notes: str = ""`,
`profile`, `purpose`, `detail` (the `DeckSettings` literals and defaults), `theme: Literal["light", "dark"] = "light"`.
`_report_step`'s start builds the `ReportRequest` from them with `layout.output_format = house_deck` and calls
`create_and_plan(…, presentation={source_kind: "plan", source_id: <plan_id>, created_by: "plan:<plan_id>"})`, with `plan_id` parsed from the launch key
`plan:<plan_id>:v<version>:<seq>:a<attempt>` (`source_id: null` and `created_by: "system"` when the key is `None`); its result keeps `result_ref: "report:<id>"`.
**Turn into a deck…** calls `POST /api/agent/presentations` with `source` set and the thread's question as `prompt`.

### Slice 5: Agent screen

- `Mode = "Ask" | "Plan" | "Explore" | "Present"`. In `Present`, controls above the composer: Profile, Purpose, Theme,
  Template (only if templates exist), `+ Attach` (runs, CSV/XLSX, images).
- Present threads in the thread rail with a status chip: `gathering` (`pending`/`planning`), `storyline ready`,
  `building` (`rendering`), `ready` (`completed`), `failed`.
- Stage tabs for a Present thread: **Storyline** (default in `storyline_ready`: answer, figures, one card per slide with
  its headline), **Deck** (default once `has_deck`: an iframe of `GET /api/reports/{id}/deck/html`, **Re-render**,
  **Download PPTX**, **Download PDF**, **Open in Report Builder**), **Findings** (grouped by `stage`, each item showing
  `Slide <slide + 1>` because `Finding.slide` is 0-based; clicking one shows that slide in Deck; **Ask agent to fix**
  puts `Fix slide <n>: <message>` in the composer), **Sources** (from `GET /api/agent/presentations/{id}`: run refs,
  one line per dataset `<name> (<rows> rows)`, image names).
- Center stream: storyline and deck turns with changed / not changed lists, `check_figures` warnings and **Undo**;
  **Approve & Build** bar while `storyline_ready`; a `Re-render PPTX & PDF` banner while `deck_edited_since_render`.
- Thread header: `input_tokens + output_tokens` of the report as `<n> tokens`, `n` with thousands separators.

### v2 guardrails

- `arch_guard.py --strict` stays `0/0/0` (D9): `arp.reporting` and `arp.refine` never import `arp.agent.presentation`;
  `arp.agent_board` no longer imports `arp.agent`.
- `arp.agent.presentation` does not import `arp.refine`; storyline and deck turns reach `arp.refine` only through
  `arp.api.routers.refine`. PR #66 maps `arp/refine` to the `stewardiq` domain and `arp/reporting` and `arp/agent` to the
  shared kernel, so the new code adds no cross-domain edge once the guard also checks shared packages.
- No Alembic migration (D10).
- Heavy `arp.reporting` renderer imports stay lazy (optional `reporting` extra).
- Route or model changes: `python scripts/export_openapi.py` + `npm run gen:api`, both generated files committed; new
  `request<T>()` calls get a line in `frontend/src/api/contract.ts`.
- `C901 <= 15`, `vulture` and `knip` clean.

## Slices

Each PR puts `Spec: presentation-agent` and its `Rows:` line in its description. AC-25 and AC-26 are owed by every slice.

| Slice | PR contents | Risk | Needs | Rows |
|---|---|---|---|---|
| 1 | `arp.agent_board.store` imports from `arp.db.agent_models`; `PresentationOrigin` + manifest field; `create_and_plan` keyword arguments; `POST`/`GET /api/agent/presentations`, `GET …/{id}`; gathering; inbox row; refine thread filter | `risk:normal` | — | AC-1b, AC-1c, AC-2b, AC-3, AC-4, AC-4b, AC-4c, AC-4d, AC-4e, AC-5, AC-6, AC-6b, AC-6c, AC-6d, AC-7, AC-8, AC-8b, AC-12, AC-27, AC-30, AC-25, AC-26 |
| 2 | Visual ops in `refine/deck_ops.py` (+ `refine/visual_ops.py` if `C901` needs it), `RefineOp` fields, post-edit checks | `risk:normal` | slice 1 | AC-10b, AC-13, AC-13b, AC-13c, AC-14, AC-14b, AC-15, AC-15b, AC-16, AC-17, AC-18, AC-19, AC-19b, AC-28, AC-28b, AC-28c, AC-31, AC-25, AC-26 |
| 3 | Refine kind `storyline`, `StorylineOps`, token totals | `risk:normal` | slice 1 | AC-9, AC-9b, AC-9c, AC-10, AC-11, AC-24, AC-25, AC-26 |
| 4 | `ReportRender` fields, `_report_step` handoff | `risk:normal` | slice 1 | AC-20, AC-20b, AC-20c, AC-25, AC-26 |
| 5 | Frontend Present mode, stage tabs, inbox routing, Turn into a deck… | `risk:normal` | slices 1 to 4 | AC-1, AC-2, AC-21, AC-21b, AC-22, AC-23, AC-24b, AC-29, AC-25, AC-26 |

## Acceptance

In rows, `P` is `/api/agent/presentations`, `R` is `/api/reports/<id>` and `F(kind)` is `/api/refine/<kind>/<id>`
for the report named in "Given". "Analyst" and "viewer" are the roles in `arp.core.auth.ROLE_RANK`.
"Stand-in `X`" means `ARP_STANDINS_DIR` is set and file `model/X.json` answers model calls whose output model is `X`;
stand-ins are logged to `calls.jsonl` as `{"kind": "model", "name": "X", …}`. A row's test picks stand-in answers that
satisfy its Given. Unless a row says otherwise: `GatherPlan` = `{"reads": []}`; `Storyline` = the **demo storyline**
(title `Q3 climate update`, 2 slides with `visual` `chart` and `flow` and headlines `A and B compared` and
`How it works`, 2 `closing` actions, every source ref pointing at dataset `d1`); slide-fill models answer a valid
slide each. Request datasets: `d1` (`dataset_id` and `name` `d1`, columns `name`, `value`, rows
`{"name": "A", "value": 10}`, `{"name": "B", "value": 20}`), sent inline in every `POST P` of these rows.
"Demo deck" is a Present report made by `POST P` `{"prompt": "Q3 climate update", "datasets": [d1]}` with those
stand-ins, then `POST R/storyline/approve`; the test checks with `GET R/deck` that it holds 4 slides: 1 cover
(headline `Q3 climate update`), 2 `chart` (`kind: "bar"` on `d1`, headline `A and B compared`), 3 `flow` (headline
`How it works`, 2 steps, 1 arrow), 4 `next_steps`, and that `GET R` shows `deck_edited_since_render: false` and `GET P/<id>` shows `theme: "light"`. `Finding.slide` is 0-based: "the 2nd slide" is `slide: 1`. Ops and `changed` are 1-based.
IDs AC-1 to AC-25 keep the numbers of rev 1; rows with a letter suffix or from AC-26 on are new in rev 2.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Signed in as analyst, Agent screen | Pick `Present`, type `Q3 climate update`, send | The thread rail shows a new row titled `Q3 climate update` with chip `gathering`, and it is selected | evaluator |
| AC-1b | Analyst; default stand-ins | `POST P` `{"prompt": "Q3 climate update"}` | HTTP 202 `{"report_id": "<id>"}`; `GET R` at once returns `presentation.source_kind: "brief"`, `output_format: "house_deck"`; within 10 s `status: "storyline_ready"` | holdout |
| AC-1c | Viewer | `POST P` `{"prompt": "x"}` | HTTP 403 `{"detail": "Viewers cannot change documents."}`; `GET P` unchanged | holdout |
| AC-2 | Present reports in `storyline_ready`, `completed`, `failed` | Open the Agent screen | Their rail chips read `storyline ready`, `ready`, `failed` | evaluator |
| AC-2b | Same three reports plus one report made by `POST /api/reports` | `GET P` | HTTP 200, exactly the three Present reports, newest `created_at` first | holdout |
| AC-3 | AC-1b's report in `storyline_ready` | `GET R/storyline` | HTTP 200, 2 slides with headlines `A and B compared`, `How it works`, `approved: false` | holdout |
| AC-4 | Completed run `run_1` of a type with a dataset; default stand-ins | `POST P` with `run_refs: [{"kind": "run", "ref_id": "run_1"}]`, wait for `storyline_ready` | `GET P/<id>`: `run_refs` contains `run_1`; `datasets` contains exactly one entry with `dataset_id: "run_run_1"`, besides `d1` | holdout |
| AC-4b | Stand-in `GatherPlan` naming 6 reads: 3× `portfolio_exposure`, 3× `smart_search`; `call_capability` replaced by a fake whose `portfolio_exposure` answer is `{"rows": [{"a": 1}]}` and `smart_search` answer is `{"answer": "ok"}` | Run gathering for `{"prompt": "x"}` | The fake was called exactly 4 times (3 `portfolio_exposure`, then 1 `smart_search`); the request has datasets `portfolio_exposure_1` to `portfolio_exposure_3`, each with 1 row, and the note line `Source: smart_search 1` | unit |
| AC-4c | Accepted exploration `<e1>` (UUID) whose Board has a `table` block `<b1>` with 2 rows and a `note` block `<b2>` | `POST P` with `source: {"kind": "exploration", "id": "<e1>"}`, wait for `storyline_ready` | `GET P/<id>`: `datasets` contains `{"dataset_id": "board_<b1>", "name": "board_<b1>", "rows": 2}`; `notes` contains the line `Source: board <b2>` | holdout |
| AC-5 | Default stand-ins except `GatherPlan` = `{"reads": [{"capability_id": "universe_build", "args": {}}, {"capability_id": "extraction", "args": {}}]}` | `POST P` `{"prompt": "x"}`, wait for `storyline_ready` | `GET /api/runs` gained exactly one run, of type `presentation`; `GET P/<id>` `datasets` holds only `d1` | holdout |
| AC-6 | Exploration `<e1>` (UUID) with `accepted_at` null | `POST P` with `source: {"kind": "exploration", "id": "<e1>"}` | HTTP 422 `{"detail": "Only an accepted exploration can seed a deck"}`; `GET P` unchanged | holdout |
| AC-6b | No plan `nope` | `POST P` with `source: {"kind": "plan", "id": "nope"}` | HTTP 404 `{"detail": "Source thread not found"}` | holdout |
| AC-4d | Plan `pl_1` whose one done step has `result_ref: "run:run_1"`; default stand-ins | `POST P` with `source: {"kind": "plan", "id": "pl_1"}`, wait for `storyline_ready` | `GET P/<id>` `run_refs` contains `run_1` | holdout |
| AC-4e | Ask thread `<a1>` whose newest answered ask's answer is `Scope 1 fell 12%` | `POST P` with `source: {"kind": "ask", "id": "<a1>"}`, wait for `storyline_ready` | `GET P/<id>` `notes` contains the line `Source: ask <a1>` followed by `Scope 1 fell 12%` | holdout |
| AC-6d | Ask thread `<a2>` with no answered ask | `POST P` with `source: {"kind": "ask", "id": "<a2>"}` | HTTP 404 `{"detail": "Source thread not found"}` | holdout |
| AC-6c | — | `POST P` with `source: {"kind": "exploration", "id": "e1"}` (not a UUID) | HTTP 404 `{"detail": "Source thread not found"}` | holdout |
| AC-7 | AC-1b's report in `storyline_ready`, 60 s later, no approve call | `GET R` | `status: "storyline_ready"`, `has_deck: false`; `calls.jsonl` has no line with `"name": "SlideContent"` | holdout |
| AC-8 | AC-1b's report in `storyline_ready` | `GET /api/agent/inbox` | Contains exactly one row with this `report_id`: `{"kind": "storyline_review", "report_id": "<id>", "title": "Review storyline: Q3 climate update", "href": "#/agent/presentation/<id>", "plan_id": null, "seq": null, "exploration_id": null}` | holdout |
| AC-8b | Same report after AC-12 (`completed`) | `GET /api/agent/inbox` | No row with this `report_id` | holdout |
| AC-9 | Report in `storyline_ready` (AC-3); stand-in `StorylineOps` = `{"reply": "Done", "ops": [{"op": "update_slide", "slide": 2, "headline": "Emissions fell 12%"}]}` | `POST F(storyline)/turns` `{"message": "sharpen slide 2"}`, poll `GET /api/refine/turns/<t>` | Turn `status: "done"`, `changed` contains 2; `GET R/storyline` slide 2 headline is `Emissions fell 12%` | holdout |
| AC-9b | Same report; stand-in `StorylineOps` = `{"reply": "Done", "ops": [{"op": "delete_slide", "slide": 7}]}` | Same | Turn `done`, `not_changed` has exactly 1 entry; `GET R/storyline` equals the storyline before the turn | holdout |
| AC-9c | Demo deck (`completed`) | `POST /api/refine/storyline/<id>/turns` `{"message": "x"}` | HTTP 409 `{"detail": "This report has no storyline waiting for review."}` | holdout |
| AC-10 | After AC-9 | `POST F(storyline)/undo` | HTTP 200; `GET R/storyline` equals the storyline before AC-9 | holdout |
| AC-10b | Demo deck after a deck turn `[{"op": "set_headline", "slide": 1, "text": "New title"}]` | `POST F(deck)/undo` | HTTP 200; `GET R/deck` equals the deck before that turn | holdout |
| AC-11 | A storyline turn `running` on report X | A second `POST /api/refine/storyline/X/turns` | HTTP 409 `{"detail": "A change is already running on this document."}` | holdout |
| AC-12 | AC-1b's report in `storyline_ready` | `POST R/storyline/approve` | HTTP 200, `status: "completed"`; `GET R/deck` has 4 slides (cover, `A and B compared`, `How it works`, next steps); `GET R/download?file=output.pptx` returns HTTP 200 | holdout |
| AC-13 | Demo deck | Deck turn, stand-in `RefineOps` = `{"reply": "Done", "ops": [{"op": "replace_visual", "slide": 2, "visual": {"type": "points", "points": ["A rose", "B rose", "C fell"]}}]}` | Turn `done`, `changed` contains 2; `GET R/deck` slide 2 `visual.type` is `points`; slides 1 and 3 equal their state before | holdout |
| AC-13b | Demo deck | Deck turn `[{"op": "add_slide", "after": 0, "text": "Agenda", "visual": {"type": "section", "number": 1, "title": "Agenda"}}]` | `GET R/deck` has 5 slides; slide 1 headline is `Agenda`, slide 2 headline is `Q3 climate update` | holdout |
| AC-13c | Demo deck | Deck turn `[{"op": "replace_visual", "slide": 2, "visual": {"type": "points", "points": ["only one"]}}]` | `not_changed` has exactly 1 entry with `id: 2`; slide 2 `visual.type` stays `chart` | holdout |
| AC-14 | Demo deck | Deck turn `[{"op": "set_chart_kind", "slide": 2, "kind": "line"}]` | Slide 2 `visual.kind` is `line` | holdout |
| AC-14b | Demo deck | Deck turn `[{"op": "set_chart_kind", "slide": 2, "kind": "heatmap"}]` (`d1` has one category column only) | `not_changed` has exactly 1 entry with `id: 2`; slide 2 `visual.kind` stays `bar` | holdout |
| AC-15 | Demo deck | Deck turn `[{"op": "set_flow_mermaid", "slide": 3, "mermaid": "flowchart LR\n  a[Start] --> b[End]"}]` | `GET R/deck` slide 3 `visual.steps` labels are `Start`, `End` and `visual.arrows` has 1 entry; `GET R/deck/html` returns HTTP 200 | holdout |
| AC-15b | Demo deck | Deck turn `[{"op": "set_flow_mermaid", "slide": 3, "mermaid": "flowchart LR\n  a -->"}]` | `not_changed` has exactly 1 entry with `id: 3`; slide 3 equals its state before | holdout |
| AC-16 | Demo deck with no `exclamation` finding | Deck turn `[{"op": "set_headline", "slide": 2, "text": "A beats B!"}]` | `GET R/findings` contains a finding with `slide: 1`, `stage: "lint"`, `rule: "exclamation"` | holdout |
| AC-17 | Demo deck | Deck turn `[{"op": "set_headline", "slide": 2, "text": "B is 45"}]` | Turn `done`, `changed` contains 2, `check_figures: [2]`; `GET R/findings` contains a finding with `slide: 1`, `stage: "lint"`, `rule: "number_not_in_source"` | holdout |
| AC-18 | A legacy deck (`layout`/`variant`/`slots`, no `visual`) | The existing `test_refine_deck_ops.py`, `test_refine_agent.py` and `test_refine_api.py` cases, including undo of a turn whose `before` has no `_request` key | All pass unchanged | unit |
| AC-19 | Demo deck rendered (`deck_edited_since_render: false`) | Deck turn as AC-14, then `GET R` | `deck_edited_since_render: true`; `calls.jsonl` gained exactly 1 line, `"name": "RefineOps"` | holdout |
| AC-19b | After AC-19 | `POST R/render` | HTTP 200, `deck_edited_since_render: false`; `calls.jsonl` gained no line | holdout |
| AC-20 | `_report_step(settings)` with the demo `Storyline` stand-in | Its start is called with launch key `plan:pl_1:v1:1:a0`, `source_ids=["run_1"], title="Board pack", theme="dark"`, then its finish | The report's manifest has `title: "Board pack"`, `status: "storyline_ready"`, `presentation.source_kind: "plan"`, `presentation.source_id: "pl_1"`, `presentation.created_by: "plan:pl_1"`; its request has `layout.theme: "dark"`; finish returns `result_ref: "report:<id>"`, `gate: true` | unit |
| AC-20b | Same | Start called with only `source_ids=["run_1"]` | Request `title: "Research plan report"`, `layout.theme: "light"`, `deck.profile: "committee"` | unit |
| AC-20c | A plan's `report_render` report in `storyline_ready` (AC-20) | `GET /api/agent/inbox` | Its `step_review` row is there and no `storyline_review` row has its `report_id` | unit |
| AC-21 | AC-4c's accepted exploration | Click **Turn into a deck…** on it | A Present thread opens; once its chip reads `storyline ready`, the Sources tab lists `board_<b1> (2 rows)` | evaluator |
| AC-21b | AC-4e's ask thread | Click **Turn into a deck…** on its answer | A Present thread opens; once `storyline ready`, its Sources tab shows the note `Source: ask <a1>` | evaluator |
| AC-22 | Demo deck after AC-16 (one `exclamation` finding on `slide: 1`) | Open each stage tab at 1280 px and at 800 px viewport width | Storyline: 2 slide cards, `A and B compared` and `How it works`; Deck: the deck iframe and the buttons Re-render, Download PPTX, Download PDF; Findings: a `lint` group whose items include `Slide 2`; Sources: `d1 (2 rows)`. At both widths `document.documentElement.scrollWidth <= window.innerWidth` | evaluator |
| AC-23 | Demo deck after AC-16 | Click it in Findings, then **Ask agent to fix** | Deck tab shows slide 2; the composer text starts with `Fix slide 2:` | evaluator |
| AC-24 | Present report with `input_tokens: 1000`, `output_tokens: 200`; a fake model answering a deck turn with `LLMUsage(input_tokens=100, output_tokens=20)` | The turn finishes | The manifest has `input_tokens: 1100`, `output_tokens: 220` | unit |
| AC-24b | Present report with `input_tokens: 1100`, `output_tokens: 220` | Open its thread | The thread header reads `1,320 tokens` | evaluator |
| AC-25 | Each slice's branch | Run `backend/tests/test_reporting_*.py` and `backend/tests/test_refine_*.py` | All pass; no test removed or weakened | unit |
| AC-26 | Each slice's branch | `python .github/scripts/arch_guard.py --strict` | Exit code 0 | unit |
| AC-27 | Demo deck after a deck turn | `GET /api/refine/threads` | No row with `doc_id` equal to the demo deck's id | holdout |
| AC-28 | Demo deck | Deck turn `[{"op": "set_theme", "theme": "dark"}]` | `GET R/deck/html` returns HTTP 200 and differs from its body before the turn; after `POST F(deck)/undo` it equals that body again | holdout |
| AC-28b | Demo deck | Deck turn `[{"op": "set_emphasis", "slide": 3, "index": 9}]`, then one with `"index": 1` | First: `not_changed` has exactly 1 entry with `id: 3`. Second: slide 3 `visual.emphasis` equals `visual.steps[1].id` | holdout |
| AC-28c | Demo deck after 3 deck turns deleting slides 4, 3 and 2 (1 slide left) | Deck turn `[{"op": "delete_slide", "slide": 1}]` | `not_changed` = `[{"id": 1, "reason": "A deck needs at least one slide"}]`; the deck still has 1 slide | holdout |
| AC-30 | Demo deck (`completed`), default stand-ins | `ReportingService.rerun` on it | The new report's manifest has `presentation: null`, `rerun_of` the old id | unit |
| AC-31 | Demo deck | Deck turn `[{"op": "move_slide", "slide": 3, "to": 2}]` | `GET R/deck` slide 2 `visual.type` is `flow`, slide 3 `visual.type` is `chart` | holdout |
| AC-29 | Demo deck after AC-19 (banner shown) | Click **Re-render**, then **Download PPTX** | The `Re-render PPTX & PDF` banner disappears; the browser receives a file ending in `.pptx` | evaluator |

Must not change: `ReportBuilder.tsx` creation and the existing report routes (AC-12, AC-20b); legacy deck refine
(AC-18); the existing suites (AC-25); the layer DAG (AC-26); Refine `rfp` and `deck` threads keep their routes and
messages (AC-11, AC-18).
