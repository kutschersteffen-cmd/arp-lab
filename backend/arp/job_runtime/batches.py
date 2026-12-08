"""A batch is the set of extraction runs sharing `params.batch_id` (see `POST /api/extraction/batches`)."""

from __future__ import annotations

from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import get_job_launcher
from arp.schemas.common import JobStatus, RunManifest
from arp.storage.run_store import RunStore


def batch_runs(run_store: RunStore, batch_id: str) -> list[RunManifest]:
    """The batch's sub-runs in `batch_index` order; empty when there is no such batch."""
    runs = [m for m in run_store.list_runs("extraction") if m.params.get("batch_id") == batch_id]
    return sorted(runs, key=lambda m: m.params.get("batch_index", 0))


def cancel_batch(run_store: RunStore, batch_id: str) -> dict:
    """Marks every pending sub-run `cancelled` and asks the running one to stop, as `/runs/{id}/cancel` does."""
    jobs = JobManager(run_store)
    for m in batch_runs(run_store, batch_id):
        jobs.cancel_if_pending(m.run_id)
    # Read again: a sub-run that started in between is running now, and nothing else is pending.
    running = [m.run_id for m in batch_runs(run_store, batch_id) if m.status == JobStatus.RUNNING]
    for run_id in running:
        jobs.request_cancel(run_id)
    get_job_launcher().start_next(batch_id)  # nothing is pending: drops the held jobs
    return {"batch_id": batch_id, "cancelling": running}
