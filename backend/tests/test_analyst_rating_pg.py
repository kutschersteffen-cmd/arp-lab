"""Analyst agent slice D (spec analyst-agent-lab, AC-13): rate(brief, universe) on Postgres."""

# ruff: noqa: F811 - the fixtures come from the ratings tests and are used by name
from __future__ import annotations

import pytest
from sqlalchemy import select

from arp.analyst.models import AnalystBrief, BriefTheme, UniverseMember
from arp.analyst.rating import _better, rate
from arp.db import models as m
from arp.db.session import transaction
from arp.domains.transition import ratings
from tests.test_ratings_api_pg import facts  # noqa: F401

BRIEF = AnalystBrief(question="Netzspeicher", language="de", theme=BriefTheme(name="Grid-scale battery storage"))
LETTERS = [b.letter for b in ratings.sorted_bands("7_band")]  # best first


def member(ids: dict[str, str], name: str, role: str) -> UniverseMember:
    return UniverseMember(company_id=ids[name], name=f"Co {name}", role=role, reason="-")


@pytest.fixture
def ids(pg):
    """Company name without the "Co " prefix -> company id, for every company the test has created."""
    def lookup() -> dict[str, str]:
        with transaction(pg) as s:
            return {c.name.removeprefix("Co ").upper(): str(c.id) for c in s.scalars(select(m.Company))}

    return lookup


@pytest.fixture
def universe(facts, ids):
    """A, B pure plays with the best f_num and f_bool, C significant, D and E minor; E has Argus data, none for the rating."""
    for number, company in zip((50, 40, 30, 20), "ABCD", strict=True):
        facts(company, "f_num", number)
        facts(company, "f_bool", company in "AB")
    facts("E", "f_pct", 5)
    roles = {"A": "pure_play", "B": "pure_play", "C": "significant", "D": "minor", "E": "minor"}
    found = ids()
    return [member(found, c, role) for c, role in roles.items()]


def test_rate_saves_a_scorecard_and_bands_every_company(universe):  # AC-13
    result = rate(BRIEF, universe, ["f_num", "f_bool"])
    saved = ratings.get(result.scorecard_id)
    assert saved["name"] == "Analyst: Grid-scale battery storage" and saved["status"] == "draft"
    assert set(result.bands) == {u.company_id for u in universe}
    by_name = {u.name: result.bands[u.company_id] for u in universe}
    assert by_name["Co A"] == LETTERS[0]  # best role, best rank
    assert LETTERS[0] not in (by_name["Co D"], by_name["Co E"])  # minor never gets the top band
    assert "Bänder gelten nur im Paket (Rating Builder rankt über alle Argus-Firmen)" in result.notes


def test_minor_role_is_capped_even_with_the_best_numbers(facts, ids):  # AC-13
    facts("M", "f_num", 99)
    facts("N", "f_num", 1)
    found = ids()
    minor, pure = member(found, "M", "minor"), member(found, "N", "pure_play")
    result = rate(BRIEF, [minor, pure], ["f_num"])
    assert result.bands[minor.company_id] != LETTERS[0]
    saved = ratings.get(result.scorecard_id)["versions"][0]
    assert saved["definition"]["rules"] == [
        {"type": "cap", "field_id": "theme_exposure", "op": "=", "value": "minor", "at_most": LETTERS[1]}]


def test_a_pure_play_without_argus_values_does_not_win_on_its_role(facts, ids):
    for company, number in (("P", 50), ("Q", 30), ("R", 10)):
        facts(company, "f_num", number)
    facts("X", "f_pct", 1)  # has Argus data, none of the rating's field
    found = ids()
    universe = [member(found, c, "pure_play") for c in "PQRX"]
    result = rate(BRIEF, universe, ["f_num"])
    rank = {u.name: LETTERS.index(result.bands[u.company_id]) for u in universe}
    assert rank["Co X"] > rank["Co Q"]  # worse than a pure play with mid-ranked data
    assert "keine Argus-Werte" in result.drivers[found["X"]]
    assert "keine Argus-Werte" not in result.drivers[found["Q"]]


def test_default_fields_are_chosen_within_the_universe(universe):
    result = rate(BRIEF, universe)
    assert "höher ist besser" in result.notes[1] and "F_NUM" in result.notes[1] and "F_PCT" not in result.notes[1]
    assert result.drivers[universe[0].company_id][0] == "Rolle pure_play: 3/3"


def test_rate_with_no_argus_values_in_the_universe_rates_on_the_role(pg):
    only = UniverseMember(company_id="00000000-0000-0000-0000-000000000001", name="Co Z", role="significant", reason="-")
    result = rate(BRIEF, [only])
    assert result.notes[1].startswith("Keine Argus-Felder") and set(result.bands) == {only.company_id}


def test_members_off_the_ledger_get_no_band(universe):
    off = UniverseMember(company_id="", name="Fluence Energy", role="pure_play", reason="-")
    result = rate(BRIEF, [*universe, off], ["f_num"])
    assert set(result.bands) == {u.company_id for u in universe}


def test_values_are_read_by_isin_too(pg, facts, ids):
    for company, number in (("S", 10), ("T", 20)):
        facts(company, "f_num", number)
    found = ids()
    with transaction(pg) as s:
        s.add(m.CompanyIdentifier(company_id=found["S"], scheme=m.IdScheme.ISIN, value="DE000TEST001"))
    assert ratings.values_of([found["S"], found["T"]], ["f_num"]) == {found["S"]: {"f_num": 10}, found["T"]: {"f_num": 20}}


def test_lower_is_better_follows_the_field_name():
    assert _better({"field_id": "scope1_ghg", "name": "Scope 1 emissions"}) == "lower"
    assert _better({"field_id": "capacity", "name": "Installed capacity"}) == "higher"


def test_unknown_field_is_refused(universe):
    with pytest.raises(ValueError, match="not usable as rating fields: f_nope"):
        rate(BRIEF, universe, ["f_num", "f_nope"])
