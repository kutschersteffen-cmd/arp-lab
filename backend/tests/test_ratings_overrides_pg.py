"""Rating builder 2, slice 2 (spec rating-builder-2): overrides with a second person's approval, on Postgres."""

# ruff: noqa: F811 - the fixtures come from the slice-1 modules and are used by name
from __future__ import annotations

from arp.api.auth import Principal
from arp.domains.transition import ratings
from tests.test_ratings_api_pg import ANALYST, APPROVER, VIEWER, api, facts  # noqa: F401
from tests.test_ratings_format2_pg import RANK, base, detail, f_facts, metric, one, preview, saved  # noqa: F401

SENIOR = Principal(user_id="analyst1", name="analyst1", role="approver")  # proposes and could approve
REASON = {"letter": "A", "reason": "capex plan after report date"}


def setup(api, defn=None):
    """F saved as v1; returns (rating id, X's issuer ref)."""
    defn = defn or base()
    return saved(api, defn), preview(api, defn)["X"]["issuer_ref"]


def propose(api, rid, ref, user=ANALYST, **body):
    return api.as_(user).post(f"/api/ratings/{rid}/versions/1/overrides", json={"issuer_ref": ref, **(body or REASON)})


def x_row(api, rid, version=1):
    rows = api.get(f"/api/ratings/{rid}/versions/{version}/results").json()["companies"]
    return next(r for r in rows if r["company"] == "Co X")


def test_proposed_override_changes_nothing_until_approved(api, f_facts):  # AC-27, AC-66
    rid, ref = setup(api)
    res = propose(api, rid, ref)
    assert (res.status_code, res.json()["status"]) == (201, "proposed")
    x = x_row(api, rid)
    assert (x["letter"], x["calc_letter"], x["override"]["status"]) == ("AA", "AA", "proposed")


def test_an_approver_other_than_the_proposer_approves(api, f_facts):  # AC-28
    rid, ref = setup(api)
    propose(api, rid, ref)
    res = api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/overrides/{ref}/approve")
    assert (res.status_code, res.json()["status"]) == (200, "approved")
    again = api.as_(Principal(user_id="approver2", name="approver2", role="approver")).post(f"/api/ratings/{rid}/versions/1/overrides/{ref}/approve")  # approving twice
    assert again.json()["approved_by"] == "approver1"
    x = x_row(api, rid)
    assert (x["letter"], x["calc_letter"], x["override"]["approved_by"], x["override"]["proposed_by"]) == (
        "A", "AA", "approver1", "analyst1")
    csv = api.get(f"/api/ratings/{rid}/versions/1/results.csv").text.splitlines()
    assert next(line for line in csv if "Co X" in line).split(",")[3:5] == ["A", "AA"]


def test_the_proposer_cannot_approve_their_own_override(api, f_facts):  # AC-29
    rid, ref = setup(api)
    propose(api, rid, ref, SENIOR)
    res = api.as_(SENIOR).post(f"/api/ratings/{rid}/versions/1/overrides/{ref}/approve")
    assert (res.status_code, res.json()["detail"]) == (403, "the proposer cannot approve their own override")
    assert x_row(api, rid)["letter"] == "AA"


def test_an_override_needs_a_reason_and_a_letter_of_the_scale(api, f_facts):  # AC-30, AC-31
    rid, ref = setup(api)
    for reason in ("  ", "", None):
        res = propose(api, rid, ref, letter="A", reason=reason)
        assert (res.status_code, res.json()["detail"]) == (422, "an override needs a reason")
    res = propose(api, rid, ref, letter="ZZ", reason="why")
    assert (res.status_code, res.json()["detail"]) == (422, "letter ZZ is not on this rating's scale")


def test_removing_an_override_restores_the_calculated_letter(api, f_facts):  # AC-32
    rid, ref = setup(api)
    propose(api, rid, ref)
    api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/overrides/{ref}/approve")
    assert api.delete(f"/api/ratings/{rid}/versions/1/overrides/{ref}").status_code == 204
    x = x_row(api, rid)
    assert (x["letter"], x["override"]) == ("AA", None)
    assert api.delete(f"/api/ratings/{rid}/versions/1/overrides/{ref}").status_code == 404


def test_a_new_version_starts_without_overrides(api, f_facts):  # AC-33
    rid, ref = setup(api)
    propose(api, rid, ref)
    api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/overrides/{ref}/approve")
    assert api.as_(ANALYST).post(f"/api/ratings/{rid}/versions").status_code == 201
    x = x_row(api, rid, 2)
    assert (x["letter"], x["override"]) == ("AA", None)


def test_a_new_proposal_replaces_an_approved_one(api, f_facts):
    rid, ref = setup(api)
    propose(api, rid, ref)
    api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/overrides/{ref}/approve")
    propose(api, rid, ref, letter="B", reason="second look")
    x = x_row(api, rid)
    assert (x["letter"], x["override"]["letter"], x["override"]["status"]) == ("AA", "B", "proposed")


def test_roles_and_unknowns(api, f_facts):
    rid, ref = setup(api)
    assert propose(api, rid, ref, VIEWER).status_code == 403
    propose(api, rid, ref)
    assert api.as_(ANALYST).post(f"/api/ratings/{rid}/versions/1/overrides/{ref}/approve").status_code == 403
    assert api.as_(ANALYST).delete(f"/api/ratings/{rid}/versions/1/overrides/{ref}").status_code == 403
    assert propose(api, rid, "nobody").status_code == 404
    assert propose(api, rid, ["x"]).status_code == 404
    assert propose(api, "rt_none", ref).status_code == 404
    assert api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/overrides/nobody/approve").status_code == 404


def test_an_approved_override_counts_in_diff_and_by_company(api, f_facts):
    rid, ref = setup(api)
    api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/ratify")
    propose(api, rid, ref)
    api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/overrides/{ref}/approve")
    assert api.get(f"/api/ratings/by-company/{ref}").json()[0]["letter"] == "A"
    api.as_(ANALYST).post(f"/api/ratings/{rid}/versions")
    changed = api.get(f"/api/ratings/{rid}/versions/2/diff", params={"against": 1}).json()["changed"]
    assert [(c["from"], c["to"]) for c in changed] == [("A", "AA")]


def test_rank_needs_a_number_field(api, f_facts):  # #339 should-fix
    for field in ("f_bool", "f_a"):
        assert detail(api, one(metric(field, RANK))) == f"field {field}: rank needs a number field"


def test_a_preview_reads_the_field_list_once(api, f_facts, monkeypatch):  # #339 should-fix
    calls = []
    real = ratings.fields
    monkeypatch.setattr(ratings, "fields", lambda: calls.append(1) or real())
    preview(api, base(rules=[{"type": "cap", "field_id": "f_bool", "op": "=", "value": False, "at_most": "BB"}]))
    assert len(calls) == 1
