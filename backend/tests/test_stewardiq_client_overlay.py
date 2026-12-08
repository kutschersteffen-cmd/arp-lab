"""Spec stewardiq-client-overlay-design: mandates, overlay and client exceptions against a database at Alembic head
(`stw_client_exceptions` comes from 0004)."""

from __future__ import annotations

import os
import re
import uuid
from contextlib import contextmanager

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, pool, text

from arp.api.auth import Principal, authorize, current_user
from arp.api.deps import get_engagement_store
from arp.api.main import app
from arp.config import get_settings
from arp.schemas.common import CompanyRef
from arp.schemas.engagement import IssueStatus
from arp.schemas.portfolio import Holding, Portfolio, SecurityRef
from arp.storage.portfolio_store_factory import build_portfolio_store
from arp.storage.postgres_engagement_store import PostgresEngagementStore

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="needs ARP_TEST_POSTGRES_DSN")

USERS = {
    "analyst1": "analyst", "approver1": "approver", "approver2": "approver", "viewer1": "viewer",
}  # fmt: skip
TRUNCATE = (
    "TRUNCATE holdings, security_resolutions, securities, portfolios, legacy_companies, stw_client_exceptions, "
    "stw_companies CASCADE"
)


@contextmanager
def _database():
    from arp.db.migrations import alembic_config

    name = f"arp_s9_{uuid.uuid4().hex[:10]}"
    admin = create_engine(DSN, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(DSN).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        command.upgrade(alembic_config(dsn), "head")
        yield dsn
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


@pytest.fixture(scope="module")
def head_db():
    with _database() as dsn:
        yield dsn


@pytest.fixture
def db(head_db, monkeypatch):
    monkeypatch.setenv("ARP_POSTGRES_DSN", head_db)
    get_settings.cache_clear()
    get_engagement_store.cache_clear()  # an earlier module may have cached a store on another database
    engine = create_engine(head_db, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text(TRUNCATE))
    engine.dispose()
    yield head_db
    app.dependency_overrides.pop(current_user, None)
    get_settings.cache_clear()
    get_engagement_store.cache_clear()


def _sql(dsn: str, sql: str, **params) -> list[tuple]:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            return [tuple(r) for r in conn.execute(text(sql), params)]
    finally:
        engine.dispose()


def _store():
    return build_portfolio_store(get_settings())


def _seed(portfolios: dict[str, tuple[list[str], dict[str, float]]], day: str = "2026-06-30") -> None:
    store = _store()
    for cid, name in (("c_a", "Alpha AG"), ("c_b", "Beta plc"), ("c_c", "Gamma SA"), ("c_d", "Delta Oy")):
        store.save_company(CompanyRef(company_id=cid, name=name))
        store.save_security(
            SecurityRef(security_id=f"s_{cid[2:]}", name=name, asset_class="equity", currency="EUR", company_id=cid)
        )
    for pid, (tags, holdings) in portfolios.items():
        store.save_portfolio(Portfolio(portfolio_id=pid, name=pid, tags=tags))
        if holdings:
            store.save_snapshot(
                pid, day, [Holding(holder_id=pid, security_id=s, as_of_date=day, market_value_eur=v) for s, v in holdings.items()]
            )


FIXTURE = {
    "p_nordic_eq": (["client:nordic", "client_name:Nordic Sovereign"], {"s_a": 600.0, "s_b": 300.0}),
    "p_nordic_fi": (["client:nordic"], {"s_b": 100.0}),
    "p_house": ([], {"s_c": 500.0}),
    "p_bad": (["client:Not Valid!"], {"s_d": 50.0}),
}


def _fixture(dsn: str, **extra) -> None:
    _seed(FIXTURE | extra)
    eng = PostgresEngagementStore(dsn)
    eng.open_issue("c_a", "Alpha AG", theme="climate")
    _, closed = eng.open_issue("c_a", "Alpha AG", theme="board")
    eng.set_issue_status("c_a", closed.issue_id, IssueStatus.CLOSED)
    _, stalled = eng.open_issue("c_c", "Gamma SA", theme="water")
    eng.set_issue_status("c_c", stalled.issue_id, IssueStatus.STALLED)


def _as(user: str) -> TestClient:
    """Sign in as `user` through the real router-level `authorize` (the autouse fixture overrides it)."""
    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides[current_user] = lambda: Principal(user_id=user, name=user, role=USERS[user])
    return TestClient(app)


BODY = {"company_id": "c_b", "exception_type": "exclusion_list", "note": " Client excludes coal "}
BASE = "/api/stewardship/mandates"


def _create(user: str = "analyst1", **body) -> dict:
    r = _as(user).post(f"{BASE}/nordic/exceptions", json=BODY | body)
    assert r.status_code == 201, r.text
    return r.json()


def _decide(user: str, exception_id: str, decision: str):
    return _as(user).post(f"{BASE}/nordic/exceptions/{exception_id}/decision", json={"decision": decision})


def test_ac1_mandates(db):
    _fixture(db)
    assert _as("viewer1").get(BASE).json()["mandates"] == [
        {"mandate_id": "house", "kind": "house", "label": "House",
         "portfolio_ids": ["p_bad", "p_house", "p_nordic_eq", "p_nordic_fi"], "aum_eur": 1550.0, "company_count": 4},
        {"mandate_id": "nordic", "kind": "client", "label": "Nordic Sovereign",
         "portfolio_ids": ["p_nordic_eq", "p_nordic_fi"], "aum_eur": 1000.0, "company_count": 2},
    ]  # fmt: skip


def test_ac2_ac3_ac5_ac6_label_case_house_tag_and_empty(db):
    _fixture(db, p_x=(["client:ukdb"], {"s_c": 10.0}), p_house=(["client:NORDIC", "client:house"], {"s_c": 500.0}),
             p_empty=(["client:empty"], {}))  # fmt: skip
    m = {x["mandate_id"]: x for x in _as("viewer1").get(BASE).json()["mandates"]}
    assert list(m) == ["house", "empty", "nordic", "ukdb"]
    assert m["house"]["kind"] == "house"
    assert m["ukdb"] == {"mandate_id": "ukdb", "kind": "client", "label": "ukdb", "portfolio_ids": ["p_x"],
                         "aum_eur": 10.0, "company_count": 1}  # fmt: skip
    assert m["nordic"]["portfolio_ids"] == ["p_house", "p_nordic_eq", "p_nordic_fi"]
    assert m["nordic"]["aum_eur"] == 1500.0
    assert m["empty"] == {"mandate_id": "empty", "kind": "client", "label": "empty", "portfolio_ids": ["p_empty"],
                          "aum_eur": 0.0, "company_count": 0}  # fmt: skip


def test_ac4_no_portfolios(db):
    assert _as("viewer1").get(BASE).json()["mandates"] == [
        {"mandate_id": "house", "kind": "house", "label": "House", "portfolio_ids": [], "aum_eur": 0.0, "company_count": 0}
    ]


def test_ac7_ac9_client_overlay(db):
    _fixture(db)
    o = _as("viewer1").get(f"{BASE}/nordic/overlay").json()
    assert o["holdings"] == [
        {"company_id": "c_a", "name": "Alpha AG", "exposure_eur": 600.0, "weight_pct": 60.0, "engaged": True,
         "open_issues": 1, "live_exceptions": 0},
        {"company_id": "c_b", "name": "Beta plc", "exposure_eur": 400.0, "weight_pct": 40.0, "engaged": False,
         "open_issues": 0, "live_exceptions": 0},
    ]  # fmt: skip
    assert (o["aum_eur"], o["company_count"], o["engaged_count"], o["live_exception_count"], o["house_view_pct"],
            o["exceptions"]) == (1000.0, 2, 1, 0, 100.0, [])  # fmt: skip
    assert _as("viewer1").get(f"{BASE}/nobody/overlay").status_code == 404


def test_ac8_house_overlay(db):
    _fixture(db)
    o = _as("viewer1").get(f"{BASE}/house/overlay").json()
    assert [(h["company_id"], h["exposure_eur"]) for h in o["holdings"]] == [
        ("c_a", 600.0),
        ("c_c", 500.0),
        ("c_b", 400.0),
        ("c_d", 50.0),
    ]
    assert o["holdings"][1]["engaged"] is True and o["holdings"][1]["open_issues"] == 1
    assert (o["engaged_count"], o["live_exception_count"], o["house_view_pct"], o["exceptions"]) == (2, 0, 100.0, [])


def test_ac45_newest_snapshot_per_portfolio(db):
    _fixture(db)
    store = _store()
    store.save_snapshot(
        "p_nordic_eq",
        "2026-07-31",
        [Holding(holder_id="p_nordic_eq", security_id="s_a", as_of_date="2026-07-31", market_value_eur=200.0)],
    )
    o = _as("viewer1").get(f"{BASE}/nordic/overlay").json()
    assert [(h["company_id"], h["exposure_eur"]) for h in o["holdings"]] == [("c_a", 200.0), ("c_b", 100.0)]
    assert o["aum_eur"] == 300.0


def test_ac10_ac11_ac12_create(db):
    _fixture(db)
    e = _create()
    assert re.fullmatch(r"cexc_[0-9a-f]{12}", e["exception_id"])
    assert {k: e[k] for k in ("client_id", "company_id", "exception_type", "theme", "note", "status", "decision",
                              "created_by", "decided_by", "decided_at")} == {
        "client_id": "nordic", "company_id": "c_b", "exception_type": "exclusion_list", "theme": None,
        "note": "Client excludes coal", "status": "open", "decision": "pending", "created_by": "analyst1",
        "decided_by": None, "decided_at": None,
    }  # fmt: skip
    assert _sql(
        db,
        "SELECT client_name, legacy_company_id, company_uuid, source, extension_metadata->>'created_by' "
        "FROM stw_client_exceptions",
    ) == [("Nordic Sovereign", "c_b", None, "app", "analyst1")]
    o = _as("viewer1").get(f"{BASE}/nordic/overlay").json()
    assert (o["live_exception_count"], o["holdings"][1]["live_exceptions"], o["house_view_pct"]) == (1, 1, 50.0)
    assert [x["exception_id"] for x in o["exceptions"]] == [e["exception_id"]]


def test_ac13_ac46_dismissed_is_not_live(db):
    _fixture(db)
    _create()
    second = _create()
    assert _decide("approver1", second["exception_id"], "decline").status_code == 200
    rows = _as("viewer1").get(f"{BASE}/nordic/exceptions").json()["exceptions"]
    assert [(r["exception_id"], r["status"]) for r in rows][0] == (second["exception_id"], "dismissed")
    assert len(rows) == 2
    o = _as("viewer1").get(f"{BASE}/nordic/overlay").json()
    assert (o["live_exception_count"], o["holdings"][1]["live_exceptions"]) == (1, 1)


@pytest.mark.parametrize(
    ("user", "mandate", "body", "status", "detail"),
    [
        ("viewer1", "nordic", {}, 403, None),  # AC-14
        ("viewer1", "nobody", {}, 403, None),  # AC-15
        ("analyst1", "nordic", {"company_id": "c_c"}, 422, "Company c_c is not held by mandate nordic"),  # AC-16
        ("analyst1", "nordic", {"note": "   "}, 422, "Note must not be blank"),  # AC-17
        ("analyst1", "nordic", {"exception_type": "escalation_override"}, 422, None),  # AC-18
        ("analyst1", "house", {}, 404, None),  # AC-19
        ("analyst1", "nobody", {}, 404, None),
    ],
)
def test_ac14_to_ac19_refused_creates(db, user, mandate, body, status, detail):
    _fixture(db)
    r = _as(user).post(f"{BASE}/{mandate}/exceptions", json=BODY | body)
    assert r.status_code == status
    if detail:
        assert r.json()["detail"] == detail
    assert _sql(db, "SELECT count(*) FROM stw_client_exceptions") == [(0,)]


def test_ac20_house_has_no_exception_list(db):
    _fixture(db)
    assert _as("viewer1").get(f"{BASE}/house/exceptions").status_code == 404
    assert _as("viewer1").get(f"{BASE}/nobody/exceptions").status_code == 404


def test_ac21_adopt_then_ac25_already_decided(db):
    _fixture(db)
    e = _create()
    r = _decide("approver1", e["exception_id"], "adopt")
    assert r.status_code == 200
    body = r.json()
    assert (body["decision"], body["status"], body["decided_by"]) == ("adopt", "active", "approver1")
    assert body["decided_at"]
    again = _decide("approver2", e["exception_id"], "decline")
    assert again.status_code == 409
    assert again.json()["detail"] == f"Exception {e['exception_id']} is already decided"
    assert _sql(db, "SELECT decision, status, decided_by FROM stw_client_exceptions") == [("adopt", "active", "approver1")]


def test_ac22_decline(db):
    _fixture(db)
    body = _decide("approver1", _create()["exception_id"], "decline").json()
    assert (body["decision"], body["status"]) == ("decline", "dismissed")


def test_ac23_four_eyes(db):
    _fixture(db)
    e = _create("approver1")
    r = _decide("approver1", e["exception_id"], "decline")
    assert r.status_code == 403
    assert r.json()["detail"] == "Four-eyes rule: client exception decision needs an approver who is not an author"
    assert _sql(db, "SELECT decision FROM stw_client_exceptions") == [("pending",)]


def test_ac24_analyst_cannot_decide(db):
    _fixture(db)
    r = _decide("analyst1", _create()["exception_id"], "adopt")
    assert r.status_code == 403
    assert r.json()["detail"] == "Requires role 'approver' for client exception decision"


def test_ac26_ac27_unknown_exception_and_bad_body(db):
    _fixture(db)
    assert _decide("approver1", "cexc_000000000000", "adopt").status_code == 404
    assert _decide("approver1", "cexc_000000000000", "maybe").status_code == 422
