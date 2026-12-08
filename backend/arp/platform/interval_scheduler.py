from __future__ import annotations

import asyncio
import logging
from calendar import monthrange
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar, Literal, Protocol

from pydantic import BaseModel

logger = logging.getLogger(__name__)


def calendar_due(
    today: date, *, dates: list[str], rule: Literal["month_end", "quarter_end"] | None, last_fire: str | None
) -> str | None:
    """ISO date to fire for, or None. A listed date fires on the day or the next tick
    (once: only dates after `last_fire` count); a rule fires on its day."""
    cands = [d for d in dates if d <= today.isoformat()]
    if rule:  # most recent period end <= today
        y, m = today.year, today.month
        if today.day != monthrange(y, m)[1]:
            y, m = (y, m - 1) if m > 1 else (y - 1, 12)
        while rule == "quarter_end" and m % 3:
            y, m = (y, m - 1) if m > 1 else (y - 1, 12)
        end = date(y, m, monthrange(y, m)[1]).isoformat()
        if last_fire is not None or end == today.isoformat():  # a new config never fires for a past period
            cands.append(end)
    cands = [d for d in cands if last_fire is None or d > last_fire]
    return max(cands) if cands else None


class ConfigStore(Protocol):
    """Where schedule configs live: one versioned JSON document per key (`arp.db.JsonDocumentRepo`)."""

    def get_with_version(self, doc_key: str) -> tuple[dict[str, Any], int] | None: ...

    def put(self, doc_key: str, payload: dict[str, Any]) -> int: ...


class IntervalScheduler:
    """Owns one automatic (scheduled) run and exposes the same entry point
    manual triggers use, so "run automatically" and "run now" never diverge
    in behavior.

    The schedule config is one row in `config_store` under `job_id`, so the API, the worker and
    the CLI share it. A running scheduler polls the row every `poll_seconds` and applies a
    change made by another process. A `<state_dir>/schedule.json` left by an older install is
    imported once, when there is no row yet; the file is never changed. Subclasses supply the
    config model, job id, defaults and the run itself.
    """

    config_cls: ClassVar[type[BaseModel]]
    job_id: ClassVar[str]

    def __init__(self, state_dir: Path, config_store: ConfigStore, poll_seconds: float = 60) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._run_task: asyncio.Task | None = None
        self._poll_task: asyncio.Task | None = None
        self._legacy_path: Path = state_dir / "schedule.json"
        self._store = config_store
        self._poll_seconds = poll_seconds
        self._seen_version: int | None = None  # version of the row this instance last wrote or applied

    def _default_config(self) -> Any:
        raise NotImplementedError

    @staticmethod
    def _calendar(config: Any) -> bool:
        return bool(getattr(config, "calendar_dates", None) or getattr(config, "calendar_rule", None))

    def _ready(self, config: Any) -> bool:
        return config.enabled

    async def _run(self, config: Any) -> None:
        """Run once and record the outcome on `config` (e.g. last_run_id);
        the caller persists it."""
        raise NotImplementedError

    def _from_payload(self, payload: dict[str, Any]) -> Any:
        try:
            return self.config_cls.model_validate(payload)
        except ValueError:
            logger.warning("Stored %s config is invalid; using the defaults", self.job_id)
            return self._default_config()

    def _read(self) -> tuple[Any, int | None]:
        """The config and the version of the row it came from (None: no row)."""
        found = self._store.get_with_version(self.job_id)
        if found is not None:
            return self._from_payload(found[0]), found[1]
        try:
            legacy = self.config_cls.model_validate_json(self._legacy_path.read_text())
        except (OSError, ValueError):
            return self._default_config(), None
        # Also on an instance that is never started (API routes): harmless, it only matters to the poll.
        self._seen_version = self._store.put(self.job_id, legacy.model_dump(mode="json"))
        return legacy, self._seen_version

    def load_config(self) -> Any:
        return self._read()[0]

    def save_config(self, config: BaseModel) -> None:
        self._write(config)
        self._apply(config)

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        config, self._seen_version = self._read()
        self._reschedule(config)
        self._poll_task = self._loop.create_task(self._poll())

    def shutdown(self) -> None:
        for task in (self._task, self._poll_task):
            if task:
                task.cancel()
        self._loop = self._task = self._poll_task = None

    def _write(self, config: BaseModel) -> None:
        self._seen_version = self._store.put(self.job_id, config.model_dump(mode="json"))

    async def _poll(self) -> None:
        """Apply a config another process saved; a missing row or an unchanged version does nothing."""
        while True:
            await asyncio.sleep(self._poll_seconds)
            try:
                seen = self._seen_version
                found = await asyncio.to_thread(self._store.get_with_version, self.job_id)
                if self._seen_version != seen:  # this instance wrote meanwhile; the next poll compares again
                    continue
                if found is not None and found[1] != self._seen_version:
                    self._seen_version = found[1]
                    self._reschedule(self._from_payload(found[0]))
            except Exception:  # noqa: BLE001 - a database blip must not end the poll
                logger.exception("Polling the %s config failed", self.job_id)

    def _apply(self, config: Any) -> None:
        # save_config comes from sync routes (threadpool) and the CLI (no loop, not started);
        # the worker's poll picks the saved row up.
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._reschedule, config)

    def _interval(self, config: Any) -> float:
        # A stored interval below 1 hour (saved before the API checked it) is read as 1 hour, never back to back.
        return 24 * 3600 if self._calendar(config) else max(config.interval_hours, 1) * 3600

    def _reschedule(self, config: Any) -> None:
        if self._task:
            self._task.cancel()
        self._task = None
        if self._loop is not None and self._ready(config):
            self._task = self._loop.create_task(self._tick(self._interval(config)))

    async def _tick(self, seconds: float) -> None:
        await asyncio.sleep(5)
        while True:
            # Shielded and reused while still running: rescheduling mid-run
            # neither kills the run in progress nor starts an overlapping one.
            if self._run_task is None or self._run_task.done():
                self._run_task = asyncio.ensure_future(self._run_scheduled())
            await asyncio.shield(self._run_task)
            await asyncio.sleep(seconds)

    def _record_outcome(self, config: Any, outcome: dict[str, Any]) -> None:
        """Store what a run changed (last_run_id, ...) on the row as it is now, so a schedule saved
        while the run was going is kept; apply that save if the poll has not done so yet."""
        found = self._store.get_with_version(self.job_id)
        current = self._from_payload(found[0]) if found else config
        saved_elsewhere = found is not None and found[1] != self._seen_version
        self._write(current.model_copy(update=outcome))
        if saved_elsewhere:
            self._reschedule(current)

    async def _run_scheduled(self) -> None:
        config = self.load_config()
        if not self._ready(config):
            return
        due = None
        if self._calendar(config):
            due = calendar_due(
                datetime.now(UTC).date(), dates=config.calendar_dates, rule=config.calendar_rule,
                last_fire=config.last_calendar_fire,
            )
            if due is None:
                return
        try:
            before = config.model_dump()
            await self._run(config)
            if due:
                config.last_calendar_fire = due
            self._record_outcome(config, {k: v for k, v in config.model_dump().items() if before.get(k) != v})
        except Exception:  # noqa: BLE001 - a scheduled run failing must not kill the scheduler
            logger.exception("Scheduled %s run failed", self.job_id)
