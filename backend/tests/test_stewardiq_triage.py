"""stewardiq-triage-inbox-design: the Triage Inbox queue and ratify routes against a database at Alembic head.

One database per module (created on ARP_TEST_POSTGRES_DSN's server, upgraded to head, dropped afterwards); every test
re-seeds the spec's rows. Skipped without ARP_TEST_POSTGRES_DSN.
"""

from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, pool, text

from arp.config import get_settings
from arp.core.auth import Principal

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")

SEED = """
INSERT INTO stw_companies (company_id, source, name) VALUES ('tri_co', 'seed', 'Triage Steel AG');
INSERT INTO stw_engagements (engagement_id, source, company_id) VALUES ('tri_eng', 'seed', 'tri_co');
INSERT INTO stw_objectives (objective_id, source, engagement_id) VALUES ('tri_obj', 'seed', 'tri_eng');
INSERT INTO stw_evidence_assessments (assessment_id, objective_id, engagement_id, assessment_date, assessed_by,
  investor_described_outputs, verifiable_outcomes, external_confounders, supporting_artifact_ref, influence_level,
  influence_rationale, validation_status) VALUES
  ('tri_va1', 'tri_obj', 'tri_eng', '2026-11-01', 'approver1', 'Asked for a dated plan', 'Plan published', 'Regulation', 'doc-1', 3, 'Direct ask', 'Pending Review'),
  ('tri_va2', 'tri_obj', 'tri_eng', '2026-11-02', 'analyst1', 'Asked for a target', 'Target set', 'Peers', 'doc-2', 4, 'Lead role', 'Revision Requested'),
  ('tri_va3', 'tri_obj', 'tri_eng', '2026-11-03', 'analyst1', 'Asked for disclosure', 'Disclosed', 'None seen', 'doc-3', 2, 'Minor', 'Not Required');
INSERT INTO stw_activities (activity_id, source, engagement_id, summary, logged_by, e6_interaction_type, workflow_status, channel) VALUES
  ('tri_e6', 'seed', 'tri_eng', 'Letter asking the board to vote on a plan', 'analyst1', 'advocacy_pressure', 'draft', 'Formal Letter'),
  ('tri_cap', 'seed', 'tri_eng', 'PM heard capex will slip', 'analyst1', 'informational', 'draft', 'PM Voice Capture'),
  ('tri_info', 'seed', 'tri_eng', 'Routine call', 'analyst1', 'informational', 'draft', 'Email');
INSERT INTO stw_companies (company_id, source, name) VALUES ('tri_co2', 'seed', NULL);
INSERT INTO stw_engagements (engagement_id, source, company_id) VALUES ('tri_eng2', 'seed', 'tri_co2');
INSERT INTO stw_activities (activity_id, source, engagement_id, summary, logged_by, e6_interaction_type, workflow_status, channel) VALUES
  ('tri_long', 'seed', 'tri_eng2', repeat('abcdefghij', 15), NULL, 'advocacy_pressure', 'draft', 'Formal Letter');
INSERT INTO stw_commitments (commitment_id, source, engagement_id, text, recorded_by, status) VALUES
  ('tri_cm1', 'seed', 'tri_eng', 'Publish a 2030 target by Q3', 'analyst1', 'Broken'),
  ('tri_cm2', 'seed', 'tri_eng', 'Disclose scope 3', 'analyst1', 'open');
"""
CLEAR = (
    "DELETE FROM stw_validation_events; DELETE FROM stw_evidence_assessments; DELETE FROM stw_commitments; "
    "DELETE FROM stw_activities; DELETE FROM stw_objectives; DELETE FROM stw_engagements; DELETE FROM stw_companies;"
)
PENDING = ["voice:tri_va1", "voice:tri_va2", "e6:tri_e6", "e6:tri_long", "capture:tri_cap", "commitment:tri_cm1"]


@pytest.fixture(scope="module")
def head_db():
    from arp.db.migrations import upgrade_head

    name = f"arp_s8_{uuid.uuid4().hex[:10]}"
    admin = create_engine(DSN, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(DSN).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        upgrade_head(dsn)
        yield dsn
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


@pytest.fixture
def db(head_db, monkeypatch):
    engine = create_engine(head_db, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.exec_driver_sql(CLEAR + SEED)
    monkeypatch.setenv("ARP_POSTGRES_DSN", head_db)
    get_settings.cache_clear()
    yield engine
    get_settings.cache_clear()
    engine.dispose()


def _as(user_id: str, role: str = "approver") -> TestClient:
    from arp.api.auth import authorize, current_user
    from arp.api.main import app

    principal = Principal(user_id=user_id, name=user_id, role=role)
    app.dependency_overrides[current_user] = lambda: principal
    app.dependency_overrides[authorize] = lambda: principal
    return TestClient(app)


def _one(engine, sql: str):
    with engine.connect() as conn:
        return tuple(conn.execute(text(sql)).one())


def test_pending_queue_order_and_fields(db):  # AC-1, AC-2, AC-3, AC-4
    body = _as("analyst1", "analyst").get("/api/stewardship/triage").json()
    assert body["status"] == "pending"
    assert [i["id"] for i in body["items"]] == PENDING
    assert [i["category"] for i in body["items"]] == [
        "voice_l3_validation", "voice_l3_validation", "e6_outreach_advocacy", "e6_outreach_advocacy", "zero_form_capture", "broken_commitment",
    ]
    assert body["items"][0] == {
        "id": "voice:tri_va1", "category": "voice_l3_validation", "category_label": "VOICE L3+ validation",
        "status": "pending", "title": "VOICE L3 validation: Asked for a dated plan", "issuer_name": "Triage Steel AG",
        "engagement_id": "tri_eng", "proposed_by": "approver1", "ratified_by": None,
    }
    titles = {i["id"]: i["title"] for i in body["items"]}
    assert titles["e6:tri_e6"] == "Advocacy outreach: Letter asking the board to vote on a plan"
    assert titles["capture:tri_cap"] == "PM voice capture: PM heard capex will slip"
    assert titles["commitment:tri_cm1"] == "Broken commitment: Publish a 2030 target by Q3"
    assert (body["count"], body["pending_count"], body["ratified_count"]) == (6, 6, 0)
    long = next(i for i in body["items"] if i["id"] == "e6:tri_long")  # AC-37
    assert (long["title"], long["issuer_name"], long["proposed_by"]) == ("Advocacy outreach: " + "abcdefghij" * 10, "tri_co2", None)


def test_excluded_rows_and_bad_status(db):  # AC-5, AC-6, AC-7
    client = _as("analyst1", "analyst")
    assert [i["id"] for i in client.get("/api/stewardship/triage?status=all").json()["items"]] == PENDING
    assert client.get("/api/stewardship/triage?status=bogus").status_code == 422
    assert client.get("/api/stewardship/triage?status=ratified").json()["items"] == []


def test_ratify_voice_writes_assessment_and_event(db):  # AC-8, AC-9, AC-10
    r = _as("approver2").post("/api/stewardship/triage/voice:tri_va2/ratify", json={"comment": ""})
    assert r.status_code == 200
    assert (r.json()["id"], r.json()["status"], r.json()["ratified_by"]) == ("voice:tri_va2", "ratified", "approver2")
    assert _one(db, "SELECT validation_status, validator_name, validator_comment, validation_date IS NOT NULL "
                    "FROM stw_evidence_assessments WHERE assessment_id = 'tri_va2'") == (
        "Approved", "approver2", "Approved via Triage Inbox", True)
    assert _one(db, "SELECT from_status, to_status, actor, comment, event_id ~ '^val_[0-9a-f]{12}$' "
                    "FROM stw_validation_events WHERE assessment_id = 'tri_va2'") == (
        "Revision Requested", "Approved", "approver2", "Approved via Triage Inbox", True)


@pytest.mark.parametrize(("comment", "stored"), [("Checked the minutes", "Checked the minutes"), ("  ", "Approved via Triage Inbox")])
def test_ratify_voice_comment(db, comment, stored):  # AC-11, AC-38
    _as("approver2").post("/api/stewardship/triage/voice:tri_va2/ratify", json={"comment": comment})
    assert _one(db, "SELECT validator_comment FROM stw_evidence_assessments WHERE assessment_id = 'tri_va2'") == (stored,)


def test_concurrent_ratify_writes_one_event(db):  # AC-43
    from concurrent.futures import ThreadPoolExecutor

    from arp.db.session import transaction
    from arp.domains.stewardiq.triage import AlreadyRatified, ratify

    def go(who):
        try:
            with transaction(get_settings().postgres_dsn) as session:
                ratify(session, "voice:tri_va2", user_id=who, role="approver")
            return 200
        except AlreadyRatified:
            return 409

    with ThreadPoolExecutor(2) as pool_:
        codes = sorted(pool_.map(go, ["approver1", "approver2"]))
    assert codes == [200, 409]
    assert _one(db, "SELECT count(*) FROM stw_validation_events WHERE assessment_id = 'tri_va2'") == (1,)


def test_ratify_activities_and_commitment(db):  # AC-12, AC-13, AC-14, AC-15
    client = _as("approver1")
    assert client.post("/api/stewardship/triage/e6:tri_e6/ratify", json={}).status_code == 200
    assert _one(db, "SELECT workflow_status, approved_by, approved_at IS NOT NULL FROM stw_activities "
                    "WHERE activity_id = 'tri_e6'") == ("approved", "approver1", True)
    assert client.post("/api/stewardship/triage/capture:tri_cap/ratify").status_code == 200
    assert _one(db, "SELECT workflow_status, approved_by FROM stw_activities WHERE activity_id = 'tri_cap'") == (
        "approved", "approver1")
    assert client.post("/api/stewardship/triage/commitment:tri_cm1/ratify", json={"comment": ""}).status_code == 200
    assert _one(db, "SELECT status, verified_by, verified_at IS NOT NULL FROM stw_commitments "
                    "WHERE commitment_id = 'tri_cm1'") == ("Broken", "approver1", True)
    ratified = client.get("/api/stewardship/triage?status=ratified").json()
    assert [(i["id"], i["ratified_by"]) for i in ratified["items"]] == [
        ("e6:tri_e6", "approver1"), ("capture:tri_cap", "approver1"), ("commitment:tri_cm1", "approver1")]
    assert (ratified["pending_count"], ratified["ratified_count"]) == (3, 3)


@pytest.mark.parametrize(
    ("item", "user", "role", "detail"),
    [
        ("voice:tri_va1", "approver1", "approver", "Four-eyes rule: VOICE L3+ validation needs an approver who is not an author"),
        ("e6:tri_e6", "analyst1", "analyst", "Requires role 'approver' for advocacy outreach approval"),
        ("commitment:tri_cm1", "analyst1", "analyst", "Requires role 'approver' for broken commitment confirmation"),
        ("e6:tri_e6", " ANALYST1 ", "approver", "Four-eyes rule: advocacy outreach approval needs an approver who is not an author"),
    ],
)
def test_ratify_refused(db, item, user, role, detail):  # AC-16, AC-17, AC-18
    r = _as(user, role).post(f"/api/stewardship/triage/{item}/ratify", json={"comment": ""})
    assert (r.status_code, r.json()["detail"]) == (403, detail)
    assert _one(db, "SELECT validation_status FROM stw_evidence_assessments WHERE assessment_id = 'tri_va1'") == (
        "Pending Review",)


def test_ratify_twice_is_409(db):  # AC-19
    _as("approver1").post("/api/stewardship/triage/e6:tri_e6/ratify", json={"comment": ""})
    r = _as("approver2").post("/api/stewardship/triage/e6:tri_e6/ratify", json={"comment": ""})
    assert (r.status_code, r.json()["detail"]) == (409, "Triage item e6:tri_e6 is already ratified")


@pytest.mark.parametrize("item", ["voice:tri_va3", "capture:tri_e6", "e6:tri_cap", "commitment:tri_cm2", "trigger:tri_cm1", "nocolon"])
def test_unknown_items_are_404(db, item):  # AC-20
    r = _as("approver1").post(f"/api/stewardship/triage/{item}/ratify", json={"comment": ""})
    assert (r.status_code, r.json()["detail"]) == (404, f"Unknown triage item {item}")


def test_model_cannot_ratify(db):  # rule R1 via slice 2
    r = _as("model").post("/api/stewardship/triage/e6:tri_e6/ratify", json={"comment": ""})
    assert (r.status_code, r.json()["detail"]) == (403, "Rule R1: the reserved actor 'model' cannot approve")


def test_demo_seed_is_idempotent(head_db, db):  # demo data for #/triage
    from scripts.seed_triage_demo import seed

    assert seed(head_db) == seed(head_db) == 5
    from arp.db.session import transaction
    from arp.domains.stewardiq.triage import queue

    with transaction(head_db) as session:
        items = [i for i in queue(session, "all")["items"] if "tridemo_" in i["id"]]
    assert [(i["id"], i["status"]) for i in items] == [
        ("voice:tridemo_v1", "pending"), ("voice:tridemo_v2", "ratified"), ("e6:tridemo_a1", "pending"),
        ("capture:tridemo_a2", "pending"), ("commitment:tridemo_c1", "pending"),
    ]


def test_demo_seed_reset_restores_pending(head_db, db):  # demo rehearsal: ratify, then --reset
    from arp.db.session import transaction
    from arp.domains.stewardiq.triage import queue, ratify
    from scripts.seed_triage_demo import seed

    seed(head_db)
    for item in ("voice:tridemo_v1", "e6:tridemo_a1", "capture:tridemo_a2", "commitment:tridemo_c1"):
        with transaction(head_db) as session:
            ratify(session, item, user_id="demo.approver", role="approver")
    seed(head_db, reset=True)
    with transaction(head_db) as session:
        items = [i for i in queue(session, "all")["items"] if "tridemo_" in i["id"]]
    assert sum(i["status"] == "pending" for i in items) == 4
    assert _one(db, "SELECT count(*) FROM stw_validation_events WHERE assessment_id LIKE 'tridemo%'") == (0,)
