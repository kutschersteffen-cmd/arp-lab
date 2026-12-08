"""R&D Lab target state, slice 1 (spec rd-lab-target-state): the row, the Ask ARP panels and the shared page head."""

import pytest
from playwright.sync_api import expect

from tests.e2e.test_ui_polish_2 import URL, _open, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

PANEL_PAGES = [
    ("/#/taxonomy", "Ask about Taxonomies", ["Which taxonomies still need ratifying?", "Which theme uses which taxonomy?"]),
    ("/#/valueChain", "Ask about Value Chain Explorer", ["What does an electrolyser need upstream?", "Which inputs come mostly from outside the EU?"]),
    ("/#/designStrategy", "Ask about Build a thematic universe", ["Which step is waiting on me?", "Which themes have a universe?"]),
]
HEAD_PAGES = ["/#/emergingThemes", "/#/taxonomy", "/#/designStrategy", "/#/valueChain"]
SIDEBAR = "Main"  # the Linear sidebar replaced the workspace row and its More menu (spec app-layout-linear)


def test_row_and_more(page):  # noqa: F811  AC-1, AC-2: every R&D Lab screen is a sidebar link, in order
    _open(page, "/#/rdLab")
    got = page.get_by_role("navigation", name=SIDEBAR).get_by_role("link").all_inner_texts()
    screens = ["Overview", "Theme Radar", "Taxonomies", "Theme Builder", "Themes", "Build a thematic universe", "Research Desk", "Value Chain Explorer"]
    assert [t for t in got if t in screens] == screens


def test_current_screen_marks(page):  # noqa: F811  AC-4, AC-5, AC-6
    _open(page, "/#/emergingThemes")
    nav = page.get_by_role("navigation", name=SIDEBAR)
    assert nav.locator("a[aria-current=page]").all_inner_texts() == ["Theme Radar"]
    assert page.locator("main h1").first.inner_text() == "Theme Radar"
    _open(page, "/#/themes")
    expect(page.locator("main h1").first).to_have_text("Theme dossiers")  # a hash-only goto does not reload: wait for the new page
    assert nav.locator("a[aria-current=page]").all_inner_texts() == ["Themes"]
    for path in ("/#/themes", "/#/emergingThemes"):
        _open(page, path)
        assert page.get_by_role("navigation", name="Themes", exact=True).count() == 0


@pytest.mark.parametrize("path,label,suggestions", PANEL_PAGES)
def test_ask_panel(page, path, label, suggestions):  # noqa: F811  AC-9 to AC-12
    _open(page, path)
    panel = page.get_by_role("complementary", name="Ask ARP")
    assert panel.count() == 1
    assert panel.get_by_label(label).count() == 1
    assert panel.evaluate("e => getComputedStyle(e).position") == "sticky"
    expect(panel.locator("li button")).to_have_text(suggestions)  # the suggestions appear once /api/me has answered
    assert panel.get_by_label(label).bounding_box()["y"] + 38 <= 900  # the question box is on the first screen


def test_taxonomy_panel_on_every_sub_tab(page):  # noqa: F811  AC-82
    _open(page, "/#/taxonomy")
    for name in ["Library", "New taxonomy", "Compare & merge", "Universe builder", "ETF holdings overlap"]:
        page.get_by_role("button", name=name).click()
        assert page.get_by_role("complementary", name="Ask ARP").count() == 1, name


@pytest.mark.parametrize("path", ["/#/taxonomy/authority/new", "/#/valueChain/portfolio"])
def test_no_panel_on_sub_views(page, path):  # noqa: F811  AC-13
    _open(page, path)
    assert page.get_by_role("complementary", name="Ask ARP").count() == 0


def test_overview_and_argus_keep_their_panels(page):  # noqa: F811  AC-8, AC-16
    _open(page, "/#/rdLab")  # app-layout-linear slice 4: the ask box is a popover that the head's button opens
    assert page.get_by_role("complementary", name="Ask ARP").count() == 0
    page.get_by_role("button", name="Ask about R&D Lab").click()
    assert page.get_by_role("complementary", name="Ask ARP").count() == 1
    assert page.get_by_label("Ask about R&D Lab").bounding_box()["y"] + 38 <= 900
    _open(page, "/#/argus")
    panel = page.get_by_role("complementary", name="Ask ARP")
    expect(panel.get_by_label("Ask about Argus")).to_have_count(1)
    assert panel.count() == 1 and panel.get_by_label("Ask about Argus").count() == 1
    expect(panel.locator("li button")).to_have_text(  # Argus Start enables asking once /api/me has answered
        ["Which extracted values are blocked by a data check?", "Which Argus runs failed?", "Which outputs have not been used yet?"])


@pytest.mark.parametrize("path", ["/#/rdLab", "/#/taxonomy", "/#/valueChain", "/#/designStrategy", "/#/emergingThemes"])
def test_phone_fits(page, path):  # noqa: F811  AC-15, AC-67
    _open(page, path, 390, 900)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    if path != "/#/rdLab":
        box = page.locator("[data-workspace-drawing=rdLab]").bounding_box()
        h1 = page.locator("main h1").first.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 390 and h1["x"] >= 0 and h1["x"] + h1["width"] <= 390


@pytest.mark.parametrize("path", HEAD_PAGES + ["/#/emergingThemes/r1"])
def test_head_has_the_drawing_left_of_the_title(page, path):  # noqa: F811  AC-65
    _open(page, path)
    drawings = page.locator("[data-workspace-drawing=rdLab]")
    assert drawings.count() == 1
    box, h1 = drawings.bounding_box(), page.locator("main h1").first.bounding_box()
    assert box["height"] >= 40 and box["x"] + box["width"] <= h1["x"], (box, h1)
    assert abs(box["y"] - h1["y"]) < 40  # level with the title, not above it


@pytest.mark.parametrize("width", [390, 761, 1100, 1440])
def test_title_wraps_between_words(page, width):  # noqa: F811
    for path in HEAD_PAGES:
        page.goto("about:blank")  # a hash-only goto keeps the old page
        _open(page, path, width, 900)
        split = page.locator("main h1").first.evaluate(
            """e => { const r = document.createRange(); const t = e.firstChild; const out = [];
              for (const m of t.data.matchAll(/\\S+/g)) { r.setStart(t, m.index); r.setEnd(t, m.index + m[0].length);
                out.push([m[0], new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size]); }
              return out.filter(([, n]) => n > 1); }""")
        assert split == [], (path, width, split)
