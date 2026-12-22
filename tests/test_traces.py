"""PLAN step 5, part 4: TRACE (write, fix, hold, roll average, calculate C, effect C, copies)."""

import numpy as np
import pytest
from helpers import press, wait_until
from test_instrument import Rig

from aq6317.instrument import commands as c
from aq6317.instrument.simulator import NO_DATA, calculate, curve_fit
from aq6317.ui.display import sub_scale

WL = np.round(np.linspace(1545, 1555, 2001), 3)


def gauss_db(center, fwhm, dbm, floor=-70.0):
    p = 10 ** (dbm / 10) * np.exp(-4 * np.log(2) * ((WL - center) / fwhm) ** 2) + 10 ** (floor / 10)
    return 10 * np.log10(p)


# ------------------------------------------------------------------ algorithms
def test_calculate_log_and_linear():
    a, b = np.array([-10.0, -20.0, NO_DATA]), np.array([-13.0, -20.0, -30.0])
    assert calculate(2, a, b).tolist() == [3.0, 0.0, NO_DATA]                 # A-B in dB
    assert calculate(3, a, b).tolist() == [-3.0, 0.0, NO_DATA]                # B-A
    lin = calculate(4, a, b)                                                   # A-B in mW
    assert lin[0] == pytest.approx(10 * np.log10(0.1 - 10 ** -1.3), abs=1e-3)
    assert lin[1] == NO_DATA                                                   # 0 mW: nothing to show
    assert calculate(5, a, b)[0] == NO_DATA                                    # negative power
    assert calculate(6, a, b)[1] == pytest.approx(-20 + 10 * np.log10(2), abs=1e-3)   # A+B


def test_curve_fit_of_a_gaussian_line_is_the_line():
    level = gauss_db(1550.0, 0.2, -5.0)
    fit = curve_fit(WL, level, 20, False, 3.0)
    assert WL[np.argmax(fit)] == pytest.approx(1550.0, abs=0.01)
    assert fit.max() == pytest.approx(-5.0, abs=0.05)
    near = np.abs(WL - 1550.0) < 0.1
    assert np.abs(fit[near] - level[near]).max() < 0.2


def test_peak_curve_fit_follows_the_mode_peaks():
    envelope = -10 - 12 * ((WL - 1550) / 4) ** 2
    level = np.full(len(WL), -70.0)
    for m in np.arange(1545.2, 1555, 0.8):
        level = np.maximum(level, gauss_db(m, 0.05, -10 - 12 * ((m - 1550) / 4) ** 2))
    fit = curve_fit(WL, level, 20, True, 3.0)
    inside = np.abs(WL - 1550) < 4
    assert np.abs(fit[inside] - envelope[inside]).max() < 0.3


def test_too_few_points_means_no_fit():
    level = np.full(len(WL), NO_DATA)
    assert curve_fit(WL, level, 20, False, 3.0) is None
    one_line = gauss_db(1550.0, 0.05, -5.0)
    assert curve_fit(WL, one_line, 20, True, 3.0) is None                     # one mode peak only


def test_sub_scale_shows_all_data_and_does_not_jump():
    top, step = sub_scale(np.array([-3.2, 0.0, 2.9]), 8)
    assert (top, step) == (3.0, 1.0)
    assert sub_scale(np.array([0.0, -55.0]), 8) == (0.0, 10.0)                # NORMALIZE: 0 dB at the top
    assert sub_scale(np.array([-3.0, 2.5]), 8, (3.0, 1.0)) == (3.0, 1.0)     # still fits: kept
    assert sub_scale(np.array([-0.1, 0.1]), 8, (3.0, 1.0)) == (0.1, 0.1)     # far too coarse: new scale
    assert sub_scale(np.array([NO_DATA]), 8) == (0.0, 10.0)


# --------------------------------------------------------- driver + simulator
def levels(r, t):
    return r.osa.read_trace(t).level


def test_a_minus_b_into_c_is_the_difference():
    """TEST_CHECKLIST 13: B write, A fix, A-B into C."""
    r = Rig("DFB laser")
    r.osa.set_trace_mode("B", c.TRACE_WRITE["B"])
    r.osa.single_sweep()
    r.osa.set_trace_mode("A", c.TRACE_FIX["A"])
    r.osa.set_number(c.RESOLUTION, 0.1)                                       # B changes, A stays
    r.osa.single_sweep()
    r.osa.set_trace_mode("C", c.CALCULATE_C["A-B"])
    state = r.osa.read_state()
    assert state["trace_mode"] == {"A": "FIX", "B": "WRITE", "C": "A-B"}
    a, b, diff = levels(r, "A"), levels(r, "B"), levels(r, "C")
    assert diff == pytest.approx(a - b, abs=0.011)                             # A and B are read with 2 decimals
    assert np.abs(diff).max() > 1                                              # the resolution changed the line
    assert not r.warnings


def test_max_hold_and_min_hold():
    r = Rig("FBG")
    r.osa.set_trace_mode("A", c.TRACE_HOLD["A"])
    r.osa.set_trace_mode("B", c.TRACE_HOLD["B"])
    r.osa.single_sweep()
    first_a, first_b = levels(r, "A"), levels(r, "B")
    for _ in range(3):
        r.osa.single_sweep()
    a, b = levels(r, "A"), levels(r, "B")
    assert (a >= first_a).all() and (b <= first_b).all() and (a > b + 0.5).any()
    assert r.osa.read_state()["trace_mode"] == {"A": "MAX HOLD", "B": "MIN HOLD", "C": "FIX"}


def test_rolling_average_smooths_the_noise():
    r = Rig("FBG")
    r.osa.set_center(1300)                                                     # nothing but noise
    r.osa.single_sweep()
    noisy = np.std(np.diff(levels(r, "A")))
    r.osa.set_trace_number("A", c.ROLLING_AVERAGE["A"], 10)
    for _ in range(10):
        r.osa.single_sweep()
    assert np.std(np.diff(levels(r, "A"))) < noisy / 2
    state = r.osa.read_state()
    assert state["trace_mode"]["A"] == "ROLL AVG" and state["key_values"]["roll_avg_a"] == "10"


def test_wrong_trace_settings_send_nothing():
    r = Rig()
    r.io.clear()
    for call in (lambda: r.osa.set_trace_number("A", c.ROLLING_AVERAGE["A"], 1),
                 lambda: r.osa.set_trace_number("B", c.ROLLING_AVERAGE["B"], 101),
                 lambda: r.osa.set_trace_number("C", c.CURVE_FIT_C, 100),
                 lambda: r.osa.set_trace_number("A", c.CURVE_FIT_C, 20),
                 lambda: r.osa.set_trace_mode("A", c.TRACE_HOLD["B"]),
                 lambda: r.osa.set_trace_mode("B", c.NORMALIZE_C),
                 lambda: r.osa.copy_trace("A", "A")):
        with pytest.raises(c.RangeError):
            call()
    assert not r.io


def test_copy_makes_the_target_fix():
    r = Rig("DFB laser")
    r.osa.single_sweep()
    r.osa.copy_trace("A", "B")
    assert r.osa.read_state()["trace_mode"]["B"] == "FIX"
    assert levels(r, "B") == pytest.approx(levels(r, "A"))
    r.osa.single_sweep()                                                       # A moves on, B stays
    assert not np.array_equal(levels(r, "A"), levels(r, "B"))


def test_normalize_and_curve_fit_of_c():
    r = Rig("DFB laser")
    r.osa.single_sweep()
    r.osa.copy_trace("A", "C")
    r.osa.set_trace_mode("C", c.NORMALIZE_C)
    assert levels(r, "C").max() == pytest.approx(0.0)
    r.osa.set_trace_number("C", c.CURVE_FIT_C, 20)
    fit = r.osa.read_trace("C")
    assert fit.wavelength[np.argmax(fit.level)] == pytest.approx(1550.12, abs=0.02)
    assert fit.level.max() == pytest.approx(-5.0, abs=0.1)                   # the data before NORMALIZE
    state = r.osa.read_state()
    assert state["trace_mode"]["C"] == "CRV FIT" and state["key_values"]["curve_fit_c"] == "20dB"
    r.osa.set_trace_number("C", c.CURVE_FIT_PEAK_C, 15)
    assert r.osa.read_state()["key_values"]["curve_fit_pk_c"] == "15dB"


def test_relative_c_in_linear_scale_is_still_db():
    r = Rig("DFB laser")
    r.osa.single_sweep()
    r.osa.copy_trace("A", "C")
    r.osa.set_trace_mode("C", c.NORMALIZE_C)
    r.osa.execute(c.LINEAR_SCALE)
    r.osa.read_state()
    assert levels(r, "C").max() == pytest.approx(0.0, abs=0.01)


def test_fix_of_all_traces_stops_the_sweep():
    r = Rig()
    r.osa.start_sweep("REPEAT")
    r.clock.sleep(0.5)
    r.osa.set_trace_mode("A", c.TRACE_FIX["A"])                               # B and C are FIX already
    assert r.osa.sweep_state() == "STOP"
    r.osa.poll()
    assert any("warning" in w for w in r.warnings)


def test_calculated_c_follows_a_during_the_sweep():
    r = Rig("DFB laser")
    r.osa.single_sweep()
    r.osa.copy_trace("A", "B")
    r.osa.set_trace_mode("C", c.CALCULATE_C["A-B"])
    r.osa.start_sweep("SINGLE")
    r.clock.sleep(0.6)                                                         # half of the sweep
    diff = levels(r, "C")
    assert diff[-10:] == pytest.approx(0.0)                                    # right part: still old A
    assert np.abs(diff[:10]).max() > 0                                         # left part: new A, new noise


# ----------------------------------------------------------------------- window
def click(win, label):
    for b in win.softkeys.buttons:
        if b.property("key_label") == label:
            b.click()
            return
    raise AssertionError(f"{label} not on the screen")


def test_active_trace_key_changes_the_menu(qapp, win):
    press(win, "TRACE", "ACTIVE\nTRACE")
    wait_until(qapp, lambda: win.state.value_text("active_trace") == "B")
    wait_until(qapp, lambda: any(b.property("key_label") == "MIN HOLD\nB" for b in win.softkeys.buttons))
    click(win, "ACTIVE\nTRACE")
    wait_until(qapp, lambda: any(b.property("key_label") == "CALCULATE\nC" for b in win.softkeys.buttons))
    assert win.display.trace_rows["C"].styleSheet().startswith("background")


def test_a_minus_b_on_the_screen_uses_the_sub_scale(qapp, win):
    win.open_menu("TRACE")
    win.softkeys.more.click()
    click(win, "TRACE\nA→B")                                                   # B = A, FIX
    wait_until(qapp, lambda: win.state.trace_mode["B"] == "FIX")
    win.worker.call("set_active_trace", "C")
    wait_until(qapp, lambda: win.state.value_text("active_trace") == "C")
    win.open_menu("TRACE")
    click(win, "CALCULATE\nC")
    click(win, "A-B→C")
    wait_until(qapp, lambda: win.state.trace_mode["C"] == "A-B")
    click(win, "RETURN")
    click(win, "DISPLAY C\nBLANK C")
    wait_until(qapp, lambda: win.display.sub_axis.isVisible())
    assert win.display.lbl_sub_unit.text().endswith("dB/D")
    assert win.display.trace_rows["C"].text().startswith("C:A-B")
    win.worker.call("set_trace_mode", "C", c.TRACE_FIX["C"])                  # the dB values stay in C
    wait_until(qapp, lambda: win.state.trace_mode["C"] == "FIX")
    assert win.display.sub_axis.isVisible() and win.state.c_relative
    win.worker.call("set_trace_mode", "C", c.TRACE_WRITE["C"])                # new data in dBm
    wait_until(qapp, lambda: not win.display.sub_axis.isVisible())


def test_roll_avg_key_asks_for_the_number(qapp, win):
    win.answers["ask_number"] = 20
    press(win, "TRACE", "ROLL AVG\nA")
    wait_until(qapp, lambda: win.state.trace_mode["A"] == "ROLL AVG")
    assert win.state.value_text("roll_avg_a") == "20"
    _name, (title, command, current) = win.asked[-1][0], win.asked[-1][1][:3]
    assert command is c.ROLLING_AVERAGE["A"] and current == "5"                # start value, Table 5-3


def test_trace_list_shows_the_three_traces(qapp, win):
    press(win, "TRACE", "TRACE LIST")
    dialog = win.trace_list
    assert dialog is not None and dialog.isVisible()
    rows = [[dialog.table.item(i, j).text() for j in range(3)] for i in range(3)]
    assert rows == [["A", "WRITE", "DSP"], ["B", "FIX", "BLK"], ["C", "FIX", "BLK"]]
    assert dialog.table.item(0, 5).text() == "1001"
    dialog.close()


def test_menu_keys_are_not_called_unwired(qapp, win):
    """CALCULATE C, EFFECT C, PARAMETER and RETURN only change the menu."""
    win.worker.call("set_active_trace", "C")
    wait_until(qapp, lambda: win.state.value_text("active_trace") == "C")
    win.open_menu("TRACE")
    for label in ("CALCULATE\nC", "RETURN", "EFFECT\nC", "RETURN"):
        click(win, label)
    press(win, "ANALYSIS", "PARAMETER")
    click(win, "RETURN")
    assert "not wired yet" not in win.log_view.toPlainText()
