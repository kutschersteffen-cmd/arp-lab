"""Theme Radar screen (spec theme-radar-screen, slice 2) against the running app, the radar API stubbed by Playwright routing."""

import os

import pytest

from arp.config import Settings

URL = os.environ.get("ARP_E2E_URL")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]
PERIODS = [f"2026-W{n}" for n in range(40, 46)]


def theme(radar_id, label, flag, counts, burst=0.0, status="none", candidate=None, companies=4):
    history = [{"period": p, "mention_count": c, "share": c / 100, "burst": 0.0} for p, c in zip(PERIODS, counts, strict=True)]
    history[-1]["burst"] = burst
    return {"radar_id": radar_id, "label": label, "flag": flag, "burst": burst, "share": counts[-1] / 100, "baseline_share": 0.04,
            "first_period": PERIODS[0], "last_period": PERIODS[-1], "status": status, "candidate": candidate,
            "source_mix": {"news": counts[-1], "filings": 0, "regulators": 0, "research": 0, "jobs": 0}, "company_count": companies,
            "labels": ["cell plant"], "history": history}


RADAR = {"periods": PERIODS, "companies": [], "themes": [
    theme("r1", "Sodium-ion batteries", "accelerating", [5, 5, 5, 5, 6, 20], 73.6, companies=9),
    theme("r2", "Small modular reactors", "rising", [0, 4, 4, 4, 4, 6], 3.9, "candidate", {"run_id": "et1", "theme_id": "e2"}, 5),
    theme("r3", "Solid-state transformers", "new", [0, 0, 0, 0, 0, 5], 9.0, companies=3),
    theme("r4", "Industrial heat pumps", "steady", [10] * 6, 0.0, "promoted", {"run_id": "et0", "theme_id": "e4"}, 6),
    theme("r5", "Green ammonia shipping", "cooling", [12, 12, 12, 12, 12, 6], 0.0, "rejected", {"run_id": "et0", "theme_id": "e5"}),
]}
CANDIDATE = {"theme_id": "e2", "theme_name": "Small modular reactors", "description": "d", "first_detected_date": "2026-11-11",
             "signal_velocity": 1.0, "breadth": 0.1, "persistence": 0, "novelty": 1.0, "corroborating_sources": [],
             "candidate_sectors_companies": [], "rationale": "x" * 600, "economic_rationale": "e", "confidence_score": 1.0,
             "action_score": 0.0, "xbrl_corroboration": [], "materiality": 0.0, "contradiction": 0.0, "contradiction_evidence": [],
             "company_exposure": [], "context_brief": None, "status": "candidate", "cluster_id": "k2", "run_id": "et1",
             "created_at": "2026-11-11T09:00:00Z"}


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(10_000)
        page.on("pageerror", lambda e: pytest.fail(f"page error: {e}"))
        page.route("**/api/emerging-themes/radar", lambda r: r.fulfill(json=RADAR))
        page.route("**/api/emerging-themes/runs/et1/candidates", lambda r: r.fulfill(json={"candidates": [CANDIDATE]}))
        yield page
        browser.close()


def test_radar_lists_filters_and_opens_a_panel(page):  # AC-30, AC-33, AC-38
    page.goto(f"{URL}/#/emergingThemes")
    page.get_by_role("heading", name="Theme Radar").wait_for()
    assert page.locator("table[aria-label='Themes on the radar'] tr[data-radar-id]").evaluate_all("rows => rows.map(r => r.dataset.radarId)") == ["r1", "r2", "r3", "r4", "r5"]
    page.locator("[data-flag=rising]").click()
    assert page.locator("circle[data-radar-id]").count() == 1
    page.locator("[data-flag=rising]").click()
    page.locator("tr[data-radar-id=r1]").click()
    panel = page.get_by_role("complementary", name="Theme details")
    panel.get_by_text("Accelerating · burst 73.6 · share 20.0% vs 4.0% baseline").wait_for()
    assert panel.get_by_role("table", name="Scan history").locator("tbody tr").count() == 6


@pytest.mark.parametrize("size", [(1440, 900), (390, 844)])
def test_radar_and_panel_fit_the_screen(page, size):  # AC-47, AC-49
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto(f"{URL}/#/emergingThemes")
    page.locator("tr[data-radar-id=r2]").click()
    panel = page.get_by_role("complementary", name="Theme details")
    panel.get_by_text("Rationale:").wait_for()
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth")
    assert page.evaluate("document.scrollingElement.scrollWidth") <= size[0]
