"""A Research Desk answer handed to Argus: a flow whose step 3 already holds a released schema of the answer's fields."""

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings
from arp.db import models as m
from arp.db.fields import SchemaRegistry
from arp.db.session import transaction

ALICE = Principal(user_id="alice", name="Alice", role="analyst")
FIELDS = [{"field_id": f"f{i}", "name": f"Field {i}", "description": f"What {i} means", "type": "number", "unit": "EUR m"} for i in range(1, 5)]


@pytest.fixture
def client(tmp_path, pg):
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                        documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "state", postgres_dsn=pg)
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[current_user] = lambda: ALICE
    with transaction(pg) as s:
        s.add_all([m.DeskChat(owner_id="alice", title="Green capex share"), m.DeskChat(owner_id="bob", title="Bob's chat")])
        s.flush()
        ids = [c.id for c in s.query(m.DeskChat).order_by(m.DeskChat.id).all()][-2:]
    yield TestClient(app), settings, ids
    app.dependency_overrides.pop(settings_dep, None)
    app.dependency_overrides.pop(current_user, None)


def test_a_chat_becomes_a_flow_with_a_released_schema(client):  # AC-76
    http, settings, (mine, _) = client
    r = http.post("/api/argus/flows/from-desk", json={"chat_id": mine, "fields": FIELDS})
    assert r.status_code == 201, r.text
    flow = r.json()
    assert flow["started_from"] == "Research Desk"
    assert flow["desk_chat"] == {"chat_id": mine, "title": "Green capex share", "fields": 4}
    choice = flow["schema_choice"]
    schema = SchemaRegistry(settings.postgres_dsn).get(choice["schema_id"], choice["version"])
    assert (schema.name, schema.version, schema.release_flag, len(schema.fields)) == ("Green capex share", 1, True, 4)
    assert [f.name for f in schema.fields] == [f["name"] for f in FIELDS]


def test_who_may_hand_over_what(client):  # AC-77
    http, _, (mine, bobs) = client
    body = {"chat_id": mine, "fields": FIELDS}
    assert http.post("/api/argus/flows/from-desk", json={"chat_id": 99999, "fields": FIELDS}).status_code == 404
    assert http.post("/api/argus/flows/from-desk", json={"chat_id": bobs, "fields": FIELDS}).status_code == 404  # another user's chat
    assert http.post("/api/argus/flows/from-desk", json={"chat_id": mine, "fields": []}).status_code == 422
    app.dependency_overrides[current_user] = lambda: Principal(user_id="alice", name="Alice", role="viewer")
    assert http.post("/api/argus/flows/from-desk", json=body).status_code == 403
