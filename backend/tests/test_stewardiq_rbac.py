"""Slice 2 (four-eyes approval rules): unit rows of the stewardiq-four-eyes-rbac-design spec."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.config import get_settings
from arp.core.auth import Principal
from arp.domains.stewardiq.public import ApprovalRefused, check_approval, normalize_actor_id
from arp.stewardship import drafting

MSG_BLANK = "Approval needs a signed-in person"
MSG_MODEL = "Rule R1: the reserved actor 'model' cannot approve"


def test_normalize_strips_and_lowercases():  # AC-3
    assert normalize_actor_id("  Ana ") == "ana"


@pytest.mark.parametrize("raw", [None, "", " \t"])
def test_normalize_refuses_blank(raw):  # AC-4
    with pytest.raises(ApprovalRefused) as exc:
        normalize_actor_id(raw)
    assert exc.value.args == (MSG_BLANK,)


@pytest.mark.parametrize("raw", ["model", " MODEL "])
def test_normalize_refuses_model(raw):  # AC-5
    with pytest.raises(ApprovalRefused) as exc:
        normalize_actor_id(raw)
    assert exc.value.args == (MSG_MODEL,)


def test_check_approval_returns_normalized_approver():  # AC-6
    assert check_approval(authors=["ana"], approver_id=" Bo ", approver_role="approver", action="x") == "bo"


@pytest.mark.parametrize("role", ["viewer", "analyst", "nobody"])
def test_check_approval_needs_approver_role(role):  # AC-7
    with pytest.raises(ApprovalRefused) as exc:
        check_approval(authors=["ana"], approver_id="bo", approver_role=role, action="outreach approval")
    assert exc.value.args == ("Requires role 'approver' for outreach approval",)


def test_check_approval_refuses_an_author():  # AC-8
    with pytest.raises(ApprovalRefused) as exc:
        check_approval(authors=["Ana", "bo "], approver_id="BO", approver_role="approver", action="outreach approval")
    assert exc.value.args == ("Four-eyes rule: outreach approval needs an approver who is not an author",)


def test_model_is_checked_before_role():  # AC-9
    with pytest.raises(ApprovalRefused) as exc:
        check_approval(authors=["ana"], approver_id="model", approver_role="viewer", action="x")
    assert exc.value.args == (MSG_MODEL,)


def test_blank_and_model_authors_are_ignored():  # AC-10
    assert check_approval(authors=["", "model"], approver_id="bo", approver_role="approver", action="x") == "bo"


def _save_draft(root, by="ana"):
    drafting.DraftStore(root).save(
        {
            "draft_id": "drf_s2",
            "status": "draft",
            "style_flags": [],
            "created_at": "2026-11-28T00:00:00+00:00",
            "history": [{"at": "2026-11-28T00:00:00+00:00", "by": by, "action": "created"}],
        }
    )


@pytest.fixture
def real_auth(monkeypatch, tmp_path):
    from arp.api.auth import authorize, current_user
    from arp.api.main import app

    monkeypatch.setenv("ARP_STEWARDSHIP_STREAMS_DIR", str(tmp_path))
    get_settings.cache_clear()
    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides.pop(current_user, None)
    yield app
    get_settings.cache_clear()


def test_dev_sign_in_as_model_cannot_approve(real_auth, monkeypatch, tmp_path):  # AC-16
    monkeypatch.setenv("ARP_AUTH_MODE", "dev")
    monkeypatch.setenv("ARP_DEV_USER", "model")
    get_settings.cache_clear()
    _save_draft(tmp_path)
    client = TestClient(real_auth, client=("127.0.0.1", 5000))
    r = client.post("/api/stewardship/drafts/drf_s2/approve", json={"note": ""})
    assert r.status_code == 403
    assert r.json()["detail"] == MSG_MODEL


@pytest.mark.parametrize(
    ("user_id", "role", "status", "detail"),
    [
        ("ana", "analyst", 403, "Requires role 'approver' for outreach approval"),
        ("Ana ", "approver", 403, "Four-eyes rule: outreach approval needs an approver who is not an author"),
        ("bo", "approver", 200, None),
    ],
)
def test_approve_route_maps_refusals_to_403(monkeypatch, tmp_path, user_id, role, status, detail):
    from arp.api.auth import authorize, current_user
    from arp.api.main import app

    monkeypatch.setenv("ARP_STEWARDSHIP_STREAMS_DIR", str(tmp_path))
    get_settings.cache_clear()
    _save_draft(tmp_path)
    principal = Principal(user_id=user_id, name=user_id, role=role)
    app.dependency_overrides[authorize] = lambda: principal
    app.dependency_overrides[current_user] = lambda: principal
    try:
        r = TestClient(app).post("/api/stewardship/drafts/drf_s2/approve", json={"note": ""})
    finally:
        get_settings.cache_clear()
    assert r.status_code == status
    if detail:
        assert r.json()["detail"] == detail
    else:
        assert r.json()["approved_by"] == user_id


def test_unknown_draft_is_404_before_role(monkeypatch, tmp_path):
    from arp.api.auth import current_user
    from arp.api.main import app

    monkeypatch.setenv("ARP_STEWARDSHIP_STREAMS_DIR", str(tmp_path))
    get_settings.cache_clear()
    app.dependency_overrides[current_user] = lambda: Principal(user_id="ana", name="ana", role="analyst")
    try:
        r = TestClient(app).post("/api/stewardship/drafts/drf_doesnotexist/approve", json={"note": ""})
    finally:
        get_settings.cache_clear()
    assert r.status_code == 404
    assert r.json()["detail"] == "Unknown draft"
