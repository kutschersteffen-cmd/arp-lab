"""theme-risk-mode slice 2: risk themes, assess_risk, the risk run row and the two API endpoints."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, authorize, current_user
from arp.api.deps import get_run_store
from arp.api.main import app
from arp.config import Settings, get_settings
from arp.llm.factory import build_llm_client
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.research.risk_mode import assess_risk, build_risk_theme, create_risk_theme_run
from arp.schemas.common import CompanyRef, RunManifest, SourceDocument
from arp.schemas.thematic import ActivityDefinition, CompanyMatch, ThemeDefinition

pytestmark = pytest.mark.usefixtures("pg")  # field_evidence reads the stored document index

T = build_risk_theme("Water scarcity", ["water scarcity", "drought"])
DOCS = {
    "d_sec": ["Item 1A. Risk Factors", "Competition is intense.", "Drought could stop production at two plants.",
              "We recycle water at both plants.", "Item 1B. Unresolved Staff Comments", "Water scarcity is a global issue."],
    "d_out": ["Item 1A. Risk Factors", "Competition is intense.", "Item 1B. Unresolved Staff Comments",
              "Water scarcity is a global issue."],
    "d_nosec": ["Our plants need water.", "Droughts hit our region in 2025."],
    "d_toc": ["Item 1A. Risk Factors 12", "Item 1B. Unresolved Staff Comments 20", "Drought is mentioned in our letter.",
              "Item 1A. Risk Factors", "Competition is intense.", "We rely on rain.", "Our suppliers face more storms.",
              "Item 1B. Unresolved Staff Comments"],
    "d_20f": ["Item 3. Key Information", "Our 2025 drought report is online.", "D. Risk Factors", "Competition is intense.",
              "Drought could reduce our harvest.", "Item 4. Information on the Company"],
    "d_pdf": ["Annual report", "Risk report", "Drought could stop our plants."],
    "d_arid": ["Item 1A. Risk Factors", "We sell aridity sensors.", "Item 1B. Unresolved Staff Comments"],
}


def doc(name, doc_type="10-K"):
    return SourceDocument(doc_id=name, company_id="x", doc_type=doc_type, title=name, full_text="\n".join(DOCS[name]),
                          page_breaks=[0, 14] if name == "d_pdf" else [])


def matches(*verdicts, theme=T):
    return [CompanyMatch(company_id="x", name="X Co", activity_id=a.activity_id, activity_name=a.name, verdict=v,
                         exposure_estimate="none", confidence=0.5, adjudicator_rationale="r")
            for a, v in zip(theme.activities, verdicts, strict=True)]


OPS = ("include", "exclude", "exclude")


@pytest.fixture
def standins(tmp_path, monkeypatch):
    for key in ("ARP_ANTHROPIC_API_KEY", "ARP_GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    root = tmp_path / "standins"
    (root / "model").mkdir(parents=True)

    def write(name, entries):
        (root / "model" / f"{name}.json").write_text(json.dumps([{"output": e} for e in entries]))

    write("MitigationQuotes", [{"quotes": []}])
    settings = Settings(standins_dir=root, hybrid_retrieval_enabled=False, models_universe_funnel_enabled=False,
                        anthropic_api_key=None, gemini_api_key=None)
    return settings, write, root


def calls(root, name=None):
    path = root / "calls.jsonl"
    lines = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    return [c for c in lines if name is None or c.get("name") == name]


def assess(settings, docs, verdicts, theme=T):
    return asyncio.run(assess_risk(theme, docs, matches(*verdicts, theme=theme), build_llm_client(settings)))[0]


def test_build_risk_theme():
    assert (T.kind, T.name, T.risk_terms) == ("risk", "Water scarcity", ["water scarcity", "drought"])
    assert [(a.activity_id, a.name) for a in T.activities] == [
        ("risk_operations", "Operations"), ("risk_supply_chain", "Supply chain"), ("risk_regulation", "Regulation")]
    assert all(a.seed_keywords == ["water scarcity", "drought"] and "Water scarcity" in a.in_scope_description
               for a in T.activities)


def test_build_risk_theme_cleans_terms():
    t = build_risk_theme(" Water scarcity ", [" drought ", "Drought", "", "water stress"], ["cooling water", "drought"])
    assert (t.name, t.risk_terms) == ("Water scarcity", ["drought", "water stress"])
    assert all(a.seed_keywords == ["drought", "water stress", "cooling water"] for a in t.activities)


@pytest.mark.parametrize(("topic", "terms", "message"), [("  ", ["drought"], "Provide a topic."),
                                                         ("Water", [" ", ""], "Provide at least one search term.")])
def test_build_risk_theme_refuses(topic, terms, message):
    with pytest.raises(ValueError, match=message):
        build_risk_theme(topic, terms)


def test_disclosed_with_stated_mitigation(standins):
    settings, write, _ = standins
    write("MitigationQuotes", [{"quotes": ["We recycle water at both plants."]}])
    r = assess(settings, [doc("d_sec")], OPS)
    assert (r.label, r.channels, r.mitigation, r.mitigation_quotes) == (
        "exposed_disclosed", ["Operations"], "stated", ["We recycle water at both plants."])
    assert r.disclosure.model_dump() == {"term": "drought", "quote": "Drought could stop production at two plants.",
                                         "doc_id": "d_sec", "page": None, "where": "risk_section"}


def test_ungrounded_mitigation_is_none_stated(standins):
    settings, write, _ = standins
    write("MitigationQuotes", [{"quotes": ["We pray for rain."]}])
    r = assess(settings, [doc("d_sec")], OPS)
    assert (r.mitigation, r.mitigation_quotes) == ("none_stated", [])


def test_undisclosed_makes_no_call(standins):
    settings, _, root = standins
    r = assess(settings, [doc("d_out")], ("include", "include", "exclude"))
    assert (r.label, r.channels, r.disclosure, r.mitigation) == (
        "exposed_undisclosed", ["Operations", "Supply chain"], None, None)
    assert calls(root, "MitigationQuotes") == []


def test_no_section_searches_whole_document(standins):
    r = assess(standins[0], [doc("d_nosec")], OPS)
    assert (r.label, r.disclosure.term, r.disclosure.quote, r.disclosure.where) == (
        "exposed_disclosed", "drought", "Droughts hit our region in 2025.", "document")


def test_not_exposed_still_records_disclosure_without_model_call(standins):
    settings, _, root = standins
    r = assess(settings, [doc("d_sec")], ("exclude",) * 3)
    assert (r.label, r.disclosure.quote, r.mitigation) == ("not_exposed", "Drought could stop production at two plants.", None)
    assert calls(root) == []


def test_uncertain_is_not_exposure(standins):
    r = assess(standins[0], [doc("d_sec")], ("uncertain",) * 3)
    assert (r.label, r.channels) == ("not_exposed", [])


def test_no_documents_is_not_assessed(standins):
    settings, _, root = standins
    r = assess(settings, [], ("uncertain",) * 3)
    assert (r.label, r.channels, r.disclosure, r.mitigation) == ("not_assessed", [], None, None)
    assert calls(root, "MitigationQuotes") == []


@pytest.mark.parametrize(("name", "doc_type", "label", "quote", "page"), [
    ("d_toc", "10-K", "exposed_undisclosed", None, None),
    ("d_20f", "other", "exposed_disclosed", "Drought could reduce our harvest.", None),
    ("d_pdf", "10-K", "exposed_disclosed", "Drought could stop our plants.", 2),
])
def test_section_variants(standins, name, doc_type, label, quote, page):
    r = assess(standins[0], [doc(name, doc_type)], OPS)
    assert r.label == label
    if quote is None:
        assert r.disclosure is None
    else:
        assert (r.disclosure.quote, r.disclosure.where, r.disclosure.page) == (quote, "risk_section", page)


def test_whole_word_terms(standins):
    theme = build_risk_theme("Drylands", ["arid"])
    r = assess(standins[0], [doc("d_arid")], OPS, theme=theme)
    assert (r.label, r.disclosure) == ("exposed_undisclosed", None)


def test_first_document_with_a_hit_wins(standins):
    r = assess(standins[0], [doc("d_out"), doc("d_nosec")], OPS)
    assert r.disclosure.doc_id == "d_nosec"


class _Registry:
    async def fetch_all(self, company):
        return [doc("d_sec")]


def _run_settings(standins):
    settings, write, root = standins
    write("AdjudicatorOutput", [{"verdict": "include", "confidence": 0.9, "adjudicator_rationale": "r",
                                 "exposure_estimate": "significant", "citations": []}])
    write("AgentOpinion", [{"stance": "s", "rationale": "r", "citations": [], "exposure_estimate": "significant"}])
    return settings, root


def test_risk_run_row(standins, run_store):
    settings, _ = _run_settings(standins)
    x = CompanyRef(company_id="x", name="X Co")
    run_id = create_risk_theme_run("Water scarcity", ["water scarcity", "drought"], [x], settings, run_store)
    theme = ThemeDefinition.model_validate_json((run_store.run_dir(run_id) / "theme.json").read_text())
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, theme, [x], llm=llm, verifier_llm=llm, registry=_Registry(),
                                  settings=settings, run_store=run_store))
    [row] = run_store.read_results(run_id)
    assert set(row) - {"_key"} == {"company_matches", "risk"}
    assert len(row["company_matches"]) == 3
    assert row["risk"]["label"] == "exposed_disclosed"
    assert row["risk"]["channels"] == ["Operations", "Supply chain", "Regulation"]


def test_activity_run_row_unchanged(standins, run_store):
    settings, root = _run_settings(standins)
    x = CompanyRef(company_id="x", name="X Co")
    theme = ThemeDefinition(name="Drought tech", description="d", activities=[ActivityDefinition(
        name="Drought", in_scope_description="i", out_of_scope_description="o", seed_keywords=["drought"])])
    run_id = create_theme_run(theme, [x], settings, run_store)
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, theme, [x], llm=llm, verifier_llm=llm, registry=_Registry(),
                                  settings=settings, run_store=run_store))
    [row] = run_store.read_results(run_id)
    assert set(row) - {"_key"} == {"company_matches"}
    assert calls(root, "MitigationQuotes") == []


def test_stored_theme_without_kind_loads_as_activity():
    stored = json.loads(ThemeDefinition(name="n", description="d").model_dump_json())
    del stored["kind"], stored["risk_terms"]
    t = ThemeDefinition.model_validate_json(json.dumps(stored))
    assert (t.kind, t.risk_terms) == ("activity", [])


COMPANIES = [{"company_id": "x", "name": "X Co"}, {"company_id": "y", "name": "Y Co"}]


@pytest.fixture
def client(run_store, standins, monkeypatch):
    monkeypatch.setenv("ARP_STANDINS_DIR", str(standins[2]))
    app.dependency_overrides[get_run_store] = lambda: run_store
    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u_analyst", name="analyst", role="analyst")
    get_settings.cache_clear()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.pop(current_user, None)
    app.dependency_overrides.pop(get_run_store, None)
    get_settings.cache_clear()


def test_post_risk_run(client):
    r = client.post("/api/themes/risk-runs", json={"topic": "Water scarcity",
                                                   "search_terms": [" drought ", "Drought", "water stress"],
                                                   "companies": COMPANIES})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"run_id", "theme_id", "company_count"} and body["company_count"] == 2
    params = client.get(f"/api/runs/{body['run_id']}").json()
    assert params["run_type"] == "theme"
    p = params["params"]
    assert (p["mode"], p["topic"], p["search_terms"], p["taxonomy_id"]) == (
        "risk", "Water scarcity", ["drought", "water stress"], None)


@pytest.mark.parametrize(("change", "detail"), [
    ({"topic": "  "}, "Provide a topic."),
    ({"search_terms": ["", " "]}, "Provide at least one search term."),
    ({"companies": None}, "Provide either `companies` or `universe_path`."),
])
def test_post_risk_run_refuses(client, change, detail):
    body = {"topic": "Water scarcity", "search_terms": ["drought"], "companies": COMPANIES, **change}
    r = client.post("/api/themes/risk-runs", json=body)
    assert (r.status_code, r.json()["detail"]) == (400, detail)


def test_get_risk(client, run_store):
    run_store.save_manifest(RunManifest(run_id="run_r", run_type="theme", params={"mode": "risk", "topic": "Water scarcity"}))
    for cid, label in (("a", "exposed_disclosed"), ("b", "not_exposed"), ("c", "exposed_disclosed")):
        run_store.append_result("run_r", {"_key": cid, "company_matches": [], "risk": {
            "company_id": cid, "name": cid, "label": label, "channels": [], "disclosure": None, "mitigation": None}})
    r = client.get("/api/themes/runs/run_r/risk")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"topic", "counts", "results"} and body["topic"] == "Water scarcity"
    assert body["counts"] == {"exposed_disclosed": 2, "exposed_undisclosed": 0, "not_exposed": 1, "not_assessed": 0}
    assert [x["company_id"] for x in body["results"]] == ["a", "b", "c"]


def test_get_risk_404(client, run_store):
    run_store.save_manifest(RunManifest(run_id="run_a", run_type="theme"))
    for run_id in ("run_a", "nope"):
        r = client.get(f"/api/themes/runs/{run_id}/risk")
        assert (r.status_code, r.json()["detail"]) == (404, "Not a risk run.")
