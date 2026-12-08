"""The pure scorecard engine of spec transition-intel-workbench (AC-17 to AC-36, AC-91), without a database."""

from __future__ import annotations

import pytest

from arp.domains.transition.scorecard.definition import ScorecardDefinition, weight_error
from arp.domains.transition.scorecard.engine import evaluate_scorecard
from arp.domains.transition.scorecards import parse_definition
from arp.domains.transition.store import Invalid

YES_NO = {"type": "yes_no"}
LADDER = {"type": "scale", "bands": [{"op": ">=", "value": v, "score": s} for v, s in
                                     ((100, 5), (80, 4), (60, 3), (40, 2), (20, 1))] + [{"op": "<", "value": 20, "score": 0}]}


def ind(iid, rule, weight=1, missing="score_0"):
    return {"id": iid, "weight": weight, "missing_policy": missing, "rule": rule}


def group(gid, indicators, weight=100, normalisation="pct_of_max", cap=None):
    g = {"id": gid, "weight": weight, "normalisation": normalisation, "indicators": indicators}
    return {**g, "cap": cap} if cap else g


def run(groups, values, scale="7_band", **extra):
    definition = ScorecardDefinition.model_validate({"groups": groups, "rating_scale": scale, **extra})
    return evaluate_scorecard(definition, values)


def raw(score):  # one raw_weighted_sum group whose composite equals `score`
    return group("G", [ind("x", {"type": "scale", "bands": [{"op": ">=", "value": 0, "score": score}]})],
                 normalisation="raw_weighted_sum")


def test_yes_no_pct_of_max():  # AC-17
    out = run([group("G1", [ind("a", YES_NO), ind("b", YES_NO)])], {"c": {"a": "YES", "b": "NO"}})
    assert out["c"]["groups"]["G1"]["score"] == 50.0


def test_scale_output_and_score():  # AC-18, AC-19
    out = run([group("G1", [ind("capex", LADDER)])], {"c": {"capex": 85}})["c"]["groups"]["G1"]
    assert out["indicators"]["capex"]["output"] == 4
    assert out["score"] == 80.0


def test_enum():  # AC-20
    rule = {"type": "enum", "map": {"Completed": 1.0, "FID Approved": 0.8, "Pilot": 0.4, "Delayed": 0.1}}
    assert run([group("G1", [ind("s", rule)])], {"c": {"s": "Delayed"}})["c"]["groups"]["G1"]["score"] == 10.0


def test_conditional():  # AC-21
    rule = {"type": "conditional", "ast": {"op": "if", "args": [
        {"op": "gt", "args": [{"ref": "a"}, {"const": 50}]}, {"const": 1}, {"const": 0}]}}
    out = run([group("G1", [ind("cond", rule)])], {"hi": {"a": 60}, "lo": {"a": 40}})
    assert out["hi"]["groups"]["G1"]["indicators"]["cond"]["output"] == 1
    assert out["lo"]["groups"]["G1"]["indicators"]["cond"]["output"] == 0


def _nested(depth):
    node = {"const": 1}
    for _ in range(depth):
        node = {"op": "not", "args": [node]}
    return node


@pytest.mark.parametrize("ast", [{"eval": "1"}, {"op": "eval", "args": []}, {"op": "gt", "args": [{"ref": "a"}]},
                                 _nested(8)])
def test_bad_conditional_ast_is_422(ast):  # AC-22, AC-23
    body = {"groups": [group("G1", [ind("c", {"type": "conditional", "ast": ast})])]}
    with pytest.raises(Invalid):
        parse_definition(body, for_save=True)


def test_ast_seven_deep_is_accepted():
    parse_definition({"groups": [group("G1", [ind("c", {"type": "conditional", "ast": _nested(7)})])]}, for_save=True)


@pytest.mark.parametrize(("policy", "score"), [("score_0", 50.0), ("reweight", 100.0)])
def test_missing_data_policy(policy, score):  # AC-24, AC-25
    out = run([group("G1", [ind("a", YES_NO, missing=policy), ind("b", YES_NO, missing=policy)])],
              {"c": {"a": "YES", "b": "N/A"}})
    assert out["c"]["groups"]["G1"]["score"] == score


def test_exclude_rescales_composite():  # AC-26
    out = run([group("G1", [ind("a", LADDER)], weight=60), group("G2", [ind("b", YES_NO, missing="exclude")], weight=40)],
              {"c": {"a": 85}})["c"]
    assert out["groups"]["G2"]["score"] is None
    assert out["composite"] == 80.0


def test_peer_min_max():  # AC-27, AC-28
    g = [group("G1", [ind("a", LADDER)], normalisation="raw_weighted_sum")]
    g[0]["normalisation"] = "peer_min_max"
    out = run(g, {"x": {"a": 40}, "y": {"a": 80}, "z": {"a": 100}})  # raw sums 2, 4, 5
    assert [out[r]["groups"]["G1"]["score"] for r in "xyz"] == [0.0, 66.7, 100.0]
    spread = [group("G1", [ind("a", LADDER, weight=2)], normalisation="peer_min_max")]
    out = run(spread, {"x": {"a": 20}, "y": {"a": 40}, "z": {"a": 60}})  # raw sums 2, 4, 6
    assert [out[r]["groups"]["G1"]["score"] for r in "xyz"] == [0.0, 50.0, 100.0]
    out = run(spread, {"x": {"a": 40}, "y": {"a": 40}, "z": {"a": 40}})
    assert [out[r]["groups"]["G1"]["score"] for r in "xyz"] == [50.0, 50.0, 50.0]


def test_group_weights_must_sum_to_100():  # AC-29
    body = {"groups": [group("G1", [ind("a", YES_NO)], weight=60), group("G2", [ind("b", YES_NO)], weight=35)]}
    with pytest.raises(Invalid, match="^group weights sum to 95, must be 100$"):
        parse_definition(body, for_save=True)
    assert weight_error(ScorecardDefinition.model_validate({**body, "groups": body["groups"][:1]})) is not None


def test_group_cap():  # AC-30
    cap = {"when": {"op": "gt", "args": [{"ref": "abatement_on_l_or_m_tech_pct"}, {"const": 50}]}, "cap": 45}
    seventy = {"type": "scale", "bands": [{"op": ">=", "value": 0, "score": 7}, {"op": "<", "value": 0, "score": 10}]}
    g = [group("G3", [ind("a", seventy)], cap=cap)]
    assert run(g, {"c": {"a": 1, "abatement_on_l_or_m_tech_pct": 60}})["c"]["groups"]["G3"]["score"] == 45.0
    assert run(g, {"c": {"a": 1, "abatement_on_l_or_m_tech_pct": 40}})["c"]["groups"]["G3"]["score"] == 70.0


def test_seven_band_letters():  # AC-31
    letters = [run([raw(s)], {"c": {"x": 1}})["c"]["letter_rating"] for s in (85.0, 84.9, 9.9)]
    assert letters == ["AAA", "AA", "CCC"]


def test_five_band_letters():  # AC-32
    letters = [run([raw(s)], {"c": {"x": 1}}, scale="5_band")["c"]["letter_rating"] for s in (80.0, 19.9)]
    assert letters == ["A+", "D"]


def test_stewardiq_grades_follow_the_band():  # D8
    assert run([raw(72)], {"c": {"x": 1}})["c"]["stewardiq_grade"] == "B"
    assert run([raw(5)], {"c": {"x": 1}}, scale="5_band")["c"]["stewardiq_grade"] == "E"


def test_custom_scale_needs_stewardiq_grade():  # AC-33
    scale = {"bands": [{"letter": "Good", "min": 50, "stewardiq_grade": "A"}, {"letter": "Bad", "min": None}]}
    with pytest.raises(Invalid):
        parse_definition({"groups": [raw(1)], "rating_scale": scale}, for_save=True)


def test_custom_scale_with_cap_band():
    scale = {"bands": [{"letter": "Bad", "min": None, "stewardiq_grade": "F"}, {"letter": "Good", "min": 50,
             "stewardiq_grade": "A"}], "redline_cap_band": "Bad"}
    assert run([raw(90)], {"c": {"x": 1}}, scale=scale)["c"]["letter_rating"] == "Good"
    assert run([raw(90)], {"c": {"x": 1, "redlines_breached": 2}}, scale=scale)["c"]["letter_rating"] == "Bad"


def test_redline_caps_letter():  # AC-34
    assert run([raw(90)], {"c": {"x": 1, "redlines_breached": 1}})["c"]["letter_rating"] == "BB"
    assert run([raw(10)], {"c": {"x": 1, "redlines_breached": 1}})["c"]["letter_rating"] == "B"


def test_flag_penalty_is_capped_at_20():  # AC-35
    assert run([raw(60)], {"c": {"x": 1, "consistency_flags": 5}})["c"]["composite"] == 40.0
    assert run([raw(60)], {"c": {"x": 1, "consistency_flags": 1}})["c"]["composite"] == 55.0
    assert run([raw(3)], {"c": {"x": 1, "consistency_flags": 1}})["c"]["composite"] == 0.0


def test_low_coverage_is_provisional():  # AC-36
    assert run([raw(60)], {"c": {"x": 1, "coverage_pct": 40}})["c"]["provisional"] is True
    assert run([raw(60)], {"c": {"x": 1, "coverage_pct": 50}})["c"]["provisional"] is False


def test_walk_talk_divergence_tag():  # AC-91
    assert run([raw(60)], {"c": {"x": 1, "walk_pct": 20, "talk_pct": 60}})["c"]["tags"] == ["walk_talk_divergence"]
    assert run([raw(60)], {"c": {"x": 1, "walk_pct": 40, "talk_pct": 60}})["c"]["tags"] == []


def test_gates_can_be_switched_off():
    gates = {"redline_cap": False, "flag_penalty": False, "divergence_tag": False, "provisional": False}
    out = run([raw(90)], {"c": {"x": 1, "redlines_breached": 1, "consistency_flags": 3, "walk_pct": 0, "talk_pct": 90,
                                "coverage_pct": 10}}, gates=gates)["c"]
    assert (out["letter_rating"], out["composite"], out["tags"], out["provisional"]) == ("AAA", 90.0, [], False)
