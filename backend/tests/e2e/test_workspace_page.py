"""Workspace pages (app-layout-linear slice 4: R&D Lab, StewardIQ, Transition Intel, Data Hub) against the running app."""

import pytest

from tests.e2e.test_ui_polish_2 import URL, _open, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

WORKSPACES = {"stewardiq": "StewardIQ", "transitionIntel": "Transition Intel", "rdLab": "R&D Lab", "dataHub": "Data Hub"}
FAILED = {"run_id": "r_failed", "run_type": "theme", "status": "failed", "review_count": 0, "company_count": 0,
          "completed_count": 0, "failed_count": 0, "params": {}, "created_at": "2026-11-30T08:00:00Z", "updated_at": "2026-11-30T08:00:00Z"}


@pytest.mark.parametrize("ws", WORKSPACES)
def test_head_pills_and_bands(page, ws):  # noqa: F811  AC-46, AC-48, AC-50
    _open(page, f"/#/{ws}", 1440, 900)
    assert page.locator("h1").count() == 1 and page.locator("h1").inner_text().startswith(WORKSPACES[ws])
    pills = page.get_by_role("group", name=f"{page.locator('h1').inner_text()} at a glance").get_by_role("button")
    assert [p.get_attribute("aria-pressed") for p in pills.all()] == ["true", "false", "false", "false"]
    assert page.locator(".wsp-band").count() >= 1
    assert page.locator(".hub-step").count() == 0
    for href in page.locator("a.wsp-step").evaluate_all("els => els.map((e) => e.getAttribute('href'))"):
        assert href.startswith("#/"), href


def test_pressing_a_pill_changes_the_box(page):  # noqa: F811  AC-48
    _open(page, "/#/rdLab", 1440, 900)
    box = page.locator("section.wsp-box")
    assert box.get_by_role("heading").inner_text().startswith("Needs you")
    page.get_by_role("button", name="Runs this month").click()
    assert box.get_by_role("heading").inner_text().startswith("Runs this month")


def test_ask_opens_in_a_popover_and_escape_closes_it(page):  # noqa: F811  AC-47, AC-51
    _open(page, "/#/rdLab", 1440, 900)
    assert page.get_by_role("complementary", name="Ask ARP").count() == 0
    page.get_by_role("button", name="Ask about R&D Lab").click()
    panel = page.get_by_role("complementary", name="Ask ARP")
    panel.wait_for()
    field = panel.get_by_role("textbox").bounding_box()
    assert field["y"] + field["height"] <= 900, field
    page.keyboard.press("Escape")
    assert page.get_by_role("complementary", name="Ask ARP").count() == 0


def test_a_failed_run_can_be_resumed_from_activity(page):  # noqa: F811  AC-52
    page.route("**/api/runs", lambda route: route.fulfill(json={"runs": [FAILED]}))
    posted = []
    page.route("**/api/runs/r_failed/resume", lambda route: (posted.append(route.request.method), route.fulfill(json={})))
    _open(page, "/#/rdLab")
    page.get_by_role("button", name="Resume").click()
    page.wait_for_function("true")
    assert posted == ["POST"]


@pytest.mark.parametrize("ws", WORKSPACES)
def test_fits_a_phone(page, ws):  # noqa: F811  AC-86
    _open(page, f"/#/{ws}", 390, 844)
    page.locator(".wsp-band").first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
