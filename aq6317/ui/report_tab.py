"""FBG test report tab (fields from AQ631xOPT V2, SPEC 3.4).

"Measure" runs SPEC WD THRESH at 3 dB on the analyzer's active trace (driver.measure_fbg): center
wavelength and FWHM. Reflectivity and loss are typed in. A field showing "-" has no value; the
report then says "-", not 0. The window does the measuring and saving; this tab only holds the values.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox, QDateTimeEdit, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from aq6317.report.fbg_report import NOT_GIVEN, FbgReport
from aq6317.ui.widgets import Card

FIELD_W = 190
CARD_W = 360
CONNECT_FIRST = "Connect first: the analyzer measures the active trace"
NOTE = ("Measure: the analyzer's SPEC WD THRESH at 3.00 dB, K 1.00, on its active trace. The center "
        "wavelength is the middle of that width (FWHM). Reflectivity and loss: type them in. "
        "A field showing - has no value.")


def _number(decimals: int, lo: float, hi: float, suffix: str) -> QDoubleSpinBox:
    """One step below `lo` means "no value": the box shows "-" there."""
    s = QDoubleSpinBox()
    s.setDecimals(decimals)
    s.setRange(lo - 10 ** -decimals, hi)
    s.setSpecialValueText(NOT_GIVEN)
    s.setValue(s.minimum())
    s.setSuffix(f" {suffix}")
    s.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    s.setAlignment(Qt.AlignmentFlag.AlignRight)
    s.setFixedWidth(FIELD_W)
    return s


def value_of(box: QDoubleSpinBox) -> float | None:
    return None if box.value() == box.minimum() else box.value()


def _form() -> QFormLayout:
    f = QFormLayout()
    f.setContentsMargins(0, 0, 0, 0)
    f.setHorizontalSpacing(14)
    f.setVerticalSpacing(10)
    f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
    return f


def _label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("formLabel")
    return lbl


class ReportTab(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._measured: tuple[float, float] | None = None      # (center, FWHM) as measured
        self.measured_trace = ""
        self.method = ""

        measured = Card("Measured (from trace)")
        measured.setFixedWidth(CARD_W)
        f1 = _form()
        self.center_wl = _number(3, 600, 1750, "nm")             # the analyzer's range (CTRWL)
        self.fwhm = _number(3, 0, 100, "nm")
        self.reflectivity = _number(2, 0, 100, "%")
        self.loss = _number(2, 0, 100, "dB")
        f1.addRow(_label("Center wavelength"), self.center_wl)
        f1.addRow(_label("FWHM bandwidth"), self.fwhm)
        f1.addRow(_label("Reflectivity"), self.reflectivity)
        f1.addRow(_label("Loss"), self.loss)
        measured.body.addLayout(f1)

        info = Card("Grating information")
        info.setFixedWidth(CARD_W)
        f2 = _form()
        self.maker = QLineEdit()
        self.maker.setFixedWidth(FIELD_W)
        self.maker.setMaxLength(60)
        self.grating_length = _number(1, 0, 1000, "mm")
        self.fiber_length = _number(2, 0, 10000, "m")
        self.date_time = QDateTimeEdit(QDateTime.currentDateTime())
        self.date_time.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.date_time.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.date_time.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.date_time.setFixedWidth(FIELD_W)
        f2.addRow(_label("Maker"), self.maker)
        f2.addRow(_label("Grating length"), self.grating_length)
        f2.addRow(_label("Fiber length"), self.fiber_length)
        f2.addRow(_label("Date / time"), self.date_time)
        info.body.addLayout(f2)

        forms = QHBoxLayout()
        forms.setSpacing(16)
        forms.addWidget(measured)
        forms.addWidget(info)
        forms.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.measure_button = self._button("Measure", "primary")
        self.save_txt_button = self._button("Save TXT...", "action")
        self.save_png_button = self._button("Save PNG...", "action")
        self.save_txt_button.setToolTip("The report as a text file (opens in Notepad)")
        self.save_png_button.setToolTip("The analyzer screen as a picture")
        for b in (self.measure_button, self.save_txt_button, self.save_png_button):
            buttons.addWidget(b)
        buttons.addStretch(1)
        self.set_connected(False)

        note = QLabel(NOTE)
        note.setObjectName("formLabel")
        note.setWordWrap(True)
        note.setMaximumWidth(2 * CARD_W + 16)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)
        layout.addLayout(forms)
        layout.addLayout(buttons)
        layout.addWidget(note)
        layout.addStretch(1)

    def _button(self, text: str, role: str) -> QPushButton:
        b = QPushButton(text)
        b.setProperty("role", role)
        b.setFixedHeight(32)
        b.setMinimumWidth(110)
        return b

    def set_connected(self, connected: bool) -> None:
        self.measure_button.setEnabled(connected)
        self.measure_button.setToolTip("Measure the analyzer's active trace" if connected else CONNECT_FIRST)

    def show_measured(self, center_nm: float, fwhm_nm: float, trace: str, method: str) -> None:
        self.center_wl.setValue(center_nm)
        self.fwhm.setValue(fwhm_nm)
        self._measured = (self.center_wl.value(), self.fwhm.value())    # as the boxes round them
        self.measured_trace, self.method = trace, method
        self.date_time.setDateTime(QDateTime.currentDateTime())

    def report(self, model: str, label: str) -> FbgReport:
        """The values in the boxes. If center or FWHM were changed by hand, the report says so."""
        measured = self._measured == (self.center_wl.value(), self.fwhm.value())
        return FbgReport(
            center_nm=value_of(self.center_wl), fwhm_nm=value_of(self.fwhm),
            reflectivity_pct=value_of(self.reflectivity), loss_db=value_of(self.loss),
            maker=self.maker.text().strip(),
            grating_length_mm=value_of(self.grating_length), fiber_length_m=value_of(self.fiber_length),
            tested_at=datetime.fromisoformat(self.date_time.dateTime().toString("yyyy-MM-ddTHH:mm")),
            model=model, trace=self.measured_trace if measured else "", label=label,
            method=self.method if measured else "")
