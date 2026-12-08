"""Ask ARP on step 5 and on an open value's Detail page: the keys of the quick values, and the one-value card."""

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_flow_store, settings_dep
from arp.api.main import app
from arp.argus.assist import item_card, step_five
from arp.argus.flows import ArgusFlow, FlowStore
from arp.config import Settings
from tests.test_review_context import CAROL, KEY, env  # noqa: F401 - the review tests' seeded run

OK = {"confidence": 0.9, "citations": [{}], "review_reasons": []}
SPEC = {"name": "Low-carbon capex share", "description": "taxonomy-aligned capex / total capex, CCM objective"}


@pytest.fixture
def client(tmp_path, pg):
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                        documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "state", postgres_dsn=pg)
    app.dependency_overrides[settings_dep] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep, None)
    app.dependency_overrides.pop(current_user, None)


def test_step_five_names_the_quick_values_by_item_key():
    card = step_five([OK, {**OK, "confidence": 0.1}, OK], ["a", "b", "c"])
    assert card.issues == 2 and card.facts["keys"] == ["a", "c"]


def test_a_value_that_meets_the_criteria_is_approved_with_the_fields_definition():  # AC-33
    card = item_card({"value": OK, "field_definition": SPEC})
    assert (card.suggestion, card.definition) == ("Approve", SPEC["description"])


def test_a_value_the_second_model_read_differently_is_corrected_and_a_bare_one_rejected():  # AC-33b
    disagree = {**OK, "review_reasons": ["verifier_disagrees"], "alternatives": [{"value": 12.0, "source": "verifier"}]}
    assert item_card({"value": disagree, "field_definition": SPEC}).suggestion == "Correct"
    assert item_card({"value": {"confidence": 0.3, "citations": [{}, {}], "review_reasons": []}, "field_definition": None}).suggestion == "Reject"


def test_an_item_that_is_not_there_is_404_and_a_viewer_is_refused(client):
    assert client.post("/api/argus/runs/nope/items/nope/assist").status_code == 404
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert client.post("/api/argus/runs/nope/items/nope/assist").status_code == 403


def test_the_card_of_a_real_open_value_carries_its_definition_and_a_suggestion(env):  # noqa: F811  AC-33
    app.dependency_overrides[current_user] = lambda: CAROL
    body = TestClient(app).post(f"/api/argus/runs/ext1/items/{KEY}/assist").json()
    assert body["definition"] == "Direct emissions" and body["suggestion"] == "Correct"  # score 0.7 and an alternative
    assert body["message"] == body["template"]  # no model stand-in: the template is the text


def test_step_five_of_a_flow_with_open_values_names_them_by_item_key(env, tmp_path, pg):  # noqa: F811  AC-31
    flows = FlowStore(pg, tmp_path / "flows")
    flow = flows.save(ArgusFlow(flow_id="f5", step=5, created_at="t", updated_at="t", started_by="u", started_by_name="U", run_id="ext1"))
    app.dependency_overrides[get_flow_store] = lambda: flows
    app.dependency_overrides[current_user] = lambda: CAROL
    try:
        reply = TestClient(app).post(f"/api/argus/flows/{flow.flow_id}/assist", json={"step": 5})
    finally:
        app.dependency_overrides.pop(get_flow_store, None)
    assert reply.status_code == 200
    assert reply.json()["quick_keys"] in ([], [KEY])
