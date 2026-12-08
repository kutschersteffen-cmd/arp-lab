"""UI polish 1 (docs/superpowers/specs/2026-11-15-ui-polish-1-design.md) against the running app."""

import os

import pytest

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
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(10_000)
        yield page
        browser.close()


def _open(page, path, width=1440, height=900):
    page.set_viewport_size({"width": width, "height": height})
    page.goto(URL + path)
    page.wait_for_load_state("networkidle")


def _account(page):
    """The account block at the bottom of the sidebar (the user menu of the top bar is gone)."""
    return page.get_by_role("navigation", name="Main").locator(".app-account")


# --- F1: the signed-in name is the reviewer ---


def test_ac1_menu_shows_signed_in_only(page):
    _open(page, "/#/history")
    account = _account(page)
    assert account.get_by_text("Signed in as dev (approver)").is_visible()
    assert account.locator(".theme-switch").count() == 0
    assert account.get_by_label("Reviewing as").count() == 0


def test_ac1b_reviewer_follows_me(page):
    page.add_init_script("localStorage.setItem('arp.reviewer', 'Ana')")
    _open(page, "/#/history")
    page.wait_for_function("() => localStorage.getItem('arp.reviewer') === 'dev'", timeout=5_000)


def test_ac1c_signed_out_keeps_field(page):
    page.route("**/api/me", lambda r: r.fulfill(status=401, json={"detail": "Not signed in"}))
    _open(page, "/#/history")
    assert _account(page).get_by_label("Reviewing as").count() == 1


def test_reviewer_field_returns_after_sign_out(page):
    _open(page, "/#/history")
    page.wait_for_function("() => localStorage.getItem('arp.reviewer') === 'dev'", timeout=5_000)
    page.route("**/api/me", lambda r: r.fulfill(status=401, json={"detail": "Not signed in"}))
    page.reload()
    page.wait_for_load_state("networkidle")
    assert _account(page).get_by_label("Reviewing as").input_value() == "dev"


# --- F3, F4, F8, F9: the shell ---


# AC-3/AC-3b (the workspace row lines up with the content) are retired: the row is the sidebar now (spec app-layout-linear).


def test_ac4_closed_menus_not_tabbable(page):
    # The closed phone drawer must not take focus.
    _open(page, "/#/stewardiq", 390, 844)
    page.get_by_role("button", name="Open navigation").focus()
    for _ in range(12):
        page.keyboard.press("Tab")
        assert not page.evaluate("() => !!document.activeElement.closest('.app-sidebar')")


def test_ac8_badge_padding(page):
    from tests.e2e.test_app_smoke import _long_badge

    page.route("**/api/waiting", _long_badge)
    _open(page, "/#/stewardiq")
    badge = page.locator(".app-sidebar .app-count").first
    assert badge.inner_text() == "123"
    assert badge.bounding_box()["height"] <= 24


# --- F2, F5, F7, F10, F11: workspace and Argus pages ---


def test_ac2_argus_head_has_no_duplicate_links(page):
    _open(page, "/#/argus")
    head = page.locator(".wk-head")
    assert head.get_by_role("link", name="Walkthrough").count() == 0
    assert head.get_by_role("link", name="XBRL Facts").count() == 0
    assert head.get_by_role("link", name="New extraction run →").count() == 1
    nav = page.get_by_role("navigation", name="Main")
    assert nav.get_by_role("link", name="XBRL Facts").count() == 0
    # The Walkthrough left the navigation (spec app-layout-linear), and the Overview has no "How it works" link.
    assert nav.get_by_role("link", name="Walkthrough").count() == 0


def test_ac10_captions_and_passes_on(page):
    _open(page, "/#/home")
    import re
    for cap in page.locator(".home-cards .home-card-meta").all_inner_texts():  # app-layout-linear slice 2: the card's mono line
        assert re.fullmatch(r"\d+ process(es)?( · \d+ need you)?", cap.strip(), re.I), cap


# ui-trim-workspaces removed the Library hub; rd-lab-target-state removed the Themes hub: Run history is the only hub.
@pytest.mark.parametrize("path,title", [("/#/history", "Run History")])
def test_ac6_hub_title_shows_and_links_are_tabs(page, path, title):
    _open(page, path)
    h1 = page.locator("main h1").first
    assert h1.inner_text() == title
    box = h1.bounding_box()
    assert box and box["width"] > 1 and box["height"] > 1, "the page's h1 is visible"
    sizes = page.locator(".hub-nav .nav-tab").evaluate_all("els => els.map(e => getComputedStyle(e).fontSize)")
    assert sizes and set(sizes) == {"14px"}, sizes
