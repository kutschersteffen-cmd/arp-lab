"""Analyst agent slice D (spec analyst-agent-lab, AC-13): rate(brief, universe) on Postgres."""

# ruff: noqa: F811 - the fixtures come from the ratings tests and are used by name
from __future__ import annotations

import pytest
from sqlalchemy import select

from arp.analyst.models import AnalystBrief, ThemeRef, UniverseMember
from arp.analyst.rating import rate
from arp.db import models as m
from arp.db.session import transaction
from arp.domains.transition import ratings
from tests.test_ratings_api_pg import facts  # noqa: F401

ROLES = {"A": "pure_play", "B": "pure_play", "C": "significant", "D": "minor", "E": "minor"}
BRIEF = AnalystBrief(brief_id="b1", question="Netzspeicher", theme=ThemeRef(name="Grid-scale battery storage"))


@pytest.fixture
def universe(pg, facts):
    """Five companies; f_num 50..10 and f_bool true for A and B only, E has no values at all, so D and E rank last."""
    for number, company in zip((50, 40, 30, 20), "ABCD", strict=True):
        facts(company, "f_num", number)
        facts(company, "f_bool", company in "AB")
    facts("E", "f_pct", 5)  # a company with Argus data, but none of the rating's fields
    with transaction(pg) as s:
        ids = {c.name.removeprefix("Co ").upper(): str(c.id) for c in s.scalars(select(m.Company))}
    return [UniverseMember(company_id=ids[c], name=f"Co {c}", role=role, reason="-") for c, role in ROLES.items()]


def test_rate_saves_a_scorecard_and_bands_every_company(universe):  # AC-13
    result = rate(BRIEF, universe, ["f_num", "f_bool"])
    saved = ratings.get(result.scorecard_id)
    assert saved["name"] == "Analyst: Grid-scale battery storage" and saved["status"] == "draft"
    assert set(result.bands) == {u.company_id for u in universe}
    top = ratings.sorted_bands("7_band")[0].letter
    by_name = {u.name: result.bands[u.company_id] for u in universe}
    assert by_name["Co A"] == top  # best role, best rank
    assert top not in (by_name["Co D"], by_name["Co E"])  # minor never gets the top band


def test_minor_role_is_capped_even_with_the_best_numbers(pg, facts):  # AC-13
    facts("M", "f_num", 99)
    facts("N", "f_num", 1)
    with transaction(pg) as s:
        ids = {c.name: str(c.id) for c in s.scalars(select(m.Company))}
    minor = UniverseMember(company_id=ids["Co M"], name="Co M", role="minor", reason="-")
    pure = UniverseMember(company_id=ids["Co N"], name="Co N", role="pure_play", reason="-")
    result = rate(BRIEF, [minor, pure], ["f_num"])
    top, second = (b.letter for b in ratings.sorted_bands("7_band")[:2])
    assert result.bands[minor.company_id] != top
    saved = ratings.get(result.scorecard_id)["versions"][0]
    assert saved["definition"]["rules"] == [
        {"type": "cap", "field_id": "theme_exposure", "op": "=", "value": "minor", "at_most": second}]


def test_default_fields_and_drivers(universe):
    result = rate(BRIEF, universe)
    assert result.notes and "höher ist besser" in result.notes[0]
    assert result.drivers[universe[0].company_id][0] == "Rolle pure_play: 3/3"


def test_rate_without_any_argus_values_rates_on_the_role(pg):
    only = UniverseMember(company_id="00000000-0000-0000-0000-000000000001", name="Co Z", role="significant", reason="-")
    result = rate(BRIEF, [only])
    assert result.notes == [] and set(result.bands) == {only.company_id}


def test_unknown_field_is_refused(universe):
    with pytest.raises(ValueError, match="not usable as rating fields: f_nope"):
        rate(BRIEF, universe, ["f_num", "f_nope"])
