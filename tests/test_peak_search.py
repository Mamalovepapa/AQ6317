"""PLAN step 5, part 2: peak / bottom search, next search, auto search."""

import numpy as np
import pytest
from helpers import press, wait_until
from test_instrument import Rig

from aq6317.instrument import commands as c
from aq6317.instrument.driver import InstrumentError
from aq6317.instrument.simulator import modes


def laser():
    r = Rig("DFB laser")                       # 1550.12 nm, side modes at 1549.02 and 1551.22 nm
    r.osa.set_marker_digits(3)
    r.osa.single_sweep()
    r.io.clear()
    return r


def marker(rig):
    return rig.osa.read_state()["markers"][""]


def test_modes_need_the_mode_difference():
    level = np.array([0, 5, 3, 6, 0, 2, 0.0])
    assert modes(level, 1) == [1, 3, 5]
    assert modes(level, 3) == [3]              # the dip of 2 dB and the 2 dB peak do not count
    assert modes(np.zeros(5), 1) == []


def test_peak_search_finds_the_simulated_peak():
    """TEST_CHECKLIST 9."""
    rig = Rig()
    rig.osa.single_sweep()
    rig.osa.execute(c.PEAK_SEARCH)
    nm, dbm = marker(rig)
    assert nm == pytest.approx(1550.00, abs=0.02) and dbm == pytest.approx(-20.0, abs=0.1)
    assert rig.osa.read_state()["options"]["search_kind"] == "PEAK"


def test_bottom_search_finds_the_lowest_point():
    rig = laser()
    rig.osa.execute(c.BOTTOM_SEARCH)
    t = rig.osa.read_trace("A")
    assert marker(rig)[1] == pytest.approx(t.level.min()) and marker(rig)[0] == t.wavelength[t.level.argmin()]
    assert rig.osa.read_state()["options"]["search_kind"] == "BOTTOM"


def test_next_right_left():
    """TEST_CHECKLIST 10."""
    rig = laser()
    rig.osa.execute(c.PEAK_SEARCH)
    assert marker(rig)[0] == pytest.approx(1550.12, abs=0.011)
    rig.osa.execute(c.NEXT_RIGHT)
    assert marker(rig)[0] == pytest.approx(1551.22, abs=0.011)
    rig.osa.execute(c.PEAK_SEARCH)
    rig.osa.execute(c.NEXT_LEFT)
    assert marker(rig)[0] == pytest.approx(1549.02, abs=0.011)
    rig.osa.execute(c.PEAK_SEARCH)
    rig.osa.execute(c.NEXT_SEARCH)
    assert marker(rig)[0] in (pytest.approx(1549.02, abs=0.011), pytest.approx(1551.22, abs=0.011))


def test_marker_stays_when_there_is_no_next_peak():
    rig = laser()
    rig.osa.set_number(c.MODE_DIFFERENCE, 40)                         # side modes are lower than that
    rig.osa.execute(c.PEAK_SEARCH)
    before = marker(rig)
    for code in (c.NEXT_SEARCH, c.NEXT_RIGHT, c.NEXT_LEFT):
        rig.osa.execute(code)
        assert marker(rig) == before


def test_next_search_needs_a_marker():
    rig = laser()
    for code in (c.NEXT_SEARCH, c.NEXT_RIGHT, c.NEXT_LEFT):
        with pytest.raises(InstrumentError, match="Press MARKER first"):
            rig.osa.execute(code)
    assert rig.io == []


def test_search_between_line_markers():
    rig = laser()
    rig.osa.set_line_marker(1, 1551.0)
    rig.osa.set_line_marker(2, 1552.0)
    rig.osa.set_toggle(c.SEARCH_BETWEEN_MARKERS, "ON")
    rig.osa.execute(c.PEAK_SEARCH)
    assert marker(rig)[0] == pytest.approx(1551.22, abs=0.011)


def test_auto_search_sets_the_marker_after_a_sweep():
    rig = laser()
    rig.osa.set_toggle(c.AUTO_SEARCH, "ON")
    assert rig.osa.read_state()["markers"] == {}                      # not before the first sweep
    rig.osa.single_sweep()
    assert rig.osa.read_state(quick=True)["markers"][""][0] == pytest.approx(1550.12, abs=0.011)


def test_a_marker_cleared_on_the_analyzer_is_forgotten():
    """No reply must not be asked again: three timeouts would end the connection."""
    rig = laser()
    rig.osa.execute(c.PEAK_SEARCH)
    rig.sim._clear_markers()                                          # somebody pressed ALL MKR CLEAR there
    assert rig.osa.read_state()["markers"] == {}
    assert "no longer set" in rig.warnings[-1]
    rig.osa.poll()
    assert not [w for w in rig.warnings if "CMDERR" in w]              # "no reply" was said already
    rig.io.clear()
    rig.osa.read_state()
    assert not [line for line in rig.io if line.startswith("MKR?")]


# --------------------------------------------------------------------- window
def test_function_key_runs_the_search(qapp, win):
    win._on_function_key("PEAK SEARCH")
    wait_until(qapp, lambda: win.display.marker_labels[0].text().startswith("1550.0"))
    assert win.softkeys.buttons[0].latched
    press(win, "PEAK SEARCH", "BOTTOM\nSEARCH")
    wait_until(qapp, lambda: win.state.value_text("search_kind") == "BOTTOM")
    assert win.softkeys.buttons[1].latched and win.state.markers[""][1] < -60


def test_function_key_without_connection_only_opens_the_menu(window):
    window._on_function_key("PEAK SEARCH")
    assert window.softkeys.menu_name == "PEAK SEARCH"
    assert "error" not in window.status_labels["message"].text().lower()


def test_auto_search_flag_and_mode_difference(qapp, win):
    press(win, "PEAK SEARCH", "AUTO\nSEARCH")
    wait_until(qapp, lambda: win.display.lbl_flags.isVisible())
    assert win.display.lbl_flags.text().strip() == "AUT SRC"
    win.display.sweep_buttons["SGL"].click()
    wait_until(qapp, lambda: "" in win.state.markers)
    win.answers["ask_number"] = 5.0
    press(win, "PEAK SEARCH", "MODE DIFF")
    wait_until(qapp, lambda: win.state.value_text("mode_diff") == "5.00dB")


def test_marker_above_the_screen_is_drawn_at_the_edge(qapp, win):
    win.answers["ask_number"] = -60.0
    press(win, "LEVEL", "REF LEVEL")                                  # the top is now -40, the peak is -20
    wait_until(qapp, lambda: win.state.ref_level_dbm == -60.0)
    win._on_function_key("PEAK SEARCH")
    wait_until(qapp, lambda: "" in win.state.markers)
    assert win.display.moving_marker.getData()[1][0] == -40.0
    assert "-20.0" in win.display.marker_labels[0].text()
