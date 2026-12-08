"""Plan JSON checks and dry run (spec declarative-plans D1, D2, AC-1..AC-9)."""
from __future__ import annotations

import copy
import json

import pytest

from arp.orchestration import plan_spec
from tests.plan_fixtures import plan, ref, step, universe

P2 = {"steps": [universe(taxonomy_id="T", source="S"), step("d", "document_discovery", universe_run_id=ref("u"))]}


def _errors(text) -> list[str]:
    with pytest.raises(ValueError) as exc:
        plan_spec.dry_run(text if isinstance(text, str) else json.dumps(text))
    return str(exc.value).splitlines()


def _changed(**edit):
    changed = copy.deepcopy(P2)
    changed["steps"][1].update(edit)
    return changed


def test_dry_run_lists_each_step_with_its_refs_shown_in_place():  # AC-1, AC-2
    assert plan_spec.dry_run(json.dumps(P2)) == [
        {"seq": 1, "id": "u", "kind": "universe_build", "params": {"taxonomy_id": "T", "source": "S"}, "depends_on": None},
        {"seq": 2, "id": "d", "kind": "document_discovery", "params": {"universe_run_id": "<from step 1>"}, "depends_on": 1}]


def test_companies_of_is_shown_as_a_one_item_list_and_depends_on_the_first_reference():
    text = plan(universe(), step("e", "extraction", schema_id="s", universe_run_id=ref("u"),
                                 companies={"companies_of": "u"}))
    entry = plan_spec.dry_run(text)[1]
    assert entry["params"]["companies"] == ["<from step 1>"] and entry["depends_on"] == 1


@pytest.mark.parametrize(("text", "line"), [
    ("u = universe_build()", "plan is not valid JSON"),
    ('{"x": 1}', 'plan is not {"steps": [...]}'),
    ('{"steps": []}', "plan has no steps"),
    ('{"steps": [{"id": "u", "kind": "universe_build"}]}', "step 1: args: Field required"),
    ('{"steps": [3]}', "step 1: Input should be a valid dictionary or instance of PlanStep"),
    (plan(step("Bad", "universe_build")), "step 1: bad id Bad"),
])
def test_shape_errors(text, line):
    assert line in _errors(text)


@pytest.mark.parametrize(("plan_json", "line"), [
    (_changed(kind="query_facts"), "step d: unknown kind query_facts"),  # AC-7
    (_changed(args={"universe_run_id": ref("x")}), "step d: unknown ref x.run_id"),  # AC-4
    (_changed(args={"universe_run_id": ref("d")}), "step d: unknown ref d.run_id"),
    (_changed(args={"universe_run_id": ref("u", "companies")}), "step d: bad ref u.companies"),
    (_changed(args={"universe_run_id": ref("u"), "foo": 1}), "step d: foo: Extra inputs are not permitted"),  # AC-6
    (_changed(args={"universe_run_id": ref("u"), "companies": [{"companies_of": "u"}]}),
     "step d: companies: companies_of must be the whole value"),
    (_changed(args={"universe_run_id": ref("u"), "companies": {"companies_of": "u", "exposure": ["huge"]}}),
     "step d: bad exposure huge"),
    (_changed(args={"universe_run_id": ref("u"), "companies": {"companies_of": "later"}}),
     "step d: unknown ref later"),
    (_changed(id="u"), "duplicate step id u"),  # AC-8
])
def test_step_errors(plan_json, line):
    assert line in _errors(plan_json)


def test_swapped_steps_name_the_ref_that_is_not_yet_defined():  # AC-5
    swapped = copy.deepcopy(P2)
    swapped["steps"].reverse()
    assert "step d: unknown ref u.run_id" in _errors(swapped)


def test_more_than_twenty_steps_are_refused():  # AC-9
    many = plan(*(universe(f"s{i}") for i in range(1, 22)))
    assert "plan has 21 steps, max 20" in _errors(many)


def test_every_error_is_reported_in_step_order():
    two_bad = plan(step("a", "nope"), step("b", "document_discovery", universe_run_id=ref("zz")))
    assert _errors(two_bad) == ["step a: unknown kind nope", "step b: unknown ref zz.run_id"]


def test_the_callers_check_sees_the_dry_run_except_unchanged_kept_steps():
    seen: list[list[int]] = []

    def check(entries):
        seen.append([e["seq"] for e in entries])
        return [f"seen {len(entries)}"]

    with pytest.raises(ValueError, match="seen 1"):
        plan_spec.dry_run(json.dumps(P2), check, kept=P2["steps"][:1])
    changed = copy.deepcopy(P2)
    changed["steps"][0]["args"]["source"] = "other"
    with pytest.raises(ValueError, match="seen 2"):  # a kept step that was edited is checked again
        plan_spec.dry_run(json.dumps(changed), check, kept=P2["steps"][:1])
    assert seen == [[2], [1, 2]]


@pytest.mark.parametrize("companies", [{"companies_of": ["u"]}, {"companies_of": "u", "exposure": [["x"]]},
                                        {"companies_of": "u", "exposure": "pure_play"}])
def test_a_malformed_companies_of_is_an_error_line_not_a_crash(companies):
    text = plan(universe(), step("e", "extraction", universe_run_id=ref("u"), schema_id="s", companies=companies))
    assert _errors(text)[0].startswith("step e: ")


def test_an_id_with_a_trailing_newline_is_refused():
    assert _errors(plan(universe("u\n"))) == ["step 1: bad id u"]


def test_resolve_replaces_refs_and_filters_companies():
    results = {"u": {"id": "u1", "run_id": "r_1", "companies": [
        {"id": "a", "exposure": "pure_play", "included": True}, {"id": "b", "exposure": "minor", "included": True},
        {"id": "c", "exposure": "pure_play", "included": False}]}}
    args = {"run": ref("u"), "name": ref("u", "id"), "all": {"companies_of": "u"},
            "in": {"companies_of": "u", "exposure": ["pure_play"], "included": True}, "list": [ref("u"), "x"]}
    assert plan_spec.resolve(args, results) == {
        "run": "r_1", "name": "u1", "all": ["a", "b", "c"], "in": ["a"], "list": ["r_1", "x"]}


def test_with_source_needs_a_universe_build_step():
    with pytest.raises(ValueError, match="template has no universe_build source to replace"):
        plan_spec.with_source(plan(step("x", "xbrl_facts", universe_run_id="r")), "s.csv")


def test_a_python_script_is_not_a_plan():
    assert not plan_spec.is_plan('u = universe_build(taxonomy_id="t", source="s")\n')
    assert plan_spec.is_plan(plan(universe()))
    with pytest.raises(plan_spec.RetiredPlanFormat, match="retired script format"):
        plan_spec.steps_of("1 + 1")
