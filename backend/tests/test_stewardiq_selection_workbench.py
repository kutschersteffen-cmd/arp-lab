"""stewardiq-selection-workbench-design: lifecycle and expectations API on an Alembic head database.

Skipped without ARP_TEST_POSTGRES_DSN. One database per module (slice 1's tables exist only after `alembic upgrade
head`); each test empties the rows it reads and loads the spec's three companies and holdings.
"""

from __future__ import annotations

import os
import re
import uuid

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, pool, text
from typer.testing import CliRunner

from arp.api.auth import Principal, current_user

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")

A = "00000000-0000-0000-0000-00000000000a"
B = "00000000-0000-0000-0000-00000000000b"
C = "00000000-0000-0000-0000-00000000000c"
USERS = {
    "ana": Principal(user_id="ana", name="Ana", role="analyst"),
    "bo": Principal(user_id="bo", name="Bo", role="approver"),
    "cy": Principal(user_id="cy", name="Cy", role="approver"),
    "vi": Principal(user_id="vi", name="Vi", role="viewer"),
}
API = "/api/stewardship"


@pytest.fixture(scope="module")
def head_dsn():
    from arp.db.migrations import alembic_config

    name = f"arp_s6_{uuid.uuid4().hex[:10]}"
    admin = create_engine(DSN, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(DSN).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        command.upgrade(alembic_config(dsn), "head")
        yield dsn
    finally:
        from arp.db.postgres import get_engine

        get_engine(dsn).dispose()
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def _exec(dsn: str, sql: str, **params):
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            res = conn.execute(text(sql), params)
            return res.all() if res.returns_rows else None
    finally:
        engine.dispose()


@pytest.fixture
def db(head_dsn, monkeypatch):
    from arp.config import get_settings

    _exec(head_dsn, "TRUNCATE stw_programme_lifecycle_events, stw_selection_reviews, stw_programme_assessments, "
                    "stw_programme_expectations, holdings, securities, companies CASCADE")
    for cid, name in ((A, "Alpha AG"), (B, "Beta plc"), (C, "Gamma SA")):
        _exec(head_dsn, "INSERT INTO companies (id, name) VALUES (:i, :n)", i=cid, n=name)
    holdings = [("P1", "2026-10-31", A, 50_000_000.0), ("P1", "2026-10-31", B, 10_000_000.0),
                ("P1", "2026-09-30", A, 999.0), ("P2", "2026-10-31", A, 5_000_000.0), ("P2", "2026-10-31", A, None), ("P1", "2026-09-30", C, 1000.0)]
    for n, (pid, d, cid, mv) in enumerate(holdings):
        sid = f"sec{n}"
        _exec(head_dsn, "INSERT INTO securities (security_id, name, asset_class, currency) VALUES (:s, :s, 'equity', 'EUR')", s=sid)
        _exec(head_dsn, "INSERT INTO holdings (kind, portfolio_id, security_id, as_of_date, market_value_eur, company_id) "
                        "VALUES ('portfolio', :p, :s, :d, :mv, :c)", p=pid, s=sid, d=d, mv=mv, c=cid)
    monkeypatch.setenv("ARP_POSTGRES_DSN", head_dsn)
    get_settings.cache_clear()
    yield head_dsn
    get_settings.cache_clear()


def _seed(monkeypatch, dsn: str):
    from arp.cli import app

    monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
    return CliRunner().invoke(app, ["stewardship", "seed-expectations"])


@pytest.fixture
def seeded(db, monkeypatch):
    assert _seed(monkeypatch, db).exit_code == 0
    return db


@pytest.fixture
def client():
    from arp.api.main import app

    return TestClient(app)


def as_(user: str):
    from arp.api.main import app

    app.dependency_overrides[current_user] = lambda: USERS[user]


def I(p):  # noqa: E743 - the spec's name
    return {"programme_id": p, "action": "INCLUDE"}


def K(p):
    return {"programme_id": p, "action": "CONTINUE"}


def stage(client, cid, actions, user="ana", **extra):
    as_(user)
    return client.put(f"{API}/lifecycle/{cid}/stage", json={"actions": actions, **extra})


def ratify(client, cid, user):
    as_(user)
    return client.post(f"{API}/lifecycle/{cid}/ratify")


def candidates(client, query=""):
    as_("vi")
    return client.get(f"{API}/lifecycle/candidates{query}")


def by_name(body):
    return {c["name"]: c for c in body["candidates"]}


def test_ac1_candidates_ordered_by_exposure(seeded, client):
    r = candidates(client)
    assert r.status_code == 200
    body = r.json()
    assert body["queue"] == "all" and body["count"] == 3
    assert [c["name"] for c in body["candidates"]] == ["Alpha AG", "Beta plc", "Gamma SA"]
    assert [c["exposure_eur"] for c in body["candidates"]] == [55000000.0, 10000000.0, 0.0]
    assert all(c["active_programmes"] == [] and c["open_review"] is None for c in body["candidates"])


def test_ac2_ac3_ac4_queue_search_limit(seeded, client):
    r = candidates(client, "?queue=bogus")
    assert r.status_code == 422
    assert r.json()["detail"] == "queue must be one of: all, inclusion, continuation, staged"
    r = candidates(client, "?search=%20BETA%20").json()
    assert r["count"] == 1 and r["candidates"][0]["name"] == "Beta plc"
    r = candidates(client, "?limit=2").json()
    assert [c["name"] for c in r["candidates"]] == ["Alpha AG", "Beta plc"]
    assert candidates(client, "?limit=0").status_code == 422


def test_ac5_ac6_stage_include_needs_four_eyes(seeded, client):
    r = stage(client, A, [I("climate")])
    assert r.status_code == 200, r.text
    rev = r.json()
    assert re.fullmatch(r"rev_[0-9a-f]{12}", rev["review_id"])
    assert rev["review_status"] == "Pending_Four_Eyes" and rev["four_eyes_required"] is True
    assert rev["analyst_id"] == "ana" and rev["exposure_eur_snapshot"] == 55000000.0
    assert rev["actions"] == [{"programme_id": "climate", "action": "INCLUDE", "exit_reason_code": None,
                               "non_selection_rationale": None, "promoted_expectation_ids": []}]
    assert _exec(seeded, "SELECT source, scope, policy_version FROM stw_selection_reviews") == [("app", "house", "v0")]
    staged = candidates(client, "?queue=staged").json()
    assert staged["count"] == 1
    assert staged["candidates"][0]["open_review"] == {"review_id": rev["review_id"], "review_status": "Pending_Four_Eyes",
                                                      "analyst_id": "ana", "four_eyes_required": True, "action_count": 1}
    assert candidates(client, "?queue=inclusion").json()["count"] == 3


def test_ac7_ac8_restage_keeps_or_replaces(seeded, client):
    first = stage(client, A, [I("climate")]).json()["review_id"]
    r = stage(client, A, [K("climate")])
    assert r.status_code == 422 and r.json()["detail"] == "Programme climate is not active for this company"
    as_("vi")
    assert client.get(f"{API}/lifecycle/{A}/dossier").json()["open_review"]["review_id"] == first
    new = stage(client, A, [I("nature")]).json()["review_id"]
    assert _exec(seeded, "SELECT review_id FROM stw_selection_reviews WHERE company_uuid = :c", c=A) == [(new,)]


@pytest.mark.parametrize(
    ("actions", "extra", "detail"),
    [
        ([], {}, "At least one lifecycle action is required"),
        ([I("climate"), K("climate")], {}, "Programme climate appears twice"),
        ([I("tiers")], {}, "Unknown programme tiers"),
        ([{"programme_id": "climate", "action": "TERMINATE"}], {},
         "TERMINATE needs exit_reason_code, one of: below_threshold_divested, consolidated, exclusion_referral, "
         "objectives_met, unresponsive_exhausted"),
        ([{"programme_id": "climate", "action": "TERMINATE", "exit_reason_code": "bored"}], {},
         "TERMINATE needs exit_reason_code, one of: below_threshold_divested, consolidated, exclusion_referral, "
         "objectives_met, unresponsive_exhausted"),
        ([{"programme_id": "ai", "action": "DECLINE_MONITOR", "non_selection_rationale": "  "}], {},
         "DECLINE_MONITOR needs a non_selection_rationale"),
        ([{"programme_id": "climate", "action": "INCLUDE", "promoted_expectation_ids": ["exp_nature_tnfd"]}], {},
         "Expectation exp_nature_tnfd does not belong to programme climate"),
        ([{"programme_id": "climate", "action": "ESCALATE"}], {}, None),
        ([I("climate")], {"coalition_role": "Chair"}, None),
    ],
)
def test_ac9_to_ac15_stage_validation(seeded, client, actions, extra, detail):
    r = stage(client, A, actions, **extra)
    assert r.status_code == 422
    if detail is not None:
        assert r.json()["detail"] == detail


def test_ac16_bad_and_unknown_company(seeded, client):
    r = stage(client, "not-a-uuid", [I("climate")])
    assert r.status_code == 422 and r.json()["detail"] == "company_uuid must be a UUID"
    r = stage(client, "00000000-0000-0000-0000-0000000000ff", [I("climate")])
    assert r.status_code == 404 and r.json()["detail"] == "Unknown company 00000000-0000-0000-0000-0000000000ff"


def _include_climate(client):
    rev = stage(client, A, [I("climate")]).json()["review_id"]
    r = ratify(client, A, "bo")
    assert r.status_code == 200, r.text
    return rev, r.json()


def test_ac17_second_person_ratifies(seeded, client):
    rev, body = _include_climate(client)
    assert body["review_status"] == "Ratified" and body["ratified_by"] == "bo"
    [ev] = body["events"]
    assert (ev["programme_id"], ev["action"], ev["actor_id"], ev["validator_id"], ev["review_id"]) == (
        "climate", "INCLUDE", "ana", "bo", rev)
    assert re.fullmatch(r"lce_[0-9a-f]{12}", ev["lifecycle_event_id"])
    a = by_name(candidates(client).json())["Alpha AG"]
    assert a["active_programmes"] == ["climate"] and a["open_review"] is None
    assert _exec(seeded, "SELECT (SELECT count(*) FROM stw_engagements), (SELECT count(*) FROM stw_objectives)") == [(0, 0)]


def test_ac18_ac19_author_cannot_ratify_four_eyes(seeded, client):
    stage(client, A, [I("climate")])
    r = ratify(client, A, "ana")
    assert r.status_code == 403
    assert r.json()["detail"] == "Requires role 'approver' for selection ratification"
    assert _exec(seeded, "SELECT count(*) FROM stw_programme_lifecycle_events") == [(0,)]
    stage(client, A, [I("climate")], user="bo")
    r = ratify(client, A, "bo")
    assert r.status_code == 403
    assert r.json()["detail"] == "Four-eyes rule: selection ratification needs an approver who is not an author"


def test_ac20_decline_ratified_by_author(seeded, client):
    r = stage(client, B, [{"programme_id": "ai", "action": "DECLINE_MONITOR", "non_selection_rationale": "Low exposure"}])
    assert r.json()["four_eyes_required"] is False and r.json()["review_status"] == "Staged"
    r = ratify(client, B, "ana")
    assert r.status_code == 200 and r.json()["ratified_by"] == "ana"
    [ev] = r.json()["events"]
    assert (ev["actor_id"], ev["validator_id"], ev["action"]) == ("ana", None, "DECLINE_MONITOR")


def test_ac21_ac34_terminate_by_another_approver(seeded, client):
    _include_climate(client)
    stage(client, A, [{"programme_id": "climate", "action": "TERMINATE", "exit_reason_code": "objectives_met"}])
    r = ratify(client, A, "vi")
    assert r.status_code == 403 and r.json()["detail"] == "Requires role 'analyst' or higher"
    assert ratify(client, A, "cy").status_code == 200
    assert by_name(candidates(client).json())["Alpha AG"]["active_programmes"] == []
    as_("vi")
    d = client.get(f"{API}/lifecycle/{A}/dossier").json()
    assert [h["action"] for h in d["history"]] == ["TERMINATE", "INCLUDE"]
    assert (d["history"][0]["exit_reason_code"], d["history"][0]["validator_id"]) == ("objectives_met", "cy")
    assert next(p for p in d["programmes"] if p["programme_id"] == "climate")["active"] is False


def test_ac22_continue_by_author(seeded, client):
    _include_climate(client)
    stage(client, A, [K("climate")])
    r = ratify(client, A, "ana")
    assert r.status_code == 200 and r.json()["ratified_by"] == "ana"
    assert r.json()["events"][0]["action"] == "CONTINUE" and r.json()["events"][0]["validator_id"] is None
    assert by_name(candidates(client).json())["Alpha AG"]["active_programmes"] == ["climate"]


def test_ac23_ratify_rechecks_state(seeded, client):
    stage(client, A, [I("climate")])
    _exec(seeded, "INSERT INTO stw_programme_lifecycle_events (lifecycle_event_id, company_uuid, programme_id, action, "
                  "actor_id) VALUES ('lce_manual', :c, 'climate', 'INCLUDE', 'x')", c=A)
    r = ratify(client, A, "bo")
    assert r.status_code == 409 and r.json()["detail"] == "Programme climate is already active for this company"
    assert _exec(seeded, "SELECT review_status FROM stw_selection_reviews WHERE company_uuid = :c", c=A) == [
        ("Pending_Four_Eyes",)]
    assert _exec(seeded, "SELECT count(*) FROM stw_programme_lifecycle_events WHERE company_uuid = :c", c=A) == [(1,)]


def test_ac24_ac25_no_open_review_and_withdraw(seeded, client):
    r = ratify(client, C, "bo")
    assert r.status_code == 409 and r.json()["detail"] == f"No open review for company {C}"
    stage(client, A, [I("climate")])
    as_("ana")
    assert client.delete(f"{API}/lifecycle/{A}/stage").json() == {"company_uuid": A, "withdrawn": 1}
    assert client.delete(f"{API}/lifecycle/{A}/stage").json()["withdrawn"] == 0
    assert candidates(client, "?queue=staged").json()["count"] == 0


def test_ac26_seed_is_idempotent(db, monkeypatch):
    first, second = _seed(monkeypatch, db), _seed(monkeypatch, db)
    assert first.exit_code == 0 and second.exit_code == 0
    assert first.output.strip() == "Seeded 12 expectations (0 already present)"
    assert second.output.strip() == "Seeded 0 expectations (12 already present)"
    assert _exec(db, "SELECT count(*) FROM stw_programme_expectations") == [(12,)]


def test_ac27_ac28_ac29_programmes_and_new_expectation(seeded, client):
    as_("vi")
    progs = client.get(f"{API}/lifecycle/programmes").json()["programmes"]
    assert [p["programme_id"] for p in progs] == ["ai", "climate", "governance", "nature", "norm_violations",
                                                   "supply_chain"]
    climate = next(p for p in progs if p["programme_id"] == "climate")
    assert [e["expectation_id"] for e in climate["expectations"]] == ["exp_climate_targets", "exp_climate_capex"]
    body = {"title": "Methane intensity disclosed", "expectation_rule": "Reports methane intensity yearly",
            "ambition_level": "Transparency"}
    as_("ana")
    r = client.post(f"{API}/lifecycle/programmes/climate/expectations", json=body)
    assert r.status_code == 403 and r.json()["detail"] == "Requires role 'approver' or higher"
    as_("bo")
    r = client.post(f"{API}/lifecycle/programmes/climate/expectations", json=body)
    assert r.status_code == 200
    assert re.fullmatch(r"exp_[0-9a-f]{12}", r.json()["expectation_id"]) and r.json()["display_order"] == 3
    climate = next(p for p in client.get(f"{API}/lifecycle/programmes").json()["programmes"] if p["programme_id"] == "climate")
    assert climate["expectations"][2]["title"] == "Methane intensity disclosed"
    r = client.post(f"{API}/lifecycle/programmes/climate/expectations", json=body | {"title": "  "})
    assert r.status_code == 422 and r.json()["detail"] == "title and expectation_rule must not be blank"
    r = client.post(f"{API}/lifecycle/programmes/tiers/expectations", json=body)
    assert r.status_code == 404 and r.json()["detail"] == "Unknown programme tiers"


def test_ac30_to_ac33_dossier_and_assessments(seeded, client):
    as_("vi")
    d = client.get(f"{API}/lifecycle/{A}/dossier").json()
    assert d["company"]["name"] == "Alpha AG" and len(d["programmes"]) == 6
    assert all(not p["active"] for p in d["programmes"])
    assert all(e["status"] == "No Data" and e["assessed_by"] is None for p in d["programmes"] for e in p["expectations"])
    assert d["history"] == [] and d["open_review"] is None
    req = {"expectation_id": "exp_climate_targets", "status": "Gap", "observed_value": "No SBTi target"}
    r = client.post(f"{API}/lifecycle/{A}/assessments", json=req)
    assert r.status_code == 403 and r.json()["detail"] == "Requires role 'analyst' or higher"
    as_("ana")
    for status in ("Gap", "Partial"):
        r = client.post(f"{API}/lifecycle/{A}/assessments", json=req | {"status": status})
        assert r.status_code == 200
        assert r.json()["source_kind"] == "MANUAL" and r.json()["assessed_by"] == "ana"
        assert re.fullmatch(r"pas_[0-9a-f]{12}", r.json()["assessment_id"])
    d = client.get(f"{API}/lifecycle/{A}/dossier").json()
    exps = {e["expectation_id"]: e for p in d["programmes"] for e in p["expectations"]}
    assert (exps["exp_climate_targets"]["status"], exps["exp_climate_targets"]["assessed_by"]) == ("Partial", "ana")
    assert exps["exp_climate_capex"]["status"] == "No Data"
    assert client.post(f"{API}/lifecycle/{A}/assessments", json=req | {"status": "Excellent"}).status_code == 422
    r = client.post(f"{API}/lifecycle/{A}/assessments", json=req | {"expectation_id": "exp_nope"})
    assert r.status_code == 404 and r.json()["detail"] == "Unknown expectation exp_nope"


def test_multi_action_history_keeps_stored_order(seeded, client):
    stage(client, A, [I("nature"), I("climate"), I("ai")])
    assert ratify(client, A, "bo").status_code == 200
    as_("vi")
    hist = client.get(f"{API}/lifecycle/{A}/dossier").json()["history"]
    assert [h["programme_id"] for h in hist] == ["ai", "climate", "nature"]


def test_ac46_worklist_programmes_route_untouched():
    import json
    from pathlib import Path

    from arp.api.main import app

    committed = json.loads((Path(__file__).resolve().parents[2] / "frontend/src/api/openapi.json").read_text())
    assert app.openapi()["paths"]["/api/stewardship/programmes"] == committed["paths"]["/api/stewardship/programmes"]


def test_ratify_twice_writes_events_once(seeded, client):
    stage(client, A, [I("climate")])
    from arp.config import get_settings
    from arp.db.session import transaction
    from arp.domains.stewardiq import lifecycle

    with transaction(get_settings().postgres_dsn) as s:
        review = lifecycle.open_reviews(s, uuid.UUID(A))[A]
    assert ratify(client, A, "bo").status_code == 200
    with transaction(get_settings().postgres_dsn) as s, pytest.raises(lifecycle.LifecycleError):
        lifecycle.ratify_review(s, uuid.UUID(A), review, "cy")  # a stale second click
    assert _exec(seeded, "SELECT count(*) FROM stw_programme_lifecycle_events") == [(1,)]
