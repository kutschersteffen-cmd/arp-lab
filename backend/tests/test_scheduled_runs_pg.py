"""Scheduled runs, slice 5 (spec argus-run-backend): schedule formats and slots, the API, and the tick that starts due
schedules."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store, settings_dep
from arp.api.main import app
from arp.argus import scheduled_start
from arp.argus.scheduled_runs import check_schedule, next_slot, run_due
from arp.argus.start_request import StartRequest
from arp.config import Settings
from arp.db.session import transaction
from arp.db.trace_models import ScheduledRun
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import run_lease
from arp.schemas.common import CompanyRef, JobStatus
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition

BERLIN = ZoneInfo("Europe/Berlin")


def _utc(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


def _berlin(*args) -> datetime:
    return datetime(*args, tzinfo=BERLIN).astimezone(UTC)


def _schema() -> DataPointSchema:
    field = FieldDefinition(
        name="green_capex_usd_m", description="Green capex in USD millions.", data_type=FieldDataType.CURRENCY_AMOUNT,
        unit="USD millions", extraction_instructions="Find the green capex figure.", seed_keywords=["green capex"])
    return DataPointSchema(name="Green Capex", fields=[field])


def _body(schedule: str = "daily 06:00", **extra) -> dict:
    request = StartRequest(profile="custom", datapoint_schema=_schema(), trial=True,
                           companies=[CompanyRef(company_id="c1", name="Acme")])
    return {"name": "Nightly", "start_request": request.model_dump(mode="json"), "schedule": schedule, **extra}


# --- formats and slots (no database) ---

@pytest.mark.parametrize("schedule", ["daily 06:00", "weekly Mon 06:00", "weekly Sun 23:59", "monthly 1 00:00", "monthly 28 06:00"])
def test_valid_formats(schedule):
    assert check_schedule(schedule) == schedule


@pytest.mark.parametrize("schedule", [
    "monthly 30 06:00", "monthly 0 06:00", "daily 24:00", "daily 6:00", "daily 06:60", "weekly Monday 06:00",
    "weekly mon 06:00", "hourly 06:00", "daily 06:00 ", "", "daily"])
def test_invalid_formats(schedule):
    with pytest.raises(ValueError):
        check_schedule(schedule)


def test_daily_slot_is_in_berlin_time():
    assert next_slot("daily 06:00", _utc(2026, 1, 10, 4, 59)) == _utc(2026, 1, 10, 5, 0)  # winter: UTC+1
    assert next_slot("daily 06:00", _utc(2026, 7, 10, 3, 0)) == _utc(2026, 7, 10, 4, 0)  # summer: UTC+2


def test_slot_is_strictly_after():
    assert next_slot("daily 06:00", _utc(2026, 1, 10, 5, 0)) == _utc(2026, 1, 11, 5, 0)


def test_weekly_slot():
    assert next_slot("weekly Fri 06:00", _utc(2026, 12, 7, 12, 0)) == _berlin(2026, 12, 11, 6, 0)  # 2026-12-07 is a Monday
    assert next_slot("weekly Mon 06:00", _utc(2026, 12, 7, 12, 0)) == _berlin(2026, 12, 14, 6, 0)


def test_monthly_slot():
    assert next_slot("monthly 15 06:00", _utc(2026, 12, 7, 12, 0)) == _berlin(2026, 12, 15, 6, 0)
    assert next_slot("monthly 5 06:00", _utc(2026, 12, 7, 12, 0)) == _berlin(2027, 1, 5, 6, 0)
    assert next_slot("monthly 28 06:00", _utc(2026, 1, 31, 12, 0)) == _berlin(2026, 2, 28, 6, 0)


# --- the API ---

@pytest.fixture
def api(run_store, tmp_path):
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs")
    app.dependency_overrides[get_run_store] = lambda: run_store
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[current_user] = lambda: Principal(user_id="a", name="A", role="analyst")
    yield TestClient(app)
    for dep in (get_run_store, settings_dep, current_user):
        app.dependency_overrides.pop(dep, None)


@pytest.mark.usefixtures("pg")
def test_create_returns_the_stored_row(api):  # AC-26
    before = datetime.now(UTC)
    row = api.post("/api/argus/schedules", json=_body("daily 06:00")).json()
    assert set(row) == {"schedule_id", "name", "schedule", "enabled", "next_run_at", "last_run_id"}
    assert (row["name"], row["schedule"], row["enabled"], row["last_run_id"]) == ("Nightly", "daily 06:00", True, None)
    nxt = datetime.fromisoformat(row["next_run_at"])
    assert nxt.utcoffset() == timedelta(0)
    local = nxt.astimezone(BERLIN)
    assert (local.hour, local.minute) == (6, 0) and nxt > before and nxt - before <= timedelta(hours=24)
    assert api.get("/api/argus/schedules").json() == [row]


@pytest.mark.usefixtures("pg")
@pytest.mark.parametrize("schedule", ["monthly 30 06:00", "every day"])
def test_create_refuses_a_bad_schedule(api, schedule):  # AC-40
    assert api.post("/api/argus/schedules", json=_body(schedule)).status_code == 422
    assert api.get("/api/argus/schedules").json() == []


@pytest.mark.usefixtures("pg")
def test_create_needs_name_request_and_schedule(api):
    for missing in ("name", "start_request", "schedule"):
        body = _body() | {missing: None}
        del body[missing]
        assert api.post("/api/argus/schedules", json=body).status_code == 422


@pytest.mark.usefixtures("pg")
def test_create_refuses_a_request_without_one_schema(api):
    both = _body()
    both["start_request"]["schema_ref"] = {"schema_id": "s", "version": 1}
    none = _body()
    none["start_request"]["datapoint_schema"] = None
    plan_ref = _body()
    plan_ref["start_request"] |= {"profile": "transition_plan", "datapoint_schema": None, "schema_ref": {"schema_id": "s", "version": 1}}
    for body in (both, none, plan_ref):
        assert api.post("/api/argus/schedules", json=body).status_code == 400


@pytest.mark.usefixtures("pg")
def test_create_refuses_a_request_without_companies(api):
    body = _body()
    body["start_request"]["companies"] = []
    assert api.post("/api/argus/schedules", json=body).status_code == 400


@pytest.mark.usefixtures("pg")
def test_a_viewer_cannot_write(api):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert api.post("/api/argus/schedules", json=_body()).status_code == 403
    assert api.get("/api/argus/schedules").status_code == 200


@pytest.mark.usefixtures("pg")
def test_patch_and_delete(api):
    created = api.post("/api/argus/schedules", json=_body("daily 06:00")).json()
    url = f"/api/argus/schedules/{created['schedule_id']}"

    renamed = api.patch(url, json={"name": "Weekly check"}).json()
    assert renamed["name"] == "Weekly check" and renamed["next_run_at"] == created["next_run_at"]

    changed = api.patch(url, json={"schedule": "weekly Fri 07:30"}).json()
    local = datetime.fromisoformat(changed["next_run_at"]).astimezone(BERLIN)
    assert (local.strftime("%a %H:%M"), changed["schedule"]) == ("Fri 07:30", "weekly Fri 07:30")

    assert api.patch(url, json={"schedule": "monthly 30 06:00"}).status_code == 422
    assert api.patch(url, json={"enabled": False}).json()["enabled"] is False

    assert api.delete(url).status_code == 204
    assert api.get("/api/argus/schedules").json() == []
    assert api.patch(url, json={"name": "x"}).status_code == 404
    assert api.delete(url).status_code == 404


# --- the tick ---

NOW = _utc(2026, 12, 7, 12, 0)


def _add(schedule_id="sch_1", *, next_run_at=NOW - timedelta(days=2), enabled=True, last_run_id=None, schedule="daily 06:00"):
    request = StartRequest(profile="custom", datapoint_schema=_schema(), trial=True,
                           companies=[CompanyRef(company_id="c1", name="Acme")])
    with transaction() as s:
        s.add(ScheduledRun(schedule_id=schedule_id, name=schedule_id, start_request=request.model_dump(mode="json"),
                           schedule=schedule, enabled=enabled, next_run_at=next_run_at, last_run_id=last_run_id))


def _row(schedule_id="sch_1") -> ScheduledRun:
    with transaction() as s:
        row = s.get(ScheduledRun, schedule_id)
        s.expunge(row)
        return row


class _Starter:
    def __init__(self, run_store):
        self.run_store, self.calls = run_store, []

    def __call__(self, req, row):
        self.calls.append((req, row.schedule_id))
        return JobManager(self.run_store).create_run("extraction", {}, 1).run_id


@pytest.mark.usefixtures("pg")
def test_a_due_schedule_starts_one_run(run_store):  # AC-27
    _add()
    start = _Starter(run_store)
    started = run_due(run_store, start, NOW)
    assert len(started) == 1 and len(start.calls) == 1
    req, schedule_id = start.calls[0]
    assert schedule_id == "sch_1" and req.companies[0].company_id == "c1" and req.datapoint_schema.name == "Green Capex"
    row = _row()
    assert row.last_run_id == started[0] and row.next_run_at == _berlin(2026, 12, 8, 6, 0)  # not two runs for two missed days
    assert run_due(run_store, start, NOW) == []  # nothing is due any more


@pytest.mark.usefixtures("pg")
def test_a_schedule_not_due_or_disabled_does_not_start(run_store):
    _add("later", next_run_at=NOW + timedelta(minutes=1))
    _add("off", enabled=False)
    start = _Starter(run_store)
    assert run_due(run_store, start, NOW) == [] and start.calls == []
    assert _row("off").next_run_at == NOW - timedelta(days=2)


@pytest.mark.usefixtures("pg")
def test_a_still_running_last_run_skips_the_slot(run_store):  # AC-28
    running = JobManager(run_store).create_run("extraction", {}, 1).run_id
    _add(last_run_id=running)
    start = _Starter(run_store)
    with run_lease(run_store, running):  # a worker holds the run
        assert run_due(run_store, start, NOW) == [] and start.calls == []
        assert run_store.load_manifest(running).params["skipped_slots"] == 1
        row = _row()
        assert row.last_run_id == running and row.next_run_at == _berlin(2026, 12, 8, 6, 0)

        _add("sch_2", next_run_at=NOW - timedelta(days=1), last_run_id=running)  # a second skip adds up
        run_due(run_store, start, NOW)
        assert run_store.load_manifest(running).params["skipped_slots"] == 2


@pytest.mark.usefixtures("pg")
def test_a_run_left_running_by_a_dead_worker_does_not_skip_for_good(run_store):
    stale = JobManager(run_store).create_run("extraction", {}, 1).run_id  # status running, nobody holds its lease
    _add(last_run_id=stale)
    assert len(run_due(run_store, _Starter(run_store), NOW)) == 1
    assert "skipped_slots" not in run_store.load_manifest(stale).params


@pytest.mark.usefixtures("pg")
def test_a_finished_last_run_does_not_skip(run_store):
    jobs = JobManager(run_store)
    done = jobs.create_run("extraction", {}, 1).run_id
    jobs.finish_run(done)
    assert run_store.load_manifest(done).status == JobStatus.COMPLETED
    _add(last_run_id=done)
    assert len(run_due(run_store, _Starter(run_store), NOW)) == 1


@pytest.mark.usefixtures("pg")
def test_a_failing_start_does_not_stop_the_others(run_store):
    _add("a", next_run_at=NOW - timedelta(hours=2))
    _add("b", next_run_at=NOW - timedelta(hours=1))
    good = _Starter(run_store)

    def start(req, row):
        if row.schedule_id == "a":
            raise RuntimeError("no schema")
        return good(req, row)

    assert len(run_due(run_store, start, NOW)) == 1
    assert _row("a").last_run_id is None and _row("a").next_run_at == _berlin(2026, 12, 8, 6, 0)
    assert _row("b").last_run_id is not None


@pytest.mark.usefixtures("pg")
def test_start_scheduled_run_writes_what_a_restart_reads(run_store, tmp_path, monkeypatch):
    launched = []

    class _Launcher:
        def launch(self, run_id, job, *, run_store=None):
            launched.append(run_id)

    monkeypatch.setattr(scheduled_start, "get_job_launcher", lambda: _Launcher())
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                        documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "disc",
                        schema_registry_dir=tmp_path / "schemas")
    _add()
    row = _row()
    req = StartRequest.model_validate(row.start_request)
    run_id = scheduled_start.start_scheduled_run(req, row, settings, run_store)

    assert launched == [run_id]
    manifest = run_store.load_manifest(run_id)
    assert manifest.params["started_by"] == "schedule:sch_1"
    saved = StartRequest.model_validate_json((run_store.run_dir(run_id) / "start_request.json").read_text())
    assert saved.companies == req.companies and (run_store.run_dir(run_id) / "step_settings.json").is_file()


@pytest.mark.usefixtures("pg")
def test_a_batch_schedule_marks_its_run_as_batch(run_store, tmp_path, monkeypatch):
    monkeypatch.setattr(scheduled_start, "get_job_launcher", lambda: type("L", (), {"launch": lambda self, *a, **k: None})())
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                        documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "disc",
                        schema_registry_dir=tmp_path / "schemas")
    _add()
    row = _row()
    req = StartRequest.model_validate(row.start_request).model_copy(update={"batch": True})
    run_id = scheduled_start.start_scheduled_run(req, row, settings, run_store)
    assert run_store.load_manifest(run_id).params["batch"] is True
