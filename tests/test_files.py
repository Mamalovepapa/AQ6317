"""PLAN step 6: trace CSV files, the FBG report, Save / Load from the window, the model setting."""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest
from helpers import wait_until
from test_instrument import Rig

from aq6317.instrument import commands as c
from aq6317.instrument.driver import REFLECTION, InstrumentError
from aq6317.report.fbg_report import NOT_GIVEN, FbgReport
from aq6317.report.trace_csv import TraceFile, TraceFileError, read_trace, write_trace
from aq6317.ui import files
from aq6317.ui.connection_dialog import AUTO_MODEL, ConnectionDialog, ConnectionSettings


def _trace(points: int = 5) -> TraceFile:
    wl = np.linspace(1549.0, 1551.0, points)
    level = np.full(points, -60.0)
    level[points // 2] = -20.123
    level[0] = -210.0                                  # no data stays as the analyzer sent it
    return TraceFile("A", wl, level, "dBm", {"Model": "AQ6317B", "Center (nm)": "1550.000"})


@pytest.fixture
def settings(tmp_path):
    from PySide6.QtCore import QSettings
    return QSettings(str(tmp_path / "test.ini"), QSettings.Format.IniFormat)


# ------------------------------------------------------------------ trace CSV
def test_a_saved_trace_reads_back_the_same(tmp_path):
    path = tmp_path / "a.csv"
    write_trace(path, _trace(1001))
    back = read_trace(path)
    assert back.trace == "A" and back.unit == "dBm"
    assert back.settings == {"Model": "AQ6317B", "Center (nm)": "1550.000"}
    np.testing.assert_allclose(back.wavelength, np.linspace(1549.0, 1551.0, 1001), atol=5e-4)
    assert back.level[0] == -210.0 and back.level[500] == pytest.approx(-20.123)


def test_the_file_is_two_columns_that_excel_reads(tmp_path):
    path = tmp_path / "a.csv"
    write_trace(path, _trace())
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "AQ6317 trace,A"
    assert "Points,5" in lines
    data = lines[lines.index("Wavelength (nm),Level (dBm)") + 1:]
    assert len(data) == 5 and data[0] == "1549.000,-210.000"
    assert all(len(line.split(",")) == 2 for line in lines if line)


def test_a_missing_row_is_an_error_not_padded(tmp_path):
    path = tmp_path / "a.csv"
    write_trace(path, _trace())
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
    with pytest.raises(TraceFileError, match="5 points but has 4"):
        read_trace(path)


@pytest.mark.parametrize("text, why", [
    ("", "not a trace file"),
    ("Wavelength,Level\n1550,-20\n", "not a trace file"),
    ("AQ6317 trace,A\nPoints,1\n\nWavelength (nm),Level (dBm)\n1550,abc\n", "two numbers"),
    ("AQ6317 trace,A\n\nWavelength (nm),Level (dBm)\n1550,-20\n", "number of points"),
    ("AQ6317 trace,A\nPoints,1\n\n1550,-20\n", "data header"),
    ("AQ6317 trace,A\nPoints,0\n\nWavelength (nm),Level (dBm)\n", "no data rows"),
])
def test_files_that_are_not_traces_are_refused(tmp_path, text, why):
    path = tmp_path / "bad.csv"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(TraceFileError, match=why):
        read_trace(path)


# ------------------------------------------------------------------ FBG report
def test_the_report_has_the_fields_of_the_old_program(tmp_path):
    r = FbgReport(center_nm=1550.0012, fwhm_nm=0.2061, reflectivity_pct=99.5, loss_db=0.25, maker="O/E",
                  grating_length_mm=10, fiber_length_m=1.5, tested_at=datetime(2026, 12, 22, 18, 5),
                  model="AQ6317B", trace="A", method="SPEC WD THRESH 3.00 dB, K 1.00")
    path = tmp_path / "r.txt"
    r.write(path)
    raw = path.read_bytes()
    assert b"\r\n" in raw and b"\n\n" not in raw.replace(b"\r\n", b"")
    text = raw.decode("utf-8")
    for line in ("Maker", "Grating length     10.0 mm", "Fiber length       1.50 m",
                 "Center wavelength  1550.001 nm", "Bandwidth (FWHM)   0.206 nm",
                 "Reflectivity       99.50 %", "Loss               0.25 dB", "Date / time        2026-12-22 18:05"):
        assert line in text
    assert "SPEC WD THRESH 3.00 dB, K 1.00" in text and "AQ6317B" in text


def test_a_value_not_given_is_not_written_as_zero():
    text = FbgReport().text()
    assert f"Reflectivity       {NOT_GIVEN}" in text and "0.00 %" not in text


# ------------------------------------------------------------------ driver
def test_fbg_measure_is_thresh_3db_with_k_1():
    rig = Rig()
    rig.sim.receive("THRK2.00,MODFT1\r\n")                  # the user had set other values
    result = rig.osa.measure_fbg(REFLECTION)
    center, fwhm = result.center_nm, result.fwhm_nm
    assert "THRESH 3.00 dB" in result.method
    assert center == pytest.approx(1550.0, abs=0.01)
    assert fwhm == pytest.approx(np.hypot(0.2, 0.05), abs=0.02)     # the FBG widened by RES 0.05 nm
    sent = [t for t in rig.io if "->" not in t]
    assert sent[-4:] == ["THRK1.00", "MODFT0", "MKUNT0", "SWTHR3.00"]       # MKUNT0: once, ANA? in nm


def test_fbg_measure_leaves_right_settings_alone():
    rig = Rig()
    rig.osa.measure_fbg(REFLECTION)
    rig.io.clear()
    rig.osa.measure_fbg(REFLECTION)
    assert [t for t in rig.io if "->" not in t] == ["SWTHR3.00"]


def test_fbg_measure_without_a_peak_says_so():
    rig = Rig("Notch filter")                                  # flat top: no 3 dB edges on the screen
    rig.osa.single_sweep()
    with pytest.raises(InstrumentError, match="no result"):
        rig.osa.measure_fbg(REFLECTION)


@pytest.mark.parametrize("chosen, idn, expected, warned", [
    ("", True, "AQ6317B", ""),
    ("AQ6317", True, "AQ6317B", "Connection settings say AQ6317"),
    ("AQ6317", False, "AQ6317", "using the model chosen"),
    ("", False, "AQ6317 (not identified)", "can be chosen in Connection settings"),
])
def test_the_model_comes_from_idn_else_from_the_setting(chosen, idn, expected, warned):
    rig = Rig(connect=False)
    if not idn:
        del rig.sim._queries[c.IDENTIFY]
    assert rig.osa.connect(1, 1000, chosen) == expected
    assert (warned in " ".join(rig.warnings)) if warned else not any("*IDN" in w or "model" in w for w in rig.warnings)


def test_the_model_setting_is_only_for_gpib(qapp):
    d = ConnectionDialog(ConnectionSettings(demo=True))
    assert not d.model.isEnabled() and d.model.currentText() == AUTO_MODEL
    d.mode.setCurrentIndex(1)
    d.model.setCurrentText("AQ6317")
    assert d.model.isEnabled() and d.result_settings().model == "AQ6317"
    d.model.setCurrentText(AUTO_MODEL)
    assert d.result_settings().model == ""


def test_the_model_setting_is_remembered(qapp, settings):
    from aq6317.ui.main_window import MainWindow
    w = MainWindow(settings=settings)
    w.apply_connection_settings(ConnectionSettings(demo=False, address=3, model="AQ6317"))
    assert MainWindow(settings=settings).connection.model == "AQ6317"
    assert "model AQ6317" in w.status_labels["message"].text()


# ------------------------------------------------------------------ window
@pytest.fixture
def saved(win, tmp_path, monkeypatch):
    """The file dialogs answer with a file in tmp_path."""
    win.open_path = None
    monkeypatch.setattr(files, "ask_save_path", lambda p, title, folder, name, f: tmp_path / name)
    monkeypatch.setattr(files, "ask_open_path", lambda p, title, folder, f: win.open_path)
    return tmp_path


def _sweep(qapp, win):
    """SINGLE, then wait for the data read at its end (state STOP alone may still be the old state)."""
    read = []
    win.worker.trace_ready.connect(lambda name, *_: read.append(name))
    win._on_sweep_key("SINGLE")
    wait_until(qapp, lambda: "A" in read and win.state.sweep_state == "STOP", 15)


def test_save_csv_writes_the_trace_as_read(qapp, win, saved):
    _sweep(qapp, win)
    win.save_csv()
    (path,) = saved.glob("AQ6317_A_*.csv")
    t = read_trace(path)
    wl, level = win.trace_book.data("A")
    assert t.trace == "A" and t.unit == "dBm" and len(t.level) == len(level)
    np.testing.assert_allclose(t.level, level, atol=6e-4)
    np.testing.assert_allclose(t.wavelength, wl, atol=6e-4)
    assert t.settings["Model"] == "AQ6317B" and t.settings["Trace mode"] == "WRITE"
    assert str(path) in win.status_labels["message"].text()


def test_save_csv_asks_which_trace_when_several_have_data(qapp, win, saved):
    _sweep(qapp, win)
    win.worker.call("copy_trace", "A", "B")
    win.worker.call("set_trace_shown", "B", True)
    wait_until(qapp, lambda: win.trace_book.data("B") is not None)
    win.answers["ask_choice"] = "B"
    win.save_csv()
    assert win.asked[-1][0] == "ask_choice" and list(win.asked[-1][1][2]) == ["A", "B"]
    (path,) = saved.glob("AQ6317_B_*.csv")
    assert read_trace(path).trace == "B"


def test_save_png_is_the_screen(qapp, win, saved):
    from PySide6.QtGui import QImage
    win.save_png()
    (path,) = saved.glob("AQ6317_screen_*.png")
    assert QImage(str(path)).width() == win.display.width()


def test_load_csv_draws_the_file_without_touching_the_analyzer(qapp, win, saved):
    _sweep(qapp, win)
    win.save_csv()
    win.open_path = next(saved.glob("*.csv"))
    center, sent = win.state.center_nm, []
    win.worker.log.connect(sent.append)
    win.load_csv()
    qapp.processEvents()
    x, _ = win.display.upper.file_curve.getData()
    assert len(x) == len(win.trace_book.data("A")[0]) and win.state.center_nm == center
    assert win.display.upper.file_tag.toPlainText().startswith("FILE: AQ6317_A_")
    assert not [t for t in sent if "->" not in t]              # view only: nothing written
    win.actions_by_name["Clear loaded CSV"].trigger()
    assert win.display.upper.file_curve.getData()[0] is None or not len(win.display.upper.file_curve.getData()[0])
    assert not win.actions_by_name["Clear loaded CSV"].isEnabled()


def test_offline_the_screen_takes_the_files_range_and_conditions(qapp, window, tmp_path, monkeypatch):
    path = tmp_path / "t.csv"
    xs = np.linspace(1300.0, 1310.0, 501)
    write_trace(path, TraceFile("B", xs, np.full(501, -40.0), "dBm", {
        "Label": "lot 7", "Resolution (nm)": "0.10", "Sensitivity": "HIGH1", "Average": "4",
        "Ref level (dBm)": "-30.0", "Scale (dB/D)": "5.0"}))
    monkeypatch.setattr(files, "ask_open_path", lambda *a: path)
    window.load_csv()
    s = window.state
    assert (s.center_nm, s.span_nm, s.sampling_points) == (1305.0, 10.0, 501)
    assert (s.ref_level_dbm, s.scale_db_div, s.resolution_nm, s.sensitivity, s.average, s.label) == (
        -30.0, 5.0, 0.10, "HIGH1", 4, "lot 7")
    assert s.analysis is None and not s.markers


def test_a_bad_file_is_refused_and_the_loaded_one_stays(qapp, window, tmp_path, monkeypatch):
    good, bad = tmp_path / "good.csv", tmp_path / "bad.csv"
    write_trace(good, TraceFile("A", np.linspace(1549, 1551, 11), np.full(11, -30.0)))
    bad.write_text("Wavelength,Level\n1550,-20\n", encoding="utf-8")
    for path in (good, bad):
        monkeypatch.setattr(files, "ask_open_path", lambda *a, p=path: p)
        window.load_csv()
    assert "not a trace file" in window.status_labels["message"].text()
    assert len(window.display.upper.file_curve.getData()[0]) == 11


def test_save_csv_without_data_says_so(qapp, window, monkeypatch):
    monkeypatch.setattr(files, "ask_save_path", lambda *a: pytest.fail("no dialog without data"))
    window.save_csv()
    assert "No trace to save" in window.status_labels["message"].text()


def test_fbg_report_measure_and_save(qapp, win, saved):
    _sweep(qapp, win)
    tab = win.report_tab
    assert tab.measure_button.isEnabled()
    tab.measure_button.click()
    wait_until(qapp, lambda: tab.center_wl.value() > 1000)
    assert tab.center_wl.value() == pytest.approx(1550.0, abs=0.01)
    assert tab.fwhm.value() == pytest.approx(0.206, abs=0.02)
    tab.loss.setValue(0.3)
    tab.save_txt_button.click()
    (path,) = saved.glob("AQ6317_FBG_*.txt")
    text = path.read_text(encoding="utf-8")
    assert "Loss               0.30 dB" in text and "Reflectivity       -" in text
    assert "THRESH 3.00 dB, K 1.00" in text and "trace A" in text
    tab.save_png_button.click()
    assert len(list(saved.glob("AQ6317_FBG_*.png"))) == 1


def test_a_changed_center_is_reported_as_typed_in(qapp, window):
    tab = window.report_tab
    assert not tab.measure_button.isEnabled()                  # not connected
    tab.show_measured(1550.0, 0.2, "A", "SPEC WD THRESH 3.00 dB, K 1.00")
    assert "THRESH" in tab.report("AQ6317B", "").text()
    tab.center_wl.setValue(1550.1)
    r = tab.report("AQ6317B", "")
    assert r.method == "" and r.trace == "" and "typed in" in r.text()


def test_the_save_dialog_adds_the_extension(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "x" / "trace"), ""))
    assert files.ask_save_path(None, "t", tmp_path / "x", "n.csv", files.CSV_FILTER) == tmp_path / "x" / "trace.csv"
    assert (tmp_path / "x").is_dir()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: ("", ""))
    assert files.ask_save_path(None, "t", tmp_path, "n.csv", files.CSV_FILTER) is None
