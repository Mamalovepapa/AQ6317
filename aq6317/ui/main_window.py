"""Main window: menu bar, screen + soft keys, function-key row, docks, status bar.

Layout: docs/UI_STYLE.md "Layout" (PLAN step 2b). Layout only: keys open their soft-key
menus and log what was pressed; nothing is sent to an instrument yet (PLAN steps 3-5).
"""

from __future__ import annotations

import html
from datetime import datetime

from PySide6.QtCore import QPoint, QRect, QSettings, QSize, Qt
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import (
    QDockWidget, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
    QScrollArea, QSizePolicy, QTabWidget, QVBoxLayout, QWidget,
)

from aq6317 import __version__
from aq6317.model.state import InstrumentState
from aq6317.ui.connection_dialog import ConnectionDialog, ConnectionSettings
from aq6317.ui.display import SpectrumDisplay, placeholder_trace
from aq6317.ui.front_panel import FrontPanel
from aq6317.ui.function_keys import FunctionKeyBar, build_key_menu
from aq6317.ui.menus import MENU_KEYS
from aq6317.ui.report_tab import ReportTab
from aq6317.ui.softkeys import SoftKeyColumn

ERROR_COLOUR = "#D23A3A"
OK_COLOUR = "#1E9E5A"
IDLE_COLOUR = "#8A94A0"
NOT_WIRED = "not wired yet (PLAN steps 3-5)"
LATER = "Available in a later step"

MIN_SIZE = QSize(640, 520)
COMFORTABLE_SIZE = QSize(800, 670)     # the default never starts smaller, if the screen allows


def default_window_size(available: QRect) -> QSize:
    """Half the available screen, but not below COMFORTABLE_SIZE or above the screen."""
    w = max(available.width() // 2, COMFORTABLE_SIZE.width())
    h = max(available.height() // 2, COMFORTABLE_SIZE.height())
    return QSize(min(w, available.width()), min(h, available.height()))


class MainWindow(QMainWindow):
    """`demo` None = last used mode. `settings` None = nothing is read or remembered."""

    def __init__(self, demo: bool | None = None, settings: QSettings | None = None):
        super().__init__()
        self.setWindowTitle("AQ6317 / AQ6317B Control")
        self.setMinimumSize(MIN_SIZE)
        self.state = InstrumentState()
        self._settings = settings
        self._panel_extra = 0            # width added to the window for the front panel
        self.connection = self._load_connection(demo)

        self._build_central()
        self._build_docks()
        self._build_status_bar()
        self._build_menu_bar()
        self._connect_signals()
        self._restore_geometry()

        self.open_menu("SWEEP")
        wl, lvl = placeholder_trace(self.state)
        self.display.set_trace("A", wl, lvl)
        self.log("Layout preview: the trace is a static placeholder")

    # ------------------------------------------------------------------ build
    def _build_central(self) -> None:
        self.display = SpectrumDisplay(self.state)
        self.softkeys = SoftKeyColumn(self.state)
        self.key_bar = FunctionKeyBar()

        analyzer = QWidget()
        analyzer.setObjectName("analyzerPage")
        page = QVBoxLayout(analyzer)
        page.setContentsMargins(4, 4, 4, 4)
        page.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(self.display, 1)
        row.addWidget(self.softkeys)
        page.addLayout(row, 1)
        page.addWidget(self.key_bar)

        self.report_tab = ReportTab()
        report_scroll = QScrollArea()
        report_scroll.setWidget(self.report_tab)
        report_scroll.setWidgetResizable(True)
        report_scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.tabs = QTabWidget()
        self.tabs.addTab(analyzer, "Analyzer")
        self.tabs.addTab(report_scroll, "FBG Report")
        self.setCentralWidget(self.tabs)

    def _build_docks(self) -> None:
        self.front_panel = FrontPanel()
        scroll = QScrollArea()
        scroll.setObjectName("panelScroll")
        scroll.setWidget(self.front_panel)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedWidth(self.front_panel.width() + 14)
        self.panel_dock = QDockWidget("Front panel", self)
        self.panel_dock.setObjectName("panelDock")
        self.panel_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.panel_dock.setWidget(scroll)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.panel_dock)
        self.panel_dock.hide()

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setObjectName("log")
        self.log_view.setMinimumHeight(60)
        self.log_view.setMaximumBlockCount(5000)
        self.log_dock = QDockWidget("Log", self)
        self.log_dock.setObjectName("logDock")
        self.log_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.log_dock.setWidget(self.log_view)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.log_dock)
        self.log_dock.hide()
        # The front panel keeps the full height; the log goes under the screen only.
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)

    def _build_menu_bar(self) -> None:
        bar = self.menuBar()
        self.actions_by_name: dict[str, QAction] = {}

        def add(menu, name: str, slot=None) -> QAction:
            """No slot = not implemented yet: greyed."""
            a = QAction(name, self)
            if slot is None:
                a.setEnabled(False)
                a.setToolTip(LATER)
            else:
                a.triggered.connect(lambda _=False: slot())
            menu.addAction(a)
            self.actions_by_name[name] = a
            return a

        file_menu = bar.addMenu("File")
        file_menu.setToolTipsVisible(True)
        add(file_menu, "Save CSV")                                     # PLAN step 6
        add(file_menu, "Save PNG")                                     # PLAN step 6
        add(file_menu, "FBG Report", lambda: self.tabs.setCurrentIndex(1))
        file_menu.addSeparator()
        add(file_menu, "Exit", self.close)

        add(bar, "Connect")                                            # PLAN step 3
        add(bar, "Disconnect")                                         # PLAN step 3

        add(bar.addMenu("Setting"), "Connection settings...", self._edit_connection)

        view = bar.addMenu("View")
        for dock, name in ((self.panel_dock, "Show front panel"), (self.log_dock, "Show log")):
            a = dock.toggleViewAction()
            a.setText(name)
            view.addAction(a)
            self.actions_by_name[name] = a

        add(bar.addMenu("Help"), "About", self._about)

    def _build_status_bar(self) -> None:
        sb = self.statusBar()
        self.status_dot = QLabel("●")
        self.status_dot.setObjectName("status_dot")
        self.status_labels: dict[str, QLabel] = {}
        sb.addWidget(self.status_dot)
        for key in ("connection", "target", "message"):
            lbl = QLabel()
            lbl.setObjectName(f"status_{key}")
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            self.status_labels[key] = lbl
            sb.addWidget(lbl, 1 if key == "message" else 0)
        # A long message is clipped; it must not widen the window.
        self.status_labels["message"].setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.set_connected(False)
        self._show_target()

    def _connect_signals(self) -> None:
        self.key_bar.key_pressed.connect(self._on_function_key)
        self.front_panel.function_key_pressed.connect(self._on_function_key)
        self.front_panel.local_pressed.connect(lambda: self._on_function_key("LOCAL"))
        self.front_panel.data_entry.connect(lambda text: self.log(f"[DATA] {text} — {NOT_WIRED}"))
        for source in (self.front_panel.sweep_key_pressed, self.display.sweep_pressed):
            source.connect(lambda name: self.log(f"[SWEEP] {name} — {NOT_WIRED}"))
        self.display.menu_requested.connect(self._show_key_menu)
        self.softkeys.soft_key_pressed.connect(
            lambda menu, label: self.log(f"[{menu}] <{label}> — {NOT_WIRED}"))
        self.softkeys.option_changed.connect(lambda *_: self.display.apply_state(self.state))
        self.panel_dock.toggleViewAction().toggled.connect(self._make_room_for_panel)

    # ----------------------------------------------------------------- public
    def log(self, message: str, error: bool = False) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        text = html.escape(f"{stamp}  {message}")
        self.log_view.appendHtml(f'<span style="color:{ERROR_COLOUR}">{text}</span>' if error else text)
        status = self.status_labels["message"]
        status.setText(message)
        status.setToolTip(message)
        status.setStyleSheet(f"color: {ERROR_COLOUR};" if error else "")

    def set_connected(self, connected: bool) -> None:
        """Status bar only. Step 3 calls this from the worker's signals."""
        self.status_labels["connection"].setText(
            f"Status: {'CONNECTED' if connected else 'DISCONNECTED'}")
        self.status_dot.setStyleSheet(f"color: {OK_COLOUR if connected else IDLE_COLOUR};")

    def open_menu(self, name: str) -> None:
        """Open the soft-key menu of a function key, from whichever place it was pressed."""
        self.softkeys.show_menu(name)
        self.key_bar.set_current(name)
        self.front_panel.keys[name].setChecked(True)

    # ------------------------------------------------------------------ events
    def closeEvent(self, event) -> None:
        if self._settings is not None:
            self.panel_dock.hide()             # gives back the width added for the panel
            self._settings.setValue("window/geometry", self.saveGeometry())
        super().closeEvent(event)

    # ---------------------------------------------------------------- private
    def _on_function_key(self, name: str) -> None:
        if name in MENU_KEYS:
            self.tabs.setCurrentIndex(0)
            self.open_menu(name)
        else:
            self.log(f"[{name}] — {NOT_WIRED}")

    def _show_key_menu(self, pos: QPoint) -> None:
        menu = build_key_menu(self, self._on_function_key, self.softkeys.menu_name)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(pos)

    def _available(self) -> QRect:
        return (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()

    def _restore_geometry(self) -> None:
        saved = self._settings.value("window/geometry") if self._settings is not None else None
        if saved is not None and self.restoreGeometry(saved):
            return
        area = self._available()
        size = default_window_size(area)
        self.resize(size)
        self.move(area.center() - QPoint(size.width() // 2, size.height() // 2))

    def _make_room_for_panel(self, shown: bool) -> None:
        """Widen the window for the front panel if the screen has room, so the display
        keeps its size; give the width back when the panel is hidden."""
        panel = self.panel_dock.widget().width() + 6
        before = self.width()            # raising the minimum may already widen the window
        self.setMinimumWidth(MIN_SIZE.width() + (panel if shown else 0))
        if self.isMaximized() or self.isFullScreen():
            self._panel_extra = 0
            return
        if shown:
            area = self._available()
            self.resize(min(before + panel, max(before, area.width())), self.height())
            self._panel_extra = self.width() - before
            if self.x() + self.width() > area.right():
                self.move(max(area.left(), area.right() - self.width()), self.y())
        else:
            self.resize(self.width() - self._panel_extra, self.height())
            self._panel_extra = 0

    def _load_connection(self, demo: bool | None) -> ConnectionSettings:
        default = ConnectionSettings()
        if self._settings is None:
            return ConnectionSettings(demo=default.demo if demo is None else demo)
        s = self._settings
        saved_demo = s.value("connection/demo", default.demo, type=bool)
        return ConnectionSettings(
            saved_demo if demo is None else demo,
            min(30, max(0, s.value("connection/address", default.address, type=int))),
            min(120, max(1, s.value("connection/timeout_s", default.timeout_s, type=int))))

    def apply_connection_settings(self, new: ConnectionSettings) -> None:
        self.connection = new
        if self._settings is not None:
            self._settings.setValue("connection/demo", new.demo)
            self._settings.setValue("connection/address", new.address)
            self._settings.setValue("connection/timeout_s", new.timeout_s)
        self._show_target()
        self.log(f"Connection settings: {new.target}, timeout {new.timeout_s} s")

    def _show_target(self) -> None:
        self.status_labels["target"].setText(self.connection.target)

    def _edit_connection(self) -> None:
        dialog = ConnectionDialog(self.connection, self)
        if dialog.exec():
            self.apply_connection_settings(dialog.result_settings())

    def _about(self) -> None:
        QMessageBox.about(
            self, "About",
            f"<b>AQ6317 / AQ6317B Control</b><br>Version {__version__}<br><br>"
            "PC control program for the AQ6317B optical spectrum analyzer.")
