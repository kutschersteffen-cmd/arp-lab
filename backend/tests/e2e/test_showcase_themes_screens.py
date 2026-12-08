"""Showcase fixes, R&D Lab screens (spec showcase-themes-fixes, PR 1), with the API stubbed by Playwright routing."""

import os

import pytest

from arp.config import Settings

URL = os.environ.get("ARP_E2E_URL")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]
LONG = "x" * 600  # 600 characters without a line break


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.set_default_timeout(10_000)
        yield page
        browser.close()


def manifest(status="completed", **kw):
    return {"run_id": "run_t", "run_type": "theme", "created_at": "2026-11-11T09:00:00Z", "updated_at": "2026-11-11T09:00:00Z",
            "status": status, "params": {}, "company_count": 5, "completed_count": 0, "failed_count": 0, "review_count": 0,
            "input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0, **kw}


def citation(**kw):
    return {"doc_id": "d1", "doc_type": "10-K", "quote": "Revenue rose", "grounded": True, "company_id": "c1",
            "source_filename": None, "source_url": None, "page": None, "sheet": None, "match_method": "exact", **kw}


def match(citations, rationale="Builds batteries."):
    return {"company_id": "c1", "name": "Acme", "ticker": None, "activity_id": "a1", "activity_name": "Batteries",
            "verdict": "include", "exposure_estimate": "significant", "confidence": 0.8, "revenue_exposure": None,
            "indirect_exposure": None, "flagged_for_review": False, "adjudicator_rationale": rationale, "citations": citations}


def theme_results(page, *citations, rationale="Builds batteries.", open_panel=True):
    page.route("**/api/runs/run_t", lambda r: r.fulfill(json=manifest()))
    page.route("**/api/themes/runs/run_t/results*", lambda r: r.fulfill(json={"results": [match(list(citations), rationale)]}))
    page.goto(f"{URL}/#/theme/run_t")
    page.get_by_role("cell", name="Acme").wait_for()
    if open_panel:  # a row opens the Company detail panel, on its Source tab (rd-lab-target-state D8)
        page.get_by_role("cell", name="Acme").click()


def test_web_citation_links_to_its_url(page):  # AC-40
    theme_results(page, citation(source_url="https://www.sec.gov/x.htm"))
    link = page.get_by_role("link", name="view source")
    assert (link.get_attribute("href"), link.get_attribute("target"), link.get_attribute("rel")) == (
        "https://www.sec.gov/x.htm", "_blank", "noopener noreferrer")


@pytest.mark.parametrize("url", [None, "javascript:alert(1)"])
def test_no_view_source_without_a_safe_source(page, url):  # AC-41, AC-113
    theme_results(page, citation(source_url=url))
    page.get_by_text('"Revenue rose"').wait_for()
    assert page.get_by_text("view source").count() == 0


def test_no_empty_source_panel(page):  # AC-42, AC-43; rd-lab-target-state AC-70: measured with no panel open
    theme_results(page, citation(), open_panel=False)
    assert page.get_by_text('Click "view source" on any citation').count() == 0
    table = page.locator(".split-review .table-wrap").bounding_box()["width"]
    column = page.locator(".split-review").bounding_box()["width"]
    assert table >= 0.9 * column
    page.get_by_role("cell", name="Acme").click()
    page.get_by_text('"Revenue rose"').wait_for()
    assert page.get_by_text('Click "view source" on any citation').count() == 0


def test_stored_file_still_opens_the_panel(page):  # AC-114
    theme_results(page, citation(source_filename="r.pdf"))
    page.get_by_role("button", name="view source").click()
    page.locator(".source-panel").wait_for()
    assert page.locator(".split-review .source-panel").count() == 1


# Sub-pixel text layout can make the content one pixel wider than the box (CI measured 395 against 394); an unwrapped 600
# characters would be thousands of pixels, so two pixels of tolerance keeps the check meaningful.
FIT = "el => ({ fits: el.scrollWidth <= el.clientWidth + 2, scroll: el.scrollWidth, client: el.clientWidth, box: el.getBoundingClientRect().width })"


def _fits(page):
    page.get_by_role("tab", name="Debate").click()
    paragraph = page.get_by_role("tabpanel").get_by_text("x" * 600)
    paragraph.wait_for()
    return paragraph.evaluate(FIT)


def test_long_rationale_wraps(page):  # AC-115; rd-lab-target-state AC-68: the adjudicator paragraph on the Debate tab
    theme_results(page, citation(), rationale=LONG)
    measured = _fits(page)
    assert measured["fits"], measured


def test_long_candidate_detail_wraps(page):  # theme-radar-screen AC-49 (was showcase-themes-fixes AC-44, the detail cell)
    candidate = {"theme_id": "e1", "theme_name": "Heat pumps", "description": "d", "first_detected_date": "2026-11-11",
                 "signal_velocity": 1.0, "breadth": 0.1, "persistence": 0, "novelty": 1.0, "corroborating_sources": [],
                 "candidate_sectors_companies": [], "rationale": LONG, "economic_rationale": "e", "confidence_score": 1.0,
                 "action_score": 0.0, "xbrl_corroboration": [], "materiality": 0.0, "contradiction": 0.0,
                 "contradiction_evidence": [], "company_exposure": [], "context_brief": None, "status": "candidate",
                 "cluster_id": "k", "run_id": "et1", "created_at": "2026-11-11T09:00:00Z"}
    history = [{"period": "2026-W45", "mention_count": 6, "share": 0.06, "burst": 3.9}]
    radar = {"periods": ["2026-W45"], "companies": [], "themes": [{
        "radar_id": "r2", "label": "Heat pumps", "flag": "rising", "burst": 3.9, "share": 0.06, "baseline_share": 0.04,
        "first_period": "2026-W45", "last_period": "2026-W45", "status": "candidate", "candidate": {"run_id": "et1", "theme_id": "e1"},
        "source_mix": {"news": 6}, "company_count": 5, "labels": [], "history": history}]}
    page.route("**/api/emerging-themes/radar", lambda r: r.fulfill(json=radar))
    page.route("**/api/emerging-themes/runs/et1/candidates", lambda r: r.fulfill(json={"candidates": [candidate]}))
    page.goto(f"{URL}/#/emergingThemes")
    page.locator("tr[data-radar-id=r2]").click()
    panel = page.get_by_role("complementary", name="Theme details")
    panel.get_by_text("Rationale:").wait_for()
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth")


class Polls:
    def __init__(self, page, answers):
        self.count, self.answers = 0, answers
        page.route("**/api/runs/run_t", self.handle)

    def handle(self, route):
        self.count += 1
        status, body = self.answers[min(self.count, len(self.answers)) - 1]
        route.fulfill(status=status, json=body)


def _running_card(page, answers):
    polls = Polls(page, answers)
    page.route("**/api/themes/runs/run_t/results*", lambda r: r.fulfill(json={"results": []}))
    page.goto(f"{URL}/#/theme/run_t")
    page.locator(".run-progress").wait_for()
    return polls


def test_vanished_run_stops_polling(page):  # AC-45, AC-46
    polls = _running_card(page, [(200, manifest("running")), (404, {"detail": "Run not found"})])
    page.get_by_text("This run no longer exists.").wait_for(timeout=12_000)
    assert page.locator(".run-progress").count() == 0
    assert page.get_by_text("0/5").count() == 0
    seen = polls.count
    page.wait_for_timeout(12_000)
    assert polls.count == seen


def test_other_poll_error_keeps_polling(page):  # AC-116
    polls = _running_card(page, [(200, manifest("running")), (500, {"detail": "boom"})])
    page.get_by_text("Could not refresh: ").wait_for(timeout=12_000)
    seen = polls.count
    page.wait_for_timeout(12_000)
    assert polls.count > seen


def test_cancel_gives_feedback(page):  # AC-47
    _running_card(page, [(200, manifest("running"))])
    page.route("**/api/runs/run_t/cancel", lambda r: r.fulfill(json=manifest("running", cancel_requested=True)))
    page.get_by_role("button", name="Cancel run").click()
    page.get_by_text("Cancelling… the run stops after the item in progress.").wait_for()
    assert page.get_by_role("button", name="Cancel run").is_disabled()
