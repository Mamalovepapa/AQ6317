"""FBG test report tab (fields from AQ631xOPT V2, SPEC 3.4).

Step 2: layout only. Measuring from the trace and saving TXT/PNG come in PLAN step 6.
"""

from __future__ import annotations

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox, QDateTimeEdit, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from aq6317.ui.widgets import Card

LATER = "Available in a later step"
FIELD_W = 190
CARD_W = 360


def _number(decimals: int, lo: float, hi: float, suffix: str) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setDecimals(decimals)
    s.setRange(lo, hi)
    s.setSuffix(f" {suffix}")
    s.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    s.setAlignment(Qt.AlignmentFlag.AlignRight)
    s.setFixedWidth(FIELD_W)
    return s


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

        measured = Card("Measured (from trace)")
        measured.setFixedWidth(CARD_W)
        f1 = _form()
        self.center_wl = _number(3, 0, 2400, "nm")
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
        for text in ("Measure from trace A", "Save TXT", "Save PNG"):
            b = QPushButton(text)
            b.setProperty("role", "primary" if text.startswith("Measure") else "action")
            b.setEnabled(False)
            b.setToolTip(LATER)
            b.setFixedHeight(32)
            b.setMinimumWidth(110)
            buttons.addWidget(b)
        buttons.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)
        layout.addLayout(forms)
        layout.addLayout(buttons)
        layout.addStretch(1)
