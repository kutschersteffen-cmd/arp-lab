"""What the run monitor shows per company: the five stages with their status and a percentage, worked out from the
stage events the run stored (`arp.db.trace_store`). Takes rows and returns data; reads and writes nothing."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from arp.platform.trace import STAGES

_PER_FIELD_STAGES = ("find", "extract", "check")
_FINISHED = ("done", "skipped")


class RunStageProgress(BaseModel):
    status: str
    done_fields: int
    total_fields: int | None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    error: str | None = None


class RunCompanyProgress(BaseModel):
    company_id: str
    name: str
    stages: dict[str, RunStageProgress]
    percent: float | None


def _company_stage(rows: Sequence[Any], total: int | None) -> RunStageProgress:
    latest = rows[-1]
    return RunStageProgress(
        status=latest.status, done_fields=(total or 0) if latest.status == "done" else 0, total_fields=total,
        started_at=rows[0].started_at, ended_at=latest.ended_at, error=latest.error)


def _field_stage(rows: Sequence[Any], total: int | None, *, company_done: bool, read_done: bool) -> RunStageProgress:
    per_field = {r.field_id: r for r in rows}  # the newest event of each field (rows arrive oldest first)
    finished = sum(r.status in _FINISHED for r in per_field.values())
    failed = next((r for r in per_field.values() if r.status == "failed"), None)
    if failed:
        status = "failed"
    elif company_done or (total and finished >= total):
        status = "skipped" if per_field and all(r.status == "skipped" for r in per_field.values()) else "done"
    else:
        status = "running" if rows or read_done else "not_reached"
    return RunStageProgress(
        status=status, done_fields=total if company_done and total is not None else finished, total_fields=total,
        started_at=min((r.started_at for r in rows), default=None),
        ended_at=max((r.ended_at for r in rows if r.ended_at), default=None) if status != "running" else None,
        error=failed.error if failed else None)


def run_company_progress(company_id: str, name: str, events: Sequence[Any], total_fields: int | None) -> RunCompanyProgress:
    """`events`: the company's stage events of one attempt, oldest first. `total_fields`: fields in the schema, None
    when unknown (the percentage then stays empty)."""
    by_stage = {s: [e for e in events if e.stage == s] for s in STAGES}
    def not_reached() -> RunStageProgress:
        return RunStageProgress(status="not_reached", done_fields=0, total_fields=total_fields)

    if not events:
        return RunCompanyProgress(company_id=company_id, name=name, percent=None, stages={s: not_reached() for s in STAGES})
    stages: dict[str, RunStageProgress] = {}
    combine_done = bool(by_stage["combine"]) and by_stage["combine"][-1].status == "done"
    read_done = bool(by_stage["read"]) and by_stage["read"][-1].status == "done"
    for stage in STAGES:
        rows = by_stage[stage]
        if stage in _PER_FIELD_STAGES:
            stages[stage] = _field_stage(rows, total_fields, company_done=combine_done, read_done=read_done)
        elif rows:
            stages[stage] = _company_stage(rows, total_fields)
        else:
            stages[stage] = not_reached()
    percent = 100.0 if combine_done else min(100.0, round(100 * stages["check"].done_fields / total_fields, 1)) if total_fields else None
    return RunCompanyProgress(company_id=company_id, name=name, stages=stages, percent=percent)
