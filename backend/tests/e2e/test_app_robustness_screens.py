"""Screen failures say so once (spec app-robustness, slice 2): Emerging Themes, Taxonomy Library, against the running
app with the API stubbed by Playwright routing."""

import json
import os

import pytest

from arp.config import Settings

URL = os.environ.get("ARP_E2E_URL")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

SCHEDULE = {"enabled": False, "interval_hours": 24, "universe_path": None, "last_run_id": None}
HISTORY = [{"period": f"2026-W{n}", "mention_count": c, "share": 0.1, "burst": 0.0} for n, c in zip(range(40, 46), [0, 4, 4, 4, 4, 6], strict=True)]
RADAR = {"periods": [h["period"] for h in HISTORY], "companies": [], "themes": [{
    "radar_id": "r2", "label": "Small modular reactors", "flag": "rising", "burst": 3.8918, "share": 0.06, "baseline_share": 0.04,
    "first_period": "2026-W41", "last_period": "2026-W45", "status": "candidate", "candidate": {"run_id": "et_1", "theme_id": "e2"},
    "source_mix": {"news": 6, "filings": 0, "regulators": 0, "research": 0, "jobs": 0}, "company_count": 5, "labels": [], "history": HISTORY}]}


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(10_000)
        yield page
        browser.close()


def fail(page, pattern):
    page.route(pattern, lambda r: r.fulfill(status=500, content_type="application/json", body=json.dumps({"detail": "boom"})))


def ok(page, pattern, body):
    page.route(pattern, lambda r: r.fulfill(content_type="application/json", body=json.dumps(body)))


def test_radar_failure_shows_one_line(page):  # theme-radar-screen AC-42 (replaces the "Recent scans" failure row)
    fail(page, "**/api/emerging-themes/radar")
    ok(page, "**/api/emerging-themes/schedule", SCHEDULE)
    page.goto(f"{URL}/#/emergingThemes")
    page.get_by_role("alert").filter(has_text="The radar could not be loaded: boom").wait_for()
    assert page.get_by_role("alert").count() == 1


def test_schedule_failure_shows_in_its_card(page):
    ok(page, "**/api/emerging-themes/radar", {"periods": [], "themes": [], "companies": []})
    fail(page, "**/api/emerging-themes/schedule")
    page.goto(f"{URL}/#/emergingThemes")
    page.get_by_role("alert").filter(has_text="The schedule could not be loaded: boom").wait_for()
    assert page.get_by_role("alert").count() == 1


def test_candidates_failure_shows_one_line(page):
    ok(page, "**/api/emerging-themes/radar", RADAR)
    ok(page, "**/api/emerging-themes/schedule", SCHEDULE)
    fail(page, "**/api/emerging-themes/runs/et_1/candidates*")
    page.goto(f"{URL}/#/emergingThemes")
    page.locator("tr[data-radar-id=r2]").click()
    page.get_by_role("alert").filter(has_text="Candidates could not be loaded: boom").wait_for()
    assert page.get_by_role("alert").count() == 1


def test_taxonomy_list_failure_is_shown(page):
    fail(page, "**/api/taxonomies")
    page.goto(f"{URL}/#/taxonomy")
    page.get_by_role("alert").filter(has_text="The taxonomy list could not be loaded: boom").wait_for()
