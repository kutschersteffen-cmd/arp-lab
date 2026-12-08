"""R&D Lab Overview cards (spec theme-radar-screen, slice 3) against the running app, the radar API stubbed by Playwright routing."""

import os

import pytest

from arp.config import Settings
from tests.e2e.test_theme_radar_screens import RADAR

URL = os.environ.get("ARP_E2E_URL")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(10_000)
        page.on("pageerror", lambda e: pytest.fail(f"page error: {e}"))
        yield page
        browser.close()


def test_overview_shows_the_momentum_map_and_the_top_themes(page):  # AC-81, AC-82, AC-83
    page.route("**/api/emerging-themes/radar", lambda r: r.fulfill(json=RADAR))
    page.goto(f"{URL}/#/rdLab")
    page.get_by_role("heading", name="What is gaining momentum").wait_for()
    page.wait_for_function("document.querySelectorAll(\"svg[aria-label='Theme Radar chart'] circle[data-radar-id]\").length === 5")  # the circles render after the heading; an immediate count() raced them
    assert page.locator("svg[aria-label='Theme Radar chart'] circle[data-radar-id]").count() == 5
    rows = page.get_by_role("list", name="Top 5 themes").get_by_role("listitem")
    assert rows.count() == 5
    assert rows.first.inner_text().split() == ["1", "Sodium-ion", "batteries", "20", "·", "73.6"]
    assert page.get_by_role("table", name="Companies by action strength").count() == 0
    page.get_by_role("link", name="Open Theme Radar").wait_for()
    page.locator("circle[data-radar-id=r2]").dispatch_event("click")
    page.wait_for_function("location.hash === '#/emergingThemes/r2'")


def test_overview_radar_failure_leaves_the_rest(page):  # AC-84
    page.route("**/api/emerging-themes/radar", lambda r: r.fulfill(status=500, json={"detail": "boom"}))
    page.goto(f"{URL}/#/rdLab")
    page.get_by_role("alert").filter(has_text="The radar could not be loaded: boom").wait_for()
    assert page.get_by_role("heading", name="R&D Lab", level=1).count() == 1
    assert page.get_by_text("Build a thematic universe").count() >= 1


def test_other_workspaces_do_not_load_the_radar(page):  # AC-86
    asked = []
    page.on("request", lambda r: asked.append(r.url) if "/api/emerging-themes/radar" in r.url else None)
    page.goto(f"{URL}/#/stewardiq")
    page.wait_for_load_state("networkidle")
    assert asked == []


@pytest.mark.parametrize("width", [1440, 390])
def test_overview_fits_the_width(page, width):  # AC-88
    page.set_viewport_size({"width": width, "height": 900})
    page.route("**/api/emerging-themes/radar", lambda r: r.fulfill(json=RADAR))
    page.goto(f"{URL}/#/rdLab")
    page.get_by_role("list", name="Top 5 themes").wait_for()
    assert page.evaluate("document.scrollingElement.scrollWidth") <= width
