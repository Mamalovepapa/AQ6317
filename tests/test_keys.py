"""PLAN step 4: the SWEEP / CENTER / SPAN / LEVEL / SETUP soft keys control the (simulated) analyzer."""

import re

import numpy as np
import pytest
from helpers import wait_until
from PySide6.QtWidgets import QDialogButtonBox

from aq6317.instrument import commands as c
from aq6317.ui import key_actions as ka
from aq6317.ui import main_window, value_entry
from aq6317.ui.menus import MENUS, PULSE_MENU, NOT_IN_VERSION, walk

WIRED_MENUS = ("CENTER", "SPAN", "LEVEL", "SETUP")


def all_keys(menu):
    return [(m.name, k) for m in walk(menu) for page in m.pages for k in page if k is not None]


# ------------------------------------------------------------------- the table
def test_every_wired_key_exists_and_is_enabled():
    keys = {(m, k.label): k for name in MENUS for m, k in all_keys(MENUS[name])}
    for (menu, label), action in ka.ACTIONS.items():
        assert (menu, label) in keys, (menu, label)
        assert keys[(menu, label)].phase1, (menu, label)


def test_every_phase1_key_of_the_five_menus_is_wired_or_listed():
    """What is left for step 5 is named here, so nothing is forgotten silently."""
    left = {("SWEEP", "SWEEP\nMKR L1-L2")}                       # needs line markers (step 5)
    navigation = {"RETURN", "MORE"}
    for name in ("SWEEP", *WIRED_MENUS):
        for menu, key in all_keys(MENUS[name]):
            if not key.phase1 or key.label in navigation:
                continue
            wired = (menu, key.label) in ka.ACTIONS or (menu == "SWEEP" and key.label in
                                                          ("AUTO", "REPEAT", "SINGLE", "STOP"))
            assert wired or (menu, key.label) in left, (menu, key.label)
    pulse = [k.label for k in PULSE_MENU.pages[0] if not k.phase1]
    assert pulse == ["PEAK HOLD\nMODE"]                          # reply of PLMOD? is not clear (VERIFY)


def test_unclear_keys_are_greyed_with_a_reason():
    base = next(k for _m, k in all_keys(MENUS["LEVEL"]) if k.label == "BASE LVL")
    assert not base.phase1 and NOT_IN_VERSION


def test_presets_match_their_labels():
    for label, nm in ka.CENTER_PRESETS.items():
        assert float(re.search(r"([\d.]+)nm", label).group(1)) == nm
        c.CENTER.check(nm)


# --------------------------------------------------------------------- dialogs
def test_number_dialog_refuses_illegal_values(qapp):
    d = value_entry.NumberDialog("Center wavelength", c.CENTER, "1550.00")
    ok = d.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert ok.isEnabled() and d.value == 1550.0
    assert "600 to 1750 nm" in d.hint.text()
    for text, message in (("2000", "outside"), ("abc", "Not a number"), ("", ""), ("1e999", "not a number")):
        d.edit.setText(text)
        assert not ok.isEnabled() and d.value is None and message in d.problem.text(), text
    d.edit.setText("1310,5")                                     # a decimal comma is fine
    assert ok.isEnabled() and d.value == 1310.5


def test_start_must_stay_below_stop(qapp, win):
    """START / STOP are legal numbers on their own but must also fit each other (p. 5-9)."""
    for key, bad, good, reason in (("START WL", "1600", "1540", "must be below"),
                                   ("STOP WL", "1500", "1560", "must be below"),
                                   ("START WL", "100", "1500", "Span")):      # span above 1200 nm
        press(win, "CENTER", key)
        _name, (title, command, current, also) = win.asked[-1]
        d = value_entry.NumberDialog(title, command, current, None, also)
        d.edit.setText(bad)
        assert d.value is None and reason in d.problem.text(), (key, bad, d.problem.text())
        d.edit.setText(good)
        assert d.value == float(good)


def test_number_dialog_hints(qapp):
    assert "0 nm" in value_entry.range_text(c.SPAN)
    assert "0 = AUTO" in value_entry.range_text(c.SAMPLING)


def test_linear_level_dialog(qapp):
    d = value_entry.LinearLevelDialog("Reference level", c.linear_level(5e-6))
    ok = d.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert ok.isEnabled() and d.value == pytest.approx(5e-6) and d.unit.currentText() == "µW"
    d.edit.setText("2.5")
    d.unit.setCurrentText("nW")
    assert d.value == pytest.approx(2.5e-9)
    d.edit.setText("500")
    d.unit.setCurrentText("mW")
    assert not ok.isEnabled()                                    # mW goes up to 100
    d.edit.setText("0.5")
    d.unit.setCurrentText("pW")
    assert not ok.isEnabled()


# --------------------------------------------------------------------- window
@pytest.fixture
def win(qapp, window, monkeypatch):
    """Connected window; the dialogs answer with `win.answers` instead of waiting for a click."""
    window.answers = {}
    window.asked = []
    for name in ("ask_number", "ask_linear_level", "ask_choice"):
        def fake(*args, _name=name):
            window.asked.append((_name, args[1:]))
            return window.answers.get(_name)
        monkeypatch.setattr(value_entry, name, fake)
    window.actions_by_name["Connect"].trigger()
    wait_until(qapp, lambda: window.is_connected and window.display.curves["A"].getData()[0] is not None)
    return window


def press(win, menu, label):
    win.open_menu(menu)
    for _ in range(3):
        for b in win.softkeys.buttons:
            if b.property("key_label") == label:
                b.click()
                return
        win.softkeys.more.click()
    raise AssertionError(f"{label} not found in {menu}")


def log_has(win, text):
    return text in win.log_view.toPlainText()


def test_center_and_span_update_the_screen(qapp, win):
    win.answers["ask_number"] = 1310.0
    press(win, "CENTER", "CENTER")
    wait_until(qapp, lambda: win.display.condition_labels["CENTER"].text() == "1310.00nm")
    assert log_has(win, "CTRWL1310.00") and log_has(win, "CTRWL? -> 1310.00")
    win.answers["ask_number"] = 2.0
    press(win, "SPAN", "SPAN")
    wait_until(qapp, lambda: win.display.condition_labels["SPAN"].text() == "2.0nm")
    assert win.display.axis_labels["div"].text() == "0.20"
    assert win.display.condition_labels["START"].text() == "1309.00nm"
    assert win.softkeys.buttons[0].value == "2.0nm"


def test_start_and_stop_change_center_and_span(qapp, win):
    win.answers["ask_number"] = 1540.0
    press(win, "CENTER", "START WL")
    wait_until(qapp, lambda: win.display.condition_labels["START"].text() == "1540.00nm")
    assert win.display.condition_labels["STOP"].text() == "1555.00nm"
    assert win.display.condition_labels["SPAN"].text() == "15.0nm"


def test_cancel_sends_nothing(qapp, win):
    win.answers["ask_number"] = None
    before = win.log_view.toPlainText()
    press(win, "CENTER", "CENTER")
    qapp.processEvents()
    assert win.log_view.toPlainText() == before and win.asked[-1][0] == "ask_number"


def test_keys_need_a_connection(qapp, window, monkeypatch):
    monkeypatch.setattr(value_entry, "ask_number", lambda *a: pytest.fail("dialog opened"))
    press(window, "CENTER", "CENTER")
    assert "Not connected" in window.status_labels["message"].text()


def test_resolution_offers_only_legal_steps(qapp, win):
    win.answers["ask_choice"] = "0.1"
    press(win, "SETUP", "RESOLN")
    name, args = win.asked[-1]
    assert args[2] == ["0.01", "0.02", "0.05", "0.1", "0.2", "0.5", "1", "2"] and args[3] == "0.05"
    wait_until(qapp, lambda: win.display.setting_labels["RES"].text() == "0.10")
    assert log_has(win, "RESLN0.10")


def test_sensitivity_pick(qapp, win):
    win.answers["ask_choice"] = "HIGH1"
    press(win, "SETUP", "SENS")
    wait_until(qapp, lambda: win.display.setting_labels["SENS"].text() == "HIGH1")
    assert log_has(win, "SHI1")


def test_average_and_sampling_points(qapp, win):
    """TEST_CHECKLIST 8: AVG 10, SMPL 501 -> the trace has 501 points."""
    win.answers["ask_number"] = 10
    press(win, "SETUP", "AVERAGE\nTIMES")
    win.answers["ask_number"] = 501
    press(win, "SETUP", "SAMPLING\nPT")
    wait_until(qapp, lambda: win.display.setting_labels["SMPL"].text() == "501")
    win.display.sweep_buttons["SGL"].click()
    wait_until(qapp, lambda: len(win.display.curves["A"].getData()[0]) == 501, timeout=15)
    assert win.display.setting_labels["AVG"].text() == "10"
    press(win, "SETUP", "SAMPLING\nAUTO")
    wait_until(qapp, lambda: win.display.setting_labels["SMPL"].text() == "AUTO")
    assert win.state.value_text("sampling_mode") == "AUTO"


def test_ref_level_and_log_scale(qapp, win):
    win.answers["ask_number"] = -30.0
    press(win, "LEVEL", "REF LEVEL")
    wait_until(qapp, lambda: win.display.lbl_ref.text() == "-30.0")
    win.answers["ask_number"] = 5.0
    press(win, "LEVEL", "LOG SCALE")
    wait_until(qapp, lambda: win.display.setting_labels["dB/D"].text() == "5.0")
    (y0, y1) = win.display.plot.getPlotItem().vb.viewRange()[1]
    assert (y0, y1) == pytest.approx((-60.0, -20.0))                 # REF -30 is 2 divisions below the top
    assert win.softkeys.buttons[0].value == "-30.0dBm"


def test_linear_scale(qapp, win):
    """TEST_CHECKLIST 6: REF level, LIN scale."""
    press(win, "LEVEL", "LIN SCALE")
    wait_until(qapp, lambda: win.state.is_linear)
    assert win.display.lbl_unit.text() == "µW"          # the simulator's REF is -10 dBm = 100 µW
    assert win.display.setting_units["dB/D"].text() == ""
    assert win.display.lbl_ref.text() == "100"
    assert win.softkeys.buttons[2].latched
    win.answers["ask_linear_level"] = 5e-6
    press(win, "LEVEL", "REF LEVEL")
    wait_until(qapp, lambda: win.display.lbl_ref.text() == "5.00")
    assert log_has(win, "REFLU5.00")
    win.display.sweep_buttons["SGL"].click()
    wait_until(qapp, lambda: win.display.sweep_buttons["SGL"].isChecked() is False and
               win.display.curves["A"].getData()[1] is not None and
               np.nanmax(win.display.curves["A"].getData()[1]) > 1)       # peak above 1 µW (-30 dBm)
    peak = np.nanmax(win.display.curves["A"].getData()[1])
    assert peak == pytest.approx(10.0, abs=0.2)                         # -20 dBm = 10 µW, axis in µW
    win.answers["ask_number"] = 10.0
    press(win, "LEVEL", "LOG SCALE")
    wait_until(qapp, lambda: not win.state.is_linear)
    assert win.display.lbl_unit.text() == "dBm"


def test_peak_to_center_ref_and_span(qapp, win):
    win.answers["ask_number"] = 1548.0
    press(win, "CENTER", "CENTER")
    win.display.sweep_buttons["SGL"].click()
    wait_until(qapp, lambda: win.display.condition_labels["CENTER"].text() == "1548.00nm"
               and not win.display.sweep_buttons["SGL"].isChecked() and win.state.sweep_state == "STOP")
    wait_until(qapp, lambda: np.nanmax(win.display.curves["A"].getData()[1]) > -30)
    press(win, "CENTER", "PEAK\n→CENTER")
    wait_until(qapp, lambda: win.display.condition_labels["CENTER"].text() == "1550.00nm")
    press(win, "LEVEL", "PEAK\n→REF LEVEL")
    wait_until(qapp, lambda: win.display.lbl_ref.text() in ("-20.0", "-19.9", "-20.1"))
    press(win, "SPAN", "Δλ→SPAN")
    wait_until(qapp, lambda: float(win.display.condition_labels["SPAN"].text()[:-2]) < 3)


def test_wired_toggle_follows_the_analyzer(qapp, win):
    press(win, "CENTER", "AUTO\nCENTER")
    key = next(b for b in win.softkeys.buttons if b.property("key_label") == "AUTO\nCENTER")
    assert key.value == "OFF"                                    # not flipped by the click itself
    wait_until(qapp, lambda: key.value == "ON")
    assert log_has(win, "ATCTR1") and log_has(win, "ATCTR? -> 1")
    press(win, "CENTER", "AUTO\nCENTER")
    wait_until(qapp, lambda: key.value == "OFF")


def test_unit_toggle_changes_the_screen_unit(qapp, win):
    press(win, "LEVEL", "dBm\ndBm/nm")
    wait_until(qapp, lambda: win.display.lbl_unit.text() == "dBm/nm")
    assert log_has(win, "LSUNT1")


def test_pulse_light_and_its_sub_menu(qapp, win):
    press(win, "SETUP", "PLS LIGHT\nMEASURE")
    assert win.softkeys.title.text() == "PLS LIGHT"               # the sub-level opened as well
    wait_until(qapp, lambda: win.state.value_text("light_mode") == "PLS")
    next(b for b in win.softkeys.buttons if b.property("key_label") == "EXT TRG\nMODE").click()
    wait_until(qapp, lambda: win.state.value_text("pulse_mode") == "EXT TRG")
    assert next(b for b in win.softkeys.buttons if b.property("key_label") == "EXT TRG\nMODE").latched
    peak_hold = next(b for b in win.softkeys.buttons if b.property("key_label") == "PEAK HOLD\nMODE")
    assert not peak_hold.isEnabled()


def test_sweep_interval_entry(qapp, win):
    win.answers["ask_number"] = 5
    press(win, "SWEEP", "SWP INTVL")
    wait_until(qapp, lambda: win.softkeys.buttons[7].value == "5s")
    assert log_has(win, "SWPI5")


def test_out_of_range_never_reaches_the_analyzer(qapp, win):
    """The dialog refuses it; even a wrong call from code is stopped by the driver."""
    win.worker.call("set_center", 2000.0)
    wait_until(qapp, lambda: "outside 600 to 1750" in win.status_labels["message"].text())
    assert not log_has(win, "CTRWL2000")


def test_values_survive_a_reconnect(qapp, win):
    win.answers["ask_number"] = 1310.0
    press(win, "CENTER", "CENTER")
    wait_until(qapp, lambda: win.display.condition_labels["CENTER"].text() == "1310.00nm")
    win.actions_by_name["Disconnect"].trigger()
    wait_until(qapp, lambda: not win.is_connected)
    win.actions_by_name["Connect"].trigger()                    # a new simulator starts at 1550
    wait_until(qapp, lambda: win.is_connected and win.display.condition_labels["CENTER"].text() == "1550.00nm")
