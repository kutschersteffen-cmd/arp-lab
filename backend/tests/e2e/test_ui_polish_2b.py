"""UI polish 2, PR B (docs/superpowers/specs/2026-11-16-ui-polish-2-linear-design.md) against the running app."""

import pytest

from tests.e2e.test_ui_polish_2 import URL, _open, _style, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]


def _box(loc):
    return loc.bounding_box()


# app-layout-linear slice 4: the workspace head (WorkspaceHead) keeps the purpose directly under the title.
@pytest.mark.parametrize("path", ["/#/stewardiq", "/#/rdLab"])
def test_ac11_two_column_head(page, path):  # noqa: F811
    _open(page, path)
    h1, intro = _box(page.locator(".wk-head h1")), _box(page.locator(".wk-head-purpose"))
    assert intro["y"] >= h1["y"] + h1["height"] - 0.5, (h1, intro)
    assert abs(intro["x"] - h1["x"]) <= 4, (h1, intro)


@pytest.mark.parametrize("path,width", [("/#/stewardiq", 1099), ("/#/review", 1440)])
def test_ac11b_stacked_below_1100_and_elsewhere(page, path, width):  # noqa: F811
    _open(page, path, width)
    head = path == "/#/stewardiq"  # a workspace page has the shared head, the others a plain h1 and lede
    h1, intro = _box(page.locator(".wk-head h1" if head else ".page > h1")), _box(page.locator(".wk-head-purpose" if head else ".page > h1 + p"))
    assert intro["y"] >= h1["y"] + h1["height"] - 0.5, (h1, intro)


def test_filter_chips_leave_other_chips_alone(page):  # noqa: F811
    # Final check: the filter chips must not restyle the app's existing `.chip` tags (cadence chips on workspace pages).
    _open(page, "/#/stewardiq")
    cadence = page.locator(".wsp-band .chip").first
    assert _style(cadence, "cursor") != "pointer" and _box(cadence)["height"] < 32
