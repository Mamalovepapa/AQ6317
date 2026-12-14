"""Main window: header, toolbar, display + data line, soft keys, front panel, status bar, log.

Layout: docs/UI_STYLE.md "Layout". Step 2 is layout only: keys open their soft-key
menus and log what was pressed; nothing is sent to an instrument yet (PLAN steps 3-5).
"""

from __future__ import annotations

import html
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractSpinBox, QComboBox, QFrame, QHBoxLayout, QLabel, QMainWindow, QPlainTextEdit,
    QPushButton, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from aq6317 import __version__
from aq6317.model.state import InstrumentState
from aq6317.ui.display import SpectrumDisplay, placeholder_trace
from aq6317.ui.front_panel import FrontPanel
from aq6317.ui.menus import MENU_KEYS
from aq6317.ui.report_tab import ReportTab
from aq6317.ui.softkeys import SoftKeyColumn

ERROR_COLOUR = "#D23A3A"
NOT_WIRED = "not wired yet (PLAN steps 3-5)"


class MainWindow(QMainWindow):
    def __init__(self, demo: bool = True):
        super().__init__()
        self.setWindowTitle(f"AQ6317 / AQ6317B Control  {__version__}")
        self.resize(1536, 820)
        self.setMinimumSize(1280, 760)
        self.state = InstrumentState()

        self._build_central(demo)
        self._build_status_bar(demo)

        self.front_panel.function_key_pressed.connect(self._on_function_key)
        self.front_panel.sweep_key_pressed.connect(
            lambda name: self.log(f"[SWEEP] {name} — {NOT_WIRED}"))
        self.front_panel.data_entry.connect(lambda text: self.log(f"[DATA] {text} — {NOT_WIRED}"))
        self.front_panel.local_pressed.connect(lambda: self.log(f"[LOCAL] — {NOT_WIRED}"))
        self.softkeys.soft_key_pressed.connect(
            lambda menu, label: self.log(f"[{menu}] <{label}> — {NOT_WIRED}"))

        self.front_panel.keys["SWEEP"].setChecked(True)
        self.softkeys.show_menu("SWEEP")

        wl, lvl = placeholder_trace(self.state)
        self.display.set_trace("A", wl, lvl)
        self.log("Layout preview (PLAN step 2). The trace is a static placeholder.")

    # ------------------------------------------------------------------ build
    def _build_controls(self, demo: bool) -> QHBoxLayout:
        """Toolbar row (UI_STYLE: Connect, Demo/GPIB, Save CSV, Save PNG, Report, Local),
        placed in the header bar to save vertical space."""
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self._header_label("Mode"))
        self.mode = QComboBox()
        self.mode.addItems(["Demo", "GPIB"])
        self.mode.setCurrentIndex(0 if demo else 1)
        self.mode.setFixedWidth(92)
        row.addWidget(self.mode)
        row.addWidget(self._header_label("Address"))
        self.address = QSpinBox()
        self.address.setRange(0, 30)
        self.address.setValue(1)
        self.address.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.address.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.address.setFixedWidth(52)
        self.address.setToolTip("GPIB address, set on the analyzer: SYSTEM > MY ADRS")
        row.addWidget(self.address)
        row.addSpacing(8)

        self.toolbar_buttons: dict[str, QPushButton] = {}
        for text, role in (("Connect", "primary"), ("Save CSV", "tool"), ("Save PNG", "tool"),
                           ("Report", "tool"), ("Local", "tool"), ("Log", "tool")):
            b = QPushButton(text)
            b.setProperty("role", role)
            row.addWidget(b)
            self.toolbar_buttons[text] = b
        self.toolbar_buttons["Connect"].clicked.connect(
            lambda: self.log(f"Connect ({self.mode.currentText()}, address {self.address.value()}) — {NOT_WIRED}"))
        for name in ("Save CSV", "Save PNG"):
            self.toolbar_buttons[name].clicked.connect(
                lambda _=False, n=name: self.log(f"{n} — not wired yet (PLAN step 6)"))
        self.toolbar_buttons["Report"].clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        self.toolbar_buttons["Local"].clicked.connect(lambda: self.log(f"Local — {NOT_WIRED}"))
        self.toolbar_buttons["Log"].setCheckable(True)
        self.toolbar_buttons["Log"].setChecked(True)
        self.toolbar_buttons["Log"].toggled.connect(lambda on: self.log_view.setVisible(on))
        return row

    @staticmethod
    def _header_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("headerSub")
        return lbl

    def _build_central(self, demo: bool) -> None:
        header = QFrame()
        header.setObjectName("header")
        h = QHBoxLayout(header)
        h.setContentsMargins(16, 8, 16, 8)
        title = QLabel("AQ6317 / AQ6317B  Optical Spectrum Analyzer")
        title.setObjectName("headerTitle")
        h.addWidget(title)
        h.addStretch(1)
        h.addLayout(self._build_controls(demo))

        self.display = SpectrumDisplay(self.state)
        self.data_line = QLabel("MKR  —        Analysis  —")
        self.data_line.setObjectName("dataLine")
        mono = QFont("Consolas", 10)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.data_line.setFont(mono)

        left = QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(self.display, 1)
        left.addWidget(self.data_line)
        left.addWidget(self._build_log())

        self.softkeys = SoftKeyColumn()
        self.front_panel = FrontPanel()

        analyzer = QWidget()
        row = QHBoxLayout(analyzer)
        row.setContentsMargins(10, 10, 10, 10)
        row.setSpacing(10)
        row.addLayout(left, 1)
        row.addWidget(self.softkeys)
        panel_scroll = QScrollArea()
        panel_scroll.setObjectName("panelScroll")
        panel_scroll.setWidget(self.front_panel)
        panel_scroll.setWidgetResizable(True)
        panel_scroll.setFrameShape(QFrame.Shape.NoFrame)
        panel_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        panel_scroll.setFixedWidth(self.front_panel.width() + 14)
        row.addWidget(panel_scroll)

        self.report_tab = ReportTab()
        self.tabs = QTabWidget()
        self.tabs.addTab(analyzer, "Analyzer")
        self.tabs.addTab(self.report_tab, "FBG Report")

        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(header)
        v.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

    def _build_status_bar(self, demo: bool) -> None:
        sb = self.statusBar()
        self.status_labels: dict[str, QLabel] = {}
        values = {
            "connection": "DEMO (not connected)" if demo else "Disconnected",
            "model": "Model: —",
            "address": f"GPIB addr: {self.address.value()}",
            "sweep": f"Sweep: {self.state.sweep_state}",
            "error": "",
        }
        for key, text in values.items():
            lbl = QLabel(text)
            lbl.setObjectName(f"status_{key}")
            self.status_labels[key] = lbl
            sb.addPermanentWidget(lbl, 1 if key == "error" else 0)
        self.address.valueChanged.connect(
            lambda v: self.status_labels["address"].setText(f"GPIB addr: {v}"))

    def _build_log(self) -> QWidget:
        """Log panel under the display (toggle with the Log button)."""
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setObjectName("log")
        mono = QFont("Consolas", 9)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.log_view.setFont(mono)
        self.log_view.setFixedHeight(96)
        return self.log_view

    # ----------------------------------------------------------------- public
    def log(self, message: str, error: bool = False) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        text = html.escape(f"{stamp}  {message}")
        if error:
            self.log_view.appendHtml(f'<span style="color:{ERROR_COLOUR}">{text}</span>')
            self.status_labels["error"].setText(message)
        else:
            self.log_view.appendHtml(text)

    # ---------------------------------------------------------------- private
    def _on_function_key(self, name: str) -> None:
        if name in MENU_KEYS:
            self.softkeys.show_menu(name)
        else:
            self.softkeys.clear()
