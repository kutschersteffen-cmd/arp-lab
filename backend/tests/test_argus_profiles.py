"""Argus settings profiles (argus-target-state slice 8, AC-55 to AC-63)."""

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.argus.profiles import ProfileOverrides, ProfileSettings, ProfileStore, resolve, run_params
from arp.config import Settings
from arp.extraction.pipeline import create_extraction_run
from arp.schemas.datapoints import DataPointSchema

ALL = {"mode": "normal", "passages_per_field": 12, "batch_size": 0, "send_below_score": 0.6, "model": None, "ocr": "auto",
       "cost_limit_usd": 25, "run_review": True}
QUICK = {"mode": "cheap", "passages_per_field": 3, "batch_size": 2, "send_below_score": 0.6, "model": "m-1", "ocr": "always",
         "cost_limit_usd": 1.0, "run_review": False}


@pytest.fixture
def settings(tmp_path, pg):
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg)


@pytest.fixture
def client(settings):
    app.dependency_overrides[settings_dep] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep, None)
    app.dependency_overrides.pop(current_user, None)


def test_an_empty_store_lists_standard_as_the_default(client):  # AC-55
    assert client.get("/api/argus/profiles").json() == {"profiles": [{"name": "Standard", "default": True, "settings": ALL}]}


def test_create_returns_the_profile_and_a_second_create_is_a_409(client):  # AC-56
    r = client.post("/api/argus/profiles", json={"name": "Quick", "settings": QUICK})
    assert (r.status_code, r.json()) == (201, {"name": "Quick", "default": False, "settings": QUICK})
    again = client.post("/api/argus/profiles", json={"name": "Quick", "settings": ALL})
    assert (again.status_code, again.json()["detail"]) == (409, "A profile with this name exists.")
    listed = client.get("/api/argus/profiles").json()["profiles"]
    assert [(p["name"], p["default"]) for p in listed] == [("Quick", False), ("Standard", True)]  # Standard is kept, still the default


def test_a_viewer_cannot_write_but_can_read(client):  # AC-57
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert client.post("/api/argus/profiles", json={"name": "Quick", "settings": QUICK}).status_code == 403
    assert client.put("/api/argus/profiles/Standard", json={"settings": ALL}).status_code == 403
    assert client.put("/api/argus/profiles/Standard/default").status_code == 403
    assert client.delete("/api/argus/profiles/Standard").status_code == 403
    assert client.get("/api/argus/profiles").status_code == 200


@pytest.mark.parametrize("name,patch", [
    ("P", {"mode": "fast"}), ("P", {"passages_per_field": 0}), ("P", {"passages_per_field": 51}), ("P", {"batch_size": 21}),
    ("P", {"batch_size": -1}), ("P", {"send_below_score": 1.5}), ("P", {"ocr": "maybe"}), ("P", {"cost_limit_usd": 0}),
    ("", {}), ("x" * 61, {}), ("a/b", {}), ("P", {"run_review": "maybe"}),
])
def test_out_of_range_settings_and_names_are_422(client, name, patch):  # AC-58
    assert client.post("/api/argus/profiles", json={"name": name, "settings": {**ALL, **patch}}).status_code == 422


def test_all_eight_keys_are_required_and_the_limits_are_allowed(client):  # AC-58
    missing = {k: v for k, v in ALL.items() if k != "ocr"}
    assert client.post("/api/argus/profiles", json={"name": "P", "settings": missing}).status_code == 422
    edge = {**ALL, "passages_per_field": 50, "batch_size": 20, "send_below_score": 1, "cost_limit_usd": 0.01}
    assert client.post("/api/argus/profiles", json={"name": "x" * 60, "settings": edge}).status_code == 201


def test_the_default_profile_cannot_be_deleted(client):  # AC-59
    r = client.delete("/api/argus/profiles/Standard")
    assert (r.status_code, r.json()["detail"]) == (409, "The default profile cannot be deleted. Make another profile the default first.")
    assert client.delete("/api/argus/profiles/Nope").status_code == 404


def test_make_default_then_delete_the_old_one(client):  # AC-60
    client.post("/api/argus/profiles", json={"name": "Quick", "settings": QUICK})
    assert client.put("/api/argus/profiles/Quick/default").status_code == 204
    assert client.delete("/api/argus/profiles/Standard").status_code == 204
    listed = client.get("/api/argus/profiles").json()["profiles"]
    assert [(p["name"], p["default"]) for p in listed] == [("Quick", True)]
    assert client.put("/api/argus/profiles/Nope/default").status_code == 404


def test_put_changes_the_settings_but_not_the_name_or_default(client):  # AC-65
    client.post("/api/argus/profiles", json={"name": "Quick", "settings": QUICK})
    r = client.put("/api/argus/profiles/Quick", json={"settings": {**QUICK, "passages_per_field": 7}})
    assert (r.status_code, r.json()["settings"]["passages_per_field"], r.json()["default"]) == (200, 7, False)
    std = client.put("/api/argus/profiles/Standard", json={"settings": {**ALL, "ocr": "off"}})
    assert (std.json()["default"], std.json()["settings"]["ocr"]) == (True, "off")
    assert client.put("/api/argus/profiles/Nope", json={"settings": ALL}).status_code == 404
    assert client.put("/api/argus/profiles/Quick", json={"settings": {**QUICK, "mode": "fast"}}).status_code == 422


def test_names_with_spaces_and_unicode_round_trip(client):
    name = "Große Läufe 2"
    assert client.post("/api/argus/profiles", json={"name": name, "settings": QUICK}).status_code == 201
    assert client.put(f"/api/argus/profiles/{name}/default").status_code == 204
    assert any(p["name"] == name and p["default"] for p in client.get("/api/argus/profiles").json()["profiles"])


def test_run_params_hold_only_the_overrides_the_profile_sets():  # AC-61
    quick = ProfileSettings(**QUICK)
    assert run_params(quick, "Quick") == {
        "settings": {"mode": "cheap", "evidence_max_chunks": 3, "extraction_group_size": 2, "confidence_review_threshold": 0.6,
                     "llm_model": "m-1", "vision_fallback_enabled": True},
        "settings_profile": "Quick", "cost_limit_usd": 1.0, "run_review": False}
    off = run_params(ProfileSettings(**{**QUICK, "ocr": "off", "model": None}), "Q")["settings"]
    assert off["vision_fallback_enabled"] is False and "llm_model" not in off
    auto = run_params(ProfileSettings(**{**QUICK, "ocr": "auto"}), "Q")["settings"]
    assert "vision_fallback_enabled" not in auto


def test_the_run_records_the_profile(settings, run_store):  # AC-61
    schema = DataPointSchema.model_validate({"schema_id": "sch_p", "name": "P", "fields": [
        {"field_id": "f1", "name": "F", "description": "d", "data_type": "number", "extraction_instructions": "x"}]})
    extra = run_params(ProfileSettings(**QUICK), "Quick")
    run_id = create_extraction_run(schema, [], settings, run_store, trial=True, extra_params=extra)
    params = run_store.load_manifest(run_id).params
    assert params["settings"]["evidence_max_chunks"] == 3 and params["settings_profile"] == "Quick"
    assert (params["cost_limit_usd"], params["run_review"], params["trial"]) == (1.0, False, True)


def test_a_changed_profile_is_labelled_changed(settings):  # AC-63
    store = ProfileStore(settings.postgres_dsn)
    store.create("Quick", ProfileSettings(**QUICK))
    same = resolve(store, "Quick", ProfileOverrides(passages_per_field=3))  # equal to the profile's value: nothing changed
    assert same[1] == "Quick"
    cs, label = resolve(store, "Quick", ProfileOverrides(passages_per_field=5))
    assert (label, cs.passages_per_field, cs.mode) == ("Quick (changed)", 5, "cheap")
    assert resolve(store, "Quick", ProfileOverrides())[1] == "Quick"


def test_the_extractor_model_must_differ_from_the_verifier(client):
    # normal quality verifies with claude-opus-5-5 (MODES): the same model as extractor shares its blind spots
    r = client.post("/api/argus/profiles", json={"name": "Same", "settings": {**ALL, "model": "claude-opus-5-5"}})
    assert r.status_code == 422 and "claude-opus-5-5" in r.text
    assert client.post("/api/argus/profiles", json={"name": "Other", "settings": {**ALL, "model": "m-1"}}).status_code == 201
    assert client.put("/api/argus/profiles/Other", json={"settings": {**ALL, "model": "claude-opus-5-5"}}).status_code == 422
    assert client.post("/api/argus/profiles", json={"name": "Max", "settings": {**ALL, "mode": "max", "model": "claude-opus-5-5"}}).status_code == 201  # max verifies with another model


def test_an_override_that_makes_the_profile_invalid_is_refused(settings):
    import pytest as _pytest

    store = ProfileStore(settings.postgres_dsn)
    store.create("Custom", ProfileSettings(**{**ALL, "model": "claude-opus-5-5", "mode": "max"}))
    with _pytest.raises(ValueError, match="differ from the verifier"):
        resolve(store, "Custom", ProfileOverrides(mode="normal"))
