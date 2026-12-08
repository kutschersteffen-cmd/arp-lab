"""The Argus run review: values sorted into clean, to look at and not reported (AC-68 to AC-71, AC-74, AC-82)."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_document_content_store, get_run_store, settings_dep
from arp.api.main import app
from arp.argus.flows import FlowStore
from arp.argus.run_review import read_review, review_after_run
from arp.config import Settings
from arp.schemas.common import JobStatus, RunManifest
from arp.schemas.review import field_item_key
from arp.storage.document_store import DocumentContentStore
from arp.storage.run_store import RunStore
from tests.postgres_helpers import pg_dsn

pytestmark = pytest.mark.usefixtures("pg")

ANALYST = Principal(user_id="u_alice", name="Alice", role="analyst")
VIEWER = Principal(user_id="u_vic", name="Vic", role="viewer")
RUN = "extraction_r1"


def _field(n: int, *, value=100.0, confidence=0.9, reasons=()):
    return {"field_id": f"f{n}", "field_name": f"Field {n}", "value": value, "confidence": confidence, "grounded": True,
            "period_end": "2024-12-31", "review_reasons": list(reasons), "checks": [], "citations": []}


def _put(rs: RunStore, fields: list[tuple[dict, bool]], *, company="C1") -> None:
    """One company row with `fields`; each (field, queued) pair is also an open review item when `queued`."""
    rs.append_result(RUN, {"company_id": company, "name": f"Co {company}", "issuer_key": f"ISS-{company}", "run_id": RUN,
                           "fields": [f for f, _ in fields], "documents": [], "held_documents": []})
    for f, queued in fields:
        if queued:
            key = field_item_key(f"ISS-{company}", f["field_id"], f["period_end"])
            rs.append_review_item(RUN, {"item_key": key, "issuer_key": f"ISS-{company}", "company_id": company,
                                        "name": f"Co {company}", "field_id": f["field_id"], "period_end": f["period_end"], "field": f})


@pytest.fixture
def env(tmp_path, pg):
    rs = RunStore(pg, tmp_path / "runs")
    (tmp_path / "standins" / "model").mkdir(parents=True)
    settings = Settings(runs_dir=tmp_path / "runs", postgres_dsn=pg, standins_dir=tmp_path / "standins",
                        second_review_sample_rate=0.0, anthropic_api_key="")
    (tmp_path / "standins" / "model" / "ArgusAssistText.json").write_text(json.dumps({"output": {"message": "Most values are clean."}}))
    rs.save_manifest(RunManifest(run_id=RUN, run_type="extraction", status=JobStatus.COMPLETED, company_count=3))
    store = DocumentContentStore(tmp_path / "docs", dsn=pg_dsn())
    app.dependency_overrides[get_run_store] = lambda: rs
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[get_document_content_store] = lambda: store
    app.dependency_overrides[current_user] = lambda: ANALYST
    yield rs, settings, tmp_path
    for dep in (get_run_store, settings_dep, get_document_content_store, current_user):
        app.dependency_overrides.pop(dep, None)


def _thirty(rs: RunStore) -> None:
    """21 clean values, 6 to look at (3 low confidence, 3 second model disagrees), 3 without a value."""
    _put(rs, [(_field(n), True) for n in range(21)], company="C1")
    _put(rs, [(_field(100 + n, confidence=0.2 + n / 10), True) for n in range(3)]
         + [(_field(110 + n, reasons=["verifier_disagrees"]), True) for n in range(3)], company="C2")
    _put(rs, [(_field(200 + n, value=None, confidence=0.0), False) for n in range(3)], company="C3")


def _wait_done(c: TestClient) -> dict:
    for _ in range(300):
        body = c.get(f"/api/argus/runs/{RUN}/review").json()
        if body["status"] in ("done", "failed"):
            return body
        time.sleep(0.1)
    raise AssertionError("the review never finished")


def test_review_sorts_thirty_values(env):
    rs, _, _ = env
    _thirty(rs)
    c = TestClient(app)
    assert c.post(f"/api/argus/runs/{RUN}/review").status_code == 202
    body = _wait_done(c)
    assert (body["status"], body["values"], body["clean"], body["look_at"], body["not_reported"]) == ("done", 30, 21, 6, 3)
    assert body["summary"] == "Most values are clean."
    assert body["template"] == "21 of 30 values are clean, 6 need a look and 3 were not reported."
    look = body["look_at_items"]
    assert [i["field"] for i in look][:3] == ["Field 100", "Field 101", "Field 102"]  # lowest confidence first
    assert set(look[0]) == {"company", "field", "value", "why", "item_key"}
    assert {i["why"] for i in look} == {"Awaiting review"} and look[0]["company"] == "Co C2"
    assert len(body["clean_items"]) == 21 and all(set(i) == {"item_key", "context_etag"} for i in body["clean_items"])


def test_clean_items_go_through_bulk_accept(env):
    rs, _, _ = env
    _thirty(rs)
    c = TestClient(app)
    c.post(f"/api/argus/runs/{RUN}/review")
    items = _wait_done(c)["clean_items"]
    r = c.post("/api/extraction/items/bulk-accept", json={"run_id": RUN, "items": items})
    assert r.status_code == 200, r.text
    assert r.json()["accepted"] == 21


def test_failing_check_and_high_risk_are_not_clean(env):
    rs, _, _ = env
    failing = _field(1) | {"checks": [{"check_id": "numeric.in_span", "layer": 2, "outcome": "fail", "severity": "block", "detail": "x"}]}
    _put(rs, [(failing, True), (_field(2), True)])
    c = TestClient(app)
    c.post(f"/api/argus/runs/{RUN}/review")
    body = _wait_done(c)
    assert (body["clean"], body["look_at"]) == (1, 1) and body["look_at_items"][0]["field"] == "Field 1"


def test_value_without_open_item_is_settled(env):
    rs, _, _ = env
    _put(rs, [(_field(1), False), (_field(2), True)])
    c = TestClient(app)
    c.post(f"/api/argus/runs/{RUN}/review")
    body = _wait_done(c)
    assert (body["values"], body["clean"], body["settled"]) == (2, 1, 1)
    assert body["template"].endswith("1 are already settled.")


def test_threshold_comes_from_the_run(env):
    rs, _, _ = env
    _put(rs, [(_field(1, confidence=0.7), True)])
    m = rs.load_manifest(RUN)
    m.params = {"settings": {"confidence_review_threshold": 0.8}}
    rs.save_manifest(m)
    c = TestClient(app)
    c.post(f"/api/argus/runs/{RUN}/review")
    assert (_wait_done(c)["clean"], _wait_done(c)["look_at"]) == (0, 1)


def test_never_started_review_is_none(env):
    assert TestClient(app).get(f"/api/argus/runs/{RUN}/review").json()["status"] == "none"


def test_permissions_and_unknown_run(env):
    app.dependency_overrides[current_user] = lambda: VIEWER
    c = TestClient(app)
    assert c.post(f"/api/argus/runs/{RUN}/review").status_code == 403
    assert c.post("/api/argus/runs/nope/review").status_code == 403
    assert c.get(f"/api/argus/runs/{RUN}/review").status_code == 200
    app.dependency_overrides[current_user] = lambda: ANALYST
    assert c.post("/api/argus/runs/nope/review").status_code == 404
    assert c.get("/api/argus/runs/nope/review").status_code == 404


def test_running_run_cannot_be_reviewed(env):
    rs, _, _ = env
    rs.save_manifest(RunManifest(run_id=RUN, run_type="extraction", status=JobStatus.RUNNING))
    assert TestClient(app).post(f"/api/argus/runs/{RUN}/review").status_code == 409


def test_missing_stand_in_gives_the_template_as_summary(env):
    rs, _, tmp = env
    (tmp / "standins" / "model" / "ArgusAssistText.json").unlink()
    _thirty(rs)
    c = TestClient(app)
    c.post(f"/api/argus/runs/{RUN}/review")
    body = _wait_done(c)
    assert body["status"] == "done" and body["summary"] == body["template"]


def _flow_for_run(settings):
    store = FlowStore(settings.postgres_dsn, settings.runs_dir / "_flows")
    flow = store.create(ANALYST)
    store.update(flow.flow_id, lambda f: setattr(f, "run_id", RUN))


@pytest.mark.parametrize("params, started", [({}, True), ({"run_review": True}, True), ({"run_review": False}, False)])
def test_review_starts_when_the_run_ends(env, params, started):
    rs, settings, _ = env
    _thirty(rs)
    m = rs.load_manifest(RUN)
    m.params = params
    rs.save_manifest(m)
    _flow_for_run(settings)
    review_after_run(rs, RUN, settings)
    if started:
        assert _wait_done(TestClient(app))["status"] == "done"
    else:
        assert read_review(rs, RUN).status == "none"


def test_run_not_from_an_argus_flow_gets_no_review(env):
    rs, settings, _ = env
    _thirty(rs)
    review_after_run(rs, RUN, settings)
    assert read_review(rs, RUN).status == "none"


@pytest.mark.parametrize("extra", [
    {"grounded": False, "review_reasons": ["not_grounded"], "route_reasons": ["not_grounded"]},
    {"review_reasons": ["conflict", "adjudicator_unresolved"], "route_reasons": ["conflict"]},
    {"review_reasons": ["auto_corrected", "period_missing"]},
    {"route_reasons": ["unverified_list_item"]},
])
def test_value_kept_for_another_reason_is_not_clean(env, extra):
    rs, _, _ = env
    _put(rs, [(_field(1) | extra, True), (_field(2) | {"route_reasons": ["below_auto_accept_min", "first_audit_pending"]}, True)])
    c = TestClient(app)
    c.post(f"/api/argus/runs/{RUN}/review")
    body = _wait_done(c)
    assert (body["clean"], body["look_at"]) == (1, 1) and body["look_at_items"][0]["field"] == "Field 1"
    assert [i["item_key"].split(":")[1] for i in body["clean_items"]] == ["f2"]
