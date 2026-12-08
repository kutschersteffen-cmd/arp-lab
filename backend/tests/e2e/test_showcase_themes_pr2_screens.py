"""Showcase fixes, R&D Lab screens (spec showcase-themes-fixes, PR 2), with the API stubbed by Playwright routing."""

import pytest

from arp.config import Settings
from tests.e2e.test_showcase_themes_screens import URL, manifest, pytestmark  # noqa: F401 - pytestmark marks this module


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.set_default_timeout(10_000)
        yield page
        browser.close()

THEME_RESULTS = "**/api/themes/runs/{}/results*"


def _card(page, **kw):
    page.route("**/api/runs/run_t", lambda r: r.fulfill(json=manifest(**kw)))
    page.route(THEME_RESULTS.format("run_t"), lambda r: r.fulfill(json={"results": []}))
    page.goto(f"{URL}/#/theme/run_t")
    page.locator(".run-progress").wait_for()


def test_emerging_scan_counts_mentions(page):  # AC-50
    _card(page, run_type="emerging_themes", company_count=618, completed_count=618, input_tokens=5)
    page.get_by_text("618/618 mentions").wait_for()
    assert page.get_by_role("progressbar").get_attribute("aria-valuetext") == "618 of 618 mentions, 0 failed"


def test_theme_run_counts_companies(page):  # AC-98
    _card(page, completed_count=2, input_tokens=5)
    page.get_by_text("2/5 companies").wait_for()


def test_no_model_calls_instead_of_zero_cost(page):  # AC-81
    _card(page)
    page.get_by_text("No new model calls (answers reused or nothing to read)").wait_for()
    assert page.get_by_text("$0.00").count() == 0


class Counter:
    def __init__(self, page, pattern, answer):
        self.count, self.answer = 0, answer
        page.route(pattern, self.handle)

    def handle(self, route):
        self.count += 1
        route.fulfill(json=self.answer(self.count))


def test_schedule_refuses_zero_and_says_saved(page):  # AC-58, AC-59
    schedule = {"enabled": False, "interval_hours": 168, "universe_path": None, "last_run_id": None, "next_run_at": None,
                "calendar_dates": [], "calendar_rule": None, "last_calendar_fire": None}
    puts = []

    def handle(route):
        if route.request.method == "PUT":
            puts.append(route.request.post_data_json)
            return route.fulfill(json=route.request.post_data_json)
        route.fulfill(json=schedule)

    page.route("**/api/emerging-themes/schedule", handle)
    page.goto(f"{URL}/#/emergingThemes")
    interval = page.get_by_label("Interval (hours)")
    interval.fill("0")
    page.get_by_role("button", name="Save schedule").click()
    page.get_by_text("Enter an interval of at least 1 hour.").wait_for()
    assert puts == []
    interval.fill("24")
    page.get_by_role("button", name="Save schedule").click()
    page.get_by_text("Schedule saved.").wait_for()
    assert puts[0]["interval_hours"] == 24


def test_dossier_step_4_links_to_the_review(page):  # AC-61
    page.route("**/api/dossiers/d1", lambda r: r.fulfill(json={
        "dossier_id": "d1", "name": "Grid", "origin": "topic", "status": "active", "taxonomy_id": "t", "context_brief": None,
        "steps": [{"number": 4, "title": "Find companies", "state": "waiting", "detail": "1 to review", "href": "#/review/theme/r1"}]}))
    page.goto(f"{URL}/#/themes/d1")
    link = page.get_by_role("link", name="Review the open items")
    assert link.get_attribute("href") == "#/review/theme/r1"


SHELVED = {"dossier_id": "d1", "name": "Grid", "origin": "topic", "taxonomy_id": None, "context_brief": None, "steps": [],
           "status": "shelved", "shelved_by": "ana", "shelved_at": "2026-11-11T09:00:00Z", "shelve_reason": "parked"}
ACTIVE = dict(SHELVED, status="active", shelved_by=None, shelved_at=None, shelve_reason=None)
FOCUSED_TEXT = "document.activeElement.textContent"


def _stateful_dossier(page, fail_patch=False):
    state = {"d": SHELVED}

    def handle(route):
        if route.request.method == "PATCH":
            if fail_patch:
                return route.fulfill(status=500, json={"detail": "store down"})
            state["d"] = ACTIVE if route.request.post_data_json["status"] == "active" else SHELVED
        route.fulfill(json=state["d"])

    page.route("**/api/dossiers/d1", handle)
    page.goto(f"{URL}/#/themes/d1")


def test_shelve_cycle_keeps_keyboard_focus(page):  # AC-89 (UI review rounds 1-2: focus never drops to <body>)
    _stateful_dossier(page)
    for _ in range(2):  # the second cycle is the one that used to lose focus
        page.get_by_role("button", name="Un-shelve").focus()
        page.keyboard.press("Enter")
        page.get_by_text("Dossier is active again.").wait_for()
        assert page.evaluate(FOCUSED_TEXT) == "Dossier is active again."
        assert page.get_by_role("status").filter(has=page.get_by_role("button")).count() == 0
        page.keyboard.press("Tab")
        page.get_by_label("Reason").focus()
        page.keyboard.type("parked again")
        page.keyboard.press("Enter")  # submits the Shelve form
        page.get_by_role("button", name="Un-shelve").wait_for()
        assert page.evaluate(FOCUSED_TEXT).startswith("Shelved by ana")


def test_failed_unshelve_keeps_keyboard_focus(page):  # AC-89 (UI review round 2)
    _stateful_dossier(page, fail_patch=True)
    button = page.get_by_role("button", name="Un-shelve")
    button.focus()
    page.keyboard.press("Enter")
    page.get_by_role("alert").filter(has_text="store down").wait_for()
    assert page.evaluate("document.activeElement.textContent") == "Un-shelve"


def _plan(status, calls):
    return {"id": "p1", "brief": "b", "script": "s", "status": status, "approved_by": "a", "approved_at": None, "error": None,
            "version": 1, "previous_scripts": [], "calls": calls,
            "dry_run": [{"seq": c["seq"], "kind": c["kind"], "params": {}, "depends_on": None} for c in calls]}


def test_plan_step_waiting_links_to_review(page):  # AC-62, AC-64, AC-128
    calls = [{"seq": 1, "kind": "extraction", "params": {}, "status": "awaiting_review", "run_id": "r_1", "result_ref": None},
             {"seq": 2, "kind": "report_render", "params": {}, "status": "awaiting_review", "run_id": None, "result_ref": "report:7"},
             {"seq": 3, "kind": "xbrl_facts", "params": {}, "status": "awaiting_review", "run_id": "x", "result_ref": None}]
    plan = _plan("awaiting_review", calls)
    page.route("**/api/plans", lambda r: r.fulfill(json=[plan]))
    page.route("**/api/plans/p1", lambda r: r.fulfill(json=plan))
    page.goto(f"{URL}/#/plans/p1")
    links = page.locator("main").get_by_role("link", name="Review", exact=True)  # not the sidebar's Review row
    links.first.wait_for()
    assert [links.nth(i).get_attribute("href") for i in range(links.count())] == ["#/review/extraction/r_1", "#/reporting"]


def test_plans_list_follows_the_open_plan(page):  # AC-90
    calls = [{"seq": 1, "kind": "extraction", "params": {}, "status": "running", "run_id": "r", "result_ref": None}]
    detail = Counter(page, "**/api/plans/p1", lambda n: _plan("running" if n < 2 else "failed", calls))
    page.route("**/api/plans", lambda r: r.fulfill(json=[_plan("running" if detail.count < 2 else "failed", calls)]))
    page.goto(f"{URL}/#/plans/p1")
    row = page.locator("li").filter(has=page.get_by_role("button", name="b", exact=True))
    row.get_by_text("running").wait_for()
    row.get_by_text("failed").wait_for(timeout=8_000)


TAXONOMY = {"taxonomy_id": "tax1", "name": "Grid", "version": 1, "status": "ratified", "derivation_method": "manual",
            "theme": {"name": "Grid", "description": "d", "activities": []}, "created_at": "2026-11-11T09:00:00Z",
            "source_notes": "", "ratified_by": "a", "ratified_at": "2026-11-11T09:00:00Z"}


def _outputs(route):
    kind = route.request.url.split("kind=")[-1]
    item = {"kind": kind, "version": 1, "as_of": None, "status": "ratified", "by": None, "used_by": []}
    if kind == "taxonomy":
        return route.fulfill(json={"outputs": [dict(item, id="tax1", name="Grid")]})
    route.fulfill(json={"outputs": [dict(item, id="runs/_universes/eu.json", name="eu listed", count=2)]})


def test_start_names_the_run_and_results_load_when_it_finishes(page):  # AC-78, AC-79
    acme = {"company_id": "c1", "name": "Acme", "ticker": None, "activity_id": "a1", "activity_name": "Batteries",
            "verdict": "include", "exposure_estimate": "significant", "confidence": 0.8, "revenue_exposure": None,
            "indirect_exposure": None, "flagged_for_review": False, "adjudicator_rationale": "r", "citations": []}
    page.route("**/api/taxonomies", lambda r: r.fulfill(json={"taxonomies": [TAXONOMY]}))
    page.route("**/api/taxonomies/tax1/versions", lambda r: r.fulfill(json={"versions": [TAXONOMY]}))
    page.route("**/api/taxonomies/tax1/versions/1/schema*", lambda r: r.fulfill(json={"release_flag": True}))
    page.route("**/api/outputs?kind=*", _outputs)
    page.route("**/api/themes/runs", lambda r: r.fulfill(json={"run_id": "run_9", "company_count": 2}))
    Counter(page, "**/api/runs/run_9", lambda n: manifest("running" if n < 2 else "completed", run_id="run_9"))
    page.route(THEME_RESULTS.format("run_9"), lambda r: r.fulfill(json={"results": [acme]}))
    page.goto(f"{URL}/#/theme")
    page.get_by_role("button", name="Load", exact=True).click()
    page.get_by_label("Or pick a saved universe").select_option("runs/_universes/eu.json")
    page.get_by_role("button", name="Run screen against 2 companies").click()
    page.wait_for_function("() => location.hash === '#/theme/run_9'")
    assert page.get_by_label("Or pick a saved universe").input_value() == "runs/_universes/eu.json"
    page.get_by_role("cell", name="Acme").wait_for(timeout=10_000)
    page.get_by_role("button", name="Save 1 company as a universe").wait_for()  # AC-80


def test_one_company_saved(page):  # AC-80, AC-126
    one = {"company_id": "c1", "name": "Acme", "ticker": None, "activity_id": "a1", "activity_name": "Batteries",
           "verdict": "include", "exposure_estimate": "significant", "confidence": 0.8, "revenue_exposure": None,
           "indirect_exposure": None, "flagged_for_review": False, "adjudicator_rationale": "r", "citations": []}
    page.route("**/api/runs/run_t", lambda r: r.fulfill(json=manifest()))
    page.route(THEME_RESULTS.format("run_t"), lambda r: r.fulfill(json={"results": [one]}))
    page.route("**/api/universe/from-companies", lambda r: r.fulfill(json={"path": "x.json", "company_count": 1, "sample": []}))
    page.goto(f"{URL}/#/theme/run_t")
    page.get_by_role("button", name="Save 1 company as a universe").click()
    page.get_by_text("Saved 1 company as a universe.").wait_for()


def test_compare_lists_a_taxonomy_created_meanwhile(page):  # AC-83
    other = dict(TAXONOMY, taxonomy_id="tax2", name="Hydrogen later")
    Counter(page, "**/api/taxonomies", lambda n: {"taxonomies": [TAXONOMY] if n == 1 else [TAXONOMY, other]})
    page.goto(f"{URL}/#/taxonomy")
    page.get_by_role("button", name="Compare & merge").click()
    page.wait_for_function("() => [...document.querySelectorAll('option')].some(o => o.textContent.includes('Hydrogen later'))")


def test_writing_note_clears_the_action_error(page):  # AC-86
    def view(note):
        return {"dossier_id": "d1", "approved_round": None, "rounds": [{
            "round": 1, "taxonomy_version": 1, "plan_status": "approved", "proposal_run_id": None, "plan_approved_by": "a",
            "plan_approved_at": None, "sources": [], "note": note, "note_run_id": None, "search_unreachable": False}]}

    writing = {"status": "writing", "version": 1, "sections": {}, "dropped_items": 0}
    research = Counter(page, "**/api/dossiers/d1/research", lambda n: view(None if n == 1 else writing))
    page.route("**/api/dossiers/d1/research/note", lambda r: r.fulfill(status=504, json={"detail": "Gateway timeout"}))
    page.route("**/api/dossiers/d1", lambda r: r.fulfill(json={"dossier_id": "d1", "name": "Grid", "steps": []}))
    page.goto(f"{URL}/#/themes/d1/research")
    page.get_by_role("button", name="Write note").click()
    page.get_by_text("Writing the note…").wait_for()
    assert research.count >= 2
    assert page.get_by_text("Gateway timeout").count() == 0
