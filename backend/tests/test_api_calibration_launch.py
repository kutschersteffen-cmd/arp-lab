"""POST /api/calibration/runs starts its run through the job launcher, under the run lease."""
from __future__ import annotations

from arp.api.routers import calibration as router
from arp.storage.run_store import RunStore


async def test_calibration_run_is_launched_under_the_run_lease(tmp_path, pg, monkeypatch):
    run_store = RunStore(pg, tmp_path / "runs")
    launched = []
    monkeypatch.setattr(router, "get_job_launcher",
                        lambda: type("L", (), {"launch": lambda _s, rid, job, run_store: launched.append((rid, run_store))})())
    out = await router.start_calibration_run(run_store=run_store, registry=None)
    assert launched == [(out["run_id"], run_store)]
