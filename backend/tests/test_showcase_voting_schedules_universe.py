"""Spec showcase-stewardship-fixes, PR B: override reason, schedule interval, universe upload errors."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api import deps
from arp.api.routers import calibration, taxonomy_researcher, universe
from arp.config import Settings
from arp.runtime import schedulers
from arp.schemas.calibration import CalibrationScheduleConfig
from tests.schedule_store import FakeScheduleStore
from tests.test_interval_scheduler import _Scheduler, _settings

# --- G13: schedule interval of at least 1 hour (AC-156..161, 172) ---


def _schedule_client(tmp_path) -> TestClient:
    settings = Settings(calibration_agent_state_dir=tmp_path / "cal", taxonomy_researcher_state_dir=tmp_path / "tax")
    app = FastAPI()
    app.include_router(calibration.router)
    app.include_router(taxonomy_researcher.router)
    cal = _Scheduler(settings)
    app.dependency_overrides[schedulers.get_calibration_scheduler] = lambda: cal
    tax = taxonomy_researcher.TaxonomyResearcherScheduler(settings, None, None, lambda: None, None, config_store=FakeScheduleStore())
    app.dependency_overrides[schedulers.get_taxonomy_researcher_scheduler] = lambda: tax
    return TestClient(app)


def test_calibration_interval_below_one_hour_is_refused(tmp_path):  # AC-156, 157, 158, 160
    client = _schedule_client(tmp_path)
    before = client.get("/api/calibration/schedule").json()
    for enabled in (True, False):
        res = client.put("/api/calibration/schedule", json={"enabled": enabled, "interval_hours": 0})
        assert (res.status_code, res.json()["detail"]) == (422, "Interval must be at least 1 hour.")
    assert client.get("/api/calibration/schedule").json() == before
    for hours in (1, 1.5):
        assert client.put("/api/calibration/schedule", json={"enabled": False, "interval_hours": hours}).status_code == 200
        assert client.get("/api/calibration/schedule").json()["interval_hours"] == hours


def test_taxonomy_researcher_interval_below_one_hour_is_refused(tmp_path):  # AC-159
    client = _schedule_client(tmp_path)
    for hours in (0, 0.5):
        res = client.put("/api/taxonomy-researcher/schedule", json={"enabled": True, "interval_hours": hours})
        assert res.status_code == 422


def test_stored_zero_interval_loads_and_runs_hourly(tmp_path, monkeypatch):  # AC-161, 172
    (tmp_path / "schedule.json").write_text(json.dumps({"enabled": True, "interval_hours": 0}))
    s = _Scheduler(_settings(tmp_path))
    app = FastAPI()
    app.include_router(calibration.router)
    app.dependency_overrides[schedulers.get_calibration_scheduler] = lambda: s
    res = TestClient(app).get("/api/calibration/schedule")
    assert (res.status_code, res.json()["interval_hours"]) == (200, 0)
    assert s._store.rows["calibration-agent-schedule"][0]["interval_hours"] == 0

    sleeps, runs = [], []
    real_sleep = asyncio.sleep

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) > 2:
            raise asyncio.CancelledError
        await real_sleep(0)

    async def run(config):
        runs.append(1)

    s._run = run
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(s._tick(s._interval(s.load_config())))
    assert sleeps[1] >= 3600  # no second run within an hour of the first
    assert CalibrationScheduleConfig.model_validate(s._store.rows["calibration-agent-schedule"][0]).interval_hours == 0


# --- G13: universe upload errors (AC-165..168) ---


def _upload(tmp_path, name: str, text: str):
    app = FastAPI()
    app.include_router(universe.router)
    app.dependency_overrides[deps.settings_dep] = lambda: Settings(runs_dir=tmp_path)
    return TestClient(app).post("/api/universe/upload", files={"file": (name, text.encode())})


@pytest.mark.parametrize(
    ("name", "text", "detail"),
    [
        ("u.csv", "name\nAcme\n", "Row 1: company_id is required."),
        ("u.csv", "company_id,name\nA,Acme\n,Beta\n,Gamma\n", "Row 2: company_id is required."),
    ],
)
def test_universe_names_the_first_bad_row(tmp_path, name, text, detail):  # AC-165, 166
    res = _upload(tmp_path, name, text)
    assert (res.status_code, res.json()["detail"]) == (422, detail)


def test_universe_bad_value_is_named_without_pydantic_text(tmp_path):  # AC-167
    res = _upload(tmp_path, "u.json", json.dumps([{"company_id": "A", "name": 5}]))
    detail = res.json()["detail"]
    assert res.status_code == 422 and detail.startswith("Row 1: name is not valid")
    assert not any(s in detail for s in ("pydantic", "input_value", "validation error"))


def test_good_universe_still_uploads(tmp_path):  # AC-168 (must not change)
    res = _upload(tmp_path, "u.csv", "company_id,name\nA,Acme\n")
    assert res.status_code == 200 and res.json()["company_count"] == 1 and "path" in res.json() and "sample" in res.json()
