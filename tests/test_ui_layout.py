"""PLAN step 2: layout checks (no instrument logic yet)."""

import pytest

from aq6317.ui.front_panel import OUT_OF_SCOPE, QUICK_SWEEP_KEYS
from aq6317.ui.menus import MENU_KEYS, MENUS, NOT_IN_VERSION, SOFTKEY_SLOTS, trace_menu

# SPEC 3.2 key groups
SPEC_KEYS = ["SWEEP", "CENTER", "SPAN", "LEVEL", "SETUP", "MARKER", "PEAK SEARCH",
             "ANALYSIS", "TRACE", "DISPLAY", "MEMORY", "LOCAL"]


def test_every_spec_key_exists_and_is_enabled(window):
    for name in SPEC_KEYS:
        key = window.front_panel.keys[name]
        assert key.isEnabled(), name


def test_out_of_scope_keys_disabled_with_tooltip(window):
    for name in OUT_OF_SCOPE:
        key = window.front_panel.keys[name]
        assert not key.isEnabled(), name
        assert key.toolTip() == NOT_IN_VERSION


def test_quick_sweep_keys(window):
    for name in QUICK_SWEEP_KEYS:
        assert window.front_panel.keys[f"SWEEP:{name}"].isEnabled()
    assert window.front_panel.keys["SWEEP:STOP"].property("role") == "stop"


def test_every_menu_key_has_a_menu():
    assert set(MENU_KEYS) == set(SPEC_KEYS) - {"LOCAL"}
    for name in MENU_KEYS:
        assert MENUS[name], name


@pytest.mark.parametrize("name", MENU_KEYS)
def test_menu_pages_fit_the_softkey_column(name):
    pages = MENUS[name]
    limit = SOFTKEY_SLOTS - 1 if len(pages) > 1 else SOFTKEY_SLOTS
    for page in pages:
        assert 1 <= len(page) <= limit


@pytest.mark.parametrize("active", ["A", "B", "C"])
def test_trace_menu_per_active_trace(active):
    page1 = trace_menu(active)[0]
    assert any(k and k.label.endswith(active) for k in page1)


def test_function_key_opens_its_menu(window):
    window.front_panel.keys["LEVEL"].click()
    assert window.softkeys.menu_name == "LEVEL"
    assert window.softkeys.buttons[0].text().startswith("REF LEVEL")
    assert window.softkeys.buttons[-1].text() == "MORE 1/2"


def test_more_key_cycles_pages(window):
    window.front_panel.keys["MARKER"].click()
    more = window.softkeys.buttons[-1]
    assert more.text() == "MORE 1/3"
    more.click()
    assert more.text() == "MORE 2/3"
    assert window.softkeys.buttons[0].text() == "LINE\nMARKER 1"
    more.click()
    more.click()
    assert more.text() == "MORE 1/3"


def test_phase2_softkeys_disabled_with_tooltip(window):
    window.front_panel.keys["SPAN"].click()
    horzn = next(b for b in window.softkeys.buttons if b.text().startswith("HORZN"))
    assert not horzn.isEnabled()
    assert horzn.toolTip() == NOT_IN_VERSION


def test_softkey_press_is_logged(window):
    window.front_panel.keys["SWEEP"].click()
    window.softkeys.buttons[2].click()   # SINGLE
    assert "<SINGLE>" in window.log_view.toPlainText()


def test_display_ranges_follow_state(window):
    vb = window.display.plot.getPlotItem().vb
    (x0, x1), (y0, y1) = vb.viewRange()
    s = window.state
    assert x0 == pytest.approx(s.start_nm)
    assert x1 == pytest.approx(s.stop_nm)
    assert y1 == pytest.approx(s.ref_level_dbm)
    assert y0 == pytest.approx(s.ref_level_dbm - 10 * s.scale_db_div)


def test_screenshot(window, tmp_path):
    from aq6317.app import save_screenshot

    out = tmp_path / "shot.png"
    assert save_screenshot(window, out)
    assert out.stat().st_size > 10_000


def test_ampersand_is_not_a_shortcut_marker(window):
    """"SET MARKER 1&2" must show as 1&2, not as "12" with an underlined 2."""
    window.front_panel.keys["MARKER"].click()
    key = next(b for b in window.softkeys.buttons if "MARKER 1" in b.text() and "SET" in b.text())
    assert key.text() == "SET\nMARKER 1&&2"        # Qt displays "&&" as one "&"
    assert key.property("key_label") == "SET\nMARKER 1&2"
    key.click()
    assert "<SET MARKER 1&2>" in window.log_view.toPlainText()


def test_stylesheet_placeholders_resolved():
    from aq6317.app import ICON_DIR, load_stylesheet

    css = load_stylesheet()
    assert "@ICONS@" not in css
    assert (ICON_DIR / "chevron-down.svg").is_file()


def test_every_panel_uses_the_same_title_style(window):
    from aq6317.ui.widgets import Card

    cards = window.findChildren(Card)
    titles = {c.title_label.text() for c in cards}
    assert {"FUNCTION", "DATA ENTRY", "SYSTEM", "SWEEP"} <= titles
    assert all(c.title_label.objectName() == "cardTitle" for c in cards)
