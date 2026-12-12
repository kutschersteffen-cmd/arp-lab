"""Analyst agent slice D (spec analyst-agent-lab, AC-13): rate(brief, universe) on Postgres."""

# ruff: noqa: F811 - the fixtures come from the ratings tests and are used by name
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from arp.analyst.exposure import ledger_values, theme_share, theme_terms
from arp.analyst.models import AnalystBrief, BriefTheme, Evidence, ThemeShare, UniverseMember
from arp.analyst.rating import _better, _ranks, rate
from arp.db import models as m
from arp.db.company_list import Point
from arp.db.session import transaction
from arp.db.strata_import import import_strata
from arp.domains.transition import ratings
from tests.test_company_ledger import _constituent
from tests.test_ratings_api_pg import facts  # noqa: F401

BRIEF = AnalystBrief(question="Netzspeicher", language="de", theme=BriefTheme(name="Grid-scale battery storage"))
LETTERS = [b.letter for b in ratings.sorted_bands("7_band")]  # best first


PASSAGE = Evidence(doc_id="d0", page=1, quote="We build battery storage systems.")  # a passage keeps the BBB cap off


def member(ids: dict[str, str], name: str, role: str) -> UniverseMember:
    return UniverseMember(company_id=ids[name], name=f"Co {name}", role=role, reason="-", evidence=[PASSAGE])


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
    assert LETTERS.index(by_name["Co A"]) == min(LETTERS.index(b) for b in by_name.values())  # best role, best rank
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
    assert saved["definition"]["rules"][:2] == [
        {"type": "cap", "field_id": "theme_role", "op": "=", "value": "minor", "at_most": LETTERS[1]},
        {"type": "cap", "field_id": "figures_found", "op": "<", "value": 1.0, "at_most": LETTERS[1]}]


def test_a_pure_play_without_argus_values_does_not_win_on_its_role(facts, ids):
    for company, number in (("P", 50), ("Q", 30), ("R", 10)):
        facts(company, "f_num", number)
    facts("X", "f_pct", 1)  # has Argus data, none of the rating's field
    found = ids()
    universe = [member(found, c, "pure_play") for c in "PQRX"]
    result = rate(BRIEF, universe, ["f_num"])
    rank = {u.name: LETTERS.index(result.bands[u.company_id]) for u in universe}
    assert rank["Co X"] > rank["Co Q"]  # worse than a pure play with mid-ranked data
    assert not any("F_NUM" in d for d in result.drivers[found["X"]])
    assert any("F_NUM" in d for d in result.drivers[found["Q"]])


def test_default_fields_are_chosen_within_the_universe(universe):
    result = rate(BRIEF, universe)
    assert "höher ist besser" in result.notes[1] and "F_NUM" in result.notes[1] and "F_PCT" not in result.notes[1]
    assert result.drivers[universe[0].company_id][0] == "Themenanteil geschätzt 80 % (aus Rolle pure_play)"


def test_rate_with_no_argus_values_in_the_universe_rates_on_the_role(pg):
    only = UniverseMember(company_id="00000000-0000-0000-0000-000000000001", name="Co Z", role="significant", reason="-")
    result = rate(BRIEF, [only])
    assert result.notes[-1].startswith("Themenanteil aus Segment- oder Belegzahlen für 0 von 1 Firmen")
    assert set(result.bands) == {only.company_id}


def test_members_off_the_ledger_get_a_band_capped_at_bbb_until_the_theme_share_is_measured(universe):
    guess = UniverseMember(company_id=None, name="Fluence Energy", role="pure_play", reason="-", in_ledger=False,
                           evidence=[Evidence(doc_id="d1", page=2, quote="We build grid storage systems.")])
    quoted = UniverseMember(company_id=None, name="Nel ASA", role="pure_play", reason="-", in_ledger=False,
                            evidence=[Evidence(doc_id="d2", page=3, quote="Our grid storage systems made up 70% of our revenue.")])
    result = rate(BRIEF, [*universe, guess, quoted], ["f_num"])
    assert guess.band_key == "offledger:Fluence Energy"
    assert set(result.bands) == {u.company_id for u in universe} | {guess.band_key, quoted.band_key}
    cap = "Obergrenze BBB wegen Firma nicht im Ledger (ohne Kennzahlen), Themenanteil nicht gemessen"
    assert LETTERS.index(result.bands[guess.band_key]) >= LETTERS.index("BBB")  # an estimate and no figures
    assert result.drivers[guess.band_key][0] == "Themenanteil geschätzt 80 % (aus Rolle pure_play)"
    assert cap in result.drivers[guess.band_key]
    assert result.drivers[quoted.band_key][0] == "Themenanteil 70 % (Belegstelle)"  # a share with a quote is measured: no BBB cap
    assert cap not in result.drivers[quoted.band_key]


def test_a_share_the_model_read_from_a_segment_passage_counts_as_measured(universe):
    segment = Evidence(doc_id="d3", page=7, quote="Segment Storage: 410 of 1,000 total revenue.", kind="segment")
    read = ThemeShare(percent=41.0, doc_id="d3", page=7, quote="Segment Storage: 410 of 1,000 total revenue.")
    estimated = UniverseMember(company_id=None, name="Fluence Energy", role="pure_play", reason="-", in_ledger=False, evidence=[segment])
    measured = estimated.model_copy(update={"name": "Stem Inc", "theme_share": read})
    result = rate(BRIEF, [*universe, estimated, measured], ["f_num"])
    assert result.drivers[measured.band_key][0] == "Themenanteil 41 % (Segmentbeleg S. 7)"
    assert not any(d.startswith("Obergrenze BBB") for d in result.drivers[measured.band_key])
    assert any(d.startswith("Obergrenze BBB") for d in result.drivers[estimated.band_key])  # same segment hit, share not read: capped (no citation)
    assert result.notes[-1].startswith("Themenanteil aus Segment- oder Belegzahlen für 1 von ")


def test_a_segment_hit_cites_nothing_until_its_share_is_read(strata):
    segment = Evidence(doc_id="d3", page=7, quote="Segment Storage: 410 of 1,000 total revenue.", kind="segment")
    read = ThemeShare(percent=41.0, doc_id="d3", page=7, quote=segment.quote)
    hit = UniverseMember(company_id=strata["Storex Inc"], name="Storex", role="pure_play", reason="-", evidence=[segment])
    group = UniverseMember(company_id=strata["Conglo AG"], name="Conglo", role="significant", reason="-")
    cap = "Obergrenze BBB wegen kein Beleg = kein Zitat"
    assert cap in rate(BRIEF, [hit, group]).drivers[hit.company_id]  # only a segment hit, share not read: still no citation
    assert cap not in rate(BRIEF, [hit.model_copy(update={"theme_share": read}), group]).drivers[hit.company_id]


def test_ranks_put_bands_first_then_a_measured_share_before_an_estimate():
    scores = {"a": ("BBB", 50.0), "b": ("BBB", 60.0), "c": ("AA", 10.0), "d": ("BBB", 40.0), "e": ("BBB", 55.0)}
    results = {k: {"calc_letter": letter, "score": score} for k, (letter, score) in scores.items()}
    shares = {"a": (30.0, True), "b": (80.0, False), "c": (5.0, False), "d": (60.0, True), "e": (30.0, True)}
    ranks = _ranks(results, shares)
    # AA first; then the measured BBB by share (d 60, then a and e at 30 by score: e 55 before a 50); the estimate b last
    assert [k for k, _ in sorted(ranks.items(), key=lambda kv: kv[1])] == ["c", "d", "e", "a", "b"]


def test_every_member_has_a_place_and_places_follow_the_bands(universe):
    result = rate(BRIEF, universe, ["f_num"])
    assert sorted(result.ranks.values()) == list(range(1, len(universe) + 1))
    by_place = [LETTERS.index(result.bands[k]) for k, _ in sorted(result.ranks.items(), key=lambda kv: kv[1])]
    assert by_place == sorted(by_place)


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


# --- exposure from the ledger and from quotes (no Argus fields needed) ---

STRATA = {
    "generated_at": "2026-12-05T08:24:49Z",
    "msci_world": {"constituents": [
        _constituent("US0000000101", "Storex Inc", "United States", "Electrical Equipment",
                     {"fy": 2025, "rev_m": 100, "capex_m": 30, "rnd_m": 10, "fin_tier": "tier1_deep",
                      "history": [{"fy": 2024, "rev_m": 60}]}, live_company_id="ESEF:STX"),
        _constituent("DE0000000102", "Conglo AG", "Germany", "Conglomerates",
                     {"fy": 2025, "rev_m": 20000, "capex_m": 2000, "rnd_m": 500, "fin_tier": "tier1_deep",
                      "history": [{"fy": 2024, "rev_m": 19000}]}, live_company_id="ESEF:CGL"),
    ]},
    "companies": [
        {"company_id": "ESEF:STX", "totals": {"period_end": "2025-12-31"}, "breakdowns": [
            {"metric": "revenue", "axis_kind": "segment", "items": [
                {"name": "Battery storage systems", "value_usd": 90_000_000}, {"name": "Services", "value_usd": 10_000_000}]}]},
        {"company_id": "ESEF:CGL", "totals": {"period_end": "2025-12-31"}, "breakdowns": [
            {"metric": "revenue", "axis_kind": "segment", "items": [
                {"name": "Energy storage", "value_usd": 400_000_000}, {"name": "Vehicles", "value_usd": 19_600_000_000}]}]},
    ]}


@pytest.fixture
def strata(pg):
    with transaction(pg) as s:
        import_strata(s, STRATA, date.today())
    with transaction(pg) as s:
        return {c.name: str(c.id) for c in s.scalars(select(m.Company))}


def test_a_pure_play_with_high_exposure_ranks_above_a_diversified_group(strata):
    pure = UniverseMember(company_id=strata["Storex Inc"], name="Storex", role="pure_play", reason="-")
    group = UniverseMember(company_id=strata["Conglo AG"], name="Conglo", role="significant", reason="-")
    result = rate(BRIEF, [group, pure])
    assert LETTERS.index(result.bands[pure.company_id]) < LETTERS.index(result.bands[group.company_id])
    assert result.drivers[pure.company_id][0] == "Themenanteil 90 % (Segment Battery storage systems)"
    assert result.drivers[group.company_id][0] == "Themenanteil 2 % (Segment Energy storage)"
    assert "Themenanteil aus Segment- oder Belegzahlen für 2 von 2 Firmen, der Rest aus der Rolle geschätzt" in result.notes
    assert any(n.startswith("Segmente werden über Wörter des Themas gefunden") for n in result.notes)


def test_a_quoted_revenue_share_counts_when_there_is_no_segment_figure(facts, ids):
    facts("Q", "f_num", 1)
    quote = "Our energy storage business accounted for 35.5% of our total revenue in 2025."
    q = UniverseMember(company_id=ids()["Q"], name="Co Q", role="minor", reason="-",
                       evidence=[Evidence(doc_id="d1", page=3, quote=quote)])
    result = rate(BRIEF, [q], [])
    assert result.drivers[q.company_id][0] == "Themenanteil 35.5 % (Belegstelle)"


def test_without_a_passage_a_member_gets_at_most_bbb(strata):
    cited = Evidence(doc_id="d1", page=1, quote="We build battery storage systems.")
    pure = UniverseMember(company_id=strata["Storex Inc"], name="Storex", role="pure_play", reason="-", evidence=[cited])
    bare = pure.model_copy(update={"evidence": []})
    group = UniverseMember(company_id=strata["Conglo AG"], name="Conglo", role="significant", reason="-")
    top = LETTERS.index("BBB")
    with_evidence, without = rate(BRIEF, [pure, group]), rate(BRIEF, [bare, group])
    assert LETTERS.index(with_evidence.bands[pure.company_id]) < top  # AA or better
    assert LETTERS.index(without.bands[pure.company_id]) >= top
    assert "Obergrenze BBB wegen kein Beleg = kein Zitat" in without.drivers[pure.company_id]


def test_a_company_without_any_figure_is_capped_below_the_top_band(pg, facts, ids):
    facts("Z", "f_pct", 1)  # a company the ledger and Argus know, but with no figure for the rating
    z = UniverseMember(company_id=ids()["Z"], name="Co Z", role="pure_play", reason="-", evidence=[PASSAGE])
    result = rate(BRIEF, [z])
    assert result.bands[z.company_id] != LETTERS[0]
    assert result.drivers[z.company_id] == ["Themenanteil geschätzt 80 % (aus Rolle pure_play)"]
    rules = ratings.get(result.scorecard_id)["versions"][0]["definition"]["rules"]
    assert {"type": "cap", "field_id": "figures_found", "op": "<", "value": 1.0, "at_most": LETTERS[1]} in rules


def test_theme_share_prefers_segments_over_quotes_and_needs_the_theme_in_the_quote():
    day = date(2025, 12, 31)
    points = [Point("prov:strata_x:revenue", day, "", 200.0, "USD million"),
              Point("prov:strata_x:revenue", day, "segment:Battery systems", 50.0, "USD million"),
              Point("prov:strata_x:revenue", date(2024, 12, 31), "segment:Battery old", 150.0, "USD million")]
    terms = theme_terms("Grid-scale battery storage", ["Netzspeicher"])
    assert terms == ["grid", "battery", "storage", "netzspeicher"]
    assert theme_share(points, [], terms) == (25.0, "Segment Battery systems")
    about_cars = Evidence(doc_id="d", page=1, quote="Cars were 60% of revenue.")
    about_storage = Evidence(doc_id="d", page=1, quote="Storage was 12% of sales.")
    assert theme_share([], [about_cars], terms) is None
    assert theme_share([], [about_cars, about_storage], terms) == (12.0, "Belegstelle")


def test_customer_concentration_is_no_theme_share():
    terms = theme_terms("Grid-scale battery storage", [])
    quote = ("Siemens accounted for 34% of our revenue. Our energy storage systems are sold to utilities. "
             "Our largest customer for grid storage projects accounted for 21% of revenue.")
    assert theme_share([], [Evidence(doc_id="d", page=1, quote=quote)], terms) is None  # a share needs the theme in its sentence
    own = quote + " Battery storage made up 12% of our net sales."
    assert theme_share([], [Evidence(doc_id="d", page=1, quote=own)], terms) == (12.0, "Belegstelle")


def test_ledger_values_need_a_revenue_and_an_earlier_period_for_growth():
    day = date(2025, 12, 31)
    points = [Point("prov:strata_x:revenue", day, "", 110.0, None), Point("prov:strata_x:capex", day, "", 11.0, None),
              Point("prov:strata_x:revenue", date(2024, 12, 31), "", 100.0, None)]
    assert ledger_values(points) == {"ledger_growth": 10.0, "ledger_capex_pct": 10.0}
    assert ledger_values([Point("prov:strata_x:capex", day, "", 11.0, None)]) == {}
