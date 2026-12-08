import asyncio
import json

import pytest
from pydantic import BaseModel, ValidationError

from arp.agents.calibration_agent import CalibrationAgentScheduler
from arp.agents.taxonomy_researcher import TaxonomyResearcherScheduler
from arp.config import Settings
from arp.discovery.scheduler import DiscoveryScheduler
from arp.emerging_themes.scheduler import EmergingThemesScheduler, LightScanScheduler
from arp.orchestration.publishing_scheduler import PublishingScheduler
from arp.platform import interval_scheduler
from arp.platform.interval_scheduler import IntervalScheduler
from arp.portfolio.monitoring.scheduler import PortfolioMonitoringScheduler
from arp.review.analytics import ReviewAnalyticsScheduler
from arp.schemas.calibration import CalibrationScheduleConfig
from tests.schedule_store import FakeScheduleStore


class _Scheduler(CalibrationAgentScheduler):
    def __init__(self, settings: Settings, fail: bool = False, store: FakeScheduleStore | None = None) -> None:
        super().__init__(settings, run_store=None, registry=None, config_store=store or FakeScheduleStore())
        self.fail = fail

    async def _run(self, config: CalibrationScheduleConfig) -> None:
        if self.fail:
            raise RuntimeError("boom")
        config.last_run_id = "run-1"


def _settings(tmp_path) -> Settings:
    return Settings(calibration_agent_state_dir=tmp_path, calibration_agent_schedule_enabled=False)


async def test_defaults_come_from_settings_until_a_config_is_saved(tmp_path):
    s = _Scheduler(_settings(tmp_path))
    assert s.load_config() == CalibrationScheduleConfig(enabled=False, interval_hours=24.0)
    s.start()
    assert s._task is None

    s.save_config(CalibrationScheduleConfig(enabled=True, interval_hours=6))
    await asyncio.sleep(0)
    assert s.load_config().interval_hours == 6
    assert s._task is not None and s._interval(s.load_config()) == 6 * 3600

    s.save_config(CalibrationScheduleConfig(enabled=False))
    await asyncio.sleep(0)
    assert s._task is None
    s.shutdown()


async def test_tick_runs_immediately_then_every_interval(tmp_path, monkeypatch):
    s = _Scheduler(_settings(tmp_path))
    s._write(CalibrationScheduleConfig(enabled=True))
    runs, sleeps = [], []
    real_sleep = asyncio.sleep

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) > 2:
            raise asyncio.CancelledError
        await real_sleep(0)

    async def run(config):
        runs.append(1)
        config.last_run_id = "r"

    s._run = run
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    with pytest.raises(asyncio.CancelledError):
        await s._tick(3600)
    assert sleeps == [5, 3600, 3600] and len(runs) == 2


def test_corrupt_config_falls_back_to_defaults(tmp_path):  # AC-8
    (tmp_path / "schedule.json").write_text("not json")
    s = _Scheduler(_settings(tmp_path))
    assert s.load_config() == CalibrationScheduleConfig(enabled=False, interval_hours=24.0)
    assert s._store.rows == {}


def test_a_saved_schedule_is_read_by_a_scheduler_with_another_state_dir(tmp_path):  # AC-4
    store = FakeScheduleStore()
    _Scheduler(_settings(tmp_path / "a"), store=store).save_config(CalibrationScheduleConfig(enabled=True, interval_hours=6))
    loaded = _Scheduler(_settings(tmp_path / "b"), store=store).load_config()
    assert (loaded.enabled, loaded.interval_hours) == (True, 6.0)


def test_an_old_schedule_file_is_imported_once_and_left_alone(tmp_path):  # AC-5, 6, 7
    file = tmp_path / "schedule.json"
    file.write_text(json.dumps({"enabled": False, "interval_hours": 12}))
    before = file.read_bytes()
    s = _Scheduler(_settings(tmp_path))
    assert s.load_config().interval_hours == 12.0
    assert s._store.rows["calibration-agent-schedule"][0]["interval_hours"] == 12.0
    file.write_text(json.dumps({"enabled": False, "interval_hours": 3}))  # a later edit of the file is ignored
    assert s.load_config().interval_hours == 12.0
    file.write_bytes(before)
    s.save_config(CalibrationScheduleConfig(interval_hours=5))
    assert file.read_bytes() == before


def test_every_scheduler_saves_under_its_own_key(tmp_path):  # AC-11
    store = FakeScheduleStore()
    settings = Settings(emerging_themes_state_dir=tmp_path)
    for sched in (
        _Scheduler(settings, store=store),
        TaxonomyResearcherScheduler(settings, None, None, None, None, config_store=store),
        DiscoveryScheduler(settings, None, config_store=store),
        PublishingScheduler(settings, None, None, config_store=store),
        ReviewAnalyticsScheduler(settings, None, config_store=store),
        PortfolioMonitoringScheduler(settings, None, config_store=store),
        EmergingThemesScheduler(settings, None, None, None, config_store=store),
        LightScanScheduler(settings, None, config_store=store),
    ):
        sched.save_config(sched._default_config())
    assert sorted(store.rows) == sorted([
        "calibration-agent-schedule", "taxonomy-researcher-schedule", "discovery-schedule", "publishing-schedule",
        "review-analytics-schedule", "portfolio-monitoring-schedule", "emerging-themes-schedule",
        "emerging-themes-light-scan",
    ])


def test_poll_setting_defaults_to_60_and_refuses_zero(monkeypatch):  # AC-23, 24
    monkeypatch.delenv("ARP_SCHEDULE_POLL_SECONDS", raising=False)
    assert Settings().schedule_poll_seconds == 60
    monkeypatch.setenv("ARP_SCHEDULE_POLL_SECONDS", "0")
    with pytest.raises(ValidationError):
        Settings()


class _Cfg(BaseModel):
    enabled: bool = False
    interval_hours: float = 24.0
    last_run_id: str | None = None


class _Counting(IntervalScheduler):
    config_cls = _Cfg
    job_id = "counting"

    def __init__(self, tmp_path, store) -> None:
        super().__init__(tmp_path, store, poll_seconds=1)
        self.runs = 0

    def _default_config(self) -> _Cfg:
        return _Cfg()

    async def _run(self, config: _Cfg) -> None:
        self.runs += 1
        config.last_run_id = f"run-{self.runs}"


@pytest.fixture
def fast_clock(monkeypatch):
    """Runs the scheduler's sleeps (poll 1 s, first run after 5 s) 50 times faster; returns the real sleep."""
    real = asyncio.sleep

    async def fast(seconds, *args):
        await real(seconds / 50, *args)

    monkeypatch.setattr(interval_scheduler.asyncio, "sleep", fast)
    return real


async def _until(real_sleep, condition, seconds: float = 5.0) -> None:
    """Wait (real time) until `condition()` holds; fail after `seconds`, however loaded the machine is."""
    for _ in range(int(seconds / 0.01)):
        if condition():
            return
        await real_sleep(0.01)
    raise AssertionError("condition not met in time")


async def test_a_running_scheduler_applies_a_schedule_saved_by_another_process(tmp_path, fast_clock):  # AC-9
    store = FakeScheduleStore()
    running = _Counting(tmp_path, store)
    running.start()
    assert running._task is None
    _Counting(tmp_path, store).save_config(_Cfg(enabled=True, interval_hours=1))
    await _until(fast_clock, lambda: running.runs == 1)
    running.shutdown()


async def test_a_scheduler_ignores_its_own_writes_when_polling(tmp_path, fast_clock):  # AC-10
    store = FakeScheduleStore()
    store.put("counting", {"enabled": True, "interval_hours": 1})
    s = _Counting(tmp_path, store)
    s.start()
    await _until(fast_clock, lambda: store.rows["counting"][0].get("last_run_id") == "run-1")
    reads = store.reads
    await _until(fast_clock, lambda: store.reads >= reads + 5)  # several polls after the run's own write
    assert s.runs == 1
    s.shutdown()


async def test_a_missing_row_is_ignored_by_the_poll(tmp_path, fast_clock):
    s = _Counting(tmp_path, FakeScheduleStore())
    s.start()
    await _until(fast_clock, lambda: s._store.reads >= 5)
    assert s._task is None and s._store.rows == {}
    s.shutdown()


async def test_scheduled_run_persists_outcome_and_survives_failure(tmp_path):
    s = _Scheduler(_settings(tmp_path))
    s._write(CalibrationScheduleConfig(enabled=True))
    await s._run_scheduled()
    assert s.load_config().last_run_id == "run-1"

    failing = _Scheduler(_settings(tmp_path), fail=True, store=s._store)
    await failing._run_scheduled()  # must not raise
    assert failing.load_config().last_run_id == "run-1"


async def test_disabled_schedule_does_not_run(tmp_path):
    s = _Scheduler(_settings(tmp_path))
    s._write(CalibrationScheduleConfig(enabled=False))
    await s._run_scheduled()
    assert s.load_config().last_run_id is None


def test_schedule_route_saves_one_row_in_postgres(pg, tmp_path):  # AC-2, 3 against the real repo
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from arp.api.routers import calibration
    from arp.db.json_document_repo import JsonDocumentRepo
    from arp.runtime import schedulers

    repo = JsonDocumentRepo(pg, "schedules")
    sched = CalibrationAgentScheduler(_settings(tmp_path), None, None, config_store=repo)
    app = FastAPI()
    app.include_router(calibration.router)
    app.dependency_overrides[schedulers.get_calibration_scheduler] = lambda: sched
    client = TestClient(app)
    assert client.get("/api/calibration/schedule").json() == {"enabled": False, "interval_hours": 24.0, "last_run_id": None}
    assert client.put("/api/calibration/schedule", json={"enabled": True, "interval_hours": 6}).status_code == 200
    body = client.get("/api/calibration/schedule").json()
    assert (body["enabled"], body["interval_hours"]) == (True, 6.0)
    assert repo.list_keys() == ["calibration-agent-schedule"]
    assert repo.get("calibration-agent-schedule")["interval_hours"] == 6.0


def test_an_invalid_stored_config_reads_as_the_defaults(tmp_path):
    s = _Scheduler(_settings(tmp_path))
    s._store.put("calibration-agent-schedule", {"enabled": "maybe"})
    assert s.load_config() == CalibrationScheduleConfig(enabled=False, interval_hours=24.0)


async def test_a_failing_poll_does_not_end_the_poll(tmp_path, fast_clock):
    store = FakeScheduleStore()
    s = _Counting(tmp_path, store)
    s.start()
    real_get = store.get_with_version
    calls = []

    def flaky(key):
        calls.append(key)
        if len(calls) == 1:
            raise RuntimeError("db down")
        return real_get(key)

    store.get_with_version = flaky
    await _until(fast_clock, lambda: len(calls) >= 2)
    s.shutdown()


async def test_a_schedule_saved_during_a_run_survives_the_runs_write(tmp_path, fast_clock):
    store = FakeScheduleStore()
    store.put("counting", {"enabled": True, "interval_hours": 1})
    gate, started = asyncio.Event(), asyncio.Event()

    class _Slow(_Counting):
        async def _run(self, config: _Cfg) -> None:
            started.set()
            await gate.wait()
            await super()._run(config)

    s = _Slow(tmp_path, store)
    s.start()
    await asyncio.wait_for(started.wait(), 5)  # the first run is in progress
    _Counting(tmp_path, store).save_config(_Cfg(enabled=False, interval_hours=1))
    await _until(fast_clock, lambda: s._task is None)  # the poll applied it: no further run is scheduled
    gate.set()
    await _until(fast_clock, lambda: store.rows["counting"][0].get("last_run_id") == "run-1")
    assert store.rows["counting"][0]["enabled"] is False
    assert store.rows["counting"][0]["last_run_id"] == "run-1"
    s.shutdown()


async def test_a_save_after_the_last_poll_is_applied_when_the_run_ends(tmp_path):
    store = FakeScheduleStore()
    store.put("counting", {"enabled": True, "interval_hours": 1})
    s = _Counting(tmp_path, store)
    s._loop = asyncio.get_running_loop()
    s._reschedule(s.load_config())
    assert s._task is not None
    store.put("counting", {"enabled": False, "interval_hours": 1})  # saved elsewhere, not polled yet
    await s._run_scheduled()  # reads the disabled row: no run
    assert s.runs == 0
    store.put("counting", {"enabled": True, "interval_hours": 1})
    s._run = _save_disable_then_run(s, store)
    await s._run_scheduled()
    assert s._task is None  # applied at the end of the run
    assert store.rows["counting"][0]["enabled"] is False and store.rows["counting"][0]["last_run_id"] == "run-x"
    s.shutdown()


def _save_disable_then_run(s, store):
    async def run(config):
        store.put("counting", {"enabled": False, "interval_hours": 1})
        config.last_run_id = "run-x"

    return run
