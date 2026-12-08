"""App-wide top bar, PR 2 (docs/superpowers/specs/2026-11-15-app-wide-top-bar-design.md) against the running app."""

import pytest

from tests.e2e.test_ui_polish_2 import URL, _open, _probe, _style, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

def _box(loc):
    return loc.bounding_box()


def _stub_pending_draft(pg):
    """Give StewardIQ's Drafting step one pending draft so its Engage and draft process is open and waiting."""
    pg.route(
        "**/api/stewardship/drafts",
        lambda route: route.fulfill(json={"drafts": [{"draft_id": "drf_e2e_wait", "status": "draft"}]}),
    )


def test_step_focus_visible(page):  # noqa: F811
    _stub_pending_draft(page)
    _open(page, "/#/stewardiq")
    step = page.locator("a.wsp-step").first  # workspace page slice 4: a step card is a link
    step.focus()
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Tab")
    assert _style(step, "outlineStyle") != "none"


def _runs_stub(pg, runs, pattern="**/api/runs"):
    def handle(route):
        resp = route.fetch()
        body = resp.json()
        real = body.get("runs", [])
        base = {**(real[0] if real else {"review_count": 0, "params": {}, "estimated_cost_usd": 0.0}), "company_count": 1, "completed_count": 0}
        body["runs"] = [{**base, "updated_at": "2026-11-16T00:00:00Z", "created_at": "2026-11-16T00:00:00Z", **r} for r in runs] + real
        route.fulfill(response=resp, json=body)

    pg.route(pattern, handle)


def test_ac28_running_status_is_run_blue(page):  # noqa: F811
    _runs_stub(page, [{"run_id": "e2e-run-blue", "run_type": "extraction", "status": "running"}], "**/api/runs*")
    _open(page, "/#/history")
    pill = page.locator("tr", has_text="e2e-run-blue").locator(".status-pill").first
    pill.wait_for()
    assert _style(pill, "color") == _probe(page, "--run")
    sq = pill.evaluate("e => { const s = getComputedStyle(e, '::before'); return [s.width, s.height, s.borderRadius]; }")
    assert sq == ["8px", "8px", "0px"], sq
    assert pill.inner_text().strip() == "running"


# app-layout-linear slice 4: the drawing is the shared head's (WorkspaceHead), 150 px wide left of the title; on phones the
# head stacks and it sits above the title.
HEAD_DRAWING = ".wk-head-drawing > svg.ws-drawing"
FIG = ".wk-head-drawing"
TITLE = ".wk-head h1"
PURPOSE = ".wk-head-purpose"


def test_ac30_drawing_left_of_title(page):  # noqa: F811
    _open(page, "/#/stewardiq")
    assert page.locator(".page svg.ws-drawing").count() == 1
    d, h1 = _box(page.locator(FIG)), _box(page.locator(TITLE))
    assert abs(d["width"] - 150) <= 1, d  # the head's drawing size
    assert d["x"] + d["width"] <= h1["x"] + 0.5, (d, h1)


def test_ac30b_drawing_shown_on_phone(page):  # noqa: F811
    _open(page, "/#/stewardiq", 390, 844)
    assert _style(page.locator(HEAD_DRAWING), "display") != "none"


def test_ac31_wait_accent(page):  # noqa: F811
    _stub_pending_draft(page)
    _open(page, "/#/stewardiq")
    assert page.locator(f"{HEAD_DRAWING} .ws-accent-wait").count() == 1


def test_drawing_now_accent(page):  # noqa: F811
    _runs_stub(page, [{"run_id": "e2e-cal-now", "run_type": "taxonomy_research", "status": "running"}])
    _open(page, "/#/rdLab")
    page.locator(f"{HEAD_DRAWING} .ws-accent-now").first.wait_for()
    assert page.locator(f"{HEAD_DRAWING} .ws-accent-now").count() == 1
    assert page.locator(f"{HEAD_DRAWING} .ws-accent-wait").count() == 0


def _overlap(a, b):
    return a["x"] < b["x"] + b["width"] - 0.5 and b["x"] < a["x"] + a["width"] - 0.5 and a["y"] < b["y"] + b["height"] - 0.5 and b["y"] < a["y"] + a["height"] - 0.5


@pytest.mark.parametrize("width", [1100, 1280, 1440])
def test_drawing_clears_intro(page, width):  # noqa: F811
    _open(page, "/#/stewardiq", width, 900)
    d, intro = _box(page.locator(FIG)), _box(page.locator(PURPOSE))
    assert d["x"] + d["width"] <= intro["x"] + 0.5, (intro, d)


@pytest.mark.parametrize("width", [900, 1024])
def test_drawing_clears_head_tablet(page, width):  # noqa: F811
    _open(page, "/#/stewardiq", width, 900)
    d = _box(page.locator(FIG))
    assert d and abs(d["width"] - 150) <= 1
    for sel in (TITLE, PURPOSE):
        assert not _overlap(_box(page.locator(sel)), d), sel
