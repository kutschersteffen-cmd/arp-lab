"""Rating builder 2, slice 1 (spec rating-builder-2): format 2 definitions, what-if, diff, by-company, on Postgres."""

# ruff: noqa: F811 - the fixtures come from the slice-1 module and are used by name
from __future__ import annotations

import copy

import pytest
from sqlalchemy import update

from arp.db import models as m
from arp.db.session import transaction
from tests.test_ratings_api_pg import (  # noqa: F401
    ANALYST,
    APPROVER,
    VIEWER,
    YES_NO,
    api,
    facts,
)

F_PCT = {"type": "scale", "bands": [{"op": ">=", "value": 50, "score": 3}, {"op": ">=", "value": 30, "score": 2},
                                    {"op": ">", "value": 0, "score": 1}]}
RANK = {"type": "rank", "better": "higher"}


def metric(field_id: str, rule: dict, weight: int = 1) -> dict:
    return {"field_id": field_id, "weight": weight, "missing_policy": "reweight", "rule": rule}


def theme(theme_id: str, *metrics: dict, weight: int = 100, combine: str = "weighted") -> dict:
    return {"id": theme_id, "name": theme_id, "weight": weight, "combine": combine, "metrics": list(metrics)}


def pillar(pillar_id: str, weight: int, *themes: dict, combine: str = "weighted") -> dict:
    return {"id": pillar_id, "name": pillar_id, "weight": weight, "combine": combine, "themes": list(themes)}


def base(**extra) -> dict:
    """The spec's fixture F: P1 (60) with T1 over f_pct and f_bool, P2 (40) with T2 over f_num ranked."""
    return {"pillars": [pillar("P1", 60, theme("T1", metric("f_pct", F_PCT, 2), metric("f_bool", YES_NO))),
                        pillar("P2", 40, theme("T2", metric("f_num", RANK)))], **extra}


def one(*metrics: dict, combine: str = "weighted") -> dict:
    return {"pillars": [pillar("P", 100, theme("T", *metrics, combine=combine))]}


def body(defn: dict, name: str = "ESG") -> dict:
    return {"name": name, "definition": defn}


@pytest.fixture
def f_facts(facts):
    """X f_pct 50, f_bool true, f_num 10; Y 31, false, 20; Z 0, no f_bool, 5; X also f_a (the spec's `f_other`) true."""
    for company, pct, flag, num in (("X", 50, True, 10), ("Y", 31, False, 20), ("Z", 0, None, 5)):
        facts(company, "f_pct", pct)
        facts(company, "f_num", num)
        if flag is not None:
            facts(company, "f_bool", flag)
    facts("X", "f_a", True)
    return facts


def preview(api, defn: dict, user=ANALYST) -> dict[str, dict]:
    res = api.as_(user).post("/api/ratings/preview", json={"definition": defn})
    assert res.status_code == 200, res.text
    return {c["company"].removeprefix("Co "): c for c in res.json()["companies"]}


def saved(api, defn: dict) -> str:
    res = api.as_(ANALYST).post("/api/ratings", json=body(defn))
    assert res.status_code == 201, res.text
    return res.json()["scorecard_id"]


def detail(api, defn: dict) -> str:
    res = api.as_(ANALYST).post("/api/ratings", json=body(defn))
    assert res.status_code == 422
    return res.json()["detail"]


def test_pillars_themes_and_rank_score_the_base_rating(api, f_facts):  # AC-1, AC-2, AC-3, AC-4
    rows = preview(api, base())
    x, y, z = rows["X"], rows["Y"], rows["Z"]
    assert (x["score"], x["letter"], x["pillars"]["P1"]["score"], x["pillars"]["P2"]["score"]) == (80, "AA", 100, 50)
    assert (y["score"], y["letter"], y["pillars"]["P1"]["themes"]["T1"]) == (74, "AA", 57)
    assert (z["score"], z["letter"], z["coverage_pct"], z["provisional"]) == (0, "CCC", 66, False)
    assert z["indicators"]["f_bool"]["missing"] is True
    assert [(r["indicators"]["f_num"]["points"], r["indicators"]["f_num"]["max_points"]) for r in (x, y, z)] == [
        (1.5, 3), (3.0, 3), (0.0, 3)]
    assert "groups" not in x


def test_rank_lower_is_better(api, f_facts):  # AC-5
    defn = base()
    defn["pillars"][1]["themes"][0]["metrics"][0]["rule"] = {"type": "rank", "better": "lower"}
    rows = preview(api, defn)
    assert [rows[c]["indicators"]["f_num"]["points"] for c in "XYZ"] == [1.5, 0.0, 3.0]


def test_weakest_theme_takes_the_lowest_metric(api, f_facts):  # AC-6
    defn = base()
    defn["pillars"][0]["themes"][0]["combine"] = "weakest"
    rows = preview(api, defn)
    assert (rows["X"]["score"], rows["Y"]["score"], rows["Y"]["letter"]) == (80, 40, "BBB")


def test_staircase_stops_at_the_first_metric_that_falls_short_or_is_missing(api, facts):  # AC-7, AC-8, AC-9
    facts("V", "f_pct", 60)
    facts("V", "f_bool", False)
    facts("V2", "f_pct", 60)
    steps = [metric("f_pct", F_PCT), metric("f_bool", YES_NO)]
    rows = preview(api, one(*steps, combine="staircase"))
    assert (rows["V"]["score"], rows["V"]["letter"]) == (50, "BBB")
    assert preview(api, one(*steps, combine="weakest"))["V"]["score"] == 0
    assert preview(api, one(*steps[::-1], combine="staircase"))["V2"]["score"] == 0


def test_weakest_pillar_takes_its_lowest_theme(api, f_facts):  # AC-10
    facts = f_facts
    facts("X", "f_b", False)
    defn = base()
    defn["pillars"][0] = pillar("P1", 60, defn["pillars"][0]["themes"][0] | {"weight": 50},
                                theme("T1b", metric("f_b", YES_NO), weight=50), combine="weakest")
    x = preview(api, defn)["X"]
    assert (x["pillars"]["P1"]["score"], x["pillars"]["P1"]["themes"]["T1b"]) == (0, 0)


def cap(field_id, op, value, at_most):
    return {"type": "cap", "field_id": field_id, "op": op, "value": value, "at_most": at_most}


def notch(field_id, op, value, bands=1):
    return {"type": "notch", "field_id": field_id, "op": op, "value": value, "bands": bands}


def test_a_cap_lowers_the_letter_and_is_listed(api, f_facts):  # AC-11
    rows = preview(api, base(rules=[cap("f_bool", "=", False, "BB")]))
    assert (rows["Y"]["letter"], rows["Y"]["calc_letter"]) == ("BB", "BB")
    assert rows["Y"]["rules_applied"] == [{"rule": 1, "type": "cap", "from": "AA", "to": "BB"}]
    assert (rows["Z"]["letter"], rows["Z"]["rules_applied"]) == ("CCC", [])


def test_a_notch_moves_the_letter_down_and_never_below_the_last_band(api, f_facts):  # AC-12
    rows = preview(api, base(rules=[notch("f_num", "<", 15)]))
    assert rows["X"]["letter"] == "A"
    assert (rows["Z"]["letter"], rows["Z"]["rules_applied"]) == ("CCC", [])


def test_notches_run_before_caps(api, f_facts):  # AC-13
    rows = preview(api, base(rules=[cap("f_num", "<", 15, "BBB"), notch("f_num", "<", 15)]))
    assert rows["X"]["letter"] == "BBB"
    assert [r["rule"] for r in rows["X"]["rules_applied"]] == [2, 1]


def test_a_rule_without_a_value_never_acts(api, f_facts):  # AC-14
    assert preview(api, base(rules=[cap("f_bool", "=", True, "CCC")]))["Z"]["rules_applied"] == []


def test_a_rule_may_read_a_field_that_is_no_metric(api, f_facts):  # AC-15, AC-63
    x = preview(api, base(rules=[cap("f_a", "=", True, "B")]))["X"]
    assert (x["letter"], x["indicators_total"], "f_a" in x["indicators"]) == ("B", 3, False)


def test_bad_definitions_are_422_with_exact_details(api, f_facts):  # AC-16 to AC-21, AC-68
    bad = base()
    bad["pillars"][1]["weight"] = 30
    assert detail(api, bad) == "pillar weights sum to 90, must be 100"
    bad = base()
    bad["pillars"][0]["themes"][0]["weight"] = 80
    assert detail(api, bad) == "theme weights in pillar P1 sum to 80, must be 100"
    bad = base()
    bad["pillars"][1]["themes"][0]["metrics"].append(metric("f_pct", F_PCT))
    assert detail(api, bad) == "field f_pct is used more than once"
    assert detail(api, base(rules=[cap("f_bool", "=", False, "ZZ")])) == "letter ZZ is not on this rating's scale"
    assert detail(api, base(rules=[cap("f_bool", "<", 1, "BB")])) == 'rule 1: only "=" works for a yes/no or list field'
    assert detail(api, base(rules=[cap("f_zz", "=", True, "BB")])) == "rule 1: unknown field f_zz"
    staircase_pillar = base()
    staircase_pillar["pillars"][0]["combine"] = "staircase"
    assert detail(api, staircase_pillar)
    fractional = base()
    fractional["pillars"][0]["themes"][0]["metrics"][0]["weight"] = 1.5
    assert detail(api, fractional) == "weights must be whole numbers"
    twin_pillars = base()
    twin_pillars["pillars"][1]["id"] = "P1"
    assert detail(api, twin_pillars) == "pillar id P1 is used more than once"
    twin_themes = base()
    twin_themes["pillars"][0]["themes"].append(theme("T1", metric("f_a", YES_NO)))
    twin_themes["pillars"][0]["themes"][0]["weight"] = twin_themes["pillars"][0]["themes"][1]["weight"] = 50
    assert detail(api, twin_themes) == "theme id T1 is used more than once in pillar P1"


def test_preview_skips_the_weight_sums_and_is_open_to_viewers(api, f_facts):  # AC-67, AC-77
    bad = base()
    bad["pillars"][1]["weight"] = 30
    assert preview(api, bad, VIEWER)["X"]["score"] is not None


def test_what_if_replaces_values_and_recomputes_ranks(api, f_facts):  # AC-22, AC-23, AC-64
    rid = saved(api, base())
    url = f"/api/ratings/{rid}/versions/1/what-if"
    y = preview(api, base())["Y"]["issuer_ref"]
    res = api.as_(VIEWER).post(url, json={"issuer_ref": y, "values": {"f_pct": 50}})
    assert (res.status_code, res.json()["score"], res.json()["letter"]) == (200, 91, "AAA")
    bad = api.post(url, json={"issuer_ref": y, "values": {"f_zz": 1}})
    assert (bad.status_code, bad.json()["detail"]) == (422, "field f_zz is not a metric or rule field of this rating")
    assert api.post(url, json={"issuer_ref": "nobody", "values": {}}).status_code == 404
    assert preview(api, base())["Y"]["score"] == 74  # what-if stores nothing


def test_diff_lists_companies_whose_letter_changed(api, f_facts):  # AC-24
    rid = saved(api, base())
    api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/ratify")
    better = copy.deepcopy(base())
    better["pillars"][0]["themes"][0]["metrics"][0]["rule"] = {"type": "scale", "bands": [
        {"op": ">=", "value": 30, "score": 3}, {"op": ">=", "value": 10, "score": 2}, {"op": ">", "value": 0, "score": 1}]}
    api.as_(ANALYST).post(f"/api/ratings/{rid}/versions", json=body(better))
    y = preview(api, base())["Y"]["issuer_ref"]
    res = api.get(f"/api/ratings/{rid}/versions/2/diff", params={"against": 1})
    assert res.json() == {"against": 1, "changed": [
        {"issuer_ref": y, "company": "Co Y", "from": "AA", "to": "AAA", "score_from": 74, "score_to": 91}]}


def test_by_company_lists_only_the_latest_ratified_version(api, f_facts):  # AC-25
    rid = saved(api, base())
    api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/ratify")
    api.as_(ANALYST).post(f"/api/ratings/{rid}/versions")  # draft v2
    x = preview(api, base())["X"]["issuer_ref"]
    res = api.as_(VIEWER).get(f"/api/ratings/by-company/{x}")
    assert [(e["version"], e["letter"], e["score"], e["provisional"]) for e in res.json()] == [(1, "AA", 80, False)]
    assert api.get("/api/ratings/by-company/nobody").json() == []


def test_saved_format_2_reads_back_as_saved_and_exports_calc_letter(api, f_facts):  # AC-26, AC-65
    rid = saved(api, base())
    stored = api.get(f"/api/ratings/{rid}").json()["versions"][0]["definition"]
    assert set(stored) == {"pillars", "rules", "rating_scale", "provisional_below"} and stored["pillars"] == base()["pillars"]
    assert api.as_(ANALYST).post(f"/api/ratings/{rid}/versions").json()["version"] == 2  # a copy of format 2
    csv = api.get(f"/api/ratings/{rid}/versions/1/results.csv").text.splitlines()
    assert csv[0].startswith("company,issuer_ref,score,letter,calc_letter,coverage_pct")


def test_a_bad_body_is_422_even_on_a_ratified_version(api, f_facts):  # #254 follow-up: 422 before 409
    rid = saved(api, base())
    api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/ratify")
    bad = base()
    bad["pillars"][1]["weight"] = 30
    assert api.put(f"/api/ratings/{rid}/versions/1", json=body(bad)).status_code == 422
    assert api.put(f"/api/ratings/{rid}/versions/1", json=body(base())).status_code == 409


def test_only_a_primary_citation_is_shown(api, facts, pg):  # #254 follow-up: no fallback to other citations
    facts("C", "f_pct", 50, "we aim for 50 %")
    def citation() -> dict | None:
        (row,) = preview(api, one(metric("f_pct", F_PCT))).values()
        return row["indicators"]["f_pct"]["citation"]

    assert citation()["quote"] == "we aim for 50 %"
    with transaction(pg) as s:
        s.execute(update(m.ValueCitation).values(role=m.CitationRole.CORROBORATING))
    assert citation() is None

