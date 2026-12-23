"""PLAN step 2b: main window layout (no instrument logic yet)."""

import subprocess
import sys

import pytest
from PySide6.QtCore import QPoint, QRect, QSettings, QSize
from PySide6.QtGui import QContextMenuEvent

from aq6317.ui.connection_dialog import ConnectionDialog, ConnectionSettings
from aq6317.ui.front_panel import OUT_OF_SCOPE, QUICK_SWEEP_KEYS
from aq6317.ui.function_keys import FUNCTION_KEYS, OUT_OF_SCOPE_KEYS, build_key_menu
from aq6317.ui.main_window import MIN_SIZE, MainWindow, default_window_size
from aq6317.ui.menus import NOT_IN_VERSION

# SPEC 3.2 key groups
SPEC_KEYS = {"SWEEP", "CENTER", "SPAN", "LEVEL", "SETUP", "MARKER", "PEAK SEARCH",
             "ANALYSIS", "TRACE", "DISPLAY", "MEMORY", "LOCAL"}


@pytest.fixture
def settings(tmp_path):
    return QSettings(str(tmp_path / "test.ini"), QSettings.Format.IniFormat)


def rect_in(window, widget) -> QRect:
    return QRect(widget.mapTo(window, QPoint(0, 0)), widget.size())


# ------------------------------------------------------------------- A. window
@pytest.mark.parametrize("screen,expected", [
    ((2560, 1400), (1280, 700)),      # half the screen
    ((1920, 1040), (960, 670)),       # half the width; height not below the comfortable size
    ((1366, 728), (800, 670)),
    ((700, 600), (700, 600)),         # never larger than the screen
])
def test_default_size_is_about_half_the_screen(screen, expected):
    assert default_window_size(QRect(0, 0, *screen)) == QSize(*expected)


def test_window_starts_with_the_default_size(window):
    assert window.size() == default_window_size(window.screen().availableGeometry())


@pytest.mark.parametrize("size", [(640, 520), (800, 670), (1280, 720), (1900, 1000)])
def test_resizes_without_overlapping_widgets(window, qapp, size):
    window.resize(*size)
    qapp.processEvents()
    assert (window.width(), window.height()) == size       # nothing forces a larger window
    d = window.display
    groups = [
        [d, window.softkeys, window.key_bar, window.menuBar(), window.statusBar()],
        [*window.softkeys.buttons, window.softkeys.title, window.softkeys.more],
        list(window.key_bar.keys.values()),
        [d.lbl_title, d.lbl_clock, d.data_area, d.trace_box, d.plot, d.level_axis,
         *d.setting_labels.values(), *d.condition_labels.values(),
         *d.axis_labels.values(), *d.sweep_buttons.values()],
    ]
    inside = QRect(0, 0, *size)
    for group in groups:
        rects = [rect_in(window, w) for w in group]
        for i, r in enumerate(rects):
            assert inside.contains(r), group[i]
            for j in range(i):
                assert not r.intersects(rects[j]), (group[i], group[j])


def test_fixed_text_is_not_clipped_at_minimum_size(window, qapp):
    window.resize(MIN_SIZE)
    qapp.processEvents()
    d = window.display
    for lbl in (d.lbl_title, d.lbl_clock, *d.trace_rows.values(), *d.setting_labels.values(),
                *d.condition_labels.values(), *d.axis_labels.values()):
        assert lbl.width() >= lbl.fontMetrics().horizontalAdvance(lbl.text()), lbl.text()


def test_softkey_column_keeps_its_width_and_display_grows(window, qapp):
    window.resize(MIN_SIZE)
    qapp.processEvents()
    column, display = window.softkeys.width(), window.display.width()
    window.resize(1400, 900)
    qapp.processEvents()
    assert window.softkeys.width() == column
    assert window.display.width() - display == 1400 - MIN_SIZE.width()


def test_window_size_is_remembered(qapp, settings):
    first = MainWindow(demo=True, settings=settings)
    first.show()
    first.resize(700, 560)
    first.close()
    second = MainWindow(demo=True, settings=settings)
    assert second.size() == QSize(700, 560)


# ----------------------------------------------------------------- B. menu bar
def test_menu_bar(window):
    assert [a.text() for a in window.menuBar().actions()] == [
        "File", "Connect", "Disconnect", "Setting", "View", "Help"]
    file_menu = window.menuBar().actions()[0].menu()
    assert [a.text() for a in file_menu.actions() if a.text()] == [
        "Save CSV...", "Save PNG...", "Load trace...", "Clear loaded CSV", "FBG Report", "Exit"]


def test_only_what_cannot_be_used_now_is_greyed(window):
    state = {n: a.isEnabled() for n, a in window.actions_by_name.items()}
    assert [n for n, on in state.items() if not on] == [
        "Clear loaded CSV", "Disconnect"]               # nothing loaded, nothing connected


def test_fbg_report_opens_from_the_file_menu(window):
    window.actions_by_name["FBG Report"].trigger()
    assert window.tabs.tabText(window.tabs.currentIndex()) == "FBG Report"


def test_connection_settings_are_shown_and_remembered(qapp, settings):
    w = MainWindow(settings=settings)
    assert w.status_labels["target"].text() == "DEMO"
    dialog = ConnectionDialog(ConnectionSettings(demo=False, address=7, timeout_s=15, spectrum="DFB laser"))
    w.apply_connection_settings(dialog.result_settings())
    assert w.status_labels["target"].text() == "GPIB0::7"
    assert MainWindow(settings=settings).connection == ConnectionSettings(False, 7, 15, "DFB laser")
    assert MainWindow(demo=True, settings=settings).connection.demo      # --demo wins


# ------------------------------------------------------------------- C. screen
def test_trace_status_shows_a_b_c_only(window):
    rows = window.display.trace_rows
    assert list(rows) == ["A", "B", "C"]
    assert [" ".join(r.text().split()) for r in rows.values()] == [
        "A:WRITE /DSP", "B:FIX /BLK", "C:FIX /BLK"]


def test_graph_is_10_by_8_with_ref_two_divisions_down(window):
    (x0, x1), (y0, y1) = window.display.plot.getPlotItem().vb.viewRange()
    s = window.state
    assert (x0, x1) == pytest.approx((s.start_nm, s.stop_nm))
    assert y1 == pytest.approx(s.ref_level_dbm + 2 * s.scale_db_div)       # manual p. 5-21
    assert y0 == pytest.approx(s.ref_level_dbm - 6 * s.scale_db_div)
    assert window.display.ref_tag.pos().y() == pytest.approx(s.ref_level_dbm)
    assert len(window.display.grid_x) == 10 - 1
    assert sum(line.isVisible() for line in window.display.grid_y) == 8 - 1


def test_screen_text_follows_the_state(window):
    d = window.display
    assert d.condition_labels["START"].text() == "1545.00nm"
    assert d.setting_labels["SENS"].text() == "NORM HOLD"
    assert d.axis_labels["div"].text() == "1.00"


def test_blank_soft_key_hides_the_trace(qapp, win):
    """Since step 5 the key goes to the analyzer; the screen follows what DSPA? reports."""
    from helpers import press, wait_until

    press(win, "TRACE", "DISPLAY A\nBLANK A")
    wait_until(qapp, lambda: win.display.trace_rows["A"].text().endswith("/BLK"))
    assert not win.display.curves["A"].isVisible()


# ---------------------------------------------------------- D/E. keys and panel
def test_eight_soft_keys_and_more(window):
    assert len(window.softkeys.buttons) == 8
    window.key_bar.keys["LEVEL"].click()
    assert window.softkeys.title.text() == "LEVEL"
    assert window.softkeys.more.text() == "MORE 1/2"


def test_function_keys_cover_the_spec(window):
    assert set(FUNCTION_KEYS) == SPEC_KEYS
    for name in FUNCTION_KEYS:
        assert window.key_bar.keys[name].isEnabled(), name
        assert window.front_panel.keys[name].isEnabled(), name


def test_out_of_scope_keys_are_disabled_everywhere(window):
    for name in OUT_OF_SCOPE_KEYS:
        for key in (window.key_bar.keys[name], window.front_panel.keys[name]):
            assert not key.isEnabled(), name
            assert key.toolTip() == NOT_IN_VERSION
    actions = {a.text(): a for a in build_key_menu(window, lambda n: None).actions() if a.text()}
    assert {n for n, a in actions.items() if not a.isEnabled()} == OUT_OF_SCOPE
    assert {n for n, a in actions.items() if a.isEnabled()} == SPEC_KEYS


def test_right_click_on_the_plot_opens_the_key_menu(window, qapp):
    seen = []
    window.display.menu_requested.disconnect()
    window.display.menu_requested.connect(seen.append)
    target = window.display.plot.viewport()
    qapp.sendEvent(target, QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse, QPoint(20, 20), target.mapToGlobal(QPoint(20, 20))))
    assert len(seen) == 1


def test_all_ways_to_open_a_menu_stay_in_step(window):
    window.front_panel.keys["SETUP"].click()
    assert window.softkeys.menu_name == "SETUP"
    assert window.key_bar.keys["SETUP"].isChecked()
    window.key_bar.keys["SPAN"].click()
    assert window.front_panel.keys["SPAN"].isChecked()
    assert not window.key_bar.keys["SETUP"].isChecked()


def test_front_panel_hidden_by_default_and_toggles(window, qapp):
    action = window.actions_by_name["Show front panel"]
    assert action.isCheckable() and not action.isChecked()
    assert not window.front_panel.isVisible()
    window.resize(MIN_SIZE)
    action.trigger()
    qapp.processEvents()
    assert window.front_panel.isVisible()
    action.trigger()
    qapp.processEvents()
    assert not window.front_panel.isVisible()
    assert window.size() == MIN_SIZE


def _key_colour(widget) -> str:
    """Colour left of the centred text, inside the 1 px border."""
    image = widget.grab().toImage()
    return image.pixelColor(4, image.height() // 2).name().upper()


def test_front_panel_uses_the_analyzer_key_colours(window, qapp):
    """Step 2c: the front panel has the blue keys of the analyzer page (UI_STYLE.md)."""
    window.actions_by_name["Show front panel"].trigger()
    qapp.processEvents()
    keys = window.front_panel.keys
    keys["SPAN"].click()
    qapp.processEvents()
    assert _key_colour(keys["CENTER"]) == "#5C62C4"          # key
    assert _key_colour(keys["SPAN"]) == "#0B0D38"            # selected function key
    assert _key_colour(keys["FLOPPY"]) == "#454A86"          # not in this version
    assert _key_colour(keys["7"]) == "#5C62C4"
    assert _key_colour(keys["SWEEP:STOP"]) == "#5C62C4"
    assert _key_colour(window.front_panel.entry) == "#000000"
    assert window.key_bar.keys["SPAN"].isChecked()            # still in step with the key row


def test_front_panel_keypad_says_how_to_type_a_value(window):
    window.front_panel.keys["5"].click()
    window.front_panel.keys["ENTER"].click()
    text = window.log_view.toPlainText()
    assert "[DATA] ENTER 5 — the keypad is not used in this version" in text
    assert "PLAN step" not in text


def test_sweep_buttons(window):
    assert list(window.display.sweep_buttons) == ["RPT", "SGL", "STP"]
    window.display.sweep_buttons["SGL"].click()
    assert "Not connected" in window.status_labels["message"].text()
    assert window.display.sweep_buttons["STP"].isChecked()      # no sweep is running
    for name in QUICK_SWEEP_KEYS:
        assert window.front_panel.keys[f"SWEEP:{name}"].isEnabled()


# --------------------------------------------------------------- F. status, log
def test_status_bar(window):
    labels = window.status_labels
    assert labels["connection"].text() == "Status: DISCONNECTED"
    assert labels["target"].text() == "DEMO"
    window.log("something failed", error=True)
    assert labels["message"].text() == "something failed"


def test_long_message_does_not_widen_the_window(window, qapp):
    window.resize(MIN_SIZE)
    window.log("x" * 500)
    qapp.processEvents()
    assert window.width() == MIN_SIZE.width()


def test_softkey_press_is_logged(window):
    window.open_menu("MEMORY")                  # every Phase 1 key is wired: a name that is not
    window.softkeys.soft_key_pressed.emit("MEMORY", "NO SUCH KEY")
    assert "[MEMORY] <NO SUCH KEY> — not wired yet" in window.log_view.toPlainText()


# --------------------------------------------------------------------- general
def test_ui_does_not_import_visa():
    code = "import sys, aq6317.ui.main_window; sys.exit('pyvisa' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_screenshot(window, tmp_path):
    from aq6317.app import save_screenshot

    out = tmp_path / "shot.png"
    assert save_screenshot(window, out)
    assert out.stat().st_size > 10_000


def test_stylesheet_placeholders_resolved():
    from aq6317.app import ICON_DIR, load_stylesheet

    assert "@ICONS@" not in load_stylesheet()
    assert (ICON_DIR / "chevron-down.svg").is_file()


def test_every_panel_uses_the_same_title_style(window):
    from aq6317.ui.widgets import Card

    cards = window.findChildren(Card)
    assert {"FUNCTION", "DATA ENTRY", "SYSTEM", "SWEEP"} <= {c.title_label.text() for c in cards}
    assert all(c.title_label.objectName() == "cardTitle" for c in cards)


def test_linear_axis_has_ten_divisions_and_a_unit(window):
    s = window.state
    s.update({"options": {"level_scale": "LIN"}, "ref_level_w": 5e-6})
    window.display.apply_state(s)
    d = window.display
    assert d.lbl_ref.text() == "5.00" and d.lbl_unit.text() == "µW"
    assert [lbl.text() for lbl in d.level_labels[1:]] == ["4.00", "3.00", "2.00", "1.00", "0.00"]
    assert sum(line.isVisible() for line in d.grid_y) == 10 - 1
    (y0, y1) = d.plot.getPlotItem().vb.viewRange()[1]
    assert (y0, y1) == pytest.approx((0.0, 5.0))
    assert d.setting_labels["dB/D"].text() == "LIN"
    s.update({"options": {"level_scale": "LOG"}})
    d.apply_state(s)
    assert sum(line.isVisible() for line in d.grid_y) == 8 - 1 and d.lbl_unit.text() == "dBm"


def test_trace_is_drawn_in_linear_units(window):
    s = window.state
    s.update({"options": {"level_scale": "LIN"}, "ref_level_w": 1e-5})
    window.display.set_trace("A", [1.0, 2.0], [-20.0, -30.0])
    window.display.apply_state(s)
    assert window.display.curves["A"].getData()[1].tolist() == pytest.approx([10.0, 1.0])   # the axis unit is µW
