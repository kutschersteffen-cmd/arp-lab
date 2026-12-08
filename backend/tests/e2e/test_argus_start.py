"""Argus Overview (#/argus) against the running app; the second test stubs the run list and review items."""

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
        page.console_errors = []
        page.on("console", lambda m: m.type == "error" and page.console_errors.append(m.text))
        yield page
        browser.close()


def test_argus_overview_shows_head_pills_and_chat(page):
    page.goto(URL + "/#/argus")
    page.get_by_role("heading", level=1, name="Argus").wait_for()
    assert page.get_by_role("link", name="New extraction run →").get_attribute("href") == "#/argus/new"
    assert page.get_by_role("link", name="Open Research Desk").get_attribute("href") == "#/argus/desk"
    pills = page.get_by_role("group", name="Show").get_by_role("button")
    assert [p.inner_text().rsplit(None, 1)[0] for p in pills.all()] == ["All runs", "Running", "Needs you", "Drafts", "Planned", "Completed"]
    assert pills.first.get_attribute("aria-pressed") == "true"
    assert page.get_by_label("Ask about Argus").count() == 1
    assert [li.inner_text().split("\n")[0] for li in page.get_by_role("list", name="How Argus works").get_by_role("listitem").all()] == ["01 · Plan", "02 · Cite", "03 · Approve"]
    assert page.console_errors == []


def _row(run_id, status, review_count=0, done=0):
    return {"run_id": run_id, "batch_id": None, "batch_index": None, "status": status, "created_at": "2026-10-01T10:00:00Z",
            "schema_name": "Green capex", "company_count": 4, "completed_count": done, "failed_count": 0, "review_count": review_count}


def test_runs_group_by_status_and_filter(page):
    rows = [_row("r-run", "running", done=2), _row("r-rev", "review", review_count=3, done=4), _row("r-int", "interrupted", done=1), _row("r-done", "completed", done=4)]
    page.route("**/api/argus/runs*", lambda route: route.fulfill(json={"runs": rows, "next_cursor": None}))
    page.route("**/api/argus/flows", lambda route: route.fulfill(json={"flows": []}))
    page.route("**/api/argus/schedules", lambda route: route.fulfill(json=[]))
    page.goto(URL + "/#/argus")
    box = page.get_by_role("region", name="Runs")
    box.get_by_text("r-done").wait_for()

    def titles(name):
        return [li.locator(".ov-id").inner_text() for li in box.get_by_role("region", name=name).get_by_role("listitem").all()]

    assert titles("Running") == ["r-run"] and titles("Needs you") == ["r-rev", "r-int"] and titles("Completed") == ["r-done"]
    assert box.get_by_role("link", name="3 to review").get_attribute("href") == "#/argus/review/r-rev"
    assert box.get_by_role("button", name="Resume").count() == 1
    assert "50%" in box.get_by_text("r-run").locator("xpath=..").inner_text()
    page.get_by_role("button", name="Completed").click()
    assert titles("Completed") == ["r-done"] and box.get_by_role("region", name="Running").count() == 0
    page.get_by_role("button", name="All runs").click()
    page.get_by_label("Filter runs").fill("r-int")
    assert box.locator(".ov-id").all_inner_texts() == ["r-int"]
    assert page.console_errors == []
