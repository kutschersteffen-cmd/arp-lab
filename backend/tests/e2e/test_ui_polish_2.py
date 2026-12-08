"""UI polish 2, PR A (docs/superpowers/specs/2026-11-16-ui-polish-2-linear-design.md) against the running app."""

import os

import pytest

from arp.config import Settings

URL = os.environ.get("ARP_E2E_URL")
API = os.environ.get("ARP_E2E_API_URL", "http://127.0.0.1:8000")  # the stack's API (e2e_stack.sh)
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1440, "height": 900}, color_scheme="dark")
        page.set_default_timeout(10_000)
        yield page
        browser.close()


def _open(page, path, width=1440, height=900, scheme="dark"):
    page.emulate_media(color_scheme=scheme)
    page.set_viewport_size({"width": width, "height": height})
    page.goto(URL + path)
    page.wait_for_load_state("networkidle")


def _probe(page, token, prop="color"):
    """The computed colour of `var(token)`, resolved by the browser the same way the page resolves it."""
    return page.evaluate(
        """([t, p]) => { const s = document.createElement('span'); s.style[p] = `var(${t})`; document.body.append(s);
        const c = getComputedStyle(s)[p]; s.remove(); return c; }""",
        [token, prop],
    )


def _style(locator, prop):
    return locator.evaluate(f"e => getComputedStyle(e).{prop}")


INTRO = ".page > h1 + p"


def _rgb(page, colour):
    """[r, g, b, a] in 0..1 for any CSS colour string, via a canvas (handles rgb() and color(srgb ...))."""
    return page.evaluate(
        """(c) => { const x = document.createElement('canvas').getContext('2d'); x.fillStyle = '#000'; x.fillStyle = c;
        x.fillRect(0, 0, 1, 1); const d = x.getImageData(0, 0, 1, 1).data; return [d[0]/255, d[1]/255, d[2]/255, d[3]/255]; }""",
        colour,
    )


def _contrast(page, fg, bg):
    def lum(c):
        f = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in _rgb(page, c)[:3]]
        return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]

    a, b = sorted([lum(fg), lum(bg)])
    return (b + 0.05) / (a + 0.05)


def test_ac2b_card_purpose(page):
    _open(page, "/#/home")
    assert _style(page.locator(".home-card-purpose").first, "color") == _probe(page, "--arp-ink2")  # app-layout-linear slice 2


def test_ac4c_kbd_normal(page):
    _open(page, "/#/stewardiq")
    assert _style(page.locator(".app-sidebar kbd").first, "letterSpacing") == "normal"


def test_ac5_heading_weights(page):
    _open(page, "/#/home")
    # app-layout-linear slice 2 (AC-28) supersedes the greeting's font: Geist 36 px, weight 600; the card name is 600 too.
    h1 = page.locator(".home-head h1")
    assert _style(h1, "fontSize") == "36px" and _style(h1, "fontWeight") == "600"
    assert float(_style(page.locator(".home-card-name").first, "fontSize")[:-2]) >= 16
    assert _style(page.locator(".home-card-name").first, "fontWeight") == "600"


def test_ac6_dark_hairline(page):
    _open(page, "/#/argus")
    # The Argus Overview's chat card replaced the start page's waiting card (spec app-layout-linear 3.3).
    assert _style(page.locator(".ov-chat"), "borderTopColor") == "rgb(42, 51, 69)"  # Marine card edge #2A3345 (--arp-cardEdge, spec app-layout-linear)
    page.keyboard.press("Control+k")
    field = page.locator(".palette-input")
    field.wait_for()
    field.evaluate("e => e.blur()")  # it opens focused; the rule is about the resting edge
    c = _style(field, "borderTopColor")
    assert c == _probe(page, "--field-border") and _rgb(page, c)[3] == 1


def test_ac7b_button_duration(page):
    _open(page, "/#/stewardiq")
    assert "0.1s" in _style(page.locator(".app-sidebar button").first, "transitionDuration")


# AC-9 (translucent top bar) is retired: the sidebar is a solid --arp-rail surface (spec app-layout-linear).


def test_ac9b_phone_bar_opaque(page):
    _open(page, "/#/stewardiq", 390, 844)
    bar = page.locator(".app-phonebar")
    assert _style(bar, "backdropFilter") == "none"
    assert _rgb(page, _style(bar, "backgroundColor"))[3] == 1


@pytest.mark.parametrize("scheme", ["dark"])  # the light case went with the light theme (expressive-ui-orb)
def test_ac9c_badge_solid(page, scheme):
    page.route("**/api/waiting", lambda r: r.fulfill(json={"review": 100, "decisions": 20, "ballots": 3, "total": 123}))
    _open(page, "/#/stewardiq", scheme=scheme)
    badge = page.locator(".app-sidebar .app-count").first
    bg = _style(page.locator(".app-sidebar"), "backgroundColor")  # the count is text on the sidebar, no chip of its own
    assert _rgb(page, bg)[3] == 1
    assert _contrast(page, _style(badge, "color"), bg) >= 4.5


def test_small_card_title_keeps_600(page):
    # Final review: `.card h2` went to 500, but 16px card titles keep 600.
    fid = page.request.post(f"{API}/api/argus/flows").json()["flow_id"]
    _open(page, f"/#/argus/{fid}/3")
    h2 = page.locator(".argus-schema-pick h2").first
    h2.wait_for()
    assert float(_style(h2, "fontSize")[:-2]) < 20 and _style(h2, "fontWeight") == "600"
