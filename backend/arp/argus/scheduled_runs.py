"""Scheduled Argus runs (spec argus-run-backend, slice 5): when a schedule is next due, and the tick that starts the
due ones. The worker calls `run_due` every minute."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from arp.argus.start_request import StartRequest
from arp.db import schedule_store
from arp.db.session import transaction
from arp.db.trace_models import ScheduledRun
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import RunBusy, run_lease
from arp.schemas.common import JobStatus
from arp.storage.run_store import RunStore

logger = logging.getLogger(__name__)

BERLIN = ZoneInfo("Europe/Berlin")
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_TIME = r"([01]\d|2[0-3]):([0-5]\d)"
_FORMATS = {
    "daily": re.compile(rf"daily {_TIME}"),
    "weekly": re.compile(rf"weekly ({'|'.join(WEEKDAYS)}) {_TIME}"),
    "monthly": re.compile(rf"monthly (0?[1-9]|1\d|2[0-8]) {_TIME}"),
}
FORMAT_HELP = "Use `daily HH:MM`, `weekly Mon HH:MM` (Mon to Sun) or `monthly D HH:MM` (D from 1 to 28), Berlin time."


def check_schedule(schedule: str) -> str:
    """The schedule string when it has one of the three formats, else ValueError."""
    kind = schedule.split(" ", 1)[0]
    if kind not in _FORMATS or not _FORMATS[kind].fullmatch(schedule):
        raise ValueError(FORMAT_HELP)
    return schedule


def next_slot(schedule: str, after: datetime) -> datetime:
    """The first slot of `schedule` strictly after `after`, in UTC. Slots are in Berlin time."""
    kind, *parts = check_schedule(schedule).split(" ")
    hour, minute = map(int, parts[-1].split(":"))
    day = parts[0] if len(parts) == 2 else None

    def on_day(d: date) -> bool:
        if kind == "weekly":
            return WEEKDAYS[d.weekday()] == day
        return kind == "daily" or d.day == int(day)

    first = after.astimezone(BERLIN).date()
    for offset in range(62):  # a monthly slot is at most a month away
        d = first + timedelta(days=offset)
        slot = datetime.combine(d, time(hour, minute), tzinfo=BERLIN)
        if on_day(d) and slot > after:
            return slot.astimezone(UTC)
    raise ValueError(FORMAT_HELP)  # not reached for a checked schedule


def _still_going(run_store: RunStore, run_id: str | None) -> bool:
    """The run is pending or running and a worker holds its lease: a run left "running" by a crashed worker is not going."""
    last = run_store.load_manifest(run_id) if run_id else None
    if last is None or last.status not in (JobStatus.PENDING, JobStatus.RUNNING):
        return False
    try:
        with run_lease(run_store, run_id):
            return False
    except RunBusy:
        return True


Starter = Callable[[StartRequest, ScheduledRun], str]


def run_due(run_store: RunStore, start: Starter, now: datetime | None = None) -> list[str]:
    """Starts every due schedule and returns the new run ids. A schedule whose last run is still going (its lease is held) skips the slot
    (counted on that run as `params.skipped_slots`); missed slots are not run: `next_run_at` becomes the first slot after now."""
    now = now or datetime.now(UTC)
    started: list[str] = []
    with transaction() as s:
        for row in schedule_store.due_schedules(s, now):
            try:
                if _still_going(run_store, row.last_run_id):
                    JobManager(run_store).add_skipped_slot(row.last_run_id)
                else:
                    row.last_run_id = start(StartRequest.model_validate(row.start_request), row)
                    started.append(row.last_run_id)
            except Exception:  # noqa: BLE001 - one broken schedule must not stop the others
                logger.exception("Scheduled run %s failed to start", row.schedule_id)
            try:
                row.next_run_at = next_slot(row.schedule, now)
            except ValueError:  # a schedule string that never passed the check
                logger.error("Scheduled run %s has no valid schedule; disabled", row.schedule_id)
                row.enabled = False
    return started
