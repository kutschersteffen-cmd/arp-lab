"""POST /api/extraction/batches: one start request split into sub-runs that run one after another, and the Argus run list."""

import asyncio

import pytest

from arp.api import run_scheduling
from arp.api.auth import Principal
from arp.api.routers import argus, extraction
from arp.config import Settings
from arp.job_runtime import batches
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import LocalJobLauncher
from arp.schemas.common import CompanyRef, JobStatus
from arp.storage.run_store import RunStore

SCHEMA = {"schema_id": "s", "name": "S", "fields": []}
PRINCIPAL = Principal(user_id="u-1", name="Alice", role="analyst")


class Env:
    def __init__(self, store: RunStore, settings: Settings) -> None:
        self.store, self.settings = store, settings
        self.launcher = LocalJobLauncher(lambda: store)
        self.events: list[tuple[str, str]] = []
        self.fail: set[int] = set()  # first company number (1-based) of a sub-run that raises
        self.gate: asyncio.Event | None = None  # the first sub-run waits on it

    async def start(self, n: int, size: int) -> dict:
        req = extraction.BatchStartRequest(
            profile="custom", datapoint_schema=SCHEMA, trial=True, batch_size=size,
            companies=[CompanyRef(company_id=f"c{i}", name=f"Co {i}") for i in range(1, n + 1)],
        )
        return await extraction.start_extraction_batch(
            req, settings=self.settings, run_store=self.store, registry=None, xbrl_source=None, principal=PRINCIPAL
        )

    async def execute(self, run_id, schema, companies, **_kw) -> None:
        self.events.append(("start", run_id))
        if self.gate is not None and companies[0].company_id == "c1":
            await self.gate.wait()
        await asyncio.sleep(0)
        if int(companies[0].company_id[1:]) in self.fail:
            raise RuntimeError("provider down")
        jobs = JobManager(self.store)
        jobs.record_progress(run_id, completed_delta=len(companies))
        jobs.finish_run(run_id)
        self.events.append(("end", run_id))


@pytest.fixture
def env(pg, tmp_path, monkeypatch):
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")
    e = Env(RunStore(pg, settings.runs_dir), settings)
    for module in (run_scheduling, extraction, batches):
        monkeypatch.setattr(module, "get_job_launcher", lambda: e.launcher)
    monkeypatch.setattr(
        extraction, "create_extraction_run",
        lambda _schema, companies, _settings, store, **kw: JobManager(store).create_run("extraction", kw.get("extra_params") or {}, len(companies)).run_id,
    )
    monkeypatch.setattr(extraction, "execute_extraction_run", e.execute)
    monkeypatch.setattr(extraction, "review_after_run", lambda *_a: None)
    return e


def _status(env: Env, run_id: str) -> JobStatus:
    return env.store.load_manifest(run_id).status


def test_batch_splits_in_order_and_runs_one_after_another(env):
    async def go():
        started = await env.start(5, 2)
        assert [env.store.load_manifest(r).params["batch_index"] for r in started["run_ids"]] == [0, 1, 2]
        assert [env.store.load_manifest(r).company_count for r in started["run_ids"]] == [2, 2, 1]
        await env.launcher.drain()
        return started

    started = asyncio.run(go())
    ids = started["run_ids"]
    assert env.events == [(kind, r) for r in ids for kind in ("start", "end")]  # never two at once
    assert all(_status(env, r) == JobStatus.COMPLETED for r in ids)
    assert env.store.load_manifest(ids[1]).params["batch_size"] == 2


def test_sub_runs_wait_pending_until_their_turn(env):
    async def go():
        env.gate = asyncio.Event()
        started = await env.start(4, 2)
        await asyncio.sleep(0.05)
        waiting = (_status(env, started["run_ids"][0]), _status(env, started["run_ids"][1]))
        env.gate.set()
        await env.launcher.drain()
        return waiting

    assert asyncio.run(go()) == (JobStatus.RUNNING, JobStatus.PENDING)


def test_a_failed_sub_run_does_not_stop_the_batch(env):
    async def go():
        env.fail = {1}
        started = await env.start(4, 2)
        await env.launcher.drain()
        return started["run_ids"]

    first, second = asyncio.run(go())
    assert (_status(env, first), _status(env, second)) == (JobStatus.FAILED, JobStatus.COMPLETED)


def test_cancel_stops_the_running_sub_run_and_cancels_the_pending_ones(env):
    async def go():
        env.gate = asyncio.Event()
        started = await env.start(5, 2)
        await asyncio.sleep(0.05)
        cancelled = await extraction.cancel_extraction_batch(started["batch_id"], run_store=env.store)
        env.gate.set()
        await env.launcher.drain()
        return started["run_ids"], cancelled

    ids, cancelled = asyncio.run(go())
    assert cancelled["cancelling"] == [ids[0]]
    assert [_status(env, r) for r in ids[1:]] == [JobStatus.CANCELLED, JobStatus.CANCELLED]
    assert [e for e in env.events if e[1] in ids[1:]] == []
    assert env.store.read_results(ids[1]) == []


def test_a_pending_sub_run_cancelled_on_its_own_ends_cancelled(env):
    async def go():
        env.gate = asyncio.Event()
        started = await env.start(6, 2)
        await asyncio.sleep(0.05)
        JobManager(env.store).request_cancel(started["run_ids"][1])  # what /api/runs/{id}/cancel does
        env.gate.set()
        await env.launcher.drain()
        return started["run_ids"]

    ids = asyncio.run(go())
    assert [_status(env, r) for r in ids] == [JobStatus.COMPLETED, JobStatus.CANCELLED, JobStatus.COMPLETED]
    assert not [e for e in env.events if e[1] == ids[1]]


def test_cancel_of_an_unknown_batch_is_404(env):
    with pytest.raises(extraction.HTTPException) as err:
        asyncio.run(extraction.cancel_extraction_batch("bat_nope", run_store=env.store))
    assert err.value.status_code == 404


def test_run_list_groups_a_batch_and_filters_by_status(env):
    jobs = JobManager(env.store)

    def single(review: int) -> str:
        run = jobs.create_run("extraction", {}, 3)
        jobs.record_progress(run.run_id, completed_delta=3, review_delta=review)
        jobs.finish_run(run.run_id)
        return run.run_id

    with_review, clean = single(2), single(0)

    async def go():
        started = await env.start(5, 2)
        await env.launcher.drain()
        return started

    started = asyncio.run(go())
    rows = argus.list_argus_runs(status=None, limit=50, cursor=0, run_store=env.store)["runs"]
    batch = next(r for r in rows if r["batch_id"] == started["batch_id"])
    assert (batch["status"], batch["company_count"], len(batch["children"])) == ("completed", 5, 3)
    assert [r["batch_id"] for r in rows if r["batch_id"]] == [started["batch_id"]]  # sub-runs only as children

    def listed(status):
        return {r.get("run_id") for r in argus.list_argus_runs(status=status, limit=50, cursor=0, run_store=env.store)["runs"]}

    assert with_review in listed("review") and clean not in listed("review")
    assert clean in listed("completed") and with_review not in listed("completed")


def test_run_list_pages_newest_first(env):
    jobs = JobManager(env.store)
    ids = [jobs.create_run("extraction", {}, 1).run_id for _ in range(3)]
    page = argus.list_argus_runs(status=None, limit=2, cursor=0, run_store=env.store)
    assert [r["run_id"] for r in page["runs"]] == ids[::-1][:2] and page["next_cursor"] == 2
    rest = argus.list_argus_runs(status=None, limit=2, cursor=2, run_store=env.store)
    assert [r["run_id"] for r in rest["runs"]] == ids[:1] and rest["next_cursor"] is None
