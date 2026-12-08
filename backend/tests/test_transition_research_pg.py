"""Transition Intel research agents and document stream, slice 2 of spec transition-intel-workbench (AC-37 to
AC-45, D27–D30). The model, search and fetches are answered by stand-ins (arp/standins.py)."""

from __future__ import annotations

import io
import json

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from arp.api.auth import Principal, current_user
from arp.api.main import app

BASE = "/api/transition-projects/climate_transition"
R = BASE + "/research"
ANALYST = Principal(user_id="analyst1", name="analyst1", role="analyst")
VIEWER = Principal(user_id="viewer1", name="viewer1", role="viewer")
SOURCE = ("Renewable Power Generation Costs. In the European Union, new utility-scale solar PV had a levelised cost "
          "of USD 48/MWh in 2024, below the USD 105/MWh of a new-build gas combined-cycle plant.")
QUOTE = "new utility-scale solar PV had a levelised cost of USD 48/MWh in 2024"
URL = "https://www.irena.org/costs-2024.pdf"


def _pdf(text: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, text)
    c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture
def stand_ins(tmp_path, monkeypatch):
    from arp.config import get_settings

    folder = tmp_path / "standins"
    (folder / "model").mkdir(parents=True)
    (folder / "search.json").write_text(json.dumps({"results": [
        {"title": "A blog", "url": "https://example.com/post", "snippet": "opinion"},
        {"title": "IRENA costs", "url": URL, "snippet": "LCOE"}]}))
    (folder / "fetch.json").write_text(json.dumps({URL: {"text": SOURCE}}))
    monkeypatch.setenv("ARP_STANDINS_DIR", str(folder))
    get_settings.cache_clear()

    def answer(values: dict, quotes: dict) -> None:
        (folder / "model" / "TransitionResearchDraft.json").write_text(
            json.dumps({"output": {"values": values, "quotes": quotes}}))

    yield answer
    get_settings.cache_clear()


@pytest.fixture
def api(pg, stand_ins):
    app.dependency_overrides[current_user] = lambda: ANALYST
    client = TestClient(app)
    client.answer = stand_ins
    yield client
    app.dependency_overrides.pop(current_user, None)


def _session_with_approved_url(api) -> tuple[str, str]:
    res = api.post(R + "/sessions")
    assert res.status_code == 201
    sid = res.json()["session_id"]
    results = api.post(R + "/search", json={"session_id": sid, "query": "lcoe eu"}).json()["results"]
    assert [r["url"] for r in results] == [URL, "https://example.com/post"]  # ranked by authority_score
    assert results[0]["authority_score"] > results[1]["authority_score"]
    src = results[0]["source_id"]
    assert api.post(f"{R}/sessions/{sid}/sources/{src}/approve").status_code == 200
    return sid, src


def _cell(api):
    return api.get(BASE + "/barriers/matrix").json()["cells"]["PWR-T1"]["European Union"]


def test_unapproved_source_is_refused(api):  # AC-37
    sid, src = _session_with_approved_url(api)
    body = {"session_id": sid, "source_ids": ["S2"], "target": {"criterion_code": "PWR-T1", "region": "European Union"}}
    res = api.post(R + "/draft-barrier", json=body)
    assert (res.status_code, res.json()) == (422, {"detail": "source not approved: S2"})


def test_ungrounded_quote_is_left_out(api):  # AC-38
    sid, src = _session_with_approved_url(api)
    api.answer({"rating": "H", "rationale": "Renewables are cheaper."},
               {"rating": QUOTE, "rationale": "Offshore wind auctions in Japan cleared at record lows this spring."})
    body = {"session_id": sid, "source_ids": [src], "target": {"criterion_code": "PWR-T1", "region": "EU"}}
    res = api.post(R + "/draft-barrier", json=body)
    assert res.status_code == 200
    out = res.json()
    assert out["value"] == {"rating": "H"} and out["ungrounded"] == ["rationale"]
    assert out["proposal"]["proposed"]["origin"] == "agent_draft"
    assert out["proposal"]["proposed"]["rationale"] is None  # the ungrounded rationale is not stored


def test_barrier_draft_only_proposes(api):  # AC-39
    sid, src = _session_with_approved_url(api)
    api.answer({"rating": "L"}, {"rating": QUOTE})
    body = {"session_id": sid, "source_ids": [src], "target": {"criterion_code": "PWR-T1", "region": "European Union"}}
    assert api.post(R + "/draft-barrier", json=body).status_code == 200
    cell = _cell(api)
    assert (cell["rating"], cell["proposed"]["rating"], cell["proposed"]["origin"]) == ("H", "L", "agent_draft")
    assert cell["proposed"]["approved_sources"][0]["source_id"] == src
    history = api.get(BASE + "/barriers/cells/PWR-T1/European%20Union/history").json()
    assert [h["origin"] for h in history] == ["bundled", "agent_draft"]


def test_barrier_draft_without_grounded_rating_stores_nothing(api):  # D30
    sid, src = _session_with_approved_url(api)
    api.answer({"rating": "L", "evidence": "USD 48/MWh"}, {"rating": "a sentence that is nowhere in the source",
                                                          "evidence": QUOTE})
    body = {"session_id": sid, "target": {"criterion_code": "PWR-T1", "region": "European Union"}}
    out = api.post(R + "/draft-barrier", json=body).json()
    assert out["proposal"] is None and out["ungrounded"] == ["rating"] and out["value"] == {"evidence": "USD 48/MWh"}
    assert _cell(api)["proposed"] is None


def test_benchmark_draft_only_proposes(api):  # AC-40
    sid, src = _session_with_approved_url(api)

    def power():
        return next(p for p in api.get(BASE + "/pathways").json() if p["sector"] == "Power & Utilities")

    before = power()["low_carbon_capex_pct"]
    api.answer({"low_carbon_capex_pct": 48}, {"low_carbon_capex_pct": QUOTE})
    body = {"session_id": sid, "source_ids": [src], "target": {"sector": "Power & Utilities"}}
    assert api.post(R + "/draft-benchmark", json=body).status_code == 200
    after = power()
    assert (after["low_carbon_capex_pct"], after["proposed"]["low_carbon_capex_pct"]) == (before, 48)
    assert after["proposed"]["origin"] == "agent_draft"


def test_indicator_draft_only_proposes(api):  # AC-41
    sid, src = _session_with_approved_url(api)

    def ambition():
        return next(i for i in api.get(BASE + "/indicators").json() if i["id"] == "tp_a_ambition_4")

    before = ambition()
    api.answer({"guideline": "Count solar costs.", "rules": [{"kind": "requires", "field": "tp_nope", "equals": "YES"}]},
               {"guideline": QUOTE, "rules": QUOTE})
    body = {"session_id": sid, "source_ids": [src], "target": {"field_id": "tp_a_ambition_4"}}
    out = api.post(R + "/draft-indicator", json=body).json()
    assert "rules" in out["ungrounded"] and out["value"] == {"guideline": "Count solar costs."}  # bad rule dropped
    after = ambition()
    assert (after["guideline"], after["status"]) == (before["guideline"], "proposed")
    assert (after["proposed"]["guideline"], after["proposed"]["origin"]) == ("Count solar costs.", "agent_draft")


def test_pdf_upload_streams_back_and_can_be_approved(api):  # AC-42, D29
    data = _pdf(SOURCE[:90])
    sid = api.post(R + "/sessions").json()["session_id"]
    res = api.post(R + "/upload", files={"file": ("costs.pdf", data, "application/pdf")}, data={"session_id": sid})
    assert res.status_code == 201
    doc_id = res.json()["doc_id"]
    got = api.get(f"{R}/documents/{doc_id}")
    assert got.status_code == 200 and got.headers["content-type"] == "application/pdf" and got.content == data
    assert api.post(f"{R}/sessions/{sid}/sources/{doc_id}/approve").status_code == 200
    out = api.post(R + "/extract", json={"session_id": sid, "source_ids": [doc_id],
                                         "quote": "Renewable Power Generation Costs. In the European Union"}).json()
    assert out["grounded"] and out["source_id"] == doc_id
    assert api.get(f"/api/transition-projects/prj_other/research/documents/{doc_id}").status_code == 404
    api.answer({"rating": "L"}, {"rating": "Renewable Power Generation Costs. In the European Union"})
    body = {"session_id": sid, "source_ids": [doc_id], "target": {"criterion_code": "PWR-T1", "region": "EU"}}
    cited = api.post(R + "/draft-barrier", json=body).json()["proposal"]["proposed"]["approved_sources"]
    assert [(c["doc_id"], c["page"], c["field"], c["title"]) for c in cited] == [(doc_id, 1, "rating", "costs.pdf")]


def test_search_result_approves_in_another_session_and_citations_name_the_grounding_source(api):  # D29, D30
    sid, src = _session_with_approved_url(api)
    other = api.post(R + "/sessions").json()["session_id"]  # never searched: the source id still resolves
    assert api.post(f"{R}/sessions/{other}/sources/{src}/approve").status_code == 200
    doc_id = api.post(R + "/upload", files={"file": ("u.pdf", _pdf("Uploaded note on grid connection queues."),
                                                     "application/pdf")}).json()["doc_id"]
    assert api.post(f"{R}/sessions/{sid}/sources/{doc_id}/approve").status_code == 200
    api.answer({"rating": "L"}, {"rating": QUOTE})  # grounded in the URL source, not in the requested upload
    body = {"session_id": sid, "source_ids": [doc_id], "target": {"criterion_code": "PWR-T1", "region": "EU"}}
    cited = api.post(R + "/draft-barrier", json=body).json()["proposal"]["proposed"]["approved_sources"]
    assert [(c["source_id"], c["doc_id"], c["page"], c["quote"]) for c in cited] == [(src, None, None, QUOTE)]


def test_missing_document_and_non_pdf(api):  # AC-43, AC-44
    assert api.get(R + "/documents/doc_missing").status_code == 404
    res = api.post(R + "/upload", files={"file": ("notes.txt", b"plain text", "text/plain")})
    assert res.status_code == 415


def test_source_text_unavailable_and_unknown_session(api):  # D29
    sid = api.post(R + "/sessions").json()["session_id"]
    results = api.post(R + "/search", json={"session_id": sid, "query": "x"}).json()["results"]
    blog = next(r["source_id"] for r in results if "example.com" in r["url"])
    res = api.post(f"{R}/sessions/{sid}/sources/{blog}/approve")
    assert (res.status_code, res.json()) == (422, {"detail": f"source text unavailable: {blog}"})
    assert api.post(R + "/search", json={"session_id": "rs_nope", "query": "x"}).status_code == 404
    assert api.post(f"{R}/sessions/{sid}/sources/src_unknown/approve").status_code == 404


def test_viewer_cannot_draft(api):
    from arp.api.auth import authorize

    sid, src = _session_with_approved_url(api)
    app.dependency_overrides.pop(authorize, None)  # the conftest signs every test in past the router check
    app.dependency_overrides[current_user] = lambda: VIEWER
    body = {"session_id": sid, "target": {"sector": "Power & Utilities"}}
    assert api.post(R + "/draft-benchmark", json=body).status_code == 403


def test_draft_golden_cli(pg, tmp_path, stand_ins):  # AC-45, with the stand-in model in place of the real one
    from typer.testing import CliRunner

    from arp.cli import app as cli

    cases = tmp_path / "cases.jsonl"
    cases.write_text(json.dumps({"id": "c1", "kind": "barrier", "target": {"criterion_code": "PWR-T1", "region": "EU"},
                                 "source_text": SOURCE, "expected": {"rating": "H"}}) + "\n")
    stand_ins({"rating": "H"}, {"rating": QUOTE})
    ok = CliRunner().invoke(cli, ["transition-intel", "draft-golden", "--cases", str(cases), "--min-precision", "0.9"])
    assert ok.exit_code == 0, ok.output
    stand_ins({"rating": "L"}, {"rating": QUOTE})
    bad = CliRunner().invoke(cli, ["transition-intel", "draft-golden", "--cases", str(cases), "--min-precision", "0.9"])
    assert bad.exit_code == 1 and "precision 0.00" in bad.output


def test_bundled_golden_cases_are_well_formed():
    from pathlib import Path

    from arp.domains.transition.research import FIELDS, normalise_target
    from arp.domains.transition.research_golden import load_cases

    cases = load_cases(Path(__file__).parent / "golden" / "transition_intel")
    assert len(cases) >= 8 and len({c["id"] for c in cases}) == len(cases)
    for c in cases:
        normalise_target(c["kind"], c["target"])
        assert c["expected"] and set(c["expected"]) <= set(FIELDS[c["kind"]]) and c["source_text"]


def test_latest_session_lists_its_approved_sources(api):  # the research pane after a reload
    assert api.get(R + "/sessions/latest").json() == {"session_id": None, "approved": []}
    sid, src = _session_with_approved_url(api)
    assert api.get(R + "/sessions/latest").json() == {
        "session_id": sid, "approved": [{"source_id": src, "doc_id": None, "title": "IRENA costs", "url": URL}]}
