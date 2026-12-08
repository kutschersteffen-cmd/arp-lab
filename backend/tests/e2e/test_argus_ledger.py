"""Argus company ledger (spec argus-target-state, slice 7) in the running app, the network answered by the test."""

import pytest

from tests.e2e.test_ui_polish_2 import URL, _open, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

LEDGER = {
    "company_id": "rwe", "name": "RWE", "ticker": "RWEG", "lei": "529900ABCDEFGHIJC940", "isin": None, "cik": None, "country": "DE", "sector": "Utilities",
    "rows": [
        {"field": "Total capex", "values": {"2023": 8690, "2024": 11320, "2025": 11887}, "change": "+5 %", "last_run": "29 Nov"},
        {"field": "Total R&D spend", "values": {"2023": 33, "2024": 41, "2025": None}, "change": None, "last_run": "12 Oct"},
    ],
    "runs": [{"run_id": "r2", "label": "Capex v2", "date": "29 Nov"}, {"run_id": "r1", "label": "Capex v1", "date": "12 Oct"}],
}


def _serve(page):  # noqa: F811
    page.route("**/api/argus/ledger/rwe", lambda route: route.fulfill(json=LEDGER))
    page.route("**/api/argus/ledger?*", lambda route: route.fulfill(json=[{"company_id": "rwe", "name": "RWE", "ticker": "RWEG"}]))


@pytest.mark.parametrize("width", [390, 1440])
def test_ledger_page_shows_the_values_and_does_not_overflow(page, width):  # noqa: F811
    _serve(page)
    _open(page, "/#/argus/ledger/rwe", width, 900)
    page.get_by_role("heading", name="RWE", exact=True).wait_for()
    table = page.get_by_role("table", name="Approved values over time")
    assert [c.strip() for c in table.locator("th").all_inner_texts()][:5] == ["Field", "2023", "2024", "2025", "Change"]
    assert page.get_by_text("open", exact=True).count() == 1
    assert [t.strip() for t in page.get_by_role("tab").all_inner_texts()] == ["Values", "Runs"]
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), width


def test_the_company_switch_opens_the_ledger_of_the_pick(page):  # noqa: F811
    _serve(page)
    _open(page, "/#/argus/ledger")
    page.get_by_label("Switch company: name, ticker, LEI").fill("rwe")
    page.get_by_role("link", name="RWE", exact=True).click()
    page.wait_for_url("**/#/argus/ledger/rwe")
    page.get_by_role("heading", name="RWE", exact=True).wait_for()


@pytest.mark.parametrize("width", [390, 1440])
def test_a_long_indicator_question_leaves_the_years_in_view(page, width):  # noqa: F811
    long_q = "Does the company report an absolute greenhouse gas emission reduction target for the company, its subsidiaries and " * 2
    ledger = {**LEDGER, "rows": [{"field": "A_headline_1", "values": {"2023": 1, "2024": 2, "2025": 3}, "change": "+50 %", "last_run": "29 Nov"}]}
    page.route("**/api/argus/ledger/rwe", lambda route: route.fulfill(json=ledger))
    page.route("**/api/transition-plan/indicators", lambda route: route.fulfill(json=[{"identifier": "A_headline_1", "question": long_q}]))
    _open(page, "/#/argus/ledger/rwe", width, 900)
    page.get_by_text("Does the company report").wait_for()
    cell = page.get_by_role("cell", name="3", exact=True).bounding_box()
    wrap = page.locator(".argus-ledger-values .table-wrap").bounding_box()
    assert cell["x"] >= wrap["x"] and cell["x"] + cell["width"] <= wrap["x"] + wrap["width"] + 1, (cell, wrap)
