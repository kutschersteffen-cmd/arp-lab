"""Rating builder, slice 1 (spec rating-builder): /api/ratings over Argus facts, on Postgres."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, authorize, current_user
from arp.api.main import app
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.fields import SchemaRegistry
from arp.db.session import transaction
from arp.domains.transition import ratings
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from tests.transition_alignment_helpers import publish, register_documents

ANALYST = Principal(user_id="analyst1", name="analyst1", role="analyst")
APPROVER = Principal(user_id="approver1", name="approver1", role="approver")
VIEWER = Principal(user_id="viewer1", name="viewer1", role="viewer")
QUOTE = "we aim for 50 %"

YES_NO = {"type": "yes_no"}
F_PCT_BANDS = {"type": "scale", "bands": [{"op": ">=", "value": 50, "score": 3}, {"op": ">=", "value": 30, "score": 2},
                                           {"op": ">", "value": 0, "score": 1}]}


def metric(field_id: str, rule: dict, weight: float = 1, **extra) -> dict:
    return {"id": field_id, "weight": weight, "rule": rule, **extra}


def definition(*metrics: dict, **extra) -> dict:
    """One group G1 of weight 100 holding `metrics`."""
    return {"groups": [{"id": "G1", "weight": 100, "normalisation": "pct_of_max", "indicators": list(metrics)}], **extra}


def base(**extra) -> dict:
    """The spec's base rating: `f_pct` (scale) and `f_bool` (yes/no), both reweighted when missing."""
    return definition(metric("f_pct", F_PCT_BANDS, missing_policy="reweight"),
                      metric("f_bool", YES_NO, missing_policy="reweight"), **extra)


def body(defn: dict, name: str = "ESG") -> dict:
    return {"name": name, "definition": defn}


@pytest.fixture
def api(pg):
    """`as_(principal)` signs in as that user, with the router-level role check (`authorize`) switched back on."""
    client = TestClient(app)
    app.dependency_overrides.pop(authorize, None)

    def as_(principal: Principal) -> TestClient:
        app.dependency_overrides[current_user] = lambda: principal
        return client

    client.as_ = as_
    yield client
    app.dependency_overrides.pop(current_user, None)


def _fields(pg) -> None:
    def field(field_id, data_type, **kw):
        return FieldDefinition(field_id=field_id, name=field_id.upper(), description=field_id, data_type=data_type,
                               extraction_instructions="-", **kw)

    registry = SchemaRegistry(pg)
    fields = [field("f_pct", "percentage", unit="%"), field("f_bool", "boolean"), field("f_str", "string"),
              field("f_none", "number"), field("f_num", "number"), field("coverage_pct", "number"),
              field("f_enum", "enum", allowed_values=["low", "high"]),
              field("f_yn", "enum", allowed_values=["yes", "no", "not_disclosed"])]
    fields += [field(f"f_{x}", "boolean") for x in "abcd"]
    saved = registry.save(DataPointSchema(schema_id="sch_ratings_test", name="Ratings test", fields=fields))
    registry.release(saved.schema_id, saved.version)


@pytest.fixture
def facts(pg, run_store):
    """`put(company, field, value, quote=None)` approves a fact; companies are created on first use."""
    _fields(pg)
    register_documents(pg, "P2")
    ids: dict[str, object] = {}

    def put(company: str, field_id: str, value, quote: str | None = None) -> None:
        if company not in ids:
            with transaction(pg) as s:
                ids[company] = resolve(s, [(m.IdScheme.UNIVERSE, company.lower())], name=f"Co {company}",
                                       allow_create=True).company_id
        publish(pg, run_store, [(ids[company], field_id, None, value, None, "P2", 47, quote)])

    return put


@pytest.fixture
def base_facts(facts):
    """X: f_pct 50, f_bool true (cited); Y: f_pct 31 only."""
    facts("X", "f_pct", 50, QUOTE)
    facts("X", "f_bool", True)
    facts("Y", "f_pct", 31)
    return facts


def preview(api, defn: dict) -> dict[str, dict]:
    res = api.as_(ANALYST).post("/api/ratings/preview", json={"definition": defn})
    assert res.status_code == 200, res.text
    return {c["company"]: c for c in res.json()["companies"]}


def test_fields_offer_only_counted_metric_types(api, facts):  # AC-1, AC-2
    for company in "XYZ":
        facts(company, "f_pct", 10)
    facts("X", "f_bool", True)
    facts("X", "f_str", "text")
    facts("X", "f_enum", "low")
    listed = {f["field_id"]: f for f in api.get("/api/ratings/fields").json()}
    assert listed["f_pct"]["companies_with_value"] == 3
    assert listed["f_pct"]["suggested_rule"] == {"type": "scale", "bands": []}
    assert (listed["f_bool"]["companies_with_value"], listed["f_bool"]["suggested_rule"]) == (1, YES_NO)
    assert listed["f_enum"]["suggested_rule"] == {"type": "enum", "map": {"low": 0, "high": 0}}
    assert "f_str" not in listed and "f_none" not in listed


def test_create_checks_role_and_rating_rules(api, base_facts):  # AC-3 to AC-9, AC-34, AC-35, AC-55
    res = api.as_(ANALYST).post("/api/ratings", json=body(base()))
    assert res.status_code == 201
    assert res.json()["scorecard_id"].startswith("rt_") and (res.json()["version"], res.json()["status"]) == (1, "draft")
    assert api.as_(VIEWER).post("/api/ratings", json=body(base())).status_code == 403

    def detail(defn=None, **top) -> str:
        res = api.as_(ANALYST).post("/api/ratings", json={**body(defn or base()), **top})
        assert res.status_code == 422
        return res.json()["detail"]

    conditional = definition(metric("f_bool", {"type": "conditional", "ast": {"op": "eq", "args": [{"const": 1}, {"const": 1}]}}))
    assert detail(conditional) == "conditional rules are not available for ratings"
    capped = base()
    capped["groups"][0]["cap"] = {"when": {"op": "eq", "args": [{"const": 1}, {"const": 1}]}, "cap": 50}
    assert detail(capped) == "group caps are not available for ratings"
    fractional = base(rating_scale={"bands": [{"letter": "Hi", "min": 55.5, "stewardiq_grade": "C"},
                                                {"letter": "Lo", "stewardiq_grade": "C"}]})
    assert detail(fractional) == "band minimums must be whole numbers"
    two_groups = base()
    two_groups["groups"][0]["weight"] = 60
    two_groups["groups"].append({"id": "G2", "weight": 30, "indicators": [metric("f_num", YES_NO)]})
    assert detail(two_groups) == "group weights sum to 90, must be 100"
    twice = base()
    twice["groups"][0]["indicators"].append(metric("f_pct", YES_NO))
    assert detail(twice) == "field f_pct is used more than once"
    assert detail(None, scorecard=base()) == "body must be {name, definition}"


def test_ratings_fix_gates_and_default_missing_policy(api, base_facts):  # AC-8, AC-34
    gates = {"redline_cap": True, "flag_penalty": True, "divergence_tag": True, "provisional": True}
    defn = definition(metric("f_bool", YES_NO), gates=gates)
    rid = api.as_(ANALYST).post("/api/ratings", json=body(defn)).json()["scorecard_id"]
    stored = api.get(f"/api/ratings/{rid}").json()["versions"][0]["definition"]
    assert stored["gates"] == {"redline_cap": False, "flag_penalty": False, "divergence_tag": False, "provisional": True}
    assert stored["groups"][0]["indicators"][0]["missing_policy"] == "reweight"


def test_ratify_needs_approver_and_freezes_the_version(api, base_facts):  # AC-10, AC-11, AC-31
    rid = api.as_(ANALYST).post("/api/ratings", json=body(base())).json()["scorecard_id"]
    ratify = f"/api/ratings/{rid}/versions/1/ratify"
    assert api.as_(ANALYST).post(ratify).status_code == 403
    assert api.as_(APPROVER).post(ratify).json()["status"] == "ratified"
    res = api.as_(ANALYST).put(f"/api/ratings/{rid}/versions/1", json=body(base()))
    assert (res.status_code, res.json()) == (409, {"detail": "scorecard version 1 is ratified"})


def test_preview_scores_sourced_values_with_citations(api, base_facts):  # AC-12, AC-13, AC-15, AC-32, AC-33, AC-38
    rows = preview(api, base())
    x, y = rows["Co X"], rows["Co Y"]
    assert (x["score"], x["letter"], x["coverage_pct"], x["sourced"], x["indicators_total"], x["provisional"]) == (
        100, "AAA", 100, 2, 2, False)
    assert (y["score"], y["letter"], y["coverage_pct"], y["provisional"]) == (66, "A", 50, False)
    assert (x["groups"]["G1"], y["groups"]["G1"]) == (100, 66)
    cited = x["indicators"]["f_pct"]
    assert (cited["status"], cited["citation"]["quote"], cited["citation"]["page"]) == ("approved", QUOTE, 47)
    assert y["indicators"]["f_bool"] == {"value": None, "points": None, "max_points": 1, "missing": True, "status": None,
                                         "citation": None}
    weighted = definition(metric("f_pct", F_PCT_BANDS, weight=2), metric("f_bool", YES_NO))
    assert preview(api, weighted)["Co Y"]["indicators"]["f_pct"]["points"] == 2


def test_other_facts_never_reach_the_engine_and_low_coverage_is_provisional(api, base_facts):  # AC-14, AC-16
    base_facts("X", "coverage_pct", 10)
    base_facts("Z", "f_pct", 50)
    third = base()
    third["groups"][0]["indicators"].append(metric("f_num", {"type": "scale", "bands": [
        {"op": ">=", "value": 1, "score": 1}]}, missing_policy="reweight"))
    rows = preview(api, third)
    assert (rows["Co Z"]["coverage_pct"], rows["Co Z"]["provisional"]) == (33, True)
    assert (rows["Co X"]["coverage_pct"], rows["Co X"]["provisional"]) == (66, False)


def test_scales_letters_agree_with_whole_scores(api, facts):  # AC-36, AC-37, AC-54
    facts("W", "f_a", True)
    facts("W", "f_b", False)
    weights = definition(metric("f_a", YES_NO, weight=1749, missing_policy="reweight"),
                         metric("f_b", YES_NO, weight=751, missing_policy="reweight"))
    w = preview(api, weights)["Co W"]
    assert (w["score"], w["letter"]) == (70, "AA")
    assert preview(api, {**weights, "rating_scale": "5_band"})["Co W"]["letter"] == "A"
    own = {"bands": [{"letter": "Hi", "min": 50, "stewardiq_grade": "C"}, {"letter": "Lo", "stewardiq_grade": "C"}]}
    assert preview(api, {**weights, "rating_scale": own})["Co W"]["letter"] == "Hi"


def test_unscored_companies_come_last(api, facts):  # AC-17
    for company, values in {"R": (1, 1), "P": (1, 0), "Q": (None, 1)}.items():
        for field_id, value in zip(("f_a", "f_b"), values, strict=True):
            if value is not None:
                facts(company, field_id, bool(value))
    exclude = metric("f_a", YES_NO, missing_policy="exclude")
    rows = preview(api, definition(exclude, metric("f_b", YES_NO, missing_policy="reweight")))
    assert list(rows) == ["Co R", "Co P", "Co Q"] and rows["Co Q"]["score"] is None and rows["Co Q"]["letter"] is None


def test_ratings_list_newest_first_and_stay_out_of_transition(api, base_facts):  # AC-19, AC-40
    api.as_(ANALYST).post("/api/ratings", json=body(base(), "first"))
    second = api.post("/api/ratings", json=body(base(), "second")).json()["scorecard_id"]
    assert [r["name"] for r in api.get("/api/ratings").json()] == ["second", "first"]
    assert second not in [s["id"] for s in api.get("/api/transition-projects/climate_transition/scorecards").json()]
    assert api.get("/api/transition-projects/ratings/scorecards").status_code == 404


def test_new_version_copies_the_latest_definition(api, base_facts):  # AC-41
    rid = api.as_(ANALYST).post("/api/ratings", json=body(base())).json()["scorecard_id"]
    res = api.post(f"/api/ratings/{rid}/versions")
    stored = api.get(f"/api/ratings/{rid}").json()["versions"]
    assert (res.status_code, res.json()["version"], res.json()["status"]) == (201, 2, "draft")
    assert stored[1]["definition"] == stored[0]["definition"]


def test_saved_results_equal_the_preview(api, base_facts):  # AC-39
    rid = api.as_(ANALYST).post("/api/ratings", json=body(base())).json()["scorecard_id"]
    saved = api.get(f"/api/ratings/{rid}/versions/1/results").json()
    assert (saved["rating_id"], saved["version"], saved["status"]) == (rid, 1, "draft")
    assert saved["companies"] == api.post("/api/ratings/preview", json={"definition": base()}).json()["companies"]
    assert api.get(f"/api/ratings/{rid}/versions/9/results").status_code == 404


def test_csv_has_one_row_per_company_and_defuses_formulas(api, base_facts):  # AC-18, AC-42
    rid = api.as_(ANALYST).post("/api/ratings", json=body(base())).json()["scorecard_id"]
    res = api.get(f"/api/ratings/{rid}/versions/1/results.csv")
    lines = res.text.splitlines()
    assert lines[0] == ("company,issuer_ref,score,letter,coverage_pct,provisional,rating_version,rating_status,"
                        "f_pct,f_pct_points,f_bool,f_bool_points")
    assert res.headers["content-type"].startswith("text/csv")
    y = next(line for line in lines if line.startswith("Co Y,"))
    assert y.split(",")[2:] == ["66", "A", "50", "false", "1", "draft", "31", "2", "", ""]
    assert ratings._cell("=SUM(A1)") == "'=SUM(A1)"


def test_enum_values_yes_and_no_stay_text(api, facts):  # real fields such as eut_nuclear_gas_reported
    facts("E", "f_yn", "yes")
    enum = metric("f_yn", {"type": "enum", "map": {"yes": 3, "no": 0, "not_disclosed": 0}})
    row = preview(api, definition(enum))["Co E"]
    assert (row["score"], row["indicators"]["f_yn"]["value"], row["indicators"]["f_yn"]["points"]) == (100, "yes", 3)


def test_csv_writes_negative_numbers_as_numbers(api, facts):
    facts("N", "f_num", -12)
    negative = {"type": "scale", "bands": [{"op": "<", "value": 0, "score": -20}]}
    defn = definition(metric("f_num", negative), gates={"provisional": False})
    defn["groups"][0]["normalisation"] = "raw_weighted_sum"
    rid = api.as_(ANALYST).post("/api/ratings", json=body(defn)).json()["scorecard_id"]
    row = api.get(f"/api/ratings/{rid}/versions/1/results.csv").text.splitlines()[1].split(",")
    assert row[2] == "-20" and row[-2:] == ["-12", "-20"]


def test_metric_must_be_scorable_and_not_a_company_field(api, facts):
    facts("S", "f_num", "1,234")
    scale = {"type": "scale", "bands": [{"op": ">=", "value": 1, "score": 1}]}
    row = preview(api, definition(metric("f_num", scale)))["Co S"]
    assert (row["sourced"], row["coverage_pct"], row["indicators"]["f_num"]["missing"]) == (0, 0, True)
    res = api.as_(ANALYST).post("/api/ratings", json=body(definition(metric("coverage_pct", YES_NO))))
    assert (res.status_code, res.json()["detail"]) == (422, "field coverage_pct cannot be a rating metric")


def test_bodies_without_a_definition_or_with_a_bad_name(api, base_facts):
    rid = api.as_(ANALYST).post("/api/ratings", json=body(base())).json()["scorecard_id"]
    assert api.post(f"/api/ratings/{rid}/versions", json={"name": "renamed"}).status_code == 201
    assert api.put(f"/api/ratings/{rid}/versions/2", json={**body(base()), "name": " "}).status_code == 422
    infinite = base(rating_scale={"bands": [{"letter": "Hi", "min": float("inf"), "stewardiq_grade": "C"}]})
    res = api.post("/api/ratings", content='{"name": "x", "definition": ' + __import__("json").dumps(infinite) + "}",
                   headers={"content-type": "application/json"})
    assert res.status_code == 422
