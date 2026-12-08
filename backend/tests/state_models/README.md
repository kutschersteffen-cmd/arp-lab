# State-model tests

Each file writes one workflow down as a small model (its steps and its rules) and lets
[Hypothesis](https://hypothesis.readthedocs.io/en/latest/stateful.html) try many step sequences against the real
code. After every step the rules are checked. A pass means 60 derandomized sequences of up to 20 steps found no
break: it is not a proof.

| File | Workflow | Rules |
|------|----------|-------|
| `test_batch_runs.py` | batch sub-runs with cancel | B1..B6 |
| `test_review_item.py` | review decision with a second review | R1..R7 |
| `test_plan_steps.py` | plan steps with a review gate | P1..P6 |

## Run

`cd backend && pytest -q tests/state_models` (needs `ARP_TEST_POSTGRES_DSN`, as the other Postgres tests do).
The profile in `conftest.py` is fixed, so a run repeats the same sequences.
`python scripts/state_model_mutants.py` plants one bug at a time in a copy of `backend/` and checks that the rules
catch it: a rule that catches none is not testing anything.

## Add a model

Copy the smallest file (`test_review_item.py`). Give the machine its steps as `@rule` methods and each rule as an
`@invariant` or an assert right after a step, with a message that starts with the rule id (`"B2: ..."`). Add one
test function that runs the machine, and at least one planted bug per rule to `BUGS` in the script.

## Read a failure

The test prints `AssertionError: B2: ...`, then the shortest sequence that breaks it, one line per step
(`state.request_cancel(which=1)`). Replay it by hand. If the code is right and the rule is wrong, fix the rule.
If the code is wrong and its fix is a separate PR, list the rule in the file's `KNOWN_BROKEN` with the issue URL;
the fix PR empties the entry.
