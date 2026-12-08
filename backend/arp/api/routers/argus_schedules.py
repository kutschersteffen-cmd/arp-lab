"""Scheduled Argus runs over HTTP (spec argus-run-backend, slice 5): a saved start request and a schedule; the worker
starts the run when it is due (`arp.argus.scheduled_runs`)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AfterValidator, BaseModel

from arp.api.auth import Principal, require_role
from arp.api.deps import settings_dep
from arp.api.saved_universe import load_saved_universe
from arp.argus.scheduled_runs import check_schedule, next_slot
from arp.argus.start_request import StartRequest
from arp.config import Settings
from arp.db import schedule_store
from arp.db.session import transaction
from arp.db.trace_models import ScheduledRun
from arp.schemas.common import new_id

router = APIRouter(prefix="/api/argus/schedules", tags=["argus schedules"])

ScheduleStr = Annotated[str, AfterValidator(check_schedule)]


class ScheduleCreate(BaseModel):
    name: str
    start_request: StartRequest
    schedule: ScheduleStr
    enabled: bool = True


class SchedulePatch(BaseModel):
    name: str | None = None
    start_request: StartRequest | None = None
    schedule: ScheduleStr | None = None
    enabled: bool | None = None


class Schedule(BaseModel):
    schedule_id: str
    name: str
    schedule: str
    enabled: bool
    next_run_at: datetime | None
    last_run_id: str | None


def _resolved(req: StartRequest, settings: Settings) -> dict:
    """The request as the worker runs it: companies loaded from the saved universe, a schema named."""
    companies = req.companies or (load_saved_universe(req.universe_path, settings) if req.universe_path else None)
    if not companies:
        raise HTTPException(400, "Provide either `companies` or `universe_path`.")
    if req.profile == "transition_plan" and req.schema_ref is not None:
        raise HTTPException(400, "schema_ref is for the custom profile.")
    if req.profile == "custom" and (req.datapoint_schema is None) == (req.schema_ref is None):
        raise HTTPException(400, "Provide one of datapoint_schema or schema_ref.")
    return req.model_copy(update={"companies": companies, "universe_path": None}).model_dump(mode="json")


def _row(s, schedule_id: str) -> ScheduledRun:
    row = s.get(ScheduledRun, schedule_id)
    if row is None:
        raise HTTPException(404, "Schedule not found")
    return row


@router.post("", response_model=Schedule)
def create_schedule(
    body: ScheduleCreate, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst")),
) -> Schedule:
    row = ScheduledRun(
        schedule_id=new_id("sch"), name=body.name, start_request=_resolved(body.start_request, settings),
        schedule=body.schedule, enabled=body.enabled, next_run_at=next_slot(body.schedule, datetime.now(UTC)),
        created_by=principal.user_id,
    )
    with transaction() as s:
        s.add(row)
        s.flush()
        return Schedule.model_validate(row, from_attributes=True)


@router.get("", response_model=list[Schedule])
def list_schedules() -> list[Schedule]:
    with transaction() as s:
        return [Schedule.model_validate(r, from_attributes=True) for r in schedule_store.list_schedules(s)]


@router.patch("/{schedule_id}", response_model=Schedule)
def patch_schedule(
    schedule_id: str, body: SchedulePatch, settings: Settings = Depends(settings_dep),
    _: Principal = Depends(require_role("analyst")),
) -> Schedule:
    with transaction() as s:
        row = _row(s, schedule_id)
        was_enabled = row.enabled
        if body.name is not None:
            row.name = body.name
        if body.start_request is not None:
            row.start_request = _resolved(body.start_request, settings)
        if body.schedule is not None:
            row.schedule = body.schedule
        if body.enabled is not None:
            row.enabled = body.enabled
        if body.schedule is not None or (row.enabled and not was_enabled):  # slots missed while off are not run
            row.next_run_at = next_slot(row.schedule, datetime.now(UTC))
        s.flush()
        return Schedule.model_validate(row, from_attributes=True)


@router.delete("/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: str, _: Principal = Depends(require_role("analyst"))) -> None:
    with transaction() as s:
        s.delete(_row(s, schedule_id))
