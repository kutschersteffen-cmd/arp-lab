"""Batch sub-runs (spec state-model-tests B1..B6): a batch of extraction runs that start one after another,
with cancel. The real JobManager, LocalJobLauncher and cancel_batch run on Postgres; only the launch is faked."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule, run_state_machine_as_test

from arp.job_runtime import batches
from arp.job_runtime.job_manager import BATCH_SLOT, BatchSlot, JobManager
from arp.job_runtime.jobs import LocalJobLauncher
from arp.schemas.common import JobStatus, new_id
from arp.storage.run_store import RunStore

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

DONE = {JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}


class BatchMachine(RuleBasedStateMachine):
    def __init__(self, dsn, monkeypatch, runs_dir) -> None:
        super().__init__()
        self.store = RunStore(dsn, runs_dir)
        self.jobs = JobManager(self.store)
        self.batch_id = new_id("batch")
        self.launcher = LocalJobLauncher(lambda: self.store)
        self.launcher.launch = lambda run_id, job: None  # a started sub-run does no work here
        self.start_next_results: list[str | None] = []  # every start_next call, also those made by cancel_batch
        real_start_next = self.launcher.start_next

        def recording_start_next(batch_id):
            started = real_start_next(batch_id)
            self.start_next_results.append(started)
            return started

        self.launcher.start_next = recording_start_next
        monkeypatch.setattr(batches, "get_job_launcher", lambda: self.launcher)
        self.run_ids: list[str] = []
        self.cancelled_while_pending: set[str] = set()
        self.runs: list = []  # the sub-runs' manifests as of the last step
        self.last_status: dict[str, JobStatus] = {}

    @initialize(company_counts=st.lists(st.integers(1, 3), min_size=1, max_size=4))
    def create_and_start(self, company_counts):
        """The sub-runs are stored `pending`, as POST /api/extraction/batches does, then the first one starts."""
        for index, count in enumerate(company_counts):
            token = BATCH_SLOT.set(BatchSlot(self.batch_id, index, len(company_counts)))
            try:
                run_id = self.jobs.create_run("extraction", {}, count).run_id
            finally:
                BATCH_SLOT.reset(token)
            self.launcher.enqueue(self.batch_id, index, run_id, job=None)
            self.run_ids.append(run_id)
        self.launcher.start_next(self.batch_id)
        self.after_step()

    def running(self):
        return [m for m in self.runs if m.status == JobStatus.RUNNING]

    def pending(self):
        return [m for m in self.runs if m.status == JobStatus.PENDING]

    def after_step(self) -> None:
        """Reads every sub-run once, for the invariants too. B4 compares with the last step, so it is checked here."""
        self.runs = [self.store.load_manifest(run_id) for run_id in self.run_ids]  # not `batch_runs`: it lists earlier examples too
        for m in self.runs:
            before = self.last_status.get(m.run_id)
            assert before not in DONE or m.status == before or "B4" in KNOWN_BROKEN, f"B4: sub-run {m.run_id} went from {before} to {m.status}"
            self.last_status[m.run_id] = m.status

    @precondition(lambda self: self.running())
    @rule(completed=st.integers(0, 3), failed=st.integers(0, 3), error=st.sampled_from([None, "boom"]))
    def finish_running_sub_run(self, completed, failed, error):
        run = self.running()[0]
        completed = min(completed, run.company_count)
        failed = min(failed, run.company_count - completed)
        self.jobs.record_progress(run.run_id, completed_delta=completed, failed_delta=failed)
        finished = self.jobs.finish_run(run.run_id, error=error)
        cut_short = not error and finished.cancel_requested and completed + failed < run.company_count
        assert not cut_short or finished.status == JobStatus.CANCELLED or "B6" in KNOWN_BROKEN, (
            f"B6: sub-run {run.run_id} was cancelled before all items were done but ended {finished.status}"
        )
        self.launcher._start_batch_successor(self.store, run.run_id)
        self.after_step()

    def note_cancel(self, run_ids) -> None:
        """Called before a cancel: B2 follows the sub-runs that were still pending when it reached them."""
        self.cancelled_while_pending |= {m.run_id for m in self.pending() if m.run_id in run_ids}

    @rule(which=st.integers(0, 3))
    def request_cancel(self, which):
        run_id = self.run_ids[which % len(self.run_ids)]
        self.note_cancel({run_id})
        self.jobs.request_cancel(run_id)
        self.after_step()

    # The next two are offered only while they can change something, so a sequence does not end in cancels.
    @precondition(lambda self: self.pending())
    @rule(which=st.integers(0, 3))
    def cancel_if_pending(self, which):
        run_id = self.run_ids[which % len(self.run_ids)]
        self.note_cancel({run_id})
        self.jobs.cancel_if_pending(run_id)
        self.after_step()

    @precondition(lambda self: self.pending() or self.running())
    @rule()
    def cancel_batch(self):
        self.note_cancel(set(self.run_ids))
        batches.cancel_batch(self.store, self.batch_id)
        self.after_step()

    @invariant()  # first checked after create_and_start, so start_next_results is never empty
    def rules_hold(self):
        """One invariant, because Hypothesis reports the first one that fails and runs them by name: B2 goes before B1,
        since a cancelled run that starts next to the running one breaks both and the cancel is the better message."""
        started = [m.run_id for m in self.running() if m.run_id in self.cancelled_while_pending]
        assert not started or "B2" in KNOWN_BROKEN, f"B2: sub-runs {started} started after a cancel"
        assert len(self.running()) <= 1 or "B1" in KNOWN_BROKEN, f"B1: {len(self.running())} sub-runs are running at once"
        for m in self.running():
            behind = [o.run_id for o in self.pending() if o.params["batch_index"] < m.params["batch_index"]]
            assert not behind or "B3" in KNOWN_BROKEN, f"B3: sub-run {m.run_id} runs while {behind} is still pending"
        if self.start_next_results[-1] is None and not self.running():
            assert not self.pending() or "B5" in KNOWN_BROKEN, (
                f"B5: start_next found nothing to start but {[m.run_id for m in self.pending()]} is still pending"
            )


def test_batch_runs(pg, monkeypatch, tmp_path):
    run_state_machine_as_test(lambda: BatchMachine(pg, monkeypatch, tmp_path / "runs"), settings=settings.get_profile("state-models"))
