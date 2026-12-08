"""Transition Intel workbench slice 3 (spec transition-intel-workbench): evidence and action-barrier audit,
assessments, four-eyes overrides, CSV, the StewardIQ handoffs and Argus preset publishing (AC-46 to AC-63,
AC-83, AC-84, AC-86 to AC-89)."""

from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.domains.transition.audit import abatement_on_l_or_m_tech, verdict
from tests.transition_alignment_helpers import seed_defaults  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("sample_house_universe")

BASE = "/api/transition-projects/climate_transition"
ANALYST = Principal(user_id="analyst1", name="analyst1", role="analyst")
APPROVER1 = Principal(user_id="approver1", name="approver1", role="approver")
APPROVER2 = Principal(user_id="approver2", name="approver2", role="approver")
YES_NO = {"type": "yes_no"}
EU, US, CN = "European Union", "United States", "China"


@pytest.fixture
def api(pg):
    client = TestClient(app)

    def as_(principal: Principal) -> TestClient:
        app.dependency_overrides[current_user] = lambda: principal
        return client

    client.as_ = as_
    yield client
    app.dependency_overrides.pop(current_user, None)


def _lever(share, code, region, status="FID Approved", allocated=100, needed=100):
    return {"name": f"{code} {region}", "status": status, "region": region, "promised_abatement_share": share,
            "capex_allocated": allocated, "capex_needed": needed, "criterion_code": code}


def _inputs(api, ref, company, levers=(), **extra):
    body = {"company": company, "sector": "Power & Utilities", "region": EU, "levers": list(levers), **extra}
    res = api.as_(ANALYST).put(f"{BASE}/companies/{ref}/inputs", json=body)
    assert res.status_code == 200, res.text


def _ac46(api, ref="PWR1"):
    api.as_(ANALYST).put(f"{BASE}/barriers/cells/PWR-T2/China", json={"rating": "L"})
    assert api.as_(APPROVER1).post(f"{BASE}/barriers/cells/PWR-T2/China/ratify").status_code == 200
    _inputs(api, ref, "Power One", [_lever(40, "PWR-T1", EU), _lever(35, "PWR-T2", US), _lever(25, "PWR-T2", CN)])


def _scorecard(api, groups=(("G1", 100, ("i1",)),)):
    body = {"name": "S", "scorecard": {"groups": [
        {"id": gid, "weight": w, "indicators": [{"id": i, "rule": YES_NO} for i in ids]} for gid, w, ids in groups]}}
    sid = api.as_(ANALYST).post(BASE + "/scorecards", json=body).json()["id"]
    assert api.as_(APPROVER1).post(f"{BASE}/scorecards/{sid}/versions/1/ratify").status_code == 200
    return sid


def _assess(api) -> dict:
    res = api.as_(ANALYST).post(BASE + "/assessments", json={})
    assert res.status_code == 201, res.text
    return res.json()


def _row(assessment, ref):
    return next(c for c in assessment["companies"] if c["issuer_ref"] == ref)


# --- evidence audit -------------------------------------------------------------------------------------


def test_audit_abatement_share_and_verdicts(api):  # AC-46, AC-47
    _ac46(api)
    audit = api.get(f"{BASE}/companies/PWR1/evidence-audit").json()
    assert audit["abatement_on_l_or_m_tech_pct"] == 60.0
    assert [lv["verdict"] for lv in audit["levers"]] == ["credible", "tech_barrier_dependent", "tech_barrier_dependent"]
    assert [lv["tech_rating"] for lv in audit["levers"]] == ["H", "M", "L"]
    assert audit["levers"][0]["barriers"]["regulatory"]["rating"] in {"H", "M", "L"}


def test_audit_unknown_company_and_no_levers(api):  # AC-50
    assert api.get(f"{BASE}/companies/NOPE/evidence-audit").status_code == 404
    _inputs(api, "EMPTY", "Empty Co")
    assert api.get(f"{BASE}/companies/EMPTY/evidence-audit").json()["abatement_on_l_or_m_tech_pct"] is None


def test_lever_verdict_rules():  # AC-48, AC-49, D13
    assert verdict({"capex_allocated": 80, "capex_needed": 100}, "H") == "unfunded_delayed"
    assert verdict({"status": "Delayed"}, "M") == "unfunded_delayed"
    assert verdict({"capex_allocated": 80}, "H") == "credible"  # no capex_needed: not unfunded
    assert verdict({}, None) == "no_barrier_match"
    assert abatement_on_l_or_m_tech([]) is None


def test_lever_without_code_takes_the_lowest_tech_barrier(api):  # D21
    lever = {**_lever(10, None, US), "criterion_code": None}
    _inputs(api, "X", "X", [lever])
    tech = api.get(f"{BASE}/companies/X/evidence-audit").json()["levers"][0]["barriers"]["tech"]
    assert tech == {"criterion_code": "PWR-T2", "rating": "M"}


# --- assessments, overrides, CSV --------------------------------------------------------------------------


def test_no_ratified_scorecard_is_409(api):  # AC-51
    res = api.as_(ANALYST).post(BASE + "/assessments", json={})
    assert (res.status_code, res.json()) == (409, {"detail": "no ratified scorecard"})


def test_ranking_by_composite_then_name(api):  # AC-55, D11
    _scorecard(api, (("G1", 100, ("i1", "i2", "i3", "i4", "i5", "i6", "i7", "i8", "i9", "i10")),))
    seven = {f"i{n}": n <= 7 for n in range(1, 11)}
    _inputs(api, "B", "Beta AG", indicators=seven)
    _inputs(api, "A", "Alpha SA", indicators=seven)
    _inputs(api, "G", "Gamma", indicators={f"i{n}": n <= 9 for n in range(1, 11)})
    rows = _assess(api)["companies"]
    assert [(r["company"], r["rank"], r["composite"]) for r in rows] == [
        ("Gamma", 1, 90.0), ("Alpha SA", 2, 70.0), ("Beta AG", 3, 70.0)]
    assert rows[0]["letter_rating"] == "AAA" and rows[1]["letter_rating"] == "AA"


def test_four_eyes_override(api):  # AC-56, AC-57, AC-58
    _scorecard(api)
    _inputs(api, "C1", "Co", indicators={"i1": True})
    aid = _assess(api)["assessment_id"]
    body = {"issuer_ref": "C1", "letter_rating": "BBB", "rationale": "controversy", "evidence_url": "https://x"}
    own = api.as_(APPROVER1).post(f"{BASE}/assessments/{aid}/overrides", json=body).json()["override_id"]
    res = api.post(f"{BASE}/assessments/{aid}/overrides/{own}/ratify")
    assert (res.status_code, res.json()) == (403, {"detail": "four-eyes: the proposer cannot ratify their own override"})
    assert _row(api.get(f"{BASE}/assessments/{aid}").json(), "C1")["override_status"] == "proposed"
    oid = api.as_(ANALYST).post(f"{BASE}/assessments/{aid}/overrides", json=body).json()["override_id"]
    assert api.post(f"{BASE}/assessments/{aid}/overrides/{oid}/ratify").status_code == 403  # analyst is no approver
    assert api.as_(APPROVER2).post(f"{BASE}/assessments/{aid}/overrides/{oid}/ratify").status_code == 200
    row = _row(api.get(f"{BASE}/assessments/{aid}").json(), "C1")
    assert (row["letter_rating"], row["computed_letter_rating"], row["override_status"]) == ("BBB", "AAA", "ratified")
    assert row["stewardiq_grade"] == "C"


def test_override_needs_a_rationale_and_a_letter_on_the_scale(api):
    _scorecard(api)
    _inputs(api, "C1", "Co", indicators={"i1": True})
    aid = _assess(api)["assessment_id"]
    url = f"{BASE}/assessments/{aid}/overrides"
    assert api.as_(ANALYST).post(url, json={"issuer_ref": "C1", "letter_rating": "BBB", "rationale": ""}).status_code == 422
    assert api.post(url, json={"issuer_ref": "C1", "letter_rating": "ZZ", "rationale": "r"}).status_code == 422


def test_latest_ratified_override_wins_and_an_older_open_one_is_superseded(api):  # D12
    _scorecard(api)
    _inputs(api, "C1", "Co", indicators={"i1": True})
    aid = _assess(api)["assessment_id"]
    url = f"{BASE}/assessments/{aid}/overrides"

    def propose(letter):
        return api.as_(ANALYST).post(url, json={"issuer_ref": "C1", "letter_rating": letter, "rationale": "r"}).json()[
            "override_id"]

    first, second = propose("BBB"), propose("CCC")
    stale = api.as_(APPROVER2).post(f"{url}/{first}/ratify")
    assert (stale.status_code, stale.json()) == (422, {"detail": f"override {first} is superseded"})
    assert api.post(f"{url}/{second}/ratify").status_code == 200
    third = propose("A")
    assert api.as_(APPROVER2).post(f"{url}/{third}/ratify").status_code == 200
    row = _row(api.get(f"{BASE}/assessments/{aid}").json(), "C1")
    assert (row["letter_rating"], row["override_status"]) == ("A", "ratified")
    assert [o["status"] for o in row["overrides"]] == ["superseded", "ratified", "ratified"]


def test_csv_defuses_formula_text(api):  # export.csv must not carry live spreadsheet formulas
    _scorecard(api)
    _inputs(api, "+X1", '=HYPERLINK("http://evil","x")', indicators={"i1": True})
    aid = _assess(api)["assessment_id"]
    row = list(csv.reader(io.StringIO(api.get(f"{BASE}/assessments/{aid}/export.csv").text)))[1]
    assert (row[1], row[2]) == ("'+X1", '\'=HYPERLINK("http://evil","x")')
    assert row[3] == "100.0"


def test_csv_export(api):  # AC-59, D16
    _scorecard(api, (("G1", 60, ("i1",)), ("G2", 40, ("i2",))))
    _inputs(api, "P", "Plus", indicators={"i1": True, "i2": True}, coverage_pct=80)
    _inputs(api, "M", "Minus", indicators={"i1": False, "i2": True})
    aid = _assess(api)["assessment_id"]
    res = api.get(f"{BASE}/assessments/{aid}/export.csv")
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/csv")
    lines = res.text.splitlines()
    assert lines[0] == ("rank,issuer_ref,company,composite_score,letter_rating,G1,G2,"
                        "abatement_on_l_or_m_tech_pct,coverage_pct,override_status")
    rows = list(csv.reader(io.StringIO(res.text)))[1:]
    assert [(r[0], r[1], r[3], r[5], r[6], r[8]) for r in rows] == [
        ("1", "P", "100.0", "100.0", "100.0", "80.0"), ("2", "M", "40.0", "0.0", "100.0", "")]


# --- StewardIQ handoffs -----------------------------------------------------------------------------------


def _worklist(api) -> dict[str, dict]:
    res = api.get("/api/stewardship/worklist")
    assert res.status_code == 200, res.text
    return {r["issuer_id"]: r for r in res.json()["rows"]}


def test_live_grades_in_the_worklist(api):  # AC-60, AC-83, D14
    before = _worklist(api)
    first, other = list(before)[:2]
    _scorecard(api)
    _inputs(api, first, "First", indicators={"i1": True})
    aid = _assess(api)["assessment_id"]
    api.as_(ANALYST).post(f"{BASE}/assessments/{aid}/overrides",
                          json={"issuer_ref": first, "letter_rating": "AA", "rationale": "r"})
    oid = api.get(f"{BASE}/assessments/{aid}").json()["companies"][0]["overrides"][0]["override_id"]
    api.as_(APPROVER2).post(f"{BASE}/assessments/{aid}/overrides/{oid}/ratify")
    res = api.as_(ANALYST).post(f"{BASE}/assessments/{aid}/handoff/stewardship-grades", json={})
    assert res.status_code == 201, res.text
    after = _worklist(api)
    grade = after[first]["transition_grade"]
    assert (grade["value"], grade["simulated"], grade["provenance"]) == ("B", False, "live_ratified")
    untouched, was = after[other]["transition_grade"], before[other]["transition_grade"]
    assert untouched == was
    assert was is None or was["provenance"] == ("simulated" if was["simulated"] else "observed")


def test_cohort_into_a_programme_with_asks(api):  # AC-61, AC-62, D15
    ids = list(_worklist(api))[:3]
    sid_body = (("G1", 100, ("i1", "i2", "i3")),)
    _scorecard(api, sid_body)
    _inputs(api, ids[0], "Lagger", [_lever(50, "PWR-T1", EU, allocated=10, needed=100), _lever(50, "PWR-T1", EU)],
            indicators={"i1": False, "i2": False, "i3": True})
    aid = _assess(api)["assessment_id"]
    res = api.as_(ANALYST).post(f"{BASE}/assessments/{aid}/handoff/stewardship-programme",
                                json={"issuer_ids": ids, "programme_name": "Transition laggards"})
    assert res.status_code == 201, res.text
    handoff = res.json()
    programme = api.get(f"/api/stewardship/programmes/{handoff['programme_id']}").json()
    assert programme["name"] == "Transition laggards"
    assert sorted(m["issuer_id"] for m in programme["members"]) == sorted(ids)
    assert {m["status"] for m in programme["members"]} == {"proposed"}
    got = api.get(f"{BASE}/handoffs/{handoff['handoff_id']}").json()
    assert len(got["asks"][ids[0]]) == 3 and got["asks"][ids[1]] == []
    assert [a["kind"] for a in got["asks"][ids[0]]] == ["indicator", "indicator", "lever"]


# --- schema compose and Argus presets ---------------------------------------------------------------------


def test_compose_includes_a_ratified_custom_indicator(api):  # AC-63
    api.as_(ANALYST).post(BASE + "/indicators", json={"id": "tp_custom_1", "data_type": "boolean", "question": "Q?"})
    assert "tp_custom_1" not in {f["field_id"] for f in api.get(BASE + "/schemas/compose").json()["fields"]}
    api.as_(APPROVER1).post(BASE + "/indicators/tp_custom_1/ratify")
    fields = {f["field_id"]: f for f in api.get(BASE + "/schemas/compose").json()["fields"]}
    assert fields["tp_custom_1"]["description"] == "Q?" and "tp_a_ambition_4" in fields


def _schema(schema_id="sch_ti_custom_1", data_type="boolean", derived=False):
    field = {"field_id": "f_capex", "name": "Capex", "description": "d", "data_type": data_type,
             "extraction_instructions": "i"}
    flag = {"field_id": "f_flag", "name": "Flag", "description": "d", "data_type": "boolean",
            "extraction_instructions": "i"}
    if derived:
        field["derived_rule"] = {"all_of": ["f_flag"]}
    return {"schema_id": schema_id, "name": "Custom", "fields": [field, flag]}


def test_publish_preset(api):  # AC-84, AC-86 to AC-89
    bundled = [p["preset_id"] for p in api.get("/api/extraction/presets").json()]
    assert bundled == ["sch_green_lowcarbon", "sch_eu_taxonomy", "transition_plan_indicators", "sch_transition_capex",
                       "sch_transition_plan_actions", "sch_transition_delivery_kpis"]
    url = BASE + "/schemas/publish-preset"
    bad = api.as_(ANALYST).post(url, json=_schema(data_type="number", derived=True))
    assert bad.status_code == 422 and "derived_rule needs a boolean field" in bad.json()["detail"]
    clash = api.post(url, json=_schema("sch_green_lowcarbon"))
    assert (clash.status_code, clash.json()) == (409, {"detail": "preset id sch_green_lowcarbon is bundled"})
    mirror = api.post(url, json=_schema("sch_transition_rulebook"))  # the rule-book mirror is read-only too
    assert (mirror.status_code, mirror.json()) == (409, {"detail": "preset id sch_transition_rulebook is bundled"})
    published = api.post(url, json=_schema())
    assert published.status_code == 201, published.text
    listed = api.get("/api/extraction/presets").json()
    assert [p["preset_id"] for p in listed[:6]] == bundled
    assert {"preset_id": "sch_ti_custom_1", "name": "Custom", "field_count": 2} in listed
    assert api.get("/api/extraction/presets/sch_ti_custom_1").json() == published.json()["schema"]
    installed = api.post("/api/extraction/presets/sch_ti_custom_1/install")
    assert installed.json()["schema_id"] == "sch_ti_custom_1"


def test_assessment_scores_argus_only_companies(api, seed_defaults):  # noqa: F811  (D21: inputs or Argus values)
    _scorecard(api, (("G1", 100, ("tp_a_ambition_3",)),))
    row = _row(_assess(api), str(seed_defaults["C"]))
    assert (row["company"], row["composite"]) == ("Fixture Steel AG", 100.0)
