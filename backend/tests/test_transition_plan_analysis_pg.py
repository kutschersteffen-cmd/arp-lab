"""Plan Analysis and company page reads (slice 4 of spec transition-intel-workbench, Screen 1; D13, D21)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.main import app
from tests.transition_alignment_helpers import seed_defaults  # noqa: F401  (fixture)

BASE = "/api/transition-projects/climate_transition"
ANALYST = Principal(user_id="analyst1", name="analyst1", role="analyst")
APPROVER = Principal(user_id="approver1", name="approver1", role="approver")
AC46 = {
    "company": "Volt Power AG", "sector": "Power & Utilities", "region": "European Union",
    "indicators": {"tc_lowcarbon_capex_share_pct": 55.0, "tc_new_unabated_coal": True},
    "levers": [
        {"name": "Offshore wind", "status": "On track", "region": "EU", "promised_abatement_share": 40,
         "capex_allocated": 100, "capex_needed": 100, "criterion_code": "PWR-T1"},
        {"name": "Grid storage", "status": "On track", "region": "US", "promised_abatement_share": 35,
         "capex_allocated": 100, "capex_needed": 100, "criterion_code": "PWR-T2"},
        {"name": "CN solar", "status": "On track", "region": "CN", "promised_abatement_share": 25,
         "capex_allocated": 100, "capex_needed": 100, "criterion_code": "PWR-T2"},
    ],
    "redlines_breached": 1, "consistency_flags": 2, "walk_pct": 40, "talk_pct": 60, "coverage_pct": 70,
}


@pytest.fixture
def api(pg):
    client = TestClient(app)

    def as_(principal: Principal) -> TestClient:
        app.dependency_overrides[current_user] = lambda: principal
        return client

    client.as_ = as_
    yield client
    app.dependency_overrides.pop(current_user, None)


def _ratify_cell(api, code: str, region: str, rating: str) -> None:
    url = f"{BASE}/barriers/cells/{code}/{region.replace(' ', '%20')}"
    assert api.as_(ANALYST).put(url, json={"rating": rating}).status_code == 200
    assert api.as_(APPROVER).post(url + "/ratify").status_code == 200


def test_analysis_lists_companies_with_inputs(api):
    assert api.get(BASE + "/analysis").json()["companies"] == []
    api.as_(ANALYST).put(BASE + "/companies/iss_volt/inputs", json=AC46)
    body = api.get(BASE + "/analysis").json()
    row = body["companies"][0]
    assert body["tiles"]["in_scope"] == 1 and body["tiles"]["redline_breaches"] == 1
    assert (row["issuer_ref"], row["company"], row["coverage"]["pct"]) == ("iss_volt", "Volt Power AG", 70)
    assert row["capex"]["actual_pct"] == 55.0 and row["capex"]["gap_pp"] == round(55.0 - row["capex"]["benchmark_pct"], 1)


def test_lever_verdicts_follow_live_ratings(api):  # D13 with the AC-46 setup
    _ratify_cell(api, "PWR-T2", "China", "L")
    api.as_(ANALYST).put(BASE + "/companies/iss_volt/inputs", json=AC46)
    detail = api.get(BASE + "/companies/iss_volt/detail").json()
    assert [lv["verdict"] for lv in detail["levers"]] == ["credible", "tech_barrier_dependent", "tech_barrier_dependent"]
    assert detail["abatement_on_l_or_m_tech_pct"] == 60.0
    assert [r["status"] for r in detail["redline_checks"]] == ["BREACHED"]


def test_ratified_cell_shows_on_company_page(api):  # the data behind AC-70
    api.as_(ANALYST).put(BASE + "/companies/iss_volt/inputs", json=AC46)
    _ratify_cell(api, "PWR-T1", "European Union", "L")
    exposure = api.get(BASE + "/companies/iss_volt/detail").json()["barrier_exposure"]
    pwr_t1 = next(b for b in exposure if b["code"] == "PWR-T1")
    assert pwr_t1["regions"]["European Union"]["rating"] == "L"


def test_unknown_company_is_404(api):
    assert api.get(BASE + "/companies/nobody/detail").status_code == 404


def test_argus_only_company_is_listed_and_inputs_win(api, seed_defaults):  # noqa: F811  (D21)
    ref = str(seed_defaults["C"])
    row = next(r for r in api.get(BASE + "/analysis").json()["companies"] if r["issuer_ref"] == ref)
    assert (row["company"], row["origin"], row["capex"]["actual_pct"]) == ("Fixture Steel AG", "argus", 12)
    detail = api.get(f"{BASE}/companies/{ref}/detail").json()
    assert detail["capex_detail"]["ry_pct"] == 12
    api.as_(ANALYST).put(f"{BASE}/companies/{ref}/inputs", json={"indicators": {"tc_lowcarbon_capex_share_pct": 30}})
    row = next(r for r in api.get(BASE + "/analysis").json()["companies"] if r["issuer_ref"] == ref)
    assert (row["company"], row["capex"]["actual_pct"]) == ("Fixture Steel AG", 30)


def test_indicator_ids_match_the_preset_field_ids(api):  # an id with a space counts as answered in coverage
    ids = {i["id"] for i in api.get(BASE + "/indicators").json()}
    assert "tp_a_fossil_fuels_50" in ids and not any(" " in i for i in ids)
    api.as_(ANALYST).put(BASE + "/companies/iss_volt/inputs",
                         json={**AC46, "coverage_pct": None, "indicators": {"tp_a_fossil_fuels_50": True}})
    missing = api.get(BASE + "/analysis").json()["companies"][0]["coverage"]["presets"]["transition_plan_indicators"]
    assert "tp_a_fossil_fuels_50" not in missing["missing"]


def test_evidence_audit_reads_argus_facts_with_their_citation(api, seed_defaults):  # noqa: F811  (Screen 4, D21)
    ref = str(seed_defaults["C"])
    rows = {r["id"]: r for r in api.get(f"{BASE}/companies/{ref}/evidence-audit").json()["indicators"]}
    net_zero = rows["tp_a_ambition_3"]
    assert (net_zero["value"], net_zero["review_status"]) == (True, "approved")
    assert net_zero["evidence"]["page"] == 25
    assert net_zero["evidence"]["quote"] == "We aim to reach net zero across our operations by 2050."
    assert (net_zero["evidence"]["doc_id"], net_zero["evidence"]["doc_type"]) == ("P1", "transition_plan")
    api.as_(ANALYST).put(f"{BASE}/companies/{ref}/inputs", json={"indicators": {"tp_a_ambition_3": False}})
    net_zero = next(r for r in api.get(f"{BASE}/companies/{ref}/evidence-audit").json()["indicators"]
                    if r["id"] == "tp_a_ambition_3")
    assert (net_zero["value"], net_zero["review_status"], net_zero["evidence"]) == (False, "analyst_assessment", None)


def test_plan_analysis_and_audit_share_lever_verdicts(api):  # one D13 implementation
    _ratify_cell(api, "PWR-T2", "China", "L")
    api.as_(ANALYST).put(BASE + "/companies/iss_volt/inputs", json=AC46)
    detail = api.get(BASE + "/companies/iss_volt/detail").json()
    audit = api.get(BASE + "/companies/iss_volt/evidence-audit").json()
    assert [lv["verdict"] for lv in detail["levers"]] == [lv["verdict"] for lv in audit["levers"]]
    assert [lv["matched_criterion"] for lv in detail["levers"]] == ["PWR-T1", "PWR-T2", "PWR-T2"]
    assert detail["abatement_on_l_or_m_tech_pct"] == audit["abatement_on_l_or_m_tech_pct"] == 60.0
