"""PLAN step 5, part 1: moving, fixed and line markers."""

import numpy as np
import pytest
from helpers import press, wait_until
from test_instrument import Rig

from aq6317.instrument import commands as c
from aq6317.instrument.driver import InstrumentError, parse_marker
from aq6317.model.state import InstrumentState


@pytest.fixture
def rig():
    r = Rig()
    r.osa.single_sweep()
    r.io.clear()
    return r


# --------------------------------------------------------------------- driver
def test_marker_replies():
    assert parse_marker("1550.000,-020.00", "x") == (1550.0, -20.0)
    assert parse_marker("1550.000,1.000E-05", "x") == (1550.0, pytest.approx(-20.0))     # linear: W
    for bad in ("1550.000", "", "1550.000,abc", "1,2,3"):
        with pytest.raises(InstrumentError):
            parse_marker(bad, "x")


def test_nothing_is_asked_before_a_marker_is_set(rig):
    """The manual does not say what the analyzer answers then (VERIFY in GPIB_COMMANDS.md)."""
    state = rig.osa.read_state()
    assert state["markers"] == {} and state["line_markers"] == {}
    assert not [line for line in rig.io if line.startswith(("MKR?", "L1MK?", "L3MK?"))]


def test_moving_marker_sits_on_the_trace(rig):
    rig.osa.set_marker(1550.003)
    nm, dbm = rig.osa.read_state()["markers"][""]
    assert nm == 1550.0 and dbm == pytest.approx(-20.0, abs=0.1)      # points are 0.01 nm apart
    assert "WMKR1550.003" in rig.io and not rig.warnings


def test_fixed_markers_1_and_2_then_any_number(rig):
    rig.osa.set_marker(1549.9)
    rig.osa.set_marker_1_2()
    rig.osa.set_marker(1550.1)
    rig.osa.set_marker_1_2()
    rig.osa.set_fixed_marker(200)
    markers = rig.osa.read_state()["markers"]
    assert list(markers) == ["", "01", "02", "200"]
    assert markers["01"][0] == 1549.9 and markers["02"][0] == 1550.1
    assert "MKR?200" in "".join(rig.io)
    rig.osa.clear_fixed_marker(1)
    assert "01" not in rig.osa.read_state()["markers"]
    rig.osa.clear_markers()
    assert rig.osa.read_state()["markers"] == {}


def test_clearing_a_free_number_does_not_clear_the_moving_marker(rig):
    rig.osa.set_marker(1550)
    with pytest.raises(InstrumentError, match="Marker 5 is not set"):
        rig.osa.clear_fixed_marker(5)
    assert "" in rig.osa.read_state()["markers"] and "MCLR5" not in rig.io


@pytest.mark.parametrize("action", [
    lambda o: o.execute(c.MARKER_TO_CENTER), lambda o: o.execute(c.MARKER_TO_REF),
    lambda o: o.set_marker_1_2(), lambda o: o.execute(c.LINE_MARKERS_TO_SPAN),
    lambda o: o.set_toggle(c.SWEEP_BETWEEN_MARKERS, "ON"), lambda o: o.set_toggle(c.SEARCH_BETWEEN_MARKERS, "ON")])
def test_actions_that_need_a_marker_are_refused_without_one(rig, action):
    with pytest.raises(InstrumentError):
        action(rig.osa)
    assert rig.io == []                                               # nothing was sent


def test_marker_to_center_and_ref(rig):
    rig.osa.set_marker(1549.0)
    rig.osa.execute(c.MARKER_TO_CENTER)
    assert rig.osa.read_state()["center_nm"] == 1549.0
    rig.osa.set_marker(1550.0)
    rig.osa.execute(c.MARKER_TO_REF)
    assert rig.osa.read_state()["ref_level_dbm"] == pytest.approx(-20.0, abs=0.1)


def test_line_markers_to_span(rig):
    rig.osa.set_line_marker(1, 1551.0)                                # the order does not matter
    rig.osa.set_line_marker(2, 1549.0)
    rig.osa.set_line_marker(3, -30.0)
    rig.osa.set_line_marker(4, -50.25)
    state = rig.osa.read_state()
    assert state["line_markers"] == {"L1": 1551.0, "L2": 1549.0, "L3": -30.0, "L4": -50.25}
    rig.osa.execute(c.LINE_MARKERS_TO_SPAN)
    state = rig.osa.read_state()
    assert (state["center_nm"], state["span_nm"]) == (1550.0, 2.0)
    rig.osa.clear_line_markers()
    assert rig.osa.read_state()["line_markers"] == {}


def test_level_line_markers_only_in_log_scale(rig):
    rig.osa.execute(c.LINEAR_SCALE)
    with pytest.raises(InstrumentError, match="LOG scale only"):
        rig.osa.set_line_marker(3, -30.0)


def test_sweep_between_line_markers_keeps_the_rest(rig):
    before = rig.osa.read_trace("A").level
    rig.osa.set_line_marker(1, 1549.0)
    rig.osa.set_line_marker(2, 1551.0)
    rig.osa.set_toggle(c.SWEEP_BETWEEN_MARKERS, "ON")
    rig.osa.single_sweep()
    t = rig.osa.read_trace("A")
    inside = (t.wavelength >= 1549.0) & (t.wavelength <= 1551.0)
    assert np.array_equal(t.level[~inside], before[~inside]) and not np.array_equal(t.level[inside], before[inside])


def test_auto_update_follows_the_trace(rig):
    rig.osa.set_marker(1546.0)                                        # in the noise: changes every sweep
    rig.osa.set_fixed_marker(1)
    old = rig.osa.read_state()["markers"]["01"]
    rig.osa.single_sweep()
    assert rig.osa.read_state(quick=True)["markers"]["01"] == old
    rig.osa.set_toggle(c.MARKER_AUTO_UPDATE, "ON")
    rig.osa.read_state()
    rig.osa.single_sweep()
    assert rig.osa.read_state(quick=True)["markers"]["01"] != old


def test_three_digits_come_from_the_analyzer(rig):
    rig.osa.set_marker(1546.0)
    rig.osa.set_marker_digits(3)
    state = rig.osa.read_state()
    assert state["key_values"]["level_digit"] == "3"
    assert any(line.startswith("MKR? -> 1546.000,-") and len(line.split("-")[-1]) == 7 for line in rig.io)


# ---------------------------------------------------------------------- state
def test_difference_column():
    """The two examples of the manual, p. 5-36."""
    s = InstrumentState()
    s.update({"markers": {"": (1552.0, -10.0), "01": (1552.1, -20.0), "02": (1552.2, -30.0), "03": (1552.3, -40.0)}})
    assert [s.difference_text(d) for _n, _v, d in s.marker_rows()] == [
        "0.100nm  -10.00dB", "0.200nm  -20.00dB", "0.300nm  -30.00dB"]
    s.update({"options": {"marker_diff": "SPACING"}})
    assert [s.difference_text(d) for _n, _v, d in s.marker_rows()] == ["0.100nm  -10.00dB"] * 3
    s.update({"options": {"multi_marker": "OFF"}})
    assert [(n, d) for n, _v, d in s.marker_rows()] == [("01", None), ("02", None)]


def test_marker_text_in_linear_scale():
    s = InstrumentState()
    s.update({"options": {"level_scale": "LIN"}})
    assert s.marker_text((1550.0, -20.0)) == "1550.000nm  10.00µW"


# --------------------------------------------------------------------- window
def test_marker_keys_on_the_screen(qapp, win):
    d = win.display
    win.answers["ask_number"] = 1550.0
    press(win, "MARKER", "MARKER")
    assert win.asked[-1][1][2] == "1550.000"                          # offered: the middle of the screen
    wait_until(qapp, lambda: d.marker_labels[0].text().startswith("1550.000nm"))
    assert len(d.moving_marker.getData()[0]) == 1
    press(win, "MARKER", "SET\nMARKER 1&2")
    wait_until(qapp, lambda: d.marker_labels[1].text().startswith("1550.000nm"))
    win.answers["ask_number"] = 1551.0
    press(win, "MARKER", "MARKER")
    wait_until(qapp, lambda: d.marker_diffs[1].text().startswith("-1.000nm"))
    press(win, "MARKER", "ALL MKR\nCLEAR")
    wait_until(qapp, lambda: d.marker_labels[0].text() == "" and d.marker_labels[1].text() == "")
    assert len(d.moving_marker.getData()[0]) == 0


def test_line_markers_on_the_screen(qapp, win):
    """TEST_CHECKLIST 11: lines drawn, values read back."""
    d = win.display
    for key, value in (("LINE\nMARKER 1", 1549.0), ("LINE\nMARKER 2", 1551.0), ("LINE\nMARKER 3", -30.0)):
        win.answers["ask_number"] = value
        press(win, "MARKER", key)
    wait_until(qapp, lambda: d.line_markers["L3"].isVisible())
    assert d.line_markers["L1"].value() == 1549.0 and d.line_markers["L3"].value() == -30.0
    assert "L2-L1 2.000nm" in d.line_markers["L2"].label.format
    assert "L1MK? -> 1549.000" in win.log_view.toPlainText()
    press(win, "MARKER", "MKR L1-L2\n→SPAN")
    wait_until(qapp, lambda: d.condition_labels["SPAN"].text() == "2.0nm")
    press(win, "MARKER", "LINE MKR\nCLEAR")
    wait_until(qapp, lambda: not any(line.isVisible() for line in d.line_markers.values()))


def test_a_key_that_needs_a_marker_says_so(qapp, win):
    press(win, "MARKER", "MARKER\n→CENTER")
    wait_until(qapp, lambda: "Press MARKER first" in win.status_labels["message"].text())


def test_reconnect_forgets_the_markers(qapp, win):
    win.answers["ask_number"] = 1550.0
    press(win, "MARKER", "MARKER")
    wait_until(qapp, lambda: "" in win.state.markers)
    win.actions_by_name["Disconnect"].trigger()
    wait_until(qapp, lambda: not win.is_connected)
    win.actions_by_name["Connect"].trigger()
    wait_until(qapp, lambda: win.is_connected and win.state.markers == {})
