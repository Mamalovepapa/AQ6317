"""Main window: menu bar, screen + soft keys, function-key row, docks, status bar.

Layout: docs/UI_STYLE.md "Layout" (PLAN step 2b). Function keys open their soft-key
menus. Connect / Disconnect, the sweep keys, LOCAL and the soft keys listed in key_actions.py
work; the others only log what was pressed (PLAN step 5). All instrument I/O goes through
InstrumentWorker. The File menu and the FBG report tab save files on the PC (PLAN step 6).
"""

from __future__ import annotations

import html
import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSettings, QSize, Qt, Slot
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import (
    QDockWidget, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
    QScrollArea, QSizePolicy, QTabWidget, QVBoxLayout, QWidget,
)

from aq6317 import __version__
from aq6317.instrument import commands as c
from aq6317.instrument.commands import SWEEP_CODES
from aq6317.instrument.driver import FBG_SETUPS, MODELS, REFLECTION, TRANSMISSION
from aq6317.instrument.simulator import SPECTRA
from aq6317.instrument.transport import create_transport
from aq6317.instrument.worker import InstrumentWorker
from aq6317.model.state import TRACES, InstrumentState
from aq6317.report.fbg_pdf import write_pdf
from aq6317.report.trace_csv import TraceFile, TraceFileError, read_trace, write_trace
from aq6317.ui.connection_dialog import MAX_BOARD, ConnectionDialog, ConnectionSettings
from aq6317.ui.display import SpectrumDisplay
from aq6317.ui.front_panel import FrontPanel
from aq6317.ui.function_keys import FunctionKeyBar, build_key_menu
from aq6317.ui import files
from aq6317.ui import key_actions as ka
from aq6317.ui import value_entry
from aq6317.ui.menus import MENU_KEYS, SoftKey
from aq6317.ui.report_tab import ReportTab
from aq6317.ui.softkeys import SoftKeyColumn
from aq6317.ui.memory_list import MemoryBook, MemoryListDialog
from aq6317.ui.trace_list import TraceBook, TraceListDialog

ERROR_COLOUR = "#D23A3A"
OK_COLOUR = "#1E9E5A"
IDLE_COLOUR = "#8A94A0"
NOT_WIRED = "not wired yet"
KEYPAD_NOTE = ("the keypad is not used in this version. Press a soft key (for example "
               "CENTER) to type a value")
MEASURING = "Measuring the grating ..."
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
        self.trace_book = TraceBook()
        self.trace_list: TraceListDialog | None = None
        self.memory_book = MemoryBook()
        self.memory_list: MemoryListDialog | None = None
        self._last_memory = ""
        self.model_name = ""             # from the last connection (*IDN? or the setting)
        self._fbg_trace = ""
        self._demo_setup = False            # the demo spectrum chose the FBG setup, not the user
        self._settings = settings
        self._panel_extra = 0            # width added to the window for the front panel
        self.connection = self._load_connection(demo)
        self.is_connected = False
        self.worker = InstrumentWorker(self)      # its thread starts with the first job

        self._build_central()
        self._build_docks()
        self._build_status_bar()
        self._build_menu_bar()
        self._connect_signals()
        self._restore_geometry()

        self.open_menu("SWEEP")
        self.log("Not connected. Press Connect")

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
        add(file_menu, "Save CSV...", self.save_csv)
        add(file_menu, "Save PNG...", self.save_png)
        add(file_menu, "Load trace...", self.load_csv)
        clear = add(file_menu, "Clear loaded CSV", self.clear_loaded_csv)
        clear.setEnabled(False)
        clear.setToolTip("")
        file_menu.addSeparator()
        add(file_menu, "FBG Report", lambda: self.tabs.setCurrentIndex(1))
        file_menu.addSeparator()
        add(file_menu, "Exit", self.close)

        add(bar, "Connect", self.connect_instrument)
        add(bar, "Disconnect", self.disconnect_instrument).setEnabled(False)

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
        self.front_panel.data_entry.connect(lambda text: self.log(f"[DATA] {text} — {KEYPAD_NOTE}"))
        for source in (self.front_panel.sweep_key_pressed, self.display.sweep_pressed):
            source.connect(self._on_sweep_key)
        self.display.menu_requested.connect(self._show_key_menu)
        self.display.box_clicked.connect(self._on_value_box)
        self.display.line_marker_dropped.connect(self._on_line_marker_dropped)
        self.softkeys.soft_key_pressed.connect(self._on_soft_key)
        self.softkeys.intercept = self._run_soft_key
        self.softkeys.option_changed.connect(lambda *_: self.display.apply_state(self.state))
        self.panel_dock.toggleViewAction().toggled.connect(self._make_room_for_panel)
        r = self.report_tab
        r.measure_button.clicked.connect(self.measure_fbg)
        r.save_txt_button.clicked.connect(self.save_report_txt)
        r.save_pdf_button.clicked.connect(self.save_report_pdf)
        if self._settings is not None:
            saved = self._settings.value("report/setup", TRANSMISSION)
            r.set_setup(saved if saved in FBG_SETUPS else TRANSMISSION)
            r.company.setText(self._settings.value("report/company", r.company.text()))
        r.save_png_button.clicked.connect(self.save_report_png)

        # Methods, not lambdas: Qt then runs them in the UI thread (see worker.py).
        w = self.worker
        w.connected.connect(self._on_connected)
        w.disconnected.connect(self._on_disconnected)
        w.state_changed.connect(self._on_state)
        w.sweep_state.connect(self._on_sweep_state)
        w.trace_ready.connect(self._on_trace)
        w.memory_done.connect(self._on_memory_done)
        w.fbg_measured.connect(self._on_fbg_measured)
        w.log.connect(self._on_io)
        w.warning.connect(self._on_warning)
        w.error.connect(self._on_error)

    # ----------------------------------------------------------------- public
    def connect_instrument(self) -> None:
        s = self.connection
        for name in ("Connect", "Connection settings..."):
            self.actions_by_name[name].setEnabled(False)
        self.display.clear_traces()               # never show demo data as analyzer data
        self.trace_book.clear()
        self.memory_book.clear()                  # what the PC saved: known for this connection only
        self.log(f"Connecting to {s.target} ...")
        self.worker.connect_instrument(create_transport(s.demo, s.spectrum, s.board), s.address,
                                       s.timeout_s * 1000, "" if s.demo else s.model)

    def disconnect_instrument(self) -> None:
        self.worker.disconnect_instrument()

    def _append_log(self, message: str, error: bool = False) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        text = html.escape(f"{stamp}  {message}")
        self.log_view.appendHtml(f'<span style="color:{ERROR_COLOUR}">{text}</span>' if error else text)

    def log(self, message: str, error: bool = False) -> None:
        """Log line that also shows in the status bar."""
        self._append_log(message, error)
        status = self.status_labels["message"]
        status.setText(message)
        status.setToolTip(message)
        status.setStyleSheet(f"color: {ERROR_COLOUR};" if error else "")

    def set_connected(self, connected: bool) -> None:
        self.is_connected = connected
        if hasattr(self, "actions_by_name"):
            self.actions_by_name["Connect"].setEnabled(not connected)
            self.actions_by_name["Disconnect"].setEnabled(connected)
            self.actions_by_name["Connection settings..."].setEnabled(not connected)
        self.report_tab.set_connected(connected)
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
        self.worker.shutdown()
        if self._settings is not None:
            self.panel_dock.hide()             # gives back the width added for the panel
            self._settings.setValue("window/geometry", self.saveGeometry())
            if not self.connection.demo or not self._demo_setup:       # demo picks its own setup
                self._settings.setValue("report/setup", self.report_tab.setup())
            self._settings.setValue("report/company", self.report_tab.company.text().strip())
        super().closeEvent(event)

    # ---------------------------------------------------------------- private
    def _on_function_key(self, name: str) -> None:
        if name in MENU_KEYS:
            self.tabs.setCurrentIndex(0)
            self.open_menu(name)
            if name == "PEAK SEARCH" and self.is_connected:     # the key also runs the search (p. 5-38)
                bottom = self.state.value_text("search_kind") == "BOTTOM"
                self.worker.call("execute", c.BOTTOM_SEARCH if bottom else c.PEAK_SEARCH)
            if name == "ANALYSIS" and self.is_connected:        # it also runs the selected analysis (p. 5-42)
                if self.state.value_text("analysis_kind") == "ANALYSIS1":
                    self.worker.call("run_analysis1", self.state.value_text("analysis1"))
                else:
                    self.worker.call("measure_width", self.state.value_text("spec_width_method"))
        elif name == "LOCAL":
            if self._check_connected():
                self.worker.go_to_local()
                self.log("The analyzer's own keys work again (LOCAL). Any command takes control back")

    def _check_connected(self) -> bool:
        if not self.is_connected:
            self.log("Not connected. Press Connect", error=True)
        return self.is_connected

    def _on_sweep_key(self, kind: str) -> None:
        if self._check_connected():
            self.worker.sweep(kind)

    def _on_value_box(self, name: str) -> None:
        """A click on a white box of the screen: the same dialog as its soft key."""
        if not self._check_connected():
            return
        if name == "dB/D" and self.state.is_linear:       # a dB/D value would switch to LOG
            self.log("LIN scale has no dB/D. To go back to LOG scale press LEVEL, then LOG SCALE")
            return
        self._send(ka.ACTIONS[ka.VALUE_BOXES[name]])

    def _on_line_marker_dropped(self, number: int, value: float) -> None:
        if self._check_connected():
            self.worker.call("set_line_marker", number, value)
        else:
            self.display.apply_state(self.state)          # back to where it was

    def _on_soft_key(self, menu: str, label: str) -> None:
        if menu == "SWEEP" and label in SWEEP_CODES:
            self._on_sweep_key(label)
        elif (menu, label) not in ka.WIRED and not self._is_navigation(label):
            self.log(f"[{menu}] <{label}> — {NOT_WIRED}")

    def _is_navigation(self, label: str) -> bool:
        """RETURN and the keys that open a sub-menu do their work in the soft-key column."""
        menu = self.softkeys.current
        for page in menu.pages if menu is not None else []:
            for key in page:
                if key is not None and key.label.replace("\n", " ") == label:
                    return key.sub is not None or key.back
        return False

    def _run_soft_key(self, menu: str, key: SoftKey) -> bool:
        """Do what the key is wired to. True = the column must not flip the toggle itself."""
        action = ka.action_for(menu, key.label)
        if action is None:
            return False
        if self._check_connected():
            self._send(action)
        return bool(key.states)          # a wired toggle shows what the analyzer reports

    def _send(self, action: ka.Action) -> None:
        call, s = self.worker.call, self.state
        match action:
            case ka.Entry(command=cmd, title=title, value_id=value_id, linear_when_lin=lin):
                if lin and s.is_linear:
                    watts = value_entry.ask_linear_level(self, title, s.ref_level_w)
                    if watts is not None:
                        call("set_linear_ref", watts)
                elif cmd.steps:
                    names = [f"{v:g}" for v in cmd.steps]
                    current = self._number_in(value_id)
                    name = value_entry.ask_choice(self, title, f"{title} ({cmd.unit})", names,
                                                  f"{float(current):g}" if current else "")
                    if name is not None:
                        call("set_number", cmd, float(name))
                else:
                    value = value_entry.ask_number(self, title, cmd, self._number_in(value_id),
                                                   self._edge_check(cmd))
                    if value is not None:
                        call("set_number", cmd, value)
            case ka.Pick(command=cmd, title=title, value_id=value_id):
                name = value_entry.ask_choice(self, title, title, list(cmd.codes), s.value_text(value_id))
                if name is not None:
                    call("set_choice", cmd, name)
            case ka.Flip(command=cmd, option=option):
                names = cmd.names
                call("set_toggle", cmd, names[1 - names.index(s.value_text(option))])
            case ka.Run(code=code):
                call("execute", code)
            case ka.Set(command=cmd, value=value):
                call("set_number", cmd, value)
            case ka.Select(command=cmd, name=name):
                if cmd is c.DISPLAY_MODE and s.options["display_mode"] == name:
                    return                   # SPLIT again only opens its menu; a hold stays on
                call("set_choice", cmd, name)
            case ka.Pulse(name=name):
                call("set_pulse_mode", name)
            case ka.Do(method=method):
                call(method)
            case ka.Ask(method=method, command=cmd, title=title, value_id=value_id, args=args, log_only=log_only):
                if log_only and s.is_linear:
                    self.log(f"{title} can be set in LOG scale only", error=True)
                    return
                value = value_entry.ask_number(self, title, cmd, self._number_in(value_id))
                if value is not None:
                    call(method, *args, value)
            case ka.Digits():
                name = value_entry.ask_choice(self, "Marker level digits", "Decimals", ["1", "2", "3"],
                                              s.value_text("level_digit"))
                if name is not None:
                    call("set_marker_digits", int(name))
            case ka.Method():
                name = value_entry.ask_choice(self, "Spectral width", "Method", list(c.WIDTH_METHODS),
                                              s.value_text("spec_width_method"))
                if name is not None:
                    call("measure_width", name)
            case ka.Threshold():
                method = s.value_text("spec_width_method")
                value = value_entry.ask_number(self, f"Spectral width threshold ({method})",
                                               c.WIDTH_THRESHOLDS[method][1], self._number_in("spec_threshold"))
                if value is not None:
                    call("set_spec_threshold", value)
            case ka.Analysis1():
                name = value_entry.ask_choice(self, "ANALYSIS1", "Analysis", list(c.ANALYSIS1),
                                              s.value_text("analysis1"))
                if name is not None:
                    call("run_analysis1", name)
            case ka.TraceMode(trace=trace, code=code):
                call("set_trace_mode", trace, code)
            case ka.TraceNumber(trace=trace, command=cmd, title=title, value_id=value_id):
                value = value_entry.ask_number(self, title, cmd, self._number_in(value_id))
                if value is not None:
                    call("set_trace_number", trace, cmd, value)
            case ka.TraceShown(trace=trace):
                call("set_trace_shown", trace, not s.trace_shown[trace])
            case ka.NextTrace():
                active = s.value_text("active_trace")
                call("set_active_trace", c.TRACES[(c.TRACES.index(active) + 1) % len(c.TRACES)])
            case ka.CopyTrace(source=source, target=target):
                call("copy_trace", source, target)
            case ka.Label():
                text = value_entry.ask_text(self, "Label", s.label)
                if text is not None:
                    call("set_label", text)
            case ka.TraceList():
                self.show_trace_list()
            case ka.Memory(method=method, trace=trace, command=cmd, title=title):
                value = value_entry.ask_number(self, title, cmd, self._last_memory)
                if value is not None:
                    self._last_memory = f"{value:g}"
                    call(method, trace, value)
            case ka.MemoryList(close=close):
                if close:
                    if self.memory_list is not None:
                        self.memory_list.close()
                else:
                    self.show_memory_list()
            case ka.ListKind():
                kind = "CONDTN" if s.options["memory_list"] == "LBL" else "LBL"
                s.select_option("memory_list", kind)
                self.softkeys.apply_state(s)
                self.show_memory_list()

    # ------------------------------------------------------------- files (PC side)
    def _folder(self) -> Path:
        """The folder of the last file saved or loaded; Documents\\AQ6317 at first."""
        saved = self._settings.value("files/folder", "") if self._settings is not None else ""
        folder = Path(saved) if saved and Path(saved).is_dir() else files.default_folder()
        return folder

    def _remember_folder(self, path: Path) -> None:
        if self._settings is not None:
            self._settings.setValue("files/folder", str(path.parent))

    def save_csv(self) -> None:
        """File > Save CSV: one trace, as the analyzer sent it (dBm; dB for C after A-B ...)."""
        with_data = [t for t in TRACES if self.trace_book.data(t) is not None]
        if not with_data:
            self.log("No trace to save yet: run a sweep first", error=True)
            return
        active = self.state.options["active_trace"]
        trace = with_data[0] if len(with_data) == 1 else value_entry.ask_choice(
            self, "Save CSV", "Trace", with_data, active if active in with_data else with_data[0])
        if trace is None:
            return
        path = files.ask_save_path(self, f"Save trace {trace} as CSV", self._folder(),
                                   files.file_name(trace, "csv"), files.CSV_FILTER)
        if path is None:
            return
        wl, level = self.trace_book.data(trace)
        unit = "dB" if trace == "C" and self.state.c_relative else "dBm"
        try:
            write_trace(path, TraceFile(trace, wl, level, unit, self._csv_settings(trace)))
        except OSError as e:
            self.log(f"Could not save {path.name}: {e.strerror or e}", error=True)
            return
        self._remember_folder(path)
        self.log(f"Trace {trace} saved: {path}")

    def _csv_settings(self, trace: str) -> dict[str, str]:
        """The settings block of a CSV file: what the PC knows about this data."""
        r, s = self.trace_book.records[trace], self.state
        out = {"Model": self.model_name or "not known", "Saved": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
               "Data at": r.time, "Label": s.label, "Trace mode": r.mode, "From memory": r.source,
               "Start (nm)": f"{r.start_nm:.3f}", "Stop (nm)": f"{r.stop_nm:.3f}"}
        if r.known:
            out |= {"Resolution (nm)": f"{r.resolution_nm:.2f}", "Sensitivity": r.sensitivity,
                    "Average": str(r.average)}
        out |= {"Ref level (dBm)": f"{s.ref_level_dbm:.1f}", "Scale (dB/D)": f"{s.scale_db_div:.1f}"}
        return {k: v for k, v in out.items() if v != ""}

    def save_png(self, kind: str = "screen") -> None:
        """File > Save PNG: the analyzer screen as it is now."""
        path = files.ask_save_path(self, "Save the screen as PNG", self._folder(),
                                   files.file_name(kind, "png"), files.PNG_FILTER)
        if path is None:
            return
        if not self.display.grab().save(str(path), "PNG"):
            self.log(f"Could not save {path.name}", error=True)
            return
        self._remember_folder(path)
        self.log(f"Screen saved: {path}")

    def load_csv(self) -> None:
        """File > Load trace: show a saved CSV, or a text file of the analyzer itself, on the screen
        (view only: nothing goes to the analyzer)."""
        path = files.ask_open_path(self, "Load a trace (view only)", self._folder(), files.TRACE_FILTER)
        if path is None:
            return
        try:
            data = read_trace(path)
        except (OSError, UnicodeDecodeError, TraceFileError) as e:
            self.log(f"Could not load {path.name}: {e}", error=True)
            return
        self._remember_folder(path)
        if not self.is_connected:
            self._show_file_axes(data)
        self.display.set_file_trace(path.name, data.wavelength, data.level)
        self.actions_by_name["Clear loaded CSV"].setEnabled(True)
        x0, x1 = float(data.wavelength.min()), float(data.wavelength.max())
        note = ""
        if self.is_connected and (x1 < self.state.start_nm or x0 > self.state.stop_nm):
            note = f". It is outside the screen ({x0:.2f} to {x1:.2f} nm)"
        self.log(f"Loaded {path.name}: trace {data.trace}, {len(data.level)} points, view only{note}")

    def _show_file_axes(self, data: TraceFile) -> None:
        """Not connected: the screen takes the range, scale and conditions of the file. The markers
        and the analysis result of the analyzer's last screen no longer apply, so they go."""
        x0, x1 = float(data.wavelength.min()), float(data.wavelength.max())
        values: dict = {"center_nm": (x0 + x1) / 2, "span_nm": x1 - x0, "sampling_points": len(data.level),
                        "label": data.settings.get("Label", ""), "options": {"level_scale": "LOG"},
                        "analysis": None, "markers": {}, "line_markers": {}}
        for key, name, kind in (("ref_level_dbm", "Ref level (dBm)", float), ("scale_db_div", "Scale (dB/D)", float),
                                ("resolution_nm", "Resolution (nm)", float), ("sensitivity", "Sensitivity", str),
                                ("average", "Average", int)):
            try:
                values[key] = kind(data.settings[name])
            except (KeyError, ValueError):
                pass
        if "ref_level_dbm" in values:
            values["ref_level_w"] = 10 ** (values["ref_level_dbm"] / 10) / 1e3
        self.state.update(values)
        self._show_state()

    def clear_loaded_csv(self) -> None:
        self.display.clear_file_trace()
        self.actions_by_name["Clear loaded CSV"].setEnabled(False)
        self.log("Loaded CSV cleared")

    # ------------------------------------------------------------- FBG report
    def measure_fbg(self) -> None:
        if self._check_connected():
            self._fbg_trace = self.state.options["active_trace"]
            self.log(MEASURING)           # an old error must not stay in the status bar
            self.worker.call("measure_fbg", self.report_tab.setup())

    @Slot(object)
    def _on_fbg_measured(self, result) -> None:
        self.report_tab.show_measured(result.center_nm, result.fwhm_nm, self._fbg_trace, result.method,
                                      result.loss_db, result.reflectivity_pct)
        loss = "" if result.loss_db is None else (f", loss {result.loss_db:.2f} dB, reflectivity "
                                                  f"{result.reflectivity_pct:.2f} %")
        # A warning about this measurement came first: it stays in the status bar.
        show = self.log if self.status_labels["message"].text() == MEASURING else self._append_log
        show(f"FBG: center {result.center_nm:.3f} nm, FWHM {result.fwhm_nm:.3f} nm{loss} "
             f"(trace {self._fbg_trace}, {result.method})")

    def save_report_pdf(self) -> None:
        """The report page: product data, requirements, values and the measured trace."""
        report = self.report_tab.report(self.model_name, self.state.label)
        path = files.ask_save_path(self, "Save the FBG report as PDF", self._folder(),
                                   files.file_name("FBG", "pdf"), files.PDF_FILTER)
        if path is None:
            return
        trace = self.report_tab.measured_trace or self.state.options["active_trace"]
        wl, level = self.trace_book.data(trace) or (None, None)
        unit = "dB" if trace == "C" and self.state.c_relative else "dBm"
        try:
            write_pdf(path, report, wl, level, unit)
        except OSError as e:
            self.log(f"Could not save {path.name}: {e.strerror or e}", error=True)
            return
        self._remember_folder(path)
        self.log(f"FBG report saved: {path}")

    def save_report_txt(self) -> None:
        report = self.report_tab.report(self.model_name, self.state.label)
        path = files.ask_save_path(self, "Save the FBG report", self._folder(),
                                   files.file_name("FBG", "txt"), files.TXT_FILTER)
        if path is None:
            return
        try:
            report.write(path)
        except OSError as e:
            self.log(f"Could not save {path.name}: {e.strerror or e}", error=True)
            return
        self._remember_folder(path)
        self.log(f"FBG report saved: {path}")

    def save_report_png(self) -> None:
        """FBG report: the analyzer screen, next to the TXT file."""
        self.save_png("FBG")

    def _edge_check(self, command: c.Number):
        """START and STOP must fit each other; the analyzer keeps the one that is not changed."""
        if command is c.START:
            stop = float(self._number_in("stop"))
            return lambda start: c.check_edges(start, stop)
        if command is c.STOP:
            start = float(self._number_in("start"))
            return lambda stop: c.check_edges(start, stop)
        return None

    def _number_in(self, value_id: str | None) -> str:
        """The number part of a soft-key value ("1550.00nm" -> "1550.00"), for the pop-up."""
        if value_id is None:
            return ""
        m = re.match(r"-?\d+(?:\.\d+)?", self.state.value_text(value_id))
        return m.group(0) if m else ""

    # ------------------------------------------------------- from the worker
    @Slot(str)
    def _on_connected(self, model: str) -> None:
        self.model_name = model
        self.set_connected(True)
        setup = {"FBG": REFLECTION, "FBG transmission": TRANSMISSION, "Notch filter": TRANSMISSION}.get(
            self.connection.spectrum) if self.connection.demo else None
        self._demo_setup = setup is not None
        if setup is not None:
            self.report_tab.set_setup(setup)
        self.log(f"Connected: {model}{' (simulator)' if self.connection.demo else ''}")

    @Slot()
    def _on_disconnected(self) -> None:
        self.set_connected(False)
        self._on_sweep_state("STOP")
        self._append_log("Disconnected")

    @Slot(dict)
    def _on_state(self, values: dict) -> None:
        self.state.update(values)
        self._show_state()

    @Slot(str)
    def _on_sweep_state(self, name: str) -> None:
        self.state.sweep_state = name
        self._show_state()

    def _show_state(self) -> None:
        self.display.apply_state(self.state)
        self.softkeys.apply_state(self.state)
        self._refresh_trace_list()

    @Slot(str, object, object)
    def _on_trace(self, name: str, wavelength, level) -> None:
        self.display.set_trace(name, wavelength, level)
        self.trace_book.note(name, wavelength, level, self.state)
        self._refresh_trace_list()

    def show_trace_list(self) -> None:
        if self.trace_list is None:
            self.trace_list = TraceListDialog(self)
        self.trace_list.refresh(self.trace_book.rows(self.state))
        self.trace_list.show()
        self.trace_list.raise_()

    def show_memory_list(self) -> None:
        if self.memory_list is None:
            self.memory_list = MemoryListDialog(self)
        self._refresh_memory_list(force=True)
        self.memory_list.show()
        self.memory_list.raise_()

    def _refresh_memory_list(self, force: bool = False) -> None:
        if self.memory_list is not None and (force or self.memory_list.isVisible()):
            kind = self.state.options["memory_list"]
            self.memory_list.refresh(kind, self.memory_book.rows(kind))

    @Slot(str, str, int)
    def _on_memory_done(self, method: str, trace: str, number: int) -> None:
        """Like the analyzer's message line: "A → MEM12" after a save, "MEM12 → A" after a recall."""
        if method == "save_trace":
            self.memory_book.saved(number, trace, self.state, self.trace_book.records.get(trace))
            self.log(f"{trace} → MEM{number:02d}")
        else:
            record = self.memory_book.records.get(number)
            self.trace_book.recalled(trace, record.data if record else None, f"MEM{number:02d}")
            self.log(f"MEM{number:02d} → {trace}")
        self._refresh_memory_list()

    def _refresh_trace_list(self) -> None:
        if self.trace_list is not None and self.trace_list.isVisible():
            self.trace_list.refresh(self.trace_book.rows(self.state))

    @Slot(str)
    def _on_io(self, text: str) -> None:
        self._append_log(text)

    @Slot(str)
    def _on_warning(self, text: str) -> None:
        self.log(text, error=True)

    @Slot(str)
    def _on_error(self, text: str) -> None:
        self.log(text, error=True)
        self.display.apply_state(self.state)      # a dragged marker that was refused goes back
        if not self.is_connected:                 # a failed Connect can be tried again
            self.set_connected(False)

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
        saved_spectrum = s.value("connection/spectrum", default.spectrum)
        saved_demo = s.value("connection/demo", default.demo, type=bool)
        saved_model = s.value("connection/model", default.model)
        return ConnectionSettings(
            saved_demo if demo is None else demo,
            min(30, max(0, s.value("connection/address", default.address, type=int))),
            min(120, max(1, s.value("connection/timeout_s", default.timeout_s, type=int))),
            saved_spectrum if saved_spectrum in SPECTRA else default.spectrum,
            saved_model if saved_model in MODELS else default.model,
            min(MAX_BOARD, max(0, s.value("connection/board", default.board, type=int))))

    def apply_connection_settings(self, new: ConnectionSettings) -> None:
        self.connection = new
        if self._settings is not None:
            self._settings.setValue("connection/demo", new.demo)
            self._settings.setValue("connection/board", new.board)
            self._settings.setValue("connection/address", new.address)
            self._settings.setValue("connection/timeout_s", new.timeout_s)
            self._settings.setValue("connection/spectrum", new.spectrum)
            self._settings.setValue("connection/model", new.model)
        self._show_target()
        detail = (f"{new.spectrum} spectrum" if new.demo
                  else f"timeout {new.timeout_s} s, model {new.model or 'from *IDN?'}")
        self.log(f"Connection settings: {new.target}, {detail}")

    def _show_target(self) -> None:
        self.status_labels["target"].setText(self.connection.target)

    def connection_dialog(self) -> ConnectionDialog:
        dialog = ConnectionDialog(self.connection, self)
        dialog.find_requested.connect(self._find_instruments)
        self.worker.instruments_found.connect(dialog.show_found)
        return dialog

    @Slot()
    def _find_instruments(self) -> None:
        self.worker.find_instruments(create_transport(False))

    def _edit_connection(self) -> None:
        dialog = self.connection_dialog()
        if dialog.exec():
            self.apply_connection_settings(dialog.result_settings())
        dialog.deleteLater()

    def _about(self) -> None:
        QMessageBox.about(
            self, "About",
            f"<b>AQ6317 / AQ6317B Control</b><br>Version {__version__}<br><br>"
            "PC control program for the AQ6317B optical spectrum analyzer.")
