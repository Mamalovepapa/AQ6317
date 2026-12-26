"""Analyzer screen, laid out like the AQ6370D Viewer but with AQ6317B content.

Top to bottom: header (label + clock), marker data + trace status, MEAS CONDITION, one graph
(NORMAL DISPLAY) or two (SPLIT DISPLAY; ui/graph_pane.py), then the footer (flags, pointer
readout and RPT / SGL / STP). Colours and fonts: docs/UI_STYLE.md "Display screen".
"""

from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtCore import QDateTime, QLocale, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from aq6317.instrument import commands as c
from aq6317.model.state import TRACES, InstrumentState
from aq6317.ui.graph_pane import (  # noqa: F401  (sub_scale and the colours are used from here too)
    CENTER as _CENTER, LEFT as _LEFT, RIGHT as _RIGHT, SCREEN_BG, SCREEN_TEXT, SUB_STEPS, TRACE_COLOURS,
    GraphPane, noise_masked, screen_label as _label, sub_scale,
)

FRAME_BG = "#33386B"          # blue frame around the black areas
VALUE_TEXT = "#FFE94A"
MARKER_COLOUR = "#FFFFFF"
LINE_MARKER_COLOUR = "#B9BEE8"
WIDTH_MARKER_COLOUR = "#7FE0E0"      # the two edges of a measured width: λc ± Δλ/2
DEFAULT_TITLE = "AQ6317B  OPTICAL SPECTRUM ANALYZER"     # shown while the analyzer has no label

MARKER_ROWS = 4                # moving marker + three fixed markers
SWEEP_BUTTONS = (("RPT", "REPEAT", "Repeat sweep"), ("SGL", "SINGLE", "Single sweep"),
                 ("STP", "STOP", "Stop sweep"))

pg.setConfigOptions(antialias=True)


class SpectrumDisplay(QFrame):
    """The instrument screen."""

    menu_requested = Signal(QPoint)      # right-click, global position
    sweep_pressed = Signal(str)          # REPEAT / SINGLE / STOP
    box_clicked = Signal(str)            # a white value box (key_actions.VALUE_BOXES)
    line_marker_dropped = Signal(int, float)   # dragged with the mouse: number 1-4, nm or dBm

    def __init__(self, state: InstrumentState, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("screen")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._state = state
        self._font_px = 0
        self._raw: dict = {}         # trace -> (nm, levels) as the analyzer sent them, the newest

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(3)
        layout.addLayout(self._build_header())
        layout.addLayout(self._build_data_area())
        layout.addWidget(self._build_conditions())
        layout.addLayout(self._build_graph(), 1)
        layout.addLayout(self._build_footer())

        self._clock = QTimer(self)
        self._clock.timeout.connect(self._tick)
        self._clock.start(1000)
        self._tick()

        self._hover_proxies = [
            pg.SignalProxy(pane.plot.scene().sigMouseMoved, rateLimit=30,
                           slot=lambda evt, pane=pane: self._on_mouse_moved(evt, pane))
            for pane in (self.upper, self.lower)]
        self._scale_fonts()
        self.apply_state(state)

    # ------------------------------------------------------------------- build
    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.lbl_title = _label(DEFAULT_TITLE, "screenTitle")
        self.lbl_clock = _label("", "screenTitle", _RIGHT)
        row.addWidget(self.lbl_title, 3)
        row.addWidget(self.lbl_clock, 2)
        return row

    def _build_data_area(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)

        self.data_area = QFrame()
        self.data_area.setObjectName("blackBox")
        g = QGridLayout(self.data_area)
        g.setContentsMargins(6, 2, 6, 2)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(0)
        # One row per marker: name, value, difference.
        self.marker_names = [_label() for _ in range(MARKER_ROWS)]
        self.marker_labels = [_label("", "screenValue") for _ in range(MARKER_ROWS)]
        self.marker_diffs = [_label("", "screenValue") for _ in range(MARKER_ROWS)]
        self.marker_diffs[0].setObjectName("")           # row 0 holds the heading of the column
        for r, row_labels in enumerate(zip(self.marker_names, self.marker_labels, self.marker_diffs)):
            for column, lbl in enumerate(row_labels):
                g.addWidget(lbl, r, column)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(2, 1)
        row.addWidget(self.data_area, 1)

        self.trace_box = QFrame()
        self.trace_box.setObjectName("blackBox")
        t = QVBoxLayout(self.trace_box)
        t.setContentsMargins(3, 2, 3, 2)
        t.setSpacing(0)
        self.trace_rows: dict[str, QLabel] = {}
        for name in TRACES:
            lbl = _label()
            lbl.setMinimumWidth(0)
            t.addWidget(lbl, 1)
            self.trace_rows[name] = lbl
        t.addStretch(1)
        row.addWidget(self.trace_box)
        return row

    def _build_conditions(self) -> QFrame:
        box = QFrame()
        box.setObjectName("blackBox")
        v = QVBoxLayout(box)
        v.setContentsMargins(6, 1, 6, 2)
        v.setSpacing(0)
        v.addWidget(_label("<MEAS CONDITION>"))
        row = QHBoxLayout()
        row.setSpacing(4)
        self.condition_labels: dict[str, QLabel] = {}
        for name in ("START", "STOP", "CENTER", "SPAN"):
            caption = _label(f"{name}:")
            caption.setMinimumWidth(0)
            row.addWidget(caption)
            value = _label("", "screenValue")
            row.addWidget(value, 1)
            self.condition_labels[name] = value
        v.addLayout(row)
        return box

    def _build_graph(self) -> QVBoxLayout:
        """The upper pane; in SPLIT DISPLAY also the lower one. Markers are drawn in the pane of the
        active trace."""
        v = QVBoxLayout()
        v.setSpacing(6)
        self.upper, self.lower = GraphPane(), GraphPane()
        self.lower.hide()
        for pane in (self.upper, self.lower):
            pane.box_clicked.connect(self.box_clicked)
        v.addWidget(self.upper, 1)
        v.addWidget(self.lower, 1)
        p = self.upper                        # names kept from before split display existed
        self.plot, self.curves, self.grid_x, self.grid_y, self.ref_tag = p.plot, p.curves, p.grid_x, p.grid_y, p.ref_tag
        self.level_axis, self.level_labels, self.lbl_ref, self.lbl_unit = p.level_axis, p.level_labels, p.lbl_ref, p.lbl_unit
        self.sub_axis, self.sub_labels, self.lbl_sub_unit = p.sub_axis, p.sub_labels, p.lbl_sub_unit
        self.setting_labels, self.setting_units, self.axis_labels = p.setting_labels, p.setting_units, p.axis_labels

        self.moving_marker = pg.ScatterPlotItem(
            size=11, symbol="t", pen=pg.mkPen(MARKER_COLOUR), brush=pg.mkBrush(None))
        self.fixed_markers = pg.ScatterPlotItem(
            size=9, symbol="t", pen=pg.mkPen(MARKER_COLOUR), brush=pg.mkBrush(MARKER_COLOUR))
        self.fixed_marker_names: list[pg.TextItem] = []
        grab = pg.mkPen(MARKER_COLOUR, width=2)        # under the mouse: it can be dragged
        dash = pg.mkPen(LINE_MARKER_COLOUR, style=Qt.PenStyle.DashLine)
        self.line_markers = {
            n: pg.InfiniteLine(angle=a, pen=dash, hoverPen=grab, movable=True, label="", labelOpts={
                "position": pos, "color": LINE_MARKER_COLOUR, "fill": (0, 0, 0, 200)})
            for n, a, pos in (("L1", 90, 0.95), ("L2", 90, 0.87), ("L3", 0, 0.85), ("L4", 0, 0.85))}
        for n, line in self.line_markers.items():
            line.hide()
            line.setCursor(Qt.CursorShape.SplitVCursor if n in ("L3", "L4") else Qt.CursorShape.SplitHCursor)
            line.sigDragged.connect(lambda _line, n=n: self._on_line_dragged(n))
            line.sigPositionChangeFinished.connect(lambda _line, n=n: self._on_line_dropped(n))
        dots = pg.mkPen(WIDTH_MARKER_COLOUR, style=Qt.PenStyle.DotLine, width=1.3)
        self.width_markers = [pg.InfiniteLine(angle=90, pen=dots, movable=False) for _ in range(2)]
        for line in self.width_markers:
            line.hide()
        self.marker_pane = self.upper
        for item in self._marker_items():
            self.upper.item.addItem(item, ignoreBounds=item in self.width_markers)
        return v

    def _marker_items(self) -> list:
        return [self.moving_marker, self.fixed_markers, *self.fixed_marker_names,
                *self.line_markers.values(), *self.width_markers]

    def _move_markers(self, pane: GraphPane) -> None:
        """The markers sit on the active trace: in SPLIT DISPLAY that can be the lower pane."""
        if pane is self.marker_pane:
            return
        for item in self._marker_items():
            ignore = item in self.width_markers or isinstance(item, pg.TextItem)
            self.marker_pane.item.removeItem(item)
            pane.item.addItem(item, ignoreBounds=ignore)
        self.marker_pane = pane

    def _build_footer(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(4)
        self.lbl_flags = _label("", "valueBox", _CENTER)       # reversed text, like on the analyzer
        self.lbl_flags.hide()
        row.addWidget(self.lbl_flags)
        self.lbl_hover = _label("", "screenHint")
        row.addWidget(self.lbl_hover, 1)
        self.sweep_buttons: dict[str, QPushButton] = {}
        for short, name, tip in SWEEP_BUTTONS:
            b = QPushButton(short)
            b.setProperty("role", "sweepButton")
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setFixedSize(46, 24)
            b.clicked.connect(lambda _=False, n=name: self._on_sweep(n))
            row.addWidget(b)
            self.sweep_buttons[short] = b
        return row

    # ------------------------------------------------------------------ public
    def apply_state(self, state: InstrumentState) -> None:
        """Panes, on-screen text and markers from the settings mirror."""
        self._state = state
        options = state.options
        split = options["display_mode"] == "SPLIT"
        up = {t for t in TRACES if not split or options[f"split_{t.lower()}"] == "UP"}
        self.lower.setVisible(split)
        released = []
        for pane, held in ((self.upper, split and options["upper_hold"] == "ON"),
                           (self.lower, split and options["lower_hold"] == "ON")):
            if pane.held and not held:
                released.append(pane)
            pane.set_held(held)
        self.upper.apply(state, up)
        self.lower.apply(state, set(TRACES) - up)
        for pane in released:                # the waveforms change to the newest data (p. 5-89)
            for name, (wl, lvl) in self._raw.items():
                pane.set_trace(name, wl, lvl)
        active = options["active_trace"]
        self._move_markers(self.upper if active in up else self.lower)

        self.lbl_title.setText(state.label or DEFAULT_TITLE)
        x0, x1 = state.start_nm, state.stop_nm
        if x1 <= x0:
            x0, x1 = x0 - 0.05, x0 + 0.05
        for name, value in (("START", x0), ("STOP", x1), ("CENTER", state.center_nm)):
            self.condition_labels[name].setText(f"{value:.2f}nm")
        self.condition_labels["SPAN"].setText(f"{state.span_nm:.1f}nm")

        self._show_markers(state)

        for name, lbl in self.trace_rows.items():
            shown = state.trace_shown[name]
            lbl.setText(f"{name}:{state.trace_mode[name]:<8} /{'DSP' if shown else 'BLK'}")
            colour = TRACE_COLOURS[name]
            lbl.setStyleSheet(f"background: {colour}; color: #000000;" if name == active
                              else f"color: {colour};")

        for short, name, _tip in SWEEP_BUTTONS:
            self.sweep_buttons[short].setChecked(state.sweep_state == name)
        self._place_level_labels()

    @property
    def _axis(self):
        return self.marker_pane.axis

    def set_trace(self, trace: str, wl, lvl) -> None:
        """`lvl` is in dBm, as read from the analyzer (the driver converts linear data)."""
        self._raw[trace] = (wl, lvl)
        for pane in (self.upper, self.lower):
            pane.set_trace(trace, wl, lvl)

    def set_file_trace(self, name: str, wl, lvl) -> None:
        """File > Load CSV: drawn in the upper graph, in the colour of no trace (view only)."""
        self.upper.set_file(name, wl, lvl)

    def clear_file_trace(self) -> None:
        self.upper.clear_file()

    def clear_traces(self) -> None:
        self._raw.clear()
        for pane in (self.upper, self.lower):
            pane.set_held(False)
            pane.clear()

    def _show_markers(self, state: InstrumentState) -> None:
        """Marker values in the data area, marker symbols and line markers in the graph."""
        rows = state.marker_rows()
        moving = state.markers.get("")
        result = state.analysis_rows()
        if result:                           # the analyzer shows the result instead of the markers
            for i in range(MARKER_ROWS):
                name, value, second = result[i] if i < len(result) else ("", "", "")
                self.marker_names[i].setText(name)
                self.marker_labels[i].setText(value)
                self.marker_diffs[i].setText(second)
        else:
            self._show_marker_rows(state, rows, moving)
        width_result = state.analysis is not None and state.analysis.kind in c.WIDTH_METHODS
        if width_result:
            center, width = state.analysis.values[:2]
            for line, x in zip(self.width_markers, (center - width / 2, center + width / 2)):
                line.setValue(x)
        for line in self.width_markers:
            line.setVisible(width_result)

        pane = self.marker_pane
        on_c = state.options["active_trace"] == "C"

        def height(dbm: float) -> float:
            return pane.marker_height(dbm, on_c)

        flags = [text for option, text in (("sweep_mkr", "SWP 1-2"), ("auto_search", "AUT SRC"),
                                           ("auto_analysis", "AUT ANA"), ("search_l1l2", "SRC 1-2"))
                 if state.options[option] == "ON"]
        if state.noise_mask_dbm is not None:
            flags.append("NOI MSK")
        self.lbl_flags.setText("  ".join(flags) and f" {'  '.join(flags)} ")
        self.lbl_flags.setVisible(bool(flags))
        self.moving_marker.setData([moving[0]] if moving else [], [height(moving[1])] if moving else [])
        fixed = [(n, v[0], height(v[1])) for n, v in state.markers.items() if n]
        self.fixed_markers.setData([x for _n, x, _y in fixed], [y for _n, _x, y in fixed])
        while len(self.fixed_marker_names) < len(fixed):
            text = pg.TextItem("", color=MARKER_COLOUR, anchor=(0.5, 1.2))
            pane.item.addItem(text, ignoreBounds=True)
            self.fixed_marker_names.append(text)
        for i, text in enumerate(self.fixed_marker_names):
            text.setVisible(i < len(fixed))
            if i < len(fixed):
                text.setText(fixed[i][0])
                text.setPos(fixed[i][1], fixed[i][2])

        lines = state.line_markers
        for n, line in self.line_markers.items():
            line.setVisible(n in lines)
            if n not in lines:
                continue
            level = n in ("L3", "L4")
            movable = not level or self._level_lines_movable()
            if line.movable != movable:
                line.setMovable(movable)
            if line.moving:                  # the mouse holds it: new data must not pull it away
                continue
            line.setValue(float(pane.y(lines[n])) if level else lines[n])
            self._label_line(n, lines[n])

    def _label_line(self, n: str, value: float) -> None:
        level = n in ("L3", "L4")
        label = f"{n} {value:.2f}dBm" if level else f"{n} {value:.3f}nm"
        other = {"L2": "L1", "L4": "L3"}.get(n)
        if other in self._state.line_markers:
            diff = value - self._state.line_markers[other]
            label += f"  {n}-{other} {diff:.2f}dB" if level else f"  {n}-{other} {diff:.3f}nm"
        self.line_markers[n].label.setFormat(label)

    def _level_lines_movable(self) -> bool:
        """Line markers 3 and 4 can be set in LOG scale only, as with the keys."""
        return not self._state.is_linear and self._axis.unit_w is None

    def _show_marker_rows(self, state: InstrumentState, rows, moving) -> None:
        self.marker_names[0].setText("▽  :")
        self.marker_labels[0].setText(state.marker_text(moving) if moving else "")
        multi = state.options["multi_marker"] == "ON"
        self.marker_diffs[0].setText(("▽n-▽:" if state.options["marker_diff"] == "OFFSET" else "SPACING:")
                                     if multi else "")
        for i in range(1, MARKER_ROWS):
            name, value, diff = rows[i - 1] if i <= len(rows) else (f"{i:02d}", None, None)
            show_name = value is not None or not rows
            self.marker_names[i].setText(f"▽{name}:" if show_name else "")
            self.marker_labels[i].setText(state.marker_text(value) if value else "")
            self.marker_diffs[i].setText(state.difference_text(diff) if diff else "")

    # ------------------------------------------------------------------ events
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._scale_fonts()
        self.layout().activate()
        self._place_level_labels()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.layout().activate()
        self._place_level_labels()

    def contextMenuEvent(self, event) -> None:
        self.menu_requested.emit(event.globalPos())
        event.accept()

    # ----------------------------------------------------------------- private
    def _scale_fonts(self) -> None:
        px = max(9, min(20, int(min(self.width() / 56, self.height() / 34))))
        if px == self._font_px:
            return
        self._font_px = px
        # A style sheet is needed: the app-wide one overrides setFont().
        self.setStyleSheet(f"""
            #screen {{ background: {FRAME_BG}; border: none; }}
            #levelAxis {{ background: {FRAME_BG}; }}
            #screen QLabel {{ font-family: Consolas, "DejaVu Sans Mono", monospace;
                              font-size: {px}px; color: {SCREEN_TEXT}; background: transparent; }}
            #screen QLabel#screenTitle {{ font-size: {px + 1}px; }}
            #screen QLabel#screenValue {{ color: {VALUE_TEXT}; }}
            #screen QLabel#screenHint {{ color: #C9CCEF; }}
            #screen QLabel#valueBox {{ background: #FFFFFF; color: #000000; }}
            #screen QFrame#blackBox {{ background: {SCREEN_BG}; border: 1px solid #FFFFFF; }}
        """)
        for pane in (self.upper, self.lower):
            pane.scale(px)

    def _place_level_labels(self) -> None:
        for pane in (self.upper, self.lower):
            if pane.isVisible() or pane is self.upper:
                pane.place_labels()

    def _tick(self) -> None:
        now = QDateTime.currentDateTime()
        text = QLocale(QLocale.Language.English).toString(now, "yyyy MMM dd HH:mm")
        self.lbl_clock.setText(text)

    def _on_sweep(self, name: str) -> None:
        # The lamp follows the analyzer state, not the click.
        for short, n, _tip in SWEEP_BUTTONS:
            self.sweep_buttons[short].setChecked(self._state.sweep_state == n)
        self.sweep_pressed.emit(name)

    def _on_line_dragged(self, n: str) -> None:
        """While the button is down: the line and its label follow the mouse, inside the graph and
        the range of the command. Nothing is sent."""
        line = self.line_markers[n]
        command = c.LINE_MARKERS[int(n[1])]
        low, high = self._axis.bottom, self._axis.top
        if n in ("L1", "L2"):
            low, high = self.marker_pane.item.vb.viewRange()[0]
        value = min(high, command.high, max(low, command.low, line.value()))
        line.setValue(round(value, command.decimals))
        self._label_line(n, line.value())

    def _on_line_dropped(self, n: str) -> None:
        """Button released: one value goes out. The analyzer's answer then sets the line."""
        before, value = self._state.line_markers.get(n), self.line_markers[n].value()
        if before is None or abs(value - before) < 10 ** -c.LINE_MARKERS[int(n[1])].decimals / 2:
            self.apply_state(self._state)
        else:
            self.line_marker_dropped.emit(int(n[1]), value)

    def _on_mouse_moved(self, evt, pane: GraphPane) -> None:
        pos = evt[0]
        if not pane.plot.sceneBoundingRect().contains(pos) or pane.axis is None:
            self.lbl_hover.setText("")
            return
        p = pane.item.vb.mapSceneToView(pos)
        level = f"{p.y():.2f}" if pane.axis.unit_w is None else f"{p.y():.3g}"
        self.lbl_hover.setText(f"Pointer: {p.x():.3f}nm  {level}{pane.axis.unit}")
