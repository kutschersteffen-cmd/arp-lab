"""The Argus run list: extraction runs and batches (runs sharing `params.batch_id`), newest first."""

from __future__ import annotations

from typing import Literal

from arp.schemas.common import JobStatus, RunManifest

RunListStatus = Literal["open", "running", "interrupted", "review", "completed"]
_INTERRUPTED = {JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.PARTIALLY_COMPLETED}


def run_status(m: RunManifest) -> RunListStatus:
    if m.status == JobStatus.PENDING:
        return "open"
    if m.status == JobStatus.RUNNING:
        return "running"
    if m.status in _INTERRUPTED:
        return "interrupted"
    return "review" if m.review_count > 0 else "completed"


def _row(m: RunManifest) -> dict:
    return {
        "run_id": m.run_id, "batch_id": m.params.get("batch_id"), "batch_index": m.params.get("batch_index"),
        "status": run_status(m), "created_at": m.created_at, "schema_name": m.params.get("schema_name"),
        "company_count": m.company_count, "completed_count": m.completed_count,
        "failed_count": m.failed_count, "review_count": m.review_count,
    }


def _batch_status(children: list[RunListStatus]) -> RunListStatus:
    if "open" in children or "running" in children:
        return "running"
    return next(s for s in ("interrupted", "review", "completed") if s in children)


def _batch_row(batch_id: str, children: list[RunManifest]) -> dict:
    kids = sorted(children, key=lambda m: m.params.get("batch_index", 0))
    return {
        "batch_id": batch_id, "status": _batch_status([run_status(m) for m in kids]),
        "created_at": min(m.created_at for m in kids), "schema_name": kids[0].params.get("schema_name"),
        **{f: sum(getattr(m, f) for m in kids) for f in ("company_count", "completed_count", "failed_count", "review_count")},
        "children": [_row(m) for m in kids],
    }


def run_list(manifests: list[RunManifest], status: RunListStatus | None) -> list[dict]:
    """Runs and batches, newest first, optionally only those with this status. A batch's sub-runs are its `children`."""
    batches: dict[str, list[RunManifest]] = {}
    rows: list[dict] = []
    for m in manifests:
        if batch_id := m.params.get("batch_id"):
            batches.setdefault(batch_id, []).append(m)
        else:
            rows.append(_row(m))
    rows += [_batch_row(batch_id, kids) for batch_id, kids in batches.items()]
    rows.sort(key=lambda r: r["created_at"], reverse=True)
    return [r for r in rows if status is None or r["status"] == status]
