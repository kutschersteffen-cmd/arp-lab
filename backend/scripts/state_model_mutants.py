#!/usr/bin/env python3
"""Plants one bug at a time in a copy of backend/ and checks that the state-model tests catch it (spec state-model-tests).

A rule counts only once it has caught a bug. For each entry of BUGS the script copies backend/ to a temporary
folder (the working tree is never touched), applies the one text edit there, and runs the named test file against
the copy. Prints one line per bug: `<id>: caught`, `<id>: missed`, `<id>: skipped (known broken)` or `<id>: bad find`.

Usage (from backend/, with ARP_TEST_POSTGRES_DSN set): python scripts/state_model_mutants.py
Exit code: 0 when nothing is missed, 1 when a bug is missed, 2 when a `find` does not occur exactly once.
"""

import ast
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
BATCH, REVIEW, PLAN = (f"tests/state_models/test_{name}.py" for name in ("batch_runs", "review_item", "plan_steps"))
JOB_MANAGER, JOBS = "arp/job_runtime/job_manager.py", "arp/job_runtime/jobs.py"
REVIEW_STATE, DECIDE, EXECUTOR = "arp/core/review_state.py", "arp/review/decide.py", "arp/orchestration/plan_executor.py"

# One bug per line. `id` is "<rule id>-<n>": the rule that has to notice it.
# fmt: off
BUGS: list[dict] = [
    {"id": "B1-1", "file": JOBS, "find": "                self.start_next(batch_id)", "replace": "                self.start_next(batch_id); self.start_next(batch_id)", "test": BATCH},
    {"id": "B2-1", "file": JOB_MANAGER, "find": "if manifest.cancel_requested:", "replace": "if False:", "test": BATCH},
    {"id": "B2-2", "file": JOB_MANAGER, "find": "if manifest.status == JobStatus.PENDING:", "replace": "if False:", "test": BATCH},
    {"id": "B3-1", "file": JOBS, "find": "queue.pop(min(queue))", "replace": "queue.pop(max(queue))", "test": BATCH},
    {"id": "B4-1", "file": JOB_MANAGER, "find": "if manifest.status == JobStatus.PENDING:", "replace": "if True:", "test": BATCH},
    {"id": "B5-1", "file": JOB_MANAGER, "find": "if manifest.cancel_requested:\n                manifest.status = JobStatus.CANCELLED", "replace": "if manifest.cancel_requested:\n                return", "test": BATCH},
    {"id": "B6-1", "file": JOB_MANAGER, "find": "elif manifest.cancel_requested and manifest.completed_count + manifest.failed_count < manifest.company_count:", "replace": "elif False:", "test": BATCH},
    {"id": "R1-1", "file": REVIEW_STATE, "find": 's.state, s.effective, s.escalated = "final", row, False', "replace": 's.state, s.effective, s.escalated = "finalised", row, False', "test": REVIEW},
    {"id": "R2-1", "file": DECIDE, "find": 'raise DecisionError(409, "second review must be a different person")', "replace": "pass", "test": REVIEW},
    {"id": "R3-1", "file": REVIEW_STATE, "find": "ok = s.first is not None and agrees(s.first, row)", "replace": "ok = s.first is not None", "test": REVIEW},
    {"id": "R4-1", "file": REVIEW_STATE, "find": '("disagreed", None, row)', "replace": '("disagreed", s.first, row)', "test": REVIEW},
    {"id": "R5-1", "file": DECIDE, "find": "if not approver:", "replace": "if False:", "test": REVIEW},
    {"id": "R6-1", "file": DECIDE, "find": 'if s.state == "pending" and s.escalated and not approver:', "replace": "if False:", "test": REVIEW},
    {"id": "R7-1", "file": DECIDE, "find": 'return "second"', "replace": 's.second = {}; return "second"', "test": REVIEW},
    {"id": "P1-1", "file": EXECUTOR, "find": 'store.set_status(plan_id, "done")', "replace": 'store.set_status(plan_id, "finished")', "test": PLAN},
    {"id": "P2-1", "file": EXECUTOR, "find": 'if same and old["status"] == "done":', "replace": "if False:", "test": PLAN},
    {"id": "P3-1", "file": EXECUTOR, "find": 'if same and old["status"] == "awaiting_review":', "replace": "if False:", "test": PLAN},
    {"id": "P4-1", "file": EXECUTOR, "find": '_STARTABLE = {"approved", "failed"}', "replace": '_STARTABLE = {"approved", "failed", "cancelled"}', "test": PLAN},
    {"id": "P5-1", "file": EXECUTOR, "find": 'if c["status"] == "awaiting_review":', "replace": "if False:", "test": PLAN},
    {"id": "P6-1", "file": EXECUTOR, "find": "    except _AwaitingReview:\n        return \"awaiting_review\"", "replace": "    except _AwaitingReview:\n        store.set_status(plan_id, \"done\")\n        return \"awaiting_review\"", "test": PLAN},
]
# fmt: on


def known_broken(test_file: str) -> dict[str, str]:
    """The test file's KNOWN_BROKEN, read without importing it."""
    for node in ast.parse((BACKEND / test_file).read_text()).body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", None) == "KNOWN_BROKEN":
            return ast.literal_eval(node.value)
    return {}


def check_finds() -> bool:
    ok = True
    for bug in BUGS:
        if (BACKEND / bug["file"]).read_text().count(bug["find"]) != 1:
            print(f"{bug['id']}: bad find")
            ok = False
    return ok


def run_bug(bug: dict) -> str:
    rule_id = bug["id"].split("-")[0]
    if rule_id in known_broken(bug["test"]):
        return "skipped (known broken)"
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "backend"
        shutil.copytree(BACKEND, copy, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.egg-info"))
        target = copy / bug["file"]
        target.write_text(target.read_text().replace(bug["find"], bug["replace"]))
        env = {**os.environ, "PYTHONPATH": str(copy), "PYTHONDONTWRITEBYTECODE": "1"}
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", bug["test"]],
            cwd=copy, env=env, capture_output=True, text=True,
        )
    return "caught" if run.returncode != 0 and f"AssertionError: {rule_id}:" in run.stdout + run.stderr else "missed"


def main() -> int:
    if not check_finds():
        return 2
    results = []
    for bug in BUGS:
        results.append(run_bug(bug))
        print(f"{bug['id']}: {results[-1]}", flush=True)
    return 1 if "missed" in results else 0


if __name__ == "__main__":
    sys.exit(main())
