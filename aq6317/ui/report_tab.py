"""FBG test report tab (SPEC 3.4; fields from AQ631xOPT V2 and O/E Land's sample report).

"Measure" runs driver.measure_fbg with the chosen setup: transmission (dip), reflection (peak) or the
markers. All values can be corrected by hand. A field showing "-" has no value; the report then says
"-", not 0. The window does the measuring and saving; this tab only holds the values.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox, QComboBox, QDateTimeEdit, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from aq6317.instrument.driver import FBG_SETUPS, MARKERS, REFLECTION, TRANSMISSION, reflectivity_pct
from aq6317.report.fbg_report import NOT_GIVEN, FbgReport
from aq6317.ui.widgets import Card

FIELD_W = 190
CARD_W = 360
CONNECT_FIRST = "Connect first: the analyzer measures the active trace"
SETUP_NAMES = {TRANSMISSION: "Transmission (dip)", REFLECTION: "Reflection (peak)",
               MARKERS: "Markers (1, 2, L1, L2)"}
NOTES = {
    TRANSMISSION: "The analyzer measures the dip on its active trace (SPEC WD NOTCH, 3 dB below the highest "
                  "level). Loss = highest level minus the bottom of the dip. Reflectivity is worked out from the loss.",
    REFLECTION: "The analyzer measures the peak on its active trace (SPEC WD THRESH, 3 dB). Loss and "
                "reflectivity cannot be read from a peak: type them in.",
    MARKERS: "First place the markers: 1 at the bottom of the dip, 2 on the highest level, L1 and L2 on the two "
             "3 dB points. Width = L2 - L1, center = the middle, loss = marker 2 - marker 1.",
}
NOTE_END = " All values can be corrected by hand. A field showing - has no value."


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


def _line(text: str = "") -> QLineEdit:
    e = QLineEdit(text)
    e.setFixedWidth(FIELD_W)
    e.setMaxLength(60)
    return e


def _label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("formLabel")
    return lbl


class ReportTab(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._measured: tuple | None = None            # center, FWHM, loss, reflectivity as measured
        self.measured_trace = ""
        self.method = ""

        measured = Card("Measured (from trace)")
        measured.setFixedWidth(CARD_W)
        f1 = _form()
        self.center_wl = _number(3, 600, 1750, "nm")             # the analyzer's range (CTRWL)
        self.fwhm = _number(3, 0, 100, "nm")
        self.reflectivity = _number(2, 0, 100, "%")
        self.loss = _number(2, 0, 100, "dB")
        self.sidelobe = _number(2, 0, 100, "dB")
        self.setup_box = QComboBox()
        self.setup_box.setFixedWidth(FIELD_W)
        for key in FBG_SETUPS:
            self.setup_box.addItem(SETUP_NAMES[key], key)
        f1.addRow(_label("Setup"), self.setup_box)
        f1.addRow(_label("Center wavelength"), self.center_wl)
        f1.addRow(_label("FWHM bandwidth"), self.fwhm)
        f1.addRow(_label("Reflectivity"), self.reflectivity)
        f1.addRow(_label("Loss"), self.loss)
        f1.addRow(_label("Side lobe suppr."), self.sidelobe)
        measured.body.addLayout(f1)

        info = Card("Grating information")
        info.setFixedWidth(CARD_W)
        f2 = _form()
        self.maker, self.fiber = _line(), _line()
        self.grating_length = _number(1, 0, 1000, "mm")
        self.fiber_length = _number(2, 0, 10000, "m")
        self.date_time = QDateTimeEdit(QDateTime.currentDateTime())
        self.date_time.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.date_time.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.date_time.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.date_time.setFixedWidth(FIELD_W)
        f2.addRow(_label("Maker"), self.maker)
        f2.addRow(_label("Grating length"), self.grating_length)
        f2.addRow(_label("Fiber"), self.fiber)
        f2.addRow(_label("Fiber length"), self.fiber_length)
        f2.addRow(_label("Date / time"), self.date_time)
        info.body.addLayout(f2)

        product = Card("Product")
        product.setFixedWidth(CARD_W)
        f3 = _form()
        self.company, self.product, self.name, self.serial = _line("O/E Land Inc."), _line(), _line(), _line()
        self.package, self.temperature, self.accepted_by = _line(), _line(), _line()
        for name, field in (("Company", self.company), ("Model", self.product), ("Name", self.name),
                            ("S/N", self.serial), ("Package", self.package), ("Temperature (°C)", self.temperature),
                            ("Accepted by", self.accepted_by)):
            f3.addRow(_label(name), field)
        product.body.addLayout(f3)

        required = Card("Requirements")
        required.setFixedWidth(CARD_W)
        f4 = _form()
        self.center_req, self.fwhm_req, self.reflectivity_req, self.sidelobe_req = (_line() for _ in range(4))
        for name, field, example in (("Center wavelength", self.center_req, "1550.0 ± 0.5"),
                                     ("FWHM bandwidth", self.fwhm_req, "2.0 ± 0.3"),
                                     ("Reflectivity", self.reflectivity_req, "≥ 99"),
                                     ("Side lobe suppr.", self.sidelobe_req, "")):
            field.setPlaceholderText(f"for example {example}" if example else "")
            f4.addRow(_label(name), field)
        required.body.addLayout(f4)
        required.body.addStretch(1)

        forms = QHBoxLayout()
        forms.setSpacing(16)
        forms.addWidget(measured)
        forms.addWidget(info)
        forms.addStretch(1)
        more = QHBoxLayout()
        more.setSpacing(16)
        more.addWidget(product)
        more.addWidget(required)
        more.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.measure_button = self._button("Measure", "primary")
        self.save_pdf_button = self._button("Save PDF...", "action")
        self.save_pdf_button.setToolTip("The report page with the values and the graph")
        self.save_txt_button = self._button("Save TXT...", "action")
        self.save_png_button = self._button("Save PNG...", "action")
        self.save_txt_button.setToolTip("The report as a text file (opens in Notepad)")
        self.save_png_button.setToolTip("The analyzer screen as a picture")
        for b in (self.measure_button, self.save_pdf_button, self.save_txt_button, self.save_png_button):
            buttons.addWidget(b)
        buttons.addStretch(1)
        self.set_connected(False)

        self.note = note = QLabel()
        note.setObjectName("formLabel")
        note.setWordWrap(True)
        note.setMaximumWidth(2 * CARD_W + 16)
        self.setup_box.currentIndexChanged.connect(self._show_note)
        self.loss.valueChanged.connect(self._loss_changed)
        self._show_note()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)
        layout.addLayout(forms)
        layout.addLayout(buttons)
        layout.addWidget(note)
        layout.addLayout(more)
        layout.addStretch(1)

    def _button(self, text: str, role: str) -> QPushButton:
        b = QPushButton(text)
        b.setProperty("role", role)
        b.setFixedHeight(32)
        b.setMinimumWidth(110)
        return b

    def setup(self) -> str:
        return self.setup_box.currentData()

    def set_setup(self, setup: str) -> None:
        self.setup_box.setCurrentIndex(self.setup_box.findData(setup))

    def _show_note(self) -> None:
        self.note.setText(NOTES[self.setup()] + NOTE_END)

    def _loss_changed(self) -> None:
        """Loss of a dip -> reflectivity. In reflection the two are typed in separately."""
        if self.setup() != REFLECTION:
            loss = value_of(self.loss)
            self.reflectivity.setValue(self.reflectivity.minimum() if loss is None else reflectivity_pct(loss))

    def set_connected(self, connected: bool) -> None:
        self.measure_button.setEnabled(connected)
        self.measure_button.setToolTip("Measure the analyzer's active trace" if connected else CONNECT_FIRST)

    def show_measured(self, center_nm: float, fwhm_nm: float, trace: str, method: str,
                      loss_db: float | None = None, reflectivity: float | None = None) -> None:
        self.center_wl.setValue(center_nm)
        self.fwhm.setValue(fwhm_nm)
        for box, value in ((self.loss, loss_db), (self.reflectivity, reflectivity)):    # loss first
            box.setValue(box.minimum() if value is None else value)
        self._measured = self._values()                                 # as the boxes round them
        self.measured_trace, self.method = trace, method
        self.date_time.setDateTime(QDateTime.currentDateTime())

    def _values(self) -> tuple[float | None, ...]:
        return tuple(value_of(b) for b in (self.center_wl, self.fwhm, self.loss, self.reflectivity))

    def report(self, model: str, label: str) -> FbgReport:
        """The values in the boxes. If a measured value was changed by hand, the report says so."""
        measured = self._measured is not None and all(
            was is None or was == now for was, now in zip(self._measured, self._values()))
        return FbgReport(
            center_nm=value_of(self.center_wl), fwhm_nm=value_of(self.fwhm),
            reflectivity_pct=value_of(self.reflectivity), loss_db=value_of(self.loss),
            sidelobe_db=value_of(self.sidelobe),
            **{name: getattr(self, name).text().strip() for name in (
                "maker", "company", "product", "name", "serial", "package", "fiber", "accepted_by",
                "center_req", "fwhm_req", "reflectivity_req", "sidelobe_req")},
            temperature_c=self.temperature.text().strip().removesuffix("C").removesuffix("°").strip(),
            grating_length_mm=value_of(self.grating_length), fiber_length_m=value_of(self.fiber_length),
            tested_at=datetime.fromisoformat(self.date_time.dateTime().toString("yyyy-MM-ddTHH:mm")),
            model=model, trace=self.measured_trace if measured else "", label=label,
            method=self.method if measured else "")
