"""FlowStore on Postgres (spec postgres-only-state, slice 2): concurrent updates, missing flows, the one-time file import."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

import arp.argus.flows as flows_module
from arp.argus.flows import ArgusFlow, FlowStore, SkippedUpload
from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo

ANALYST = Principal(user_id="u_analyst", name="Ann", role="analyst")


def _flow(flow_id: str, step: int = 1) -> ArgusFlow:
    return ArgusFlow(flow_id=flow_id, created_at="2026-01-01T00:00:00Z", updated_at="2026-01-01T00:00:00Z",
                     started_by="u", started_by_name="U", step=step)


def _write_file(folder: Path, flow: ArgusFlow) -> bytes:
    folder.mkdir(parents=True, exist_ok=True)
    data = flow.model_dump_json(indent=2).encode()
    (folder / f"{flow.flow_id}.json").write_bytes(data)
    return data


@pytest.fixture(autouse=True)
def _fresh_import_cache():
    flows_module._CHECKED.clear()
    yield
    flows_module._CHECKED.clear()


def test_two_concurrent_updates_both_land(pg, tmp_path):  # AC-17
    store = FlowStore(pg, tmp_path)
    fid = store.create(ANALYST).flow_id
    barrier = threading.Barrier(2)

    def add(name: str) -> None:
        barrier.wait()
        store.update(fid, lambda f: f.skipped_uploads.append(SkippedUpload(company_id="c", filename=name, duplicate_of="d")))

    threads = [threading.Thread(target=add, args=(n,)) for n in ("a.pdf", "b.pdf")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(s.filename for s in store.get(fid).skipped_uploads) == ["a.pdf", "b.pdf"]


def test_update_of_a_missing_flow_returns_none_and_writes_no_row(pg, tmp_path):  # AC-22
    store = FlowStore(pg, tmp_path)
    assert store.update("nope", lambda f: None) is None
    assert JsonDocumentRepo(pg, "argus_flows").get("nope") is None


def test_files_are_imported_once_and_left_alone(pg, tmp_path):  # AC-15, AC-16
    a = _write_file(tmp_path, _flow("a1", 1))
    b = _write_file(tmp_path, _flow("b2", 2))
    (tmp_path / "broken.json").write_text("not json")
    store = FlowStore(pg, tmp_path)
    assert {f.flow_id: f.step for f in store.list()} == {"a1": 1, "b2": 2}
    assert (tmp_path / "a1.json").read_bytes() == a and (tmp_path / "b2.json").read_bytes() == b


def test_a_deleted_flow_does_not_come_back_after_the_import(pg, tmp_path):  # AC-21
    _write_file(tmp_path, _flow("a1"))
    store = FlowStore(pg, tmp_path)
    assert store.delete("a1", only_empty=True) is True
    flows_module._CHECKED.clear()  # a restarted process
    assert FlowStore(pg, tmp_path).get("a1") is None


def test_an_existing_row_is_not_overwritten_by_its_file(pg, tmp_path):
    _write_file(tmp_path, _flow("a1", 1))
    JsonDocumentRepo(pg, "argus_flows").put("a1", _flow("a1", 3).model_dump(mode="json"))
    assert FlowStore(pg, tmp_path).get("a1").step == 3


def test_delete_refuses_a_used_flow_and_reports_a_missing_one(pg, tmp_path):
    store = FlowStore(pg, tmp_path)
    fid = store.create(ANALYST).flow_id
    store.update(fid, lambda f: setattr(f, "step", 2))
    assert store.delete(fid, only_empty=True) is False
    assert store.delete("nope", only_empty=True) is None
    assert store.delete(fid, only_empty=False) is True
    assert store.get(fid) is None


def test_an_unsafe_flow_id_is_simply_missing(pg, tmp_path):
    store = FlowStore(pg, tmp_path)
    assert store.get("../x") is None and store.update("../x", lambda f: None) is None and store.delete("../x", only_empty=False) is None
