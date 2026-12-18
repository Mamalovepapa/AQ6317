"""PLAN step 5, part 3a: spectral width (SPEC WD, SPEC THR, PARAMETER) and notch width."""

import numpy as np
import pytest
from helpers import press, wait_until
from test_instrument import Rig

from aq6317.instrument import commands as c
from aq6317.instrument.driver import InstrumentError, parse_fields
from aq6317.instrument.simulator import notch_width, spectral_width

SETTINGS = {"ENVT1": 3.0, "ENVT2": 10.0, "ENVK": 1.0, "THRTH": 3.0, "THRK": 1.0, "MODFT": 0,
            "RMSTH": 20.0, "RMSK": 2.35, "PRMTH": 20.0, "PRMK": 2.35}
WL = np.round(np.linspace(1545, 1555, 10001), 3)


def line(center, fwhm, dbm):
    return 10 ** (dbm / 10) * np.exp(-4 * np.log(2) * ((WL - center) / fwhm) ** 2)


def db(power):
    return 10 * np.log10(power + 1e-9)            # floor at -90 dBm


def width(method, level, **changes):
    return spectral_width(method, WL, level, {**SETTINGS, **changes}, 3.0)


# ------------------------------------------------------------------ algorithms
def test_threshold_width_of_one_line_is_its_full_width():
    level = db(line(1550, 0.2, -20))
    mean, w, n = width("THRESH", level)
    assert mean == pytest.approx(1550, abs=1e-3) and w == pytest.approx(0.2, abs=2e-3) and n == 1
    assert width("THRESH", level, THRK=2.0)[1] == pytest.approx(0.4, abs=4e-3)     # x K (p. 5-181 3))
    assert width("THRESH", level, THRTH=20.0)[1] > 0.4                              # deeper: wider


def test_threshold_with_several_modes_uses_the_outer_ones():
    """p. 5-181: the outermost mode peaks above TH; MODE FIT ON = the peaks themselves."""
    level = db(line(1549, 0.05, -26) + line(1550, 0.05, -20) + line(1551, 0.05, -24) + line(1552, 0.05, -40))
    mean, w, n = width("THRESH", level, THRTH=10.0, MODFT=1)
    assert (mean, w, n) == (pytest.approx(1550), pytest.approx(2.0, abs=2e-3), 3)
    outer = width("THRESH", level, THRTH=10.0, MODFT=0)
    assert outer[1] > 2.0 and outer[1] < 2.1                   # the crossings just outside both peaks


def test_envelope_follows_the_line_between_mode_peaks():
    """p. 5-180: the straight line between peaks crosses TH1; no crossing: the outer peak."""
    level = db(line(1548, 0.02, -30) + line(1549, 0.02, -24) + line(1550, 0.02, -20)
               + line(1551, 0.02, -21) + line(1552, 0.02, -22))
    mean, w, n = width("ENVELOPE", level, ENVT1=6.0, ENVT2=20.0)
    # left: from -20 (1550) to -24 (1549) stays above -26, then to -30 (1548) it crosses at 1548.333
    # right: never below -26, so the outer peak 1552 is the edge
    assert w == pytest.approx(1552 - (1549 - 2 / 6), abs=2e-3) and n == 5
    assert width("ENVELOPE", level, ENVT1=6.0, ENVT2=5.0)[2] == 4                # TH2 limits the modes


def test_rms_of_a_gaussian_line():
    """p. 5-182: K x sigma; K = 2.35 gives the full width at half maximum of a Gaussian line."""
    mean, w, n = width("RMS", db(line(1550, 0.2, -20)))
    assert mean == pytest.approx(1550, abs=1e-3) and w == pytest.approx(0.2, rel=0.03) and n == 0


def test_peak_rms_uses_only_mode_peaks():
    level = db(line(1549, 0.02, -20) + line(1551, 0.02, -20))
    mean, w, n = width("PEAK RMS", level, PRMK=1.0)
    assert mean == pytest.approx(1550, abs=1e-3) and w == pytest.approx(1.0, abs=1e-3) and n == 2


def test_notch_peak_and_bottom():
    """p. 5-183, 5-184."""
    level = db(1e-3 * (1 - 0.99 * np.exp(-4 * np.log(2) * ((WL - 1550) / 0.4) ** 2)))   # 0 dBm, 20 dB deep
    center, w = notch_width(WL, level, 3.0, "PEAK")
    assert center == pytest.approx(1550, abs=1e-3) and 0.3 < w < 0.4
    center, w = notch_width(WL, level, 3.0, "BOTTOM")
    assert center == pytest.approx(1550, abs=1e-3) and 0 < w < 0.1
    assert notch_width(WL, level, 30.0, "PEAK") is None                       # not that deep


def test_nothing_to_measure():
    edge = db(line(1556, 2, -20))                         # the peak is off the right edge
    assert width("THRESH", edge) is None
    assert notch_width(WL, edge, 3.0, "PEAK") is None     # the lowest point is the left edge


# ------------------------------------------------------------------- simulator
def test_simulator_reply_and_settings():
    r = Rig()
    r.osa.single_sweep()
    t = r.transport
    t.write("SW1")
    assert t.query("SW?").strip() == "1"
    fields = t.query("ANA?").strip().split(",")
    assert len(fields) == 3 and fields[0] == "1550.000" and fields[2] == "001"     # ****.***,****.***,***
    t.write("SWTHR5.00")                                  # threshold + measure
    assert t.query("THRTH?").strip() == "5.00"
    t.write("ENVT12.50")                                  # the code ends in a digit
    assert t.query("ENVT1?").strip() == "2.50" and t.query("ENVT2?").strip() == "10.00"
    t.write("SW4")
    assert len(t.query("ANA?").split(",")) == 2           # notch: center, width


def test_simulator_refuses_wrong_values():
    r = Rig()
    for code in ("SW5", "SWTHR60.00", "ENVT1abc"):
        r.transport.write(code)
        assert r.osa.poll() & c.STB_CMDERR, code


# ---------------------------------------------------------------------- driver
def test_fbg_width_at_3_db():
    """TEST_CHECKLIST 12: the FBG is about 0.20 nm wide at 3 dB."""
    r = Rig()
    r.osa.single_sweep()
    r.osa.measure_width("THRESH")
    result = r.osa.set_spec_threshold(3.0)
    assert result.kind == "THRESH" and result.threshold == 3.0
    assert result.values[0] == pytest.approx(1550.0, abs=0.01)
    assert result.values[1] == pytest.approx(0.20, abs=0.02)
    assert r.osa.read_state()["analysis"] == result
    assert not r.warnings


def test_notch_threshold_has_no_measuring_code():
    r = Rig("Notch filter")
    r.osa.single_sweep()
    r.osa.measure_width("NOTCH")
    r.io.clear()
    result = r.osa.set_spec_threshold(3.0)
    writes = [t for t in r.io if "->" not in t]
    assert writes == ["NCHTH3.0", "SW4"]
    assert result.values[1] == pytest.approx(0.40, abs=0.02)


def test_threshold_out_of_range_sends_nothing():
    r = Rig()
    r.osa.measure_width("RMS")
    r.io.clear()
    with pytest.raises(c.RangeError):
        r.osa.set_spec_threshold(60)
    assert not [t for t in r.io if "->" not in t]
    with pytest.raises(c.RangeError):
        r.osa.measure_width("FLAT")


def test_no_result_is_an_error_not_an_old_value():
    r = Rig("Notch filter")                               # flat top: no 3 dB edges
    r.osa.single_sweep()
    with pytest.raises(InstrumentError, match="no result"):
        r.osa.measure_width("ENVELOPE")
    assert r.osa.read_state()["analysis"] is None
    assert not any(t.startswith("ANA?") for t in r.io)


def test_markers_replace_the_result():
    r = Rig()
    r.osa.single_sweep()
    r.osa.measure_width("THRESH")
    r.osa.execute(c.PEAK_SEARCH)
    assert r.osa.read_state()["analysis"] is None
    r.osa.measure_width("THRESH")
    r.osa.clear_markers()
    assert r.osa.read_state()["analysis"] is None


def test_state_reads_the_settings_of_the_selected_method():
    r = Rig()
    r.osa.measure_width("THRESH")
    r.osa.set_toggle(c.MODE_FIT, "ON")
    state = r.osa.read_state()
    assert state["key_values"]["spec_width_method"] == "THRESH"
    assert state["key_values"]["thr_th"] == state["key_values"]["spec_threshold"] == "10.00dB"
    assert state["options"]["mode_fit"] == "ON"
    assert "env_th1" not in state["key_values"]          # only the selected method is read


def test_sweep_end_seen_during_a_measurement_is_kept():
    r = Rig()
    r.osa.start_sweep("SINGLE")
    r.clock.sleep(5)                                      # the sweep has ended
    r.osa.measure_width("THRESH")                         # its serial poll sees the sweep end
    assert r.osa.sweep_finished()
    assert not r.warnings


def test_reply_with_the_wrong_number_of_fields():
    assert parse_fields(" 1550.000,0000.206,001", 3, "ANA?") == (1550.0, 0.206, 1.0)
    with pytest.raises(InstrumentError):
        parse_fields("1550.000,0000.206", 3, "ANA?")


# ---------------------------------------------------------------------- window
def click(win, label):
    for b in win.softkeys.buttons:
        if b.property("key_label") == label:
            b.click()
            return
    raise AssertionError(f"{label} not on the screen")


def test_spec_wd_and_spec_thr_show_the_result(qapp, win):
    win.answers["ask_choice"] = "THRESH"
    press(win, "ANALYSIS", "SPEC WD")
    wait_until(qapp, lambda: win.display.marker_names[0].text() == "SPEC WD:")
    assert win.state.value_text("spec_width_method") == "THRESH"
    win.answers["ask_number"] = 3.0
    press(win, "ANALYSIS", "SPEC THR")
    wait_until(qapp, lambda: win.display.marker_labels[0].text() == "THRESH  3.00dB")
    assert win.display.marker_names[2].text().startswith("Δλ")
    assert float(win.display.marker_labels[2].text()[:-2]) == pytest.approx(0.20, abs=0.02)
    assert win.display.marker_names[3].text().startswith("MODE")
    assert all(line.isVisible() for line in win.display.width_markers)
    assert win.state.value_text("spec_threshold") == "3.00dB"


def test_parameter_menu_follows_the_method(qapp, win):
    win.answers["ask_choice"] = "NOTCH"
    press(win, "ANALYSIS", "SPEC WD")
    wait_until(qapp, lambda: win.state.value_text("spec_width_method") == "NOTCH")
    press(win, "ANALYSIS", "PARAMETER")
    assert win.softkeys.current.name == "NOTCH"
    win.answers["ask_number"] = 6.0
    click(win, "NOTCH TH")
    wait_until(qapp, lambda: win.state.value_text("notch_th") == "6.0dB")
    click(win, "PEAK\nBOTTOM")
    wait_until(qapp, lambda: win.state.value_text("notch_side") == "BOTTOM")


def test_function_key_runs_the_width_and_all_marker_clear_removes_it(qapp, win):
    win._on_function_key("ANALYSIS")
    wait_until(qapp, lambda: win.display.marker_names[0].text() == "SPEC WD:")
    assert win.display.marker_labels[0].text().startswith("ENVELOPE")
    press(win, "ANALYSIS", "ALL MKR\nCLEAR")
    wait_until(qapp, lambda: win.display.marker_names[0].text() != "SPEC WD:")
    assert not any(line.isVisible() for line in win.display.width_markers)
