"""Setting > Connection settings: mode, demo spectrum, GPIB board and address, model, timeout.

No I/O here: FIND only asks for it (`find_requested`); the worker does it."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Signal, Slot
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QPushButton, QSpinBox, QWidget,
)

from aq6317.instrument.driver import MODELS
from aq6317.instrument.simulator import SPECTRA

AUTO_MODEL = "Auto (*IDN?)"
MAX_BOARD = 9
NOTHING_FOUND = ("Nothing found. Check: analyzer switched on, cable on its GP-IB 1 port "
                 "(not GP-IB 2), adapter plugged into the PC. The board is "
                 "usually GPIB0, as NI MAX shows it.")


@dataclass(frozen=True)
class ConnectionSettings:
    demo: bool = True
    address: int = 1
    timeout_s: int = 10          # GPIB_COMMANDS.md: at least 10 s for long data reads
    spectrum: str = SPECTRA[0]   # demo mode only
    model: str = ""              # GPIB only: "" = from *IDN?; else used when *IDN? gets no answer
    board: int = 0               # GPIB only: 1 or more when the PC has another GPIB adapter

    @property
    def target(self) -> str:
        return "DEMO" if self.demo else f"GPIB{self.board}::{self.address}"


class ConnectionDialog(QDialog):
    find_requested = Signal()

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
        self.board = QSpinBox()
        self.board.setRange(0, MAX_BOARD)
        self.board.setPrefix("GPIB")
        self.board.setValue(current.board)
        self.board.setToolTip("Number of the GPIB adapter in this PC, as NI MAX shows it. Usually GPIB0.\n"
                              "GP-IB 1 on the back of the analyzer is only the name of its port")
        self.find_button = QPushButton("Find")
        self.find_button.setAutoDefault(False)
        self.find_button.setToolTip("Look for instruments on the GPIB adapters of this PC")
        self.find_button.clicked.connect(self._find)
        self.found = QLabel()
        self.found.setWordWrap(True)
        self.found.setVisible(False)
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
        form.addRow("GPIB board", self.board)
        form.addRow("GPIB address", self.address)
        form.addRow("", self.find_button)
        form.addRow(self.found)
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
                                  "" if model == AUTO_MODEL else model, self.board.value())

    def _find(self) -> None:
        self.find_button.setEnabled(False)
        self._show("Looking for instruments ...")
        self.find_requested.emit()

    @Slot(list, str)
    def show_found(self, found: list, error: str) -> None:
        """The answer of the worker. One or more found: fill in the first."""
        self._update_enabled()
        if error or not found:
            self._show(error or NOTHING_FOUND)
            return
        board, address = found[0]
        self.board.setValue(board)
        self.address.setValue(address)
        names = ", ".join(f"GPIB{b}::{a}" for b, a in found)
        self._show(f"Found: {names}." + (" The first one is filled in." if len(found) > 1 else ""))

    def _show(self, text: str) -> None:
        self.found.setText(text)
        self.found.setVisible(True)
        self.adjustSize()

    def _update_enabled(self) -> None:
        gpib = self.mode.currentIndex() == 1
        self.spectrum.setEnabled(not gpib)
        self.board.setEnabled(gpib)
        self.find_button.setEnabled(gpib)
        self.address.setEnabled(gpib)
        self.model.setEnabled(gpib)          # the simulator answers *IDN? as an AQ6317B
        self.timeout.setEnabled(gpib)
