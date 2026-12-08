# State-model tests for three core workflows

Status: Approved 2026-12-07 (self-approved after three spec-critic rounds, owner rule of 2026-11-28).
Slug: `state-model-tests`
Risk: `risk:low` (tests and a dev dependency only; no file under `backend/arp/` changes).
Size: 1 slice, one PR.
Origin: the 100x-engineer-skill check of 2026-12-06 (thread "Prüfe Nutzen des 100x-Skills für ARPv2"). Steffen chose
to take over its one new idea, not the tool: write down each workflow's states, steps and rules as a small model,
and let a checker try many step sequences against the real code.

## Why

Our tests check the sequences someone thought of. The bugs that reached review were sequences nobody wrote down:
PR #338 had a batch sub-run cancelled while still `pending` that then stayed `pending` forever, and its batch
`running` forever. A state-model test generates sequences of steps (start, cancel, finish, decide, resume ...),
runs each against the real functions and checks the rules after every step. When a rule breaks, it prints the
shortest sequence that breaks it.

We use Hypothesis's stateful testing (`hypothesis.stateful.RuleBasedStateMachine`) because it is Python, runs in
pytest and shrinks failures to a minimal sequence. 100x's own checker calls only JavaScript, so it does not fit.

## Who uses it

Builders and reviewers: a change to run, review or plan logic now has to keep these rules true, and CI prints the
sequence that breaks one. New developers: each model file reads as the workflow's rulebook.

## What exists today (v2 main 504744c)

| Workflow | Code under test | Store |
|----------|-----------------|-------|
| Batch sub-runs | `arp/job_runtime/job_manager.py` (`JobManager.create_run`, `start_if_pending`, `cancel_if_pending`, `request_cancel`, `record_progress`, `finish_run`), `arp/job_runtime/jobs.py` (`LocalJobLauncher.enqueue`, `start_next`, `_start_batch_successor`), `arp/job_runtime/batches.py` (`cancel_batch`, `batch_runs`) | Postgres `RunStore` (`arp.db.runs`), test fixture `pg` |
| Review decision on one item | `arp/core/review_state.py` (`item_state`, `agrees`, `FINAL_STATES`), `arp/review/decide.py` (`_step`, `DecisionError`) | none (pure functions) |
| Plan steps | `arp/orchestration/plan_executor.py` (`claim_plan`, `run_plan` with `return_at_gate=True`, `cancel_plan`), `arp/orchestration/plan_store.py` (`PlanStore`) | Postgres `PlanStore`, fixture `pg` |

Hypothesis is not a dependency yet. `tests/test_extraction_batches.py`, `tests/test_review_state.py` and
`tests/test_plan_executor_pg.py` show how each workflow is set up today.


## Decisions

- **D1 Where.** One file per workflow in a new folder `backend/tests/state_models/`: `test_batch_runs.py`,
  `test_review_item.py`, `test_plan_steps.py`, plus `conftest.py` and a `README.md` (see AC-18). Each file holds
  one `RuleBasedStateMachine` and exactly one pytest function that runs it, for example
  `def test_batch_runs(pg, monkeypatch, tmp_path): run_state_machine_as_test(lambda: BatchMachine(pg, tmp_path),
  settings=settings.get_profile("state-models"))`, so pytest fixtures reach the machine and the folder has exactly
  3 tests.
- **D2 Dependency.** `hypothesis>=6.100,<7` goes into the `dev` extra of `backend/pyproject.toml`. Nothing else is
  added.
- **D3 Settings.** `tests/state_models/conftest.py` registers and loads one Hypothesis profile, `state-models`:
  `derandomize=True`, `database=None`, `deadline=None`, `max_examples=60`, `stateful_step_count=20`,
  `suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture]`. Derandomized means every
  run tries the same sequences, so a pass on some code is a pass again on the same code. No env override.
- **D4 Isolation.** Each generated example uses fresh ids (a new batch id, new run ids, a new plan id). Tables are
  reset once per test by the existing `pg` fixture, not per example.
- **D5 Real code, fake work.** The models call the functions in the table above. Only the work itself is faked:
  `LocalJobLauncher.launch` is replaced by a recorder, and plan steps are `Step`s whose `start` and `finish` the
  model controls and counts. No model call, no network, no `asyncio` task.
- **D6 Rule ids and messages.** Every rule is an `@invariant()` or a check right after a step; its assertion
  message starts with `"<rule id>: "` (for example `assert ..., "B2: sub-run r3 started after a cancel"`), so a
  failure prints `AssertionError: B2: ...`.
- **D7 A rule found broken on main.** The builder does not fix production code in this PR. Each file has a
  module-level `KNOWN_BROKEN: dict[str, str]` (rule id -> GitHub issue URL), empty when nothing is broken. A rule in
  it is not asserted. The builder opens one issue per broken rule with the shortest failing sequence and lists
  the entries in the PR description. The fix is its own PR later and empties the entry.
- **D8 Time.** The folder runs in CI's existing backend job (`pytest -q` already collects `tests/`); no new job.

## The three models

### Batch sub-runs (`test_batch_runs.py`)

Setup per example: one batch of 1 to 4 sub-runs. Each sub-run is created with
`JobManager.create_run("extraction", {}, company_count)` (company_count drawn from 1..3) while
`BATCH_SLOT.set(BatchSlot(batch_id, index, size))` is active, so it is stored `pending` with `params.batch_id` and
`params.batch_index`, as `POST /api/extraction/batches` does. Each is `enqueue`d on a `LocalJobLauncher` whose
`launch` only records the run id. The test monkeypatches `arp.job_runtime.batches.get_job_launcher` to return that
launcher. The model wraps `launcher.start_next` and records every return value, including the calls made inside
`_start_batch_successor` and `cancel_batch`. Then `start_next(batch_id)` is called once.

Steps:
- finish the running sub-run: record progress with `completed_delta` and `failed_delta` drawn so that their sum is
  0..company_count, then `finish_run` (with no error, or with `error="boom"`, drawn), then
  `_start_batch_successor` as `launch` does. The model itself calls `start_next` only here (through
  `_start_batch_successor`) and in setup; `cancel_batch` calls it on its own.
- `request_cancel` on any sub-run of the batch.
- `cancel_if_pending` on any sub-run of the batch.
- `cancel_batch(store, batch_id)`.

Rules:
- **B1** At most one sub-run of the batch has status `running`.
- **B2** A sub-run that got `request_cancel`, `cancel_if_pending` or `cancel_batch` while it was `pending` never has status `running` later.
- **B3** A sub-run never becomes `running` while a sub-run with a lower `batch_index` is still `pending`.
- **B4** A sub-run in `completed`, `partially_completed`, `failed` or `cancelled` keeps that status for the rest of the sequence.
- **B5** Once no sub-run is `running` and the most recent recorded `start_next` call returned `None`, no sub-run is `pending`.
- **B6** `finish_run` without an error, on a sub-run with `cancel_requested` true and `completed_count + failed_count < company_count`, leaves status `cancelled`.

### Review decision on one item (`test_review_item.py`)

State: the decision rows of one `value` item, folded by `item_state(rows, cosigned_at=set(), cosign_required=set())`.
People: `Principal`s A and B (role `analyst`), C and D (role `approver`).
Steps: one person sends one request, `ItemDecisionRequest(decision=d, corrected_value=cv)` with d from
`approve`, `reject`, `escalate`, `correct`, and cv = `{"value": v}` (v from {1, 2}) for `correct`, else `None`.
The model folds the rows, copies the `ItemState`, and calls `_step(state, req, principal)`.
An accepted decision appends the row `{"step": <returned step>, "user_id": ..., "decision": d,
"corrected_value": cv, "second_required": <drawn bool on a first row, else False>}`. A refused one
(`DecisionError`) appends nothing.

Rules:
- **R1** The folded state is one of `pending`, `first_done`, `second_done`, `disagreed`, `final`.
- **R2** In `second_done`, the second row's `user_id` differs from the first row's.
- **R3** In `second_done`, the first and second rows agree (`agrees`) and the effective row is the first row.
- **R4** In `disagreed`, there is no effective row.
- **R5** A row with step `resolution` is only ever appended for an approver who is neither the first nor the second reviewer of that round.
- **R6** While the item is `pending` after an `escalate` row, a decision by A or B raises `DecisionError` with status 403.
- **R7** Every `DecisionError` from `_step` has status 403, 409 or 422, and `_step` leaves the `ItemState` it was given equal to the copy taken before the call.

### Plan steps (`test_plan_steps.py`)

Setup per example: one plan in `PlanStore` with three steps of real kinds, the script `CHAIN` of
`tests/test_plan_executor_pg.py` (`universe_build`, `extraction`, `report_render`, built with
`tests.plan_fixtures`), created and approved as `_approved` there does. The `steps` dict maps each kind to a stub
`Step` the model controls and counts. Each stub's `start` returns a run id, and its `finish(run_id, **params)`
returns a JSON-serialisable dict with at least `{"run_id": run_id, "companies": []}`, as `Stubs.step` in
`tests/test_plan_executor_pg.py` does; the `extraction` stub also returns `"gate": True`.
Steps: `run_plan(plan_id, store, steps, reviewed, return_at_gate=True)`; mark the gated step reviewed (`reviewed`
returns true from then on); make the next `start` or `finish` of a drawn kind raise once; `cancel_plan`;
`claim_plan`. `PlanNotRunnable` from a step is an allowed outcome and is recorded, not a failure.

Rules:
- **P1** The plan's status is one of `draft`, `approved`, `running`, `awaiting_review`, `done`, `failed`, `cancelled`.
- **P2** A step whose call is `done` is never started again: its `start` count does not grow afterwards.
- **P3** While the gated call is `awaiting_review`, its `start` count does not grow, however often `run_plan` runs.
- **P4** After a `cancel_plan` that returned without raising, no step with a higher `seq` than the highest step started so far is ever started.
- **P5** After `cancel_plan` returns, no call of the plan is `awaiting_review`.
- **P6** The plan is `done` only when all three calls are `done`.

## Planted bugs

A rule counts only once it has caught a bug. The builder ships `backend/scripts/state_model_mutants.py`. It holds
a module-level `BUGS: list[dict]` literal, one dict per line, each `{"id": "<rule id>-<n>", "file": ..., "find":
..., "replace": ..., "test": ...}` with `file` relative to `backend/`. For each bug it copies `backend/` to a
temporary folder (never touching the working tree), applies the one edit there, and runs
`python -m pytest -q -p no:cacheprovider <test>` with the copy as working directory and `PYTHONPATH=<copy>`, so
the mutated `arp` is the one imported. It prints one line per bug: `<id>: caught` (pytest exits non-zero and its
output contains `AssertionError: <rule id>:`, the rule id being the part of `id` before the `-`),
`<id>: missed` (anything else) or `<id>: skipped (known broken)` (its rule is in `KNOWN_BROKEN`). Exit code 0 when no
line says `missed`, else 1. A `find` that does not occur exactly once in its file prints `<id>: bad find` and
exits 2 before any pytest run. The list holds at least one bug for each of the 19 rules.

## Non-goals

- No change to production code (D7). No new CI job. No coverage gate.
- No other workflows (Argus flows, schedules, StewardIQ four-eyes, publishing) in this slice.
- No proof claims: a pass means "60 derandomized sequences of up to 20 steps found no break", and the README says so.
- Not the 100x tool, its ledger or its CLI.

## Acceptance

All rows except AC-1, AC-16, AC-18, AC-19 and AC-20 need Postgres via `ARP_TEST_POSTGRES_DSN` (as in CI).
Rows AC-6..AC-14 and AC-7a apply one edit to a copy of the PR build's `backend/` and run the named test file in that copy;
"find X, replace Y" means exactly that text edit.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | The PR build, backend installed with `.[dev]` | `python -c "import hypothesis; print(hypothesis.__version__.split('.')[0])"` | prints `6` | holdout |
| AC-2 | The PR build | `cd backend && pytest -q tests/state_models` | exits 0; summary `3 passed` | holdout |
| AC-3 | The PR build | the AC-2 command run twice | both runs print the same summary line, apart from the seconds | holdout |
| AC-4 | The PR build | the AC-2 command, timed by the test | finishes in at most 120 s of wall time | holdout |
| AC-5 | The PR build | `cd backend && python scripts/state_model_mutants.py` | exits 0; each of B1..B6, R1..R7, P1..P6 not in a `KNOWN_BROKEN` appears as the prefix of at least one `<id>: caught` line; no line ends `: missed` | holdout |
| AC-6 | Copy of the build; `arp/job_runtime/job_manager.py`: find `if manifest.cancel_requested:`, replace `if False:` | `pytest -q tests/state_models/test_batch_runs.py` | exits non-zero; output contains `AssertionError: B2:` | holdout |
| AC-7 | Copy; `arp/job_runtime/job_manager.py`: find `if manifest.status == JobStatus.PENDING:`, replace `if False:` | `pytest -q tests/state_models/test_batch_runs.py` | exits non-zero; output contains `AssertionError: B2:` | holdout |
| AC-7a | Copy; `arp/job_runtime/job_manager.py`: find `if manifest.cancel_requested:\n                manifest.status = JobStatus.CANCELLED`, replace `if manifest.cancel_requested:\n                return` | `pytest -q tests/state_models/test_batch_runs.py` | exits non-zero; output contains `AssertionError: B5:` | holdout |
| AC-8 | Copy; `arp/job_runtime/jobs.py`: find `queue.pop(min(queue))`, replace `queue.pop(max(queue))` | `pytest -q tests/state_models/test_batch_runs.py` | exits non-zero; output contains `AssertionError: B3:` | holdout |
| AC-9 | Copy; `arp/review/decide.py`: find `raise DecisionError(409, "second review must be a different person")`, replace `pass` | `pytest -q tests/state_models/test_review_item.py` | exits non-zero; output contains `AssertionError: R2:` | holdout |
| AC-10 | Copy; `arp/core/review_state.py`: find `ok = s.first is not None and agrees(s.first, row)`, replace `ok = s.first is not None` | `pytest -q tests/state_models/test_review_item.py` | exits non-zero; output contains `AssertionError: R3:` | holdout |
| AC-11 | Copy; `arp/review/decide.py`: find `if not approver:`, replace `if False:` | `pytest -q tests/state_models/test_review_item.py` | exits non-zero; output contains `AssertionError: R5:` | holdout |
| AC-12 | Copy; `arp/orchestration/plan_executor.py`: find `if same and old["status"] == "done":`, replace `if False:` | `pytest -q tests/state_models/test_plan_steps.py` | exits non-zero; output contains `AssertionError: P2:` | holdout |
| AC-13 | Copy; `arp/orchestration/plan_executor.py`: find `if same and old["status"] == "awaiting_review":`, replace `if False:` | `pytest -q tests/state_models/test_plan_steps.py` | exits non-zero; output contains `AssertionError: P3:` | holdout |
| AC-14 | Copy; `arp/orchestration/plan_executor.py`: find `if c["status"] == "awaiting_review":`, replace `if False:` | `pytest -q tests/state_models/test_plan_steps.py` | exits non-zero; output contains `AssertionError: P5:` | holdout |
| AC-15 | Any one edit of AC-6..AC-14 and AC-7a | the failing `pytest` run | output contains `state = ` and `state.teardown()`; counting only lines that call a `@rule` or `@initialize` method of the machine (leading `E ` or `\| ` ignored), there are at most 20 per falsifying example | holdout |
| AC-16 | Copy; in `scripts/state_model_mutants.py` the first `"find": "` value of `BUGS` replaced by `"find": "no-such-text-xyz"` | `python scripts/state_model_mutants.py` in the copy | exits 2; prints a line ending `: bad find` | holdout |
| AC-17 | A git checkout of the PR build with a clean working tree | `python scripts/state_model_mutants.py`, then `git status --porcelain` | the second command prints nothing | holdout |
| AC-18 | The PR build | read `backend/tests/state_models/README.md` | at most 40 lines; has the headings `## Run`, `## Add a model`, `## Read a failure`; contains the phrase `not a proof` | holdout |
| AC-19 | The PR | read the PR description | lists every `KNOWN_BROKEN` entry with its issue URL, or contains `No rule broken on main` | evaluator |
| AC-20 | The PR | read the PR's changed-files list and the `backend/pyproject.toml` diff | no path under `backend/arp/`, `frontend/`, `backend/migrations/` or `.github/workflows/`; the `pyproject.toml` diff adds only the line `"hypothesis>=6.100,<7",` | evaluator |

Must not change:

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-21 | The PR build | `cd backend && pytest -q tests/test_extraction_batches.py tests/test_review_state.py tests/test_plan_executor_pg.py` | exits 0; summary `41 passed` (the count on main 504744c) | holdout |
