"""Setting > Connection settings: mode, demo spectrum, GPIB address, model, timeout. No I/O here."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QSpinBox, QWidget

from aq6317.instrument.driver import MODELS
from aq6317.instrument.simulator import SPECTRA

AUTO_MODEL = "Auto (*IDN?)"


@dataclass(frozen=True)
class ConnectionSettings:
    demo: bool = True
    address: int = 1
    timeout_s: int = 10          # GPIB_COMMANDS.md: at least 10 s for long data reads
    spectrum: str = SPECTRA[0]   # demo mode only
    model: str = ""              # GPIB only: "" = from *IDN?; else used when *IDN? gets no answer

    @property
    def target(self) -> str:
        return "DEMO" if self.demo else f"GPIB0::{self.address}"


class ConnectionDialog(QDialog):
    def __init__(self, current: ConnectionSettings, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Connection settings")
        form = QFormLayout(self)
        form.setContentsMargins(16, 16, 16, 12)
        form.setVerticalSpacing(10)

        self.mode = QComboBox()
        self.mode.addItems(["Demo (simulator)", "GPIB"])
        self.mode.setCurrentIndex(0 if current.demo else 1)
        self.spectrum = QComboBox()
        self.spectrum.addItems(SPECTRA)
        self.spectrum.setCurrentText(current.spectrum)
        self.address = QSpinBox()
        self.address.setRange(0, 30)
        self.address.setValue(current.address)
        self.address.setToolTip("Set on the analyzer: SYSTEM > MY ADRS")
        self.model = QComboBox()
        self.model.addItems([AUTO_MODEL, *MODELS])
        self.model.setCurrentText(current.model or AUTO_MODEL)
        self.model.setToolTip("The analyzer's answer to *IDN? is used when there is one.\n"
                              "Some older units do not answer: then this choice is used.")
        self.timeout = QSpinBox()
        self.timeout.setRange(1, 120)
        self.timeout.setSuffix(" s")
        self.timeout.setValue(current.timeout_s)
        form.addRow("Mode", self.mode)
        form.addRow("Demo spectrum", self.spectrum)
        form.addRow("GPIB address", self.address)
        form.addRow("Model", self.model)
        form.addRow("Timeout", self.timeout)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self.mode.currentIndexChanged.connect(self._update_enabled)
        self._update_enabled()

    def result_settings(self) -> ConnectionSettings:
        model = self.model.currentText()
        return ConnectionSettings(self.mode.currentIndex() == 0, self.address.value(),
                                  self.timeout.value(), self.spectrum.currentText(),
                                  "" if model == AUTO_MODEL else model)

    def _update_enabled(self) -> None:
        gpib = self.mode.currentIndex() == 1
        self.spectrum.setEnabled(not gpib)
        self.address.setEnabled(gpib)
        self.model.setEnabled(gpib)          # the simulator answers *IDN? as an AQ6317B
        self.timeout.setEnabled(gpib)
