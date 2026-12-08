"""Browser flow tests against the running app (backend/scripts/e2e_stack.sh up).

Opt-in like the live Superset suite: they skip unless ARP_E2E_URL points at the frontend. The
holdout acceptance tests and the evaluator agent drive the same stack the same way.
"""

import os

import pytest
from playwright.sync_api import expect

from arp.config import Settings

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
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.console_errors = []
        page.on("console", lambda m: m.type == "error" and page.console_errors.append(m.text))
        yield page
        browser.close()


def test_opening_arp_lands_on_the_landing_page(page):
    # Night Desk release 5: no page in the address shows the landing page, not the app.
    page.goto(URL)
    page.wait_for_load_state("networkidle")

    assert page.get_by_role("heading", name="Company research and stewardship at scale.").is_visible()
    assert page.locator(".app-sidebar").count() == 0
    page.get_by_role("link", name="Open ARP →").click()
    # The app sets the tab title in an effect after it mounts, so wait for it rather than for the network.
    page.wait_for_function("document.title === 'Start · ARP'", timeout=10_000)
    # Every app page has the Linear sidebar (spec app-layout-linear).
    assert page.locator(".app-sidebar").count() == 1
    assert page.console_errors == []


def test_start_page_signs_in_and_loads_without_errors(page):
    page.goto(URL + "/#/home")
    page.wait_for_load_state("networkidle")

    assert page.title() == "Start · ARP"
    assert page.get_by_text("Signed in as dev (approver)").is_visible()  # /api/me answered; the account block sits at the bottom of the sidebar
    assert page.console_errors == []


# The user menu (and its focus return) is gone: the account block is part of the sidebar (spec app-layout-linear).


def test_start_top_bar_never_pushes_a_narrow_phone_sideways(page):
    # Spec 2026-11-15-start-page-simplified, AC-16a, at 360px: a Review Queue badge must not widen the page.
    page.set_viewport_size({"width": 360, "height": 800})
    page.goto(URL + "/#/home")
    page.wait_for_load_state("networkidle")
    assert page.evaluate("() => document.documentElement.scrollWidth") <= 360


def test_navigating_to_the_review_queue_loads_it_from_the_api(page):
    page.goto(URL + "/#/home")
    page.wait_for_load_state("networkidle")

    with page.expect_response(lambda r: "/api/review" in r.url) as resp:
        page.get_by_role("navigation", name="Main").get_by_role("link", name="Needs you").click()  # ui-trim-workspaces: renamed
    assert resp.value.ok

    page.wait_for_load_state("networkidle")
    # The sidebar's own review-items request can answer first; wait for the lazy page itself.
    expect(page.get_by_role("heading", name="Needs you")).to_be_visible()
    assert page.title() == "Needs you · ARP"
    assert page.console_errors == []


# App-wide top bar (spec 2026-11-15-app-wide-top-bar): the phone drawer is gone, so
# test_phone_drawer_takes_focus_on_a_screen_without_a_sidebar_link is retired.

ROUTES = ["/#/home", "/#/review", "/#/stewardiq", "/#/argus", "/#/history", "/#/library"]


def _open(page, path, width=1440, height=900):
    page.set_viewport_size({"width": width, "height": height})
    page.goto(URL + path)
    page.wait_for_load_state("networkidle")


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_every_route_has_one_navigation(page, width, height):
    # AC-1, AC-1b: one sidebar on wide screens, one phone bar with a menu button on a phone, never both.
    for path in ROUTES:
        _open(page, path, width, height)
        assert page.get_by_role("navigation", name="Main").count() == (1 if width > 640 else 0), path
        assert page.get_by_role("banner").count() == (0 if width > 640 else 1), path
        assert page.get_by_role("button", name="Open navigation").count() == (0 if width > 640 else 1), path
        assert page.locator(".app-topbar, .start-topbar").count() == 0, path


def test_sidebar_on_argus(page):
    # AC-11: the Argus screens are sidebar links; the old workspace row is gone.
    _open(page, "/#/argus")
    assert page.locator(".ws-row").count() == 0
    links = page.get_by_role("navigation", name="Main").get_by_role("link")
    got = {links.nth(i).inner_text().split("\n")[0].strip(): links.nth(i).get_attribute("href") for i in range(links.count())}
    assert [got[k] for k in ("Overview", "New extraction", "Monitor", "Review", "Inspector", "Research Desk", "Company ledger", "Ratings")] == [
        "#/argus", "#/argus/new", "#/argus/monitor", "#/argus/review", "#/argus/inspector", "#/argus/desk", "#/argus/ledger", "#/argus/ratings"]
    assert "Walkthrough" not in got
    assert page.get_by_role("link", name="Overview", exact=True).get_attribute("aria-current") == "page"


def test_no_row_on_review_detail(page):
    _open(page, "/#/review/extraction/x")
    assert page.locator(".ws-row").count() == 0


@pytest.mark.parametrize("width", [800, 1024])
def test_top_bar_fits_tablet_widths(page, width):
    for path in ["/#/stewardiq", "/#/history"]:
        _open(page, path, width, 900)
        assert page.evaluate("() => document.documentElement.scrollWidth") <= width, path


def test_phone_bar_is_one_row_at_360(page):
    # AC-16, with a long Needs you count (123 waiting): the phone bar stays 52 px, tap targets are 44 px, nothing scrolls sideways.
    page.route("**/api/waiting", _long_badge)
    _open(page, "/#/stewardiq", 360, 800)
    bar = page.locator("header.app-phonebar")
    assert bar.bounding_box()["height"] == 52
    assert page.get_by_role("button", name="Open navigation").bounding_box()["height"] >= 44
    page.get_by_role("button", name="Open navigation").click()
    assert page.get_by_role("dialog", name="Main").get_by_role("link", name="Needs you 123").count() == 1
    assert page.evaluate("() => document.documentElement.scrollWidth") <= 360


@pytest.mark.parametrize("path", ["/#/stewardiq", "/#/argus"])
def test_overview_has_no_crumb_or_screens(page, path):
    # AC-14: the workspace row replaces the breadcrumb and the Screens chips.
    _open(page, path)
    assert page.locator(".hub-crumb").count() == 0
    assert page.locator("nav.hub-screens").count() == 0
    assert page.get_by_text("Start ›").count() == 0



def _long_badge(route):
    route.fulfill(json={"review": 100, "decisions": 20, "ballots": 3, "total": 123})


@pytest.mark.parametrize("width", [761, 800, 900])
def test_compact_sidebar_never_overlaps_the_page(page, width):
    # Review fix of the top bar, now for the 64 px icon sidebar: it and the page never share pixels, nothing scrolls sideways.
    page.route("**/api/waiting", _long_badge)
    _open(page, "/#/stewardiq", width, 700)
    side, main = page.locator(".app-sidebar").bounding_box(), page.locator("main").bounding_box()
    assert side["width"] == 64 and side["x"] + side["width"] <= main["x"] + 1
    assert page.evaluate("() => document.documentElement.scrollWidth") <= width
