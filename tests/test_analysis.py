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


# ------------------------------------------------------ review fixes (part 3b)
def test_fixed_marker_keys_bring_the_markers_back():
    r = Rig()
    r.osa.single_sweep()
    r.osa.execute(c.PEAK_SEARCH)
    r.osa.measure_width("THRESH")
    r.osa.set_fixed_marker(1)
    assert r.osa.read_state()["analysis"] is None
    r.osa.measure_width("THRESH")
    r.osa.clear_fixed_marker(1)
    assert r.osa.read_state()["analysis"] is None


def test_threshold_is_shown_with_the_decimals_of_its_key():
    from aq6317.instrument.driver import AnalysisResult
    from aq6317.model.state import InstrumentState
    s = InstrumentState()
    s.analysis = AnalysisResult("NOTCH", 3.0, (1550.0, 0.4))
    assert s.analysis_rows()[0][1] == "NOTCH  3.0dB"
    s.analysis = AnalysisResult("THRESH", 3.0, (1550.0, 0.2, 1))
    assert s.analysis_rows()[0][1] == "THRESH  3.00dB"


def test_refused_code_is_named_as_such():
    r = Rig()
    r.sim._set_width = lambda name, value: False        # an older unit without SW
    with pytest.raises(InstrumentError, match="refused SW1"):
        r.osa.measure_width("THRESH")


def test_auto_search_in_repeat_replaces_an_old_result():
    r = laser_rig()
    r.osa.run_analysis1("DFB-LD")
    r.osa.set_toggle(c.AUTO_SEARCH, "ON")
    r.osa.start_sweep("REPEAT")
    r.clock.sleep(3)
    state = r.osa.read_state(quick=True)
    assert state["analysis"] is None and "" in state["markers"]


def test_auto_search_marker_shows_during_repeat():
    """The next sweep clears DT RDY at once, so the end of a sweep is never seen in REPEAT."""
    r = Rig()
    r.osa.set_toggle(c.AUTO_SEARCH, "ON")
    r.osa.start_sweep("REPEAT")
    assert "" not in r.osa.read_state(quick=True)["markers"]        # before the first sweep end: quiet
    r.clock.sleep(3)
    nm, _dbm = r.osa.read_state(quick=True)["markers"][""]
    assert nm == pytest.approx(1550.0, abs=0.02)
    assert not r.warnings


# -------------------------------------------------------------------- ANALYSIS1
def laser_rig(spectrum="DFB laser"):
    r = Rig(spectrum)
    r.osa.single_sweep()
    return r


def test_power_of_the_laser():
    """P = S x Σ(Pi / Ri) (p. 5-45): the -5 dBm laser plus its side modes."""
    r = laser_rig()
    result = r.osa.run_analysis1("POWER")
    assert result.kind == "POWER" and result.threshold is None
    assert result.values[0] == pytest.approx(-5.0, abs=0.02)
    r.osa.set_number(c.POWER_OFFSET, 1.5)
    assert r.osa.run_analysis1("POWER").values[0] == pytest.approx(result.values[0] + 1.5, abs=0.02)
    r.osa.execute(c.LINEAR_SCALE)                                    # PLNW reply in W, shown in dBm
    assert r.osa.run_analysis1("POWER").values[0] == pytest.approx(result.values[0] + 1.5, abs=0.02)


def test_power_between_line_markers():
    r = Rig("FP laser")
    r.osa.set_span(12)
    r.osa.single_sweep()
    r.osa.set_line_marker(1, 1549.6)
    r.osa.set_line_marker(2, 1550.4)
    r.osa.set_toggle(c.SEARCH_BETWEEN_MARKERS, "ON")
    inside = r.osa.run_analysis1("POWER").values[0]
    assert inside == pytest.approx(-10.0, abs=0.05)                  # only the top mode, -10 dBm
    r.osa.set_toggle(c.SEARCH_BETWEEN_MARKERS, "OFF")
    assert r.osa.run_analysis1("POWER").values[0] > inside + 5        # all 13 modes


def test_power_with_both_line_markers_off_the_screen_is_no_result():
    r = laser_rig()
    r.osa.set_line_marker(1, 1600)
    r.osa.set_line_marker(2, 1610)
    r.osa.set_toggle(c.SEARCH_BETWEEN_MARKERS, "ON")
    with pytest.raises(InstrumentError, match="nothing to analyze"):
        r.osa.run_analysis1("POWER")


def test_dfb_ld():
    width, peak_nm, peak_dbm, offset, smsr = laser_rig().osa.run_analysis1("DFB-LD").values
    assert peak_nm == pytest.approx(1550.12, abs=0.01) and peak_dbm == pytest.approx(-5, abs=0.1)
    assert smsr == pytest.approx(35, abs=0.2) and offset == pytest.approx(1.10, abs=0.01)
    assert 0.05 < width < 0.2                                         # -20 dB width of a 0.05 nm line


def test_fp_ld_counts_the_modes():
    r = Rig("FP laser")
    r.osa.set_span(12)
    r.osa.single_sweep()
    width, peak_nm, peak_dbm, mean, total, count = r.osa.run_analysis1("FP-LD").values
    assert count == 13 and mean == pytest.approx(1550, abs=0.05) and 2 < width < 5
    assert total > peak_dbm


def test_led_width_is_the_3_db_width():
    width, *_ = laser_rig("FBG").osa.run_analysis1("LED").values
    assert width == pytest.approx(0.20, abs=0.02)


def test_unknown_analysis1_sends_nothing():
    r = Rig()
    r.io.clear()
    for kind in ("SMSR", "PMD"):
        with pytest.raises(c.RangeError):
            r.osa.run_analysis1(kind)
    assert r.io == []


# ---------------------------------------------------------------- AUTO ANALYSIS
def test_auto_analysis_needs_an_analysis_first():
    r = Rig()
    with pytest.raises(InstrumentError, match="Run SPEC WD or ANALYSIS1 first"):
        r.osa.set_toggle(c.AUTO_ANALYSIS, "ON")


def test_auto_analysis_and_auto_search_switch_each_other_off():
    r = laser_rig("FBG")
    r.osa.measure_width("THRESH")
    r.osa.set_toggle(c.AUTO_SEARCH, "ON")
    r.osa.set_toggle(c.AUTO_ANALYSIS, "ON")
    options = r.osa.read_state()["options"]
    assert options["auto_analysis"] == "ON" and options["auto_search"] == "OFF"
    r.osa.set_toggle(c.AUTO_SEARCH, "ON")
    assert r.osa.read_state()["options"]["auto_analysis"] == "OFF"


def test_auto_analysis_repeats_after_each_sweep():
    r = laser_rig("FBG")
    r.osa.measure_width("THRESH")                                     # TH 10 dB
    r.osa.set_toggle(c.AUTO_ANALYSIS, "ON")
    r.osa.set_number(c.THRESHOLD_TH, 3.0)                              # no measurement by itself
    assert r.osa.read_state()["analysis"].threshold == 10.0
    r.osa.single_sweep()
    result = r.osa.read_state(quick=True)["analysis"]
    assert result.threshold == 3.0 and result.values[1] == pytest.approx(0.20, abs=0.02)


def test_auto_analysis_during_repeat():
    r = laser_rig()
    r.osa.run_analysis1("DFB-LD")
    r.osa.set_toggle(c.AUTO_ANALYSIS, "ON")
    r.osa.start_sweep("REPEAT")
    r.clock.sleep(3)
    r.io.clear()
    assert r.osa.read_state(quick=True)["analysis"].kind == "DFB-LD"
    assert c.ANALYSIS_QUERY in [t.split(" ->")[0] for t in r.io]


def test_failed_auto_analysis_is_reported_once():
    r = laser_rig("FBG")
    r.osa.measure_width("THRESH")
    r.osa.set_toggle(c.AUTO_ANALYSIS, "ON")
    r.osa.set_center(1300)                                            # nothing but noise: no width
    r.osa.start_sweep("REPEAT")
    r.clock.sleep(5)
    assert r.osa.read_state(quick=True)["analysis"] is None
    r.clock.sleep(2)
    r.osa.read_state(quick=True)
    assert len([w for w in r.warnings if w.startswith("AUTO ANALYSIS")]) == 1


def test_failed_auto_analysis_is_not_also_a_command_error():
    """ANA? with no result gets no reply, which also sets CMDERR: one message is enough."""
    r = laser_rig("FBG")
    r.osa.measure_width("THRESH")
    r.osa.set_toggle(c.AUTO_ANALYSIS, "ON")
    r.osa.set_center(1300)                                            # nothing but noise: no width
    r.osa.single_sweep()
    assert r.osa.read_state(quick=True)["analysis"] is None
    r.osa.poll()
    assert [w for w in r.warnings if w.startswith("AUTO ANALYSIS")]
    assert not [w for w in r.warnings if "CMDERR" in w]


# ------------------------------------------------------------- window (part 3b)
def test_analysis1_power_and_its_parameter(qapp, win):
    win.answers["ask_choice"] = "POWER"
    press(win, "ANALYSIS", "ANALYSIS1")
    wait_until(qapp, lambda: win.display.marker_labels[0].text() == "POWER")
    assert win.display.marker_names[1].text() == "POWER:"
    assert win.state.value_text("analysis_kind") == "ANALYSIS1"
    assert not any(line.isVisible() for line in win.display.width_markers)
    press(win, "ANALYSIS", "PARAMETER")
    assert win.softkeys.current.name == "POWER"
    win.answers["ask_number"] = 1.0
    click(win, "PWR OFSET")
    wait_until(qapp, lambda: win.state.value_text("pwr_offset") == "1.00dB")


def test_fp_ld_has_no_parameter_menu_in_this_version(qapp, win):
    win.answers["ask_choice"] = "FP-LD"
    press(win, "ANALYSIS", "ANALYSIS1")
    wait_until(qapp, lambda: win.display.marker_labels[0].text() == "FP-LD")
    win.open_menu("ANALYSIS")
    parameter = next(b for b in win.softkeys.buttons if b.property("key_label") == "PARAMETER")
    assert not parameter.isEnabled()


def test_auto_analysis_flag(qapp, win):
    win._on_function_key("ANALYSIS")                                 # SPEC WD first
    wait_until(qapp, lambda: win.display.marker_names[0].text() == "SPEC WD:")
    press(win, "ANALYSIS", "AUTO\nANALYSIS")
    wait_until(qapp, lambda: win.display.lbl_flags.isVisible())
    assert win.display.lbl_flags.text().strip() == "AUT ANA"


def test_an_old_command_error_is_not_blamed_on_the_analysis():
    r = laser_rig("FBG")
    r.transport.write("XYZ1")                                         # an earlier wrong code
    assert r.osa.measure_width("THRESH").kind == "THRESH"
    assert any("CMDERR" in w for w in r.warnings)


def test_screen_edges_keep_two_decimals():
    """SPAN? has one decimal; the edges come from STAWL? and STPWL?."""
    r = Rig()
    r.osa.set_start(1541.18)
    r.osa.set_stop(1553.69)
    state = r.osa.read_state(quick=True)
    assert state["center_nm"] - state["span_nm"] / 2 == pytest.approx(1541.18, abs=1e-6)
    assert state["center_nm"] + state["span_nm"] / 2 == pytest.approx(1553.69, abs=1e-6)
    assert not r.warnings
