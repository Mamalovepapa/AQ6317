"""FBG report as O/E Land measures it (Maria, 2026-12-22): a dip in transmission, loss from the highest
level to the bottom of the dip, reflectivity from the loss, center in the middle of the 3 dB width."""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest
from helpers import wait_until
from test_instrument import Rig

from aq6317.instrument import commands as c
from aq6317.instrument.driver import MARKERS, REFLECTION, TRANSMISSION, InstrumentError, dip_edges, reflectivity_pct
from aq6317.report.fbg_pdf import write_pdf
from aq6317.report.fbg_report import FbgReport
from aq6317.report.trace_csv import TraceFileError, read_trace
from aq6317.ui import files
from aq6317.ui.connection_dialog import ConnectionSettings


def _rig(spectrum="FBG transmission"):
    rig = Rig(spectrum)
    rig.osa.single_sweep()
    rig.io.clear()
    return rig


# ------------------------------------------------------------------- numbers
def test_reflectivity_is_the_one_of_the_sample_report():
    assert round(reflectivity_pct(26.96), 2) == 99.80              # O/E Land report 6097-1-1
    assert reflectivity_pct(0.0) == 0.0
    assert reflectivity_pct(3.0103) == pytest.approx(50.0, abs=0.01)


def test_transmission_measures_width_center_loss_and_reflectivity():
    r = _rig().osa.measure_fbg(TRANSMISSION)
    assert r.center_nm == pytest.approx(1550.0, abs=0.02) and r.fwhm_nm == pytest.approx(2.0, abs=0.1)
    assert 24 < r.loss_db < 30
    assert r.reflectivity_pct == pytest.approx(100 * (1 - 10 ** (-r.loss_db / 10)))
    assert "NOTCH" in r.method and "3.00 dB" in r.method


def test_transmission_changes_only_what_differs():
    rig = _rig()
    rig.sim.receive("NCHTH5.0,NCHMOD1\r\n")
    rig.osa.measure_fbg(TRANSMISSION)
    sent = [t for t in rig.io if "->" not in t]
    assert [t for t in sent if t.startswith(("NCH", "SW"))] == ["NCHTH3.0", "NCHMOD0", "SW4"]
    rig.io.clear()
    rig.osa.measure_fbg(TRANSMISSION)
    assert [t for t in rig.io if "->" not in t] == ["SW4"]


def test_reflection_still_measures_the_peak_and_leaves_the_loss_open():
    r = _rig("FBG").osa.measure_fbg(REFLECTION)
    assert r.center_nm == pytest.approx(1550.0, abs=0.01) and "THRESH" in r.method
    assert r.loss_db is None and r.reflectivity_pct is None


@pytest.mark.parametrize("spectrum, setup, hint", [("FBG", TRANSMISSION, "dip"), ("Notch filter", REFLECTION, "peak")])
def test_the_wrong_setup_says_what_it_needs(spectrum, setup, hint):
    with pytest.raises(InstrumentError, match=hint):
        _rig(spectrum).osa.measure_fbg(setup)


def test_uneven_shoulders_give_a_warning():
    """Like the sample report: the light falls towards the dip on the left. The analyzer takes the outermost
    points 3 dB below the higher shoulder (p. 5-183), far from the dip."""
    rig = _rig()
    wl, level = rig.sim._traces["A"]
    rig.sim._traces["A"] = (wl, np.where(wl < 1549, level - 0.6 * (wl - 1545), level))
    rig.osa.measure_fbg(TRANSMISSION)
    assert any("uneven" in w and "Markers" in w for w in rig.warnings)


def test_no_warning_on_a_clean_dip():
    rig = _rig()
    rig.osa.measure_fbg(TRANSMISSION)
    assert not any("uneven" in w for w in rig.warnings)


def test_a_dip_below_the_noise_says_that_the_loss_is_a_minimum():
    rig = _rig()
    wl, level = rig.sim._traces["A"]
    rig.sim._traces["A"] = (wl, np.where(np.abs(wl - 1550) < 0.1, -210.0, level))
    r = rig.osa.measure_fbg(TRANSMISSION)
    assert r.loss_db < 60 and any("at least" in w for w in rig.warnings)


def test_dip_edges():
    wl = np.array([0.0, 1, 2, 3, 4, 5, 6])
    lv = np.array([0.0, 0, -6, -20, -6, 0, 0])
    assert dip_edges(wl, lv, -3.0) == pytest.approx((1.5, 4.5))
    assert dip_edges(wl, np.array([-9.0, -9, -9, -20, -6, 0, 0]), -3.0) is None


# -------------------------------------------------- markers, like the old program
def test_markers_give_the_values_of_the_old_program():
    rig = _rig()
    for n, nm in ((1, 1550.0), (2, 1547.0)):
        rig.osa.set_marker(nm)
        rig.osa.set_fixed_marker(n)
    rig.osa.set_line_marker(1, 1549.0)
    rig.osa.set_line_marker(2, 1551.1)
    m = rig.osa.read_markers()["markers"]
    r = rig.osa.measure_fbg(MARKERS)
    assert r.fwhm_nm == pytest.approx(2.1) and r.center_nm == pytest.approx(1550.05)
    assert r.loss_db == pytest.approx(m["02"][1] - m["01"][1]) and r.loss_db > 20
    assert r.reflectivity_pct == pytest.approx(reflectivity_pct(r.loss_db))


def test_missing_markers_are_named():
    rig = _rig()
    with pytest.raises(InstrumentError, match="marker 1"):
        rig.osa.measure_fbg(MARKERS)
    rig.osa.set_marker(1550.0)
    rig.osa.set_fixed_marker(1)
    rig.osa.set_marker(1547.0)
    rig.osa.set_fixed_marker(2)
    with pytest.raises(InstrumentError, match="line marker 1"):
        rig.osa.measure_fbg(MARKERS)


# ------------------------------------------------------- the analyzer's TXT files
def _txt(levels, *, code="05", kind='"A-B"', smpl=None, freq=0, scale='"SSCLG",10.0', ref="-44.5"):
    rows = [f"{1480 + 0.2 * i:.4f}, {v}" for i, v in enumerate(levels)]
    tail = ['"CTRWL",1480.40', '"SPAN",   0.8', '"START WL",1480.00', '"STOP WL",1480.80', f'"WLFREQ", {freq}',
            f'"REFL",{ref}', scale, '"RESLN", 0.01', '"AVG",   1', '"SMPLAUTO", 0',
            f'"SMPL", {smpl or len(levels)}', '"HIGH 1"', '"LBL","lot 7' + " " * 45 + '"', kind, '"LSUNT",0']
    return ("\r\n".join(["17TXT \t", " " * 50 + "\t", code + "\t", *rows, *tail]) + "\r\n" + " " * 300).encode("latin-1")


def test_the_analyzers_own_text_file_is_read(tmp_path):
    p = tmp_path / "t.txt"
    p.write_bytes(_txt(["-0.031", "+1.480", "-210.000", "-28.1", "-3.0"]))
    t = read_trace(p)
    assert t.trace == "A-B" and t.unit == "dB" and len(t.level) == 5
    assert t.wavelength[1] == pytest.approx(1480.2) and t.level[2] == -210.0
    assert t.settings["Label"] == "lot 7" and t.settings["Sensitivity"] == "HIGH1"
    assert t.settings["Resolution (nm)"] == "0.01" and t.settings["Scale (dB/D)"] == "10.0"
    assert t.settings["Ref level (dBm)"] == "0.0"                  # dB data: 0 dB must be on the screen


def test_a_measured_trace_keeps_its_reference_level(tmp_path):
    p = tmp_path / "t.txt"
    p.write_bytes(_txt(["-20.0", "-30.0"], code="00", kind='"MEAS"', scale='"LSCL", 5.0', ref="-10.0"))
    t = read_trace(p)
    assert t.unit == "dBm" and t.settings["Ref level (dBm)"] == "-10.0" and t.settings["Scale (dB/D)"] == "5.0"


@pytest.mark.parametrize("kw, why", [({"smpl": 6}, "6 points but has 5"), ({"freq": 1}, "THz")])
def test_damaged_or_frequency_files_are_refused(tmp_path, kw, why):
    p = tmp_path / "t.txt"
    p.write_bytes(_txt(["-1", "-1", "-1", "-1", "-1"], **kw))
    with pytest.raises(TraceFileError, match=why):
        read_trace(p)


def test_linear_levels_become_dbm(tmp_path):
    p = tmp_path / "t.txt"
    p.write_bytes(_txt(["1.000E-03", "1.000E-06"], code="00", kind='"MEAS"', scale='"LSCL", 5.0'))
    assert read_trace(p).level == pytest.approx([0.0, -30.0])


# -------------------------------------------------------------------- report
SAMPLE = dict(center_nm=1150.020, fwhm_nm=2.080, reflectivity_pct=99.80, loss_db=26.96, company="O/E Land Inc.",
              product="OEFBG-100", name="Fiber Bragg Grating - HR", serial="6097-1-1",
              package="Acrylate recoating - low-index", temperature_c="23", fiber="Nufern SM-GDF-10/125-M",
              fiber_length_m=2, accepted_by="Nick", center_req="1150.0 ± 0.5", fwhm_req="2.0 ± 0.3",
              reflectivity_req="≥ 99", tested_at=datetime(2024, 9, 9, 10, 0))


def test_the_text_report_has_the_fields_of_the_sample():
    text = FbgReport(**SAMPLE).text()
    for word in ("OEFBG-100", "6097-1-1", "Acrylate recoating", "23 °C", "Nufern", "Nick", "1150.0 ± 0.5", "≥ 99",
                 "1150.020 nm", "2.080 nm", "99.80 %", "26.96 dB"):
        assert word in text


def test_the_pdf_is_one_page_with_the_values(qapp, tmp_path):
    from PySide6.QtPdf import QPdfDocument
    wl = np.linspace(1140, 1160, 1001)
    p = tmp_path / "r.pdf"
    write_pdf(p, FbgReport(**SAMPLE), wl, np.where(np.abs(wl - 1150) < 1, -76.0, -50.0), "dBm")
    doc = QPdfDocument()
    doc.load(str(p))
    assert doc.pageCount() == 1
    text = doc.getAllText(0).text()
    for word in ("OEFBG-100", "6097-1-1", "1150.020", "2.080", "99.80", "26.96", "Nick"):
        assert word in text
    write_pdf(p, FbgReport(), None, None, "dBm")                   # nothing measured: still a page


# -------------------------------------------------------------------- window
@pytest.fixture
def dip(qapp, window, tmp_path, monkeypatch):
    monkeypatch.setattr(files, "ask_save_path", lambda p, title, folder, name, f: tmp_path / name)
    window.worker.disconnect_instrument()
    window.apply_connection_settings(ConnectionSettings(spectrum="FBG transmission"))
    window.connect_instrument()
    wait_until(qapp, lambda: window.is_connected and window.trace_book.data("A") is not None)
    return window


def test_measure_fills_all_four_values_and_saves_the_pdf(qapp, dip, tmp_path):
    tab = dip.report_tab
    assert tab.setup() == TRANSMISSION                             # chosen for this demo spectrum
    dip.log("an old error", error=True)
    tab.measure_button.click()
    assert "old error" not in dip.status_labels["message"].text()
    wait_until(qapp, lambda: tab.loss.value() > 20)
    assert tab.reflectivity.value() == pytest.approx(reflectivity_pct(tab.loss.value()), abs=0.01)
    assert dip.status_labels["message"].text().startswith("FBG: center 1550")
    assert tab.fwhm.value() == pytest.approx(2.0, abs=0.1)
    tab.serial.setText("6097-1-1")
    tab.save_pdf_button.click()
    (p,) = tmp_path.glob("AQ6317_FBG_*.pdf")
    assert p.stat().st_size > 3000


def test_a_warning_stays_in_the_status_bar_after_the_result(qapp, dip):
    dip.measure_fbg()
    dip._on_warning("The trace is uneven beside the dip")
    wait_until(qapp, lambda: dip.report_tab.loss.value() > 20)
    assert "uneven" in dip.status_labels["message"].text()


def test_reflectivity_follows_a_loss_that_is_typed(qapp, window):
    tab = window.report_tab
    tab.loss.setValue(26.96)
    assert tab.reflectivity.value() == pytest.approx(99.80)
    tab.reflectivity.setValue(99.5)                                # may be corrected by hand
    assert tab.loss.value() == pytest.approx(26.96)


def test_a_new_measurement_without_loss_clears_the_old_one(qapp, window):
    tab = window.report_tab
    tab.show_measured(1550.0, 2.0, "A", "x", 26.96, 99.8)
    tab.show_measured(1550.0, 0.2, "A", "y")
    r = tab.report("", "")
    assert r.loss_db is None and r.reflectivity_pct is None


def test_demo_fbg_uses_the_reflection_setup(win):
    assert win.report_tab.setup() == REFLECTION


def test_setup_and_company_are_remembered(qapp, tmp_path):
    from PySide6.QtCore import QSettings
    from aq6317.ui.main_window import MainWindow
    s = QSettings(str(tmp_path / "t.ini"), QSettings.Format.IniFormat)
    w = MainWindow(settings=s)
    w.report_tab.set_setup(MARKERS)
    w.report_tab.company.setText("PFO")
    w.close()
    w = MainWindow(settings=s)
    assert w.report_tab.setup() == MARKERS and w.report_tab.company.text() == "PFO"
    w.close()


def test_load_accepts_the_analyzers_file(qapp, window, tmp_path, monkeypatch):
    p = tmp_path / "t.TXT"
    p.write_bytes(_txt(["-0.031", "+1.480", "-2.0", "-28.1", "-3.0"]))
    monkeypatch.setattr(files, "ask_open_path", lambda *a: p)
    window.load_csv()
    assert len(window.display.upper.file_curve.getData()[0]) == 5
