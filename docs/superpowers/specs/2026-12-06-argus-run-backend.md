# Argus run backend: models per stage, attempts and checkpoints, durable traces, batches and scheduled runs, Excel output

Status: Approved, 2026-12-06 (self-approved under the standing spec rule after spec-critic rounds 1–3; owner requirements of 2026-12-06 01:05 Berlin).
Slug: `argus-run-backend`
Risk: slice 1 `risk:high` (new tables, one Alembic revision); every other slice `risk:normal`.
Size: L as a feature, six slices of size S or M.
Basis: the owner's answers of 2026-12-06 01:05 Berlin on the Argus mockups (frontend thread): point 1 "nimm als
anforderung in build des backends auf" (model per stage, checkpoints and resume, traces with chunks and tokens, batch
and plan runs, Excel output, reuse of stored documents) and point 9 "ist geklärt. machen" (store traces with prompts and
chunks durably; data governance cleared). Screen logic: the owner's `argus-design-spec.pdf` (uploaded 2026-12-05) and
the Linear mockups https://claude.ai/artifact/9FhHf1sJZaTQV6svThJdDx. Builds on spec `central-evidence-pipeline`
(stored document index, `document_chunks`, `find_evidence`).

## In two sentences

Every Argus extraction run gets numbered attempts, per company × stage events with checkpoints, and a durable record of
every model call (prompt, answer, model and revision, tokens incl. cache, cost, the chunks sent and the ones ranked but
not sent), so the monitor and the inspector show real data and a resumed run continues from its last checkpoint. On top,
a run can name a model per stage, belong to a batch, start on a schedule, and write its values to the database, an
Excel file and a CSV file.

## Decisions for the owner

1. **Checkpoint grain.** Default taken: a checkpoint is a field whose field graph (extract, verify, adjudicate,
   ground) has returned; it is stored even when a sibling field fails. A resumed attempt skips checkpointed fields and
   re-runs only the rest of that company; record checks and routing re-run over all fields when the company commits.
   Finer grain (inside a field) is not offered: a field costs seconds, and half a field cannot be applied safely.
2. **Trace retention.** Default taken: model calls are kept 365 days (`ARP_TRACE_RETENTION_DAYS`, 0 = forever); the
   worker deletes older rows nightly. Prompts and answers are stored in full; known secret patterns (API keys, bearer
   tokens, the configured API keys) are masked before writing.
3. **Who may read raw prompts.** Default taken: role `analyst` and above; `viewer` sees summaries, tokens and timing
   but not `system`, `prompt` and `answer`.
4. **Batch.** Default taken: a batch is a parent record that splits one start request into sub-runs of at most
   `batch_size` companies (default 50), started one after another; each sub-run is a normal run.
5. **Scheduled run ("plan").** Default taken: a saved start request plus a schedule (`daily HH:MM`, `weekly DOW HH:MM`
   or `monthly D HH:MM`, Berlin time), run by the worker. Research plans (`arp.orchestration` plans) are not touched.
6. **Outputs.** Default taken: `database` (facts via `observations.record`, off for trial runs as today), `excel` and
   `csv` (files written into the run folder when the run ends, also downloadable). Default `["database"]`.

## Why

On `origin/main` `51096fe`:

- Model choice per run exists only for two roles (`StepSettings.llm_model`, `llm_verifier_model`). The evidence gate
  (`evidence_gate_model`), the document tree summary (`tree_summary_model`), the adjudicator and the vision check use
  app settings or the extractor's client. The manifest stores only `model` and `verifier_model`.
- Resume (`arp/orchestration/resume.py`) works per company: companies in `results.jsonl` are skipped, a half-done
  company starts from its first field again, and there is no attempt number; the earlier try is not kept apart.
- Traces are best-effort JSON files per company (`runs/<id>/traces/<company>.json`, `arp/job_runtime/trace.py`),
  overwritten on resume. They hold model name, prompt version, the answer, input and output tokens and cost, but no
  prompt text, no cache tokens, no model revision, no fallback or retry, and passages by span rather than by stored
  chunk.
- There is no batch grouping and no scheduled Argus run. `export.xlsx` exists for theme runs only; extraction runs have
  `export.csv`.
- Stored documents are reused through the content store; the run does not record which document, text, chunk and
  index version it used.

## Goals

- G1: every extraction run has numbered attempts; the first start is attempt 1, each resume adds one.
- G2: per company × stage events (read, find, extract, check, combine) with status, times, error and checkpoint flag.
- G3: every model call of an extraction run is stored durably with prompt, answer, model, revision, tokens incl.
  cache, cost, time, fallback and retry, and the chunks it was sent; ranked-not-sent chunks are stored too.
- G4: a resumed attempt continues from the last checkpoint and never applies a checkpointed field twice.
- G5: a run can name a model per role; the manifest and the trace record configured and actual models.
- G6: batches split a start request into sub-runs; a run list shows batch children and status filters.
- G7: scheduled runs start from a saved request on a schedule.
- G8: outputs database, Excel and CSV; Excel has values, citations and review sheets.
- G9: the run manifest names the document, text, chunk and embedding versions it used.
- Anti-goal: no change to extracted values: a run with the same inputs and stand-ins gives the same facts as before.

## Not in this spec

- UI screens (frontend thread, after this backend); the document chat (waits for the AgentPanel).
- The central Schema Workbench (separate topic, owner 2026-12-06).
- Theme (R&D Lab) runs: attempts and model-call tracing for theme runs are a follow-up.
- Research plans in `arp.orchestration`.

## Design

### Trace store (slice 1)

One Alembic revision `0013_run_trace` (number agreed with the architecture thread 2026-12-06; `down_revision` the
head on `main` when the slice merges, expected `0012`). Every table references the existing `runs` table
(`runs.run_id`); no second run table. Tables:

- `run_attempts`: `run_id`, `attempt_no` (1, 2, …), `started_at`, `ended_at`, `status`
  (`running`, `interrupted`, or the run's `JobStatus` when the attempt ends: `completed`, `partially_completed`,
  `failed`, `cancelled`), `resumed_from` (attempt number or null), `principal`.
  Primary key (`run_id`, `attempt_no`).
- `stage_events`: `event_id` (PK), `run_id`, `attempt_no`, `company_key` (text, the run's
  `CompanyRef.company_id`), `company_id` (uuid FK `companies.id`, nullable, like `run_results`), `field_id` (null for company-wide stages),
  `stage` (`read|find|extract|check|combine`), `status` (`running|done|failed|skipped|not_reached`), `started_at`,
  `ended_at`, `error`, `checkpoint` (bool), `result` (JSONB, the field's stored result on a checkpoint row, else null).
  Index (`run_id`, `attempt_no`, `company_key`).
- `model_calls`: `call_id` (PK), `run_id`, `attempt_no`, `company_key`, `company_id` (uuid FK,
  nullable), `field_id` (null for a group call), `field_ids` (JSONB, every field the call covers), `stage`, `role`
  (`extractor|verifier|adjudicator|vision|gate|summary`), `provider`, `model`, `model_revision` (from the provider's
  answer when it gives one, else null), `configured_model`, `prompt_version`, `system`, `prompt`, `answer` (JSONB),
  `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_creation_tokens`, `cost_usd` (Numeric), `seconds`,
  `error`, `fallback_from` (the configured model when a fallback answered), `retry_no` (0 for the first try),
  `created_at`. `system` and `prompt` are plain text. Index (`run_id`, `company_key`, `field_id`). Every API in this spec takes and returns `company_key` as
  `company_id`. The run totals on
  `runs` stay as today and are not recomputed from these rows. Agent calls keep their own tables
  (`sandbox_execution_calls`, `research_plan_calls`); `model_calls` holds extraction-run calls only.
- One row per client call (what `LLMClient.complete_structured` returns): `retry_no` = `LLMUsage.attempts - 1`;
  `fallback_from` = `LLMUsage.fallback_from` or null; `model` = `LLMUsage.model` (the actual model);
  `configured_model` = the model the run named for that role. Roles map to stages: `summary` → `read`, `gate` →
  `find`, `extractor` → `extract`, `verifier`, `adjudicator`, `vision` → `check`.
- `model_call_chunks`: `call_id`, `chunk_id` (FK `document_chunks`), `rank`, `sent` (bool); PK (`call_id`,
  `chunk_id`).

All writes go through one `TraceRecorder` protocol in `arp/platform/trace.py` (`start_attempt`, `end_attempt`,
`record_stage`, `record_call`); the Postgres implementation lives in `arp/db/trace_store.py` and is registered in
`runtime/container.py::wire()` like `register_extraction_runner`. Without a registered recorder (tests, CLI tools
that skip `wire()`) calls are no-ops. A write failure is logged and counted in the run's step counts (`trace_write_failed`), never fails
the run. Masking: before writing, `system`, `prompt` and `answer` replace with `***` every match of
the regexes in the new `arp/core/secrets_mask.py`: `sk-ant-[A-Za-z0-9_-]{20,}`, `AIza[0-9A-Za-z_-]{35}`,
`Bearer\s+[A-Za-z0-9._~+/=-]+`, and the literal values of the settings `anthropic_api_key` and `gemini_api_key` when
set. Retention: the worker job `trace_retention` deletes `model_calls` (and their chunk rows) older than
`trace_retention_days`.

The per-company JSON trace (`traces/<company>.json`) keeps being written for the existing walkthrough until the
inspector reads the tables; nothing reads it after that (follow-up removes it).

API (role `analyst` for raw fields, `viewer` otherwise):

- `GET /api/runs/{run_id}/attempts` → list of attempts.
- `GET /api/runs/{run_id}/progress` → `{companies: [{company_id, name, stages: {read|find|extract|check|combine:
  {status, done_fields, total_fields, started_at, ended_at, error}}, percent}]}`; `percent` = done fields / total
  fields × 100, rounded to one decimal; `null` while total is unknown. `companies` lists every company of the run in run order; a
  company not yet started has all five stages `not_reached` and `percent` null.
- `GET /api/runs/{run_id}/calls?company_id=&field_id=&stage=&attempt=` → model calls without `system`, `prompt`,
  `answer`, with `chunks` (`chunk_id`, `rank`, `sent`).
- `GET /api/model-calls/{call_id}` → one call with `system`, `prompt`, `answer`. Always 200: for `viewer`, `system`, `prompt` and `answer` are null and `redacted` is true; for `analyst` and
  above `redacted` is false. `answer` is the parsed output model dumped with `model_dump(mode="json")`.

### Attempts and checkpoints (slice 2)

Starting a run opens attempt 1. A field checkpoints when its field graph (`extract_one_field`: extract, verify,
adjudicate, ground) returns. Record checks and routing still run over all fields when the company commits. A failing
field does not cancel its siblings: the company awaits every field (`gather(return_exceptions=True)`), writes their
checkpoints, then fails. `POST /api/runs/{run_id}/resume` opens attempt n+1 with `resumed_from` n. A checkpoint is a `stage_events` row `stage` `check`, `checkpoint` true, `result` = the field result. The company's
`combine` row has `checkpoint` false.
On resume, for each company without a stored result, fields with a checkpoint row in any earlier attempt are taken
from that row's `result` and not re-run. No observation is written at checkpoint time: when the company commits (as
today, through `observations.record`), checkpointed and newly run fields are committed together once. The worker's minute tick marks a `running` attempt `interrupted` when `run_alive()` is false for
its run; a resume also marks a still-`running` earlier attempt `interrupted` before opening the new one. `GET /api/runs/{run_id}/failure` gains `last_checkpoint_at` and `attempt_no`.

Stand-in support (slice 2): a `model/<Name>.json` entry may carry `"error_when_prompt_contains": "<text>"`; the
stand-in raises its `error` only for calls whose prompt contains that text, and answers `output` otherwise; an entry
with both `output` and `error` but no `error_when_prompt_contains` raises as today.

### Model per stage (slice 3)

`StepSettings` gains `adjudicator_model`, `vision_model`, `evidence_gate_model`, `tree_summary_model` (all optional; a
missing one keeps today's behaviour: adjudicator and vision on the verifier's and extractor's client as now, gate and
summary on their app settings). The manifest gains `models: {role: model}` with the effective model per role at start;
resume keeps them (as it keeps `model` and `verifier_model` today). `GET /api/argus/model-roles` lists each role:
`role`, `stage`, `setting`, `default`, `inputs` (one line), `independent_of` (the roles it must differ from: verifier
from extractor), `note`. The `model_diversity` check (spec `central-evidence-pipeline`) keeps comparing extractor and
verifier only.

### Batches and run list (slice 4)

No batch table: a batch is the set of runs sharing `params.batch_id` (`bat_<12 hex>`); its time is its first
child's `created_at`; `batch_size` is stored in each child's `params`.
`POST /api/extraction/batches` with the `StartRequest` body plus a top-level `batch_size` (1–500, default 50) →
`{batch_id, run_ids}`; companies are split in request order; sub-runs hold `params.batch_id` and
`params.batch_index` and are created at once (`pending`). When sub-run i ends, whatever its status, the job launcher
starts the next sub-run that is still `pending`; a `cancelled` sub-run is never started. `POST /api/extraction/batches/{batch_id}/cancel` cancels the running sub-run (as
`/runs/{id}/cancel`) and marks every pending one `cancelled`. `GET /api/argus/runs` (extraction runs only) `?status=open|running|interrupted|
review|completed&limit=&cursor=` → runs and batches newest first; a batch row has `batch_id`, `status`, `company_count`, `completed_count`,
`failed_count`, `review_count` (sums over children) and `children` (sub-runs). Run status mapping: `open` = pending,
`running` = running, `interrupted` = failed, cancelled or partially_completed, `review` = completed with
`review_count` > 0, `completed` = completed with `review_count` 0. A batch's status is `running` while any child is
pending or running, else the first of `interrupted`, `review`, `completed` that any child has.

### Scheduled runs (slice 5)

Table `scheduled_runs`, in the slice-1 revision `0013_run_trace` (so this spec adds one revision):
`schedule_id`, `name`, `start_request` (JSONB), `schedule` (string as decision 5), `enabled`, `next_run_at`,
`last_run_id`, `created_by`. API: `POST /api/argus/schedules` body `{name: str, start_request: StartRequest, schedule:
str, enabled: bool = true}` (first three required) → 200 with the stored row (`schedule_id`, `name`, `schedule`,
`enabled`, `next_run_at` ISO-8601 UTC, `last_run_id`); `GET /api/argus/schedules` → list; `PATCH` and `DELETE
/api/argus/schedules/{schedule_id}`. The worker's interval scheduler checks
every minute, starts due schedules through the normal start path, stores `last_run_id`, advances `next_run_at`. After a
start or a skip, `next_run_at` becomes the first slot after now (missed slots are not run). A schedule whose last
run is still running skips that slot (`params.skipped_slots` +1 on that run). Formats: `daily HH:MM`,
`weekly Mon|Tue|Wed|Thu|Fri|Sat|Sun HH:MM`, `monthly D HH:MM` with D 1–28; anything else → 422.

### Outputs and document versions (slice 6)

`StartRequest` gains `outputs: list[Literal["database","excel","csv"]] = ["database"]`. `database` keeps today's
behaviour (facts via `observations.record`, none for trial runs). Without `database`, `run_results` and
`field_observations` are still written and facts are not applied, as for trial runs. `GET
/api/runs/{run_id}/export.csv` serves extraction runs as today whatever `outputs` is. When the run ends (completed or partially
completed), `excel` writes `runs/<id>/export.xlsx` and `csv` writes `runs/<id>/export.csv`; `GET
/api/runs/{run_id}/export.xlsx` builds the workbook on request for any extraction run, whatever `outputs` is (the
`excel` output only also saves it) (sheets `Values`: company, field, period, value, unit,
confidence, status, review reason; `Citations`: one row per citation with doc_id, page, chunk_id, quote; `Review`:
the review queue). The manifest gains `documents: [{doc_id, content_key, parser_version, chunker_version, embed_model,
indexed}]`, written after the read stage, from the `central-evidence-pipeline` index.

## Slices

1. **Trace store** (`risk:high`; also creates `scheduled_runs`): AC-1 to AC-9, AC-25, AC-36 to AC-39. After
   `central-evidence-pipeline` slice 3 (runs then send `document_chunks` ids).
2. **Attempts and checkpoints**: AC-10 to AC-15, AC-43. After 1.
3. **Model per stage**: AC-16 to AC-19.
4. **Batches and run list**: AC-20 to AC-24.
5. **Scheduled runs**: AC-26 to AC-28, AC-40. After 1 (its table is created there).
6. **Outputs and document versions**: AC-29 to AC-33, AC-42, AC-44, AC-45. After `central-evidence-pipeline` slice 3.

AC-34, AC-35 and AC-41 hold for every slice.

## Acceptance

Model calls are answered by `ARP_STANDINS_DIR` fixtures. "An extraction run" is `POST /api/extraction/start` with
`profile` `custom`, a released schema of 2 fields over 2 companies with documents, unless a row says otherwise;
per-row settings go in `step_settings`, outputs in `outputs`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | A database at the previous head | `arp db upgrade` runs twice | both exit 0; tables `run_attempts`, `stage_events`, `model_calls`, `model_call_chunks` exist | holdout |
| AC-2 | An extraction run | it finishes | `GET /api/runs/{id}/attempts` returns one attempt, `attempt_no` 1, `status` `completed`, `resumed_from` null | holdout |
| AC-3 | Same | `GET /api/runs/{id}/calls` | at least one call per field with `role` `extractor` and one with `role` `verifier`; every call has `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_creation_tokens`, `seconds`, `model` | holdout |
| AC-4 | Same, as `analyst` | `GET /api/model-calls/{call_id}` of an extractor call | `prompt` contains `Field: <the field's name>`; `answer` equals `ExtractionDraft.model_validate(<fixture output>).model_dump(mode="json")`; `redacted` false | holdout |
| AC-5 | Same, as `viewer` | same request | 200; `system`, `prompt`, `answer` null; `redacted` true | holdout |
| AC-6 | Same | read an extractor call's `chunks` | at least one entry with `sent` true; every `chunk_id` exists in `document_chunks` | holdout |
| AC-7 | A company whose only document is one paragraph that contains the field's name and `sk-ant-api03-` followed by 40 letters | an extraction run's extractor call is stored | its `prompt` contains `***` and not that key | holdout |
| AC-8 | The trace store's database write raises | an extraction run | the run finishes `completed`; `step_counts.json` has `counts.trace_write_failed` ≥ 1 | unit |
| AC-9 | A model call older than `trace_retention_days` (set to 30) | the `trace_retention` job runs | that call and its chunk rows are gone; a newer call stays | unit |
| AC-10 | An extraction run, `extraction_group_size` 0, whose `ExtractionDraft` fixture has `"error_when_prompt_contains": "Field: <field 2 name>\n"` and an `error`, and whose prompts for company 2 never contain it (company 2 has field 1 only) | the run ends `partially_completed`; the fixture's `error_when_prompt_contains` and `error` keys are removed; `POST /api/runs/{id}/resume`; the run ends | `attempts` lists attempt 1 `partially_completed` and attempt 2 `completed` with `resumed_from` 1 | holdout |
| AC-11 | Same | count extractor calls for company 1 field 1 over both attempts | exactly 1 | holdout |
| AC-12 | Same | read observations and facts for company 1 field 1 | exactly one `field_observations` row with this run's id, and one current `company_facts` row | holdout |
| AC-13 | Same | `GET /api/runs/{id}/calls?attempt=1` | the failed call of company 1 field 2 is listed with a non-null `error` | holdout |
| AC-14 | An extraction run in progress | `GET /api/runs/{id}/progress` | every company has the five stages; each stage `status` is one of `running`, `done`, `failed`, `skipped`, `not_reached`; `percent` is null or between 0 and 100; `companies` has 2 entries | holdout |
| AC-15 | Attempt 1 of AC-10 (`partially_completed`) | `GET /api/runs/{id}/failure` | `attempt_no` 1; `last_checkpoint_at` non-null and not later than attempt 1's `ended_at` | holdout |
| AC-16 | Start request `step_settings.adjudicator_model` `claude-opus-5-5`; the `VerifierOutput` fixture disagrees on every field with a disagreement type that routes to the adjudicator | the run finishes | every field has an `adjudicator` call with `configured_model` `claude-opus-5-5` | holdout |
| AC-17 | Same | read the manifest | `models` has keys `extractor`, `verifier`, `adjudicator`, `vision`, `gate`, `summary`; `adjudicator` is `claude-opus-5-5` | holdout |
| AC-18 | No per-role model set | the run finishes | `models.adjudicator` equals `models.verifier` | holdout |
| AC-19 | — | `GET /api/argus/model-roles` | 6 entries; the `verifier` entry has `independent_of` `["extractor"]` | holdout |
| AC-20 | A start request over 5 companies, `batch_size` 2 | `POST /api/extraction/batches` | 200; 3 `run_ids`; their `params.batch_index` are 0, 1, 2 | holdout |
| AC-21 | Same, with the stand-in fixture set of AC-43 in `central-evidence-pipeline` and both fields first-audit passed, after all sub-runs end | `GET /api/argus/runs` | one batch row with 3 `children`, `company_count` 5, `status` `completed` | holdout |
| AC-22 | Same, `POST /api/extraction/batches/{id}/cancel` while sub-run 0 runs | sub-run 0 ends | sub-runs 1 and 2 have status `cancelled` and no results | holdout |
| AC-23 | Two extraction runs this test starts: one ends completed with `review_count` 2, one with 0 | `GET /api/argus/runs?status=review` | of those two, only the first is listed | holdout |
| AC-24 | Same | `?status=completed` | of those two, only the second is listed | holdout |
| AC-25 | A database at the previous head | `arp db upgrade` twice | exit 0; `scheduled_runs` exists | holdout |
| AC-26 | `POST /api/argus/schedules` with `schedule` `daily 06:00` | read it back | `next_run_at` is the next 06:00 Europe/Berlin after now, in UTC | holdout |
| AC-27 | A `daily 06:00` schedule whose `next_run_at` is two days in the past | the worker's scheduler tick runs | exactly one new extraction run with the saved request; `last_run_id` is its id; `next_run_at` is the next 06:00 Berlin after now | unit |
| AC-40 | `POST /api/argus/schedules` with a valid `name` and `start_request` and `schedule` `monthly 30 06:00` | the request | 422 | holdout |
| AC-28 | Same, while its last run is still running | the tick runs | no new run; `params.skipped_slots` 1 on the schedule's last run; `next_run_at` is the next 06:00 Berlin after now | unit |
| AC-29 | `outputs` `["database","excel","csv"]`, not trial | the run finishes | `runs/<id>/export.xlsx` and `runs/<id>/export.csv` exist; facts exist in `company_facts` | holdout |
| AC-30 | Same | open `export.xlsx` | sheets `Values`, `Citations`, `Review`; `Values` has one row per company × field | holdout |
| AC-31 | `outputs` `["excel"]` | the run finishes | no `company_facts` row from this run; `export.xlsx` exists | holdout |
| AC-32 | An extraction run | `GET /api/runs/{id}/export.xlsx` | 200, content type `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` | holdout |
| AC-33 | An extraction run on indexed documents | read the manifest | `documents` lists every document read, each with `content_key`, `parser_version`, `chunker_version` `1`, `embed_model` `minilm`, `indexed` true | holdout |
| AC-36 | An extraction run whose verifier fixture carries `"model": "claude-sonnet-5-5"` | read that field's verifier call | `model` `claude-sonnet-5-5` | holdout |
| AC-37 | `evidence_max_chunks` 1, a document with 3 chunks matching the field | an extraction run | that field's extractor call has 1 chunk with `sent` true and at least 1 with `sent` false | holdout |
| AC-38 | A stub client returning `LLMUsage(attempts=3, fallback_from="claude-sonnet-5-5", model="gemini-3.8-flash")` | the recorder stores the call | `retry_no` 2, `fallback_from` `claude-sonnet-5-5`, `model` `gemini-3.8-flash` | unit |
| AC-39 | `extraction_group_size` 2, schema of 2 fields | an extraction run | the group's extractor call has `field_id` null and `field_ids` with both field ids | holdout |
| AC-41 | Slice 1 merged | an extraction run, then `GET /api/argus/runs/{id}/walkthrough` | 200 with the same top-level keys as on `main` | holdout |
| AC-42 | Slice 6 merged | an extraction run, then `GET /api/runs/{id}/export.csv` | 200; the header row equals `main`'s extraction header | holdout |
| AC-43 | AC-10's attempt 1 | `GET /api/runs/{id}/failure` | still has `run_id`, `status`, `error`, `traceback`, `company_errors` | holdout |
| AC-44 | A completed theme run | `GET /api/runs/{id}/export.xlsx` | 200; sheets `Matches` and `Citations` with `main`'s header rows | holdout |
| AC-45 | Same | `GET /api/runs/{id}/export.csv` | the header row equals `main`'s theme header | holdout |
| AC-34 | Any slice | `python3 .github/scripts/arch_guard.py --strict` | exit 0 | unit |
| AC-35 | Any slice; the stand-in extraction fixture set of AC-43 in `central-evidence-pipeline` | the run finishes | every fact has status `auto_accepted` and the value of its fixture | holdout |

Must not change: AC-18 and AC-35 (values and statuses), AC-34 (layers), `export.csv` for theme runs and
`export.xlsx` for theme runs (unchanged columns).
