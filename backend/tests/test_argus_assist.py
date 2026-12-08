"""Ask ARP cards on Argus steps 1, 2 and 5: counts and buttons come from the server, the model only words the text."""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.argus.assist import is_quick_yes, step_five
from arp.argus.documents import reading
from arp.config import Settings
from arp.storage.parsed_content_cache import ParsedContent
from tests.pdf_fixtures import FILLER, make_pdf

LIST = "name,company_id\nApple Inc,aapl\nMicrosoft Corporation,msft\n"


@pytest.fixture
def settings(tmp_path, pg):
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                    documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "state", postgres_dsn=pg)


@pytest.fixture
def client(settings):
    app.dependency_overrides[settings_dep] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep, None)
    app.dependency_overrides.pop(current_user, None)


@pytest.fixture
def fid(client):
    fid = client.post("/api/argus/flows").json()["flow_id"]
    assert client.post(f"/api/argus/flows/{fid}/companies/upload", files={"file": ("u.csv", LIST)}).status_code == 200
    return fid


def assist(client, fid, step):
    return client.post(f"/api/argus/flows/{fid}/assist", json={"step": step})


def test_step_one_offers_an_edit_button_for_each_row_with_a_problem(client, fid):
    rows = client.get(f"/api/argus/flows/{fid}").json()["rows"]
    bad = [r for r in rows if r["problem"]]
    assert bad, "the fixture must contain a company without an identifier"
    body = assist(client, fid, 1).json()
    assert body["issues"] == len(bad)
    assert [(a["kind"], a["company_id"]) for a in body["actions"]] == [("edit_company", r["company_id"]) for r in bad]
    assert all(r["name"] in body["template"] for r in bad)
    assert body["message"] == body["template"]  # no stand-in file: the template is the text


def test_step_two_offers_find_documents_for_a_company_without_a_file(client, fid, tmp_path):
    pdf = make_pdf(tmp_path / "a.pdf", ["Apple Inc Annual Report 2025", FILLER], n_pages=2).read_bytes()
    r = client.post(f"/api/argus/flows/{fid}/documents/upload", data={"company_id": "aapl", "doc_type": "10-K"},
                    files={"file": ("a.pdf", pdf, "application/pdf")})
    assert r.status_code == 200, r.text
    body = assist(client, fid, 2).json()
    assert [(a["kind"], a["company_id"]) for a in body["actions"]] == [("find_documents", "msft")]
    assert body["issues"] == 1 and "Microsoft Corporation has no document yet." in body["template"]


def test_step_five_text_is_the_template_even_with_a_model(client, fid, settings, tmp_path):
    standins = tmp_path / "standins" / "model"
    standins.mkdir(parents=True)
    (standins / "ArgusAssistText.json").write_text(json.dumps({"output": {"message": "from the model"}}))
    settings.standins_dir = tmp_path / "standins"
    body = assist(client, fid, 5).json()
    assert body["message"] == body["template"] and "0 of the 0 open values" in body["template"]
    assert body["actions"] == []


def test_a_model_paragraph_replaces_the_template_on_steps_one_and_two_only(client, fid, settings, tmp_path):
    standins = tmp_path / "standins" / "model"
    standins.mkdir(parents=True)
    (standins / "ArgusAssistText.json").write_text(json.dumps({"output": {"message": "from the model"}}))
    settings.standins_dir = tmp_path / "standins"
    assert assist(client, fid, 1).json()["message"] == "from the model"


def test_a_model_failure_leaves_the_template(client, fid, settings, tmp_path):  # AC-82
    (tmp_path / "empty").mkdir()
    settings.standins_dir = tmp_path / "empty"  # no ArgusAssistText.json: the stand-in raises
    body = assist(client, fid, 1).json()
    assert body["message"] == body["template"]


def test_only_steps_one_two_and_five_have_a_card(client, fid):
    assert assist(client, fid, 3).status_code == 422
    assert assist(client, "nope", 1).status_code == 404


def test_a_viewer_cannot_ask(client, fid):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert assist(client, fid, 1).status_code == 403


def test_a_quick_yes_needs_score_one_passage_and_no_verifier_disagreement():
    ok = {"confidence": 0.9, "citations": [{}], "review_reasons": []}
    assert is_quick_yes(ok)
    assert not is_quick_yes({**ok, "confidence": 0.79})
    assert not is_quick_yes({**ok, "citations": [{}, {}]})
    assert not is_quick_yes({**ok, "review_reasons": ["verifier_disagrees"]})
    assert "1 of the 2 open values only need a yes" in step_five([ok, {**ok, "confidence": 0.1}]).template


def test_find_documents_can_be_limited_to_one_company(client, fid, monkeypatch):
    from arp.api.routers import argus as router

    started = []

    async def fake(run_id, companies, **kw):
        started.append([c.company_id for c in companies])

    monkeypatch.setattr(router, "execute_discovery_run", fake)
    client.patch(f"/api/argus/flows/{fid}", json={"source": "filings"})
    assert client.post(f"/api/argus/flows/{fid}/documents/find", json={"company_id": "zzz"}).status_code == 400
    assert client.post(f"/api/argus/flows/{fid}/documents/find", json={"company_id": "msft"}).status_code == 200
    assert started == [["msft"]]


def test_reading_counts_pages_and_scanned_pages():
    text = "x" * 50 + "\n" + "   " + "y" * 60
    stub = SimpleNamespace(lookup=lambda key, version: ParsedContent(
        content_key=key, full_text=text, page_breaks=[0, 51, 51 + 3], text_sha256="s"))
    assert reading(stub, "k") == (3, 1)
    assert reading(SimpleNamespace(lookup=lambda key, version: None), "k") == (None, None)
