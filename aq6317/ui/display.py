"""Analyzer screen, laid out like the AQ6370D Viewer but with AQ6317B content.

Top to bottom: header + clock, marker data + trace status, MEAS CONDITION,
settings bar, graph (10 x 8 grid), bottom axis line. The footer (pointer readout and
RPT / SGL / STP) closes the screen. Colours and fonts: docs/UI_STYLE.md "Display screen".
"""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QDateTime, QLocale, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from aq6317.instrument import commands as c
from aq6317.model.state import (
    HORIZONTAL_DIVISIONS, LIN_DIVISIONS, LOG_DIVISIONS, TRACES, InstrumentState,
)

FRAME_BG = "#33386B"          # blue frame around the black areas
SCREEN_BG = "#000000"
GRID = "#5A5A5A"
SCREEN_TEXT = "#FFFFFF"
VALUE_TEXT = "#FFE94A"
TRACE_COLOURS = {"A": "#FFFF00", "B": "#FF4FD8", "C": "#00E676"}
MARKER_COLOUR = "#FFFFFF"
LINE_MARKER_COLOUR = "#B9BEE8"
WIDTH_MARKER_COLOUR = "#7FE0E0"      # the two edges of a measured width: λc ± Δλ/2

MARKER_ROWS = 4                # moving marker + three fixed markers
SWEEP_BUTTONS = (("RPT", "REPEAT", "Repeat sweep"), ("SGL", "SINGLE", "Single sweep"),
                 ("STP", "STOP", "Stop sweep"))

_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_CENTER = Qt.AlignmentFlag.AlignCenter
_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

# Sub-scale for trace C in dB (A-B, B-A, NORMALIZE). The analyzer's SUB LOG settings are not in
# Phase 1, so the PC scales it itself (as with AUTO SUB SCALE): dB/D from the SUB LOG range.
SUB_STEPS = (0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0)
NO_DATA_DB = -200.0                # below this: no data

pg.setConfigOptions(antialias=True)


def sub_scale(values: np.ndarray, divisions: int,
              current: tuple[float, float] | None = None) -> tuple[float, float]:
    """(top, dB per division) that shows all the data. The current scale stays while the data
    fits it and fills at least a quarter of it, so the scale does not jump on every sweep."""
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v) & (v > NO_DATA_DB)]
    if not len(v):
        return current or (0.0, 10.0)
    low, high = float(v.min()), float(v.max())
    if current is not None:
        top, step = current
        if top - divisions * step <= low and high <= top and high - low >= divisions * step / 4:
            return current
    for step in SUB_STEPS:
        top = float(np.ceil(high / step - 1e-9) * step)
        if top - divisions * step <= low:
            return top, step
    return float(np.ceil(high / 10) * 10), SUB_STEPS[-1]


def _label(text: str = "", name: str = "", align=_LEFT) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setAlignment(align)
    lbl.setTextFormat(Qt.TextFormat.PlainText)
    # The text must never force the window to stay wide: long text is clipped instead.
    lbl.setMinimumWidth(1)
    return lbl


class SpectrumDisplay(QFrame):
    """The instrument screen."""

    menu_requested = Signal(QPoint)      # right-click, global position
    sweep_pressed = Signal(str)          # REPEAT / SINGLE / STOP

    def __init__(self, state: InstrumentState, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("screen")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._state = state
        self._font_px = 0
        self._axis = state.level_axis()
        self._raw: dict[str, tuple[np.ndarray, np.ndarray]] = {}    # levels as the analyzer sent them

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

        self._hover_proxy = pg.SignalProxy(
            self.plot.scene().sigMouseMoved, rateLimit=30, slot=self._on_mouse_moved)
        self._scale_fonts()
        self.apply_state(state)

    # ------------------------------------------------------------------- build
    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.lbl_title = _label("AQ6317B  OPTICAL SPECTRUM ANALYZER", "screenTitle")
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

    def _setting(self, row: QHBoxLayout, name: str, caption: str, unit: str, stretch: int) -> None:
        for text in (caption,) if caption else ():
            lbl = _label(text)
            lbl.setMinimumWidth(0)
            row.addWidget(lbl)
        value = _label("", "valueBox", _CENTER)
        row.addWidget(value, stretch)
        if unit:
            lbl = _label(unit)
            lbl.setMinimumWidth(0)
            row.addWidget(lbl)
            self.setting_units[name] = lbl
        self.setting_labels[name] = value

    def _build_graph(self) -> QGridLayout:
        """Left column: level labels. Right column: settings bar, plot, bottom axis line."""
        g = QGridLayout()
        g.setHorizontalSpacing(4)
        g.setVerticalSpacing(3)

        self.setting_labels: dict[str, QLabel] = {}
        self.setting_units: dict[str, QLabel] = {}
        bar = QHBoxLayout()
        bar.setSpacing(4)
        self._setting(bar, "dB/D", "", "dB/D", 3)
        bar.addStretch(1)
        self._setting(bar, "RES", "RES:", "nm", 3)
        bar.addStretch(1)
        self._setting(bar, "SENS", "SENS:", "", 6)
        bar.addStretch(1)
        self._setting(bar, "AVG", "AVG:", "", 2)
        bar.addStretch(1)
        self._setting(bar, "SMPL", "SMPL:", "", 3)
        g.addLayout(bar, 0, 1)

        self.plot = pg.PlotWidget(background=SCREEN_BG)
        self.plot.setFrameShape(QFrame.Shape.NoFrame)
        self.plot.setMinimumSize(200, 100)
        # A right-click must reach this widget, not pyqtgraph's own menu.
        self.plot.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        item = self.plot.getPlotItem()
        item.hideButtons()
        item.setMenuEnabled(False)
        item.setMouseEnabled(x=False, y=False)
        item.setContentsMargins(0, 0, 0, 0)
        for name in ("left", "bottom"):
            item.hideAxis(name)
        item.vb.setDefaultPadding(0)
        item.vb.setBorder(pg.mkPen("#FFFFFF"))
        g.addWidget(self.plot, 1, 1)

        self.level_axis = QWidget()
        self.level_axis.setObjectName("levelAxis")
        self.level_labels = [_label("", "", _RIGHT) for _ in range(LIN_DIVISIONS // 2 + 1)]
        for lbl in self.level_labels:
            lbl.setParent(self.level_axis)
        self.lbl_ref = _label("", "valueBox", _CENTER)
        self.lbl_ref.setParent(self.level_axis)
        self.lbl_unit = _label("dBm", "", _RIGHT)
        self.lbl_unit.setParent(self.level_axis)
        # The axis starts one row higher so the top label has room above the plot's first line.
        g.addWidget(self.level_axis, 0, 0, 3, 1)

        self.sub_axis = QWidget()             # right: the sub-scale of trace C in dB
        self.sub_axis.setObjectName("levelAxis")
        self.sub_labels = [_label("", "", _LEFT) for _ in range(LIN_DIVISIONS // 2 + 1)]
        for lbl in self.sub_labels:
            lbl.setParent(self.sub_axis)
        self.lbl_sub_unit = _label("", "", _LEFT)
        self.lbl_sub_unit.setParent(self.sub_axis)
        self.sub_axis.hide()
        g.addWidget(self.sub_axis, 0, 2, 3, 1)
        self._sub: tuple[float, float] | None = None

        grid_pen = pg.mkPen(GRID, style=Qt.PenStyle.DashLine)
        self.grid_x = [pg.InfiniteLine(angle=90, pen=grid_pen) for _ in range(HORIZONTAL_DIVISIONS - 1)]
        self.grid_y = [pg.InfiniteLine(angle=0, pen=grid_pen) for _ in range(LIN_DIVISIONS - 1)]
        for line in (*self.grid_x, *self.grid_y):
            item.addItem(line, ignoreBounds=True)
        self.ref_tag = pg.TextItem("REF", color=SCREEN_TEXT, anchor=(0, 0))
        item.addItem(self.ref_tag, ignoreBounds=True)

        self.curves = {t: item.plot([], [], pen=pg.mkPen(c, width=1.3), name=t)
                       for t, c in TRACE_COLOURS.items()}
        self.moving_marker = pg.ScatterPlotItem(
            size=11, symbol="t", pen=pg.mkPen(MARKER_COLOUR), brush=pg.mkBrush(None))
        item.addItem(self.moving_marker)
        self.fixed_markers = pg.ScatterPlotItem(
            size=9, symbol="t", pen=pg.mkPen(MARKER_COLOUR), brush=pg.mkBrush(MARKER_COLOUR))
        item.addItem(self.fixed_markers)
        self.fixed_marker_names: list[pg.TextItem] = []
        dash = pg.mkPen(LINE_MARKER_COLOUR, style=Qt.PenStyle.DashLine)
        self.line_markers = {
            n: pg.InfiniteLine(angle=a, pen=dash, movable=False, label="", labelOpts={
                "position": p, "color": LINE_MARKER_COLOUR, "fill": (0, 0, 0, 200)})
            for n, a, p in (("L1", 90, 0.95), ("L2", 90, 0.87), ("L3", 0, 0.85), ("L4", 0, 0.85))}
        for line in self.line_markers.values():
            line.hide()
            item.addItem(line)
        dots = pg.mkPen(WIDTH_MARKER_COLOUR, style=Qt.PenStyle.DotLine, width=1.3)
        self.width_markers = [pg.InfiniteLine(angle=90, pen=dots, movable=False) for _ in range(2)]
        for line in self.width_markers:
            line.hide()
            item.addItem(line, ignoreBounds=True)

        axis = QHBoxLayout()
        axis.setSpacing(4)
        self.axis_labels: dict[str, QLabel] = {}
        for i, (name, unit) in enumerate((("start", "nm"), ("center", "nm"), ("div", "nm/D"), ("stop", "nm"))):
            if i:
                axis.addStretch(2)
            value = _label("", "valueBox", _CENTER)
            axis.addWidget(value, 4)
            u = _label(unit)
            u.setMinimumWidth(0)
            axis.addWidget(u)
            self.axis_labels[name] = value
        g.addLayout(axis, 2, 1)
        g.setRowStretch(1, 1)
        g.setColumnStretch(1, 1)
        self.graph_grid = g
        return g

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
        """Set grid, axis ranges and on-screen text from the settings mirror."""
        self._state = state
        item = self.plot.getPlotItem()
        x0, x1 = state.start_nm, state.stop_nm
        if x1 <= x0:                         # 0 nm span: the axis still needs a width to draw
            x0, x1 = x0 - 0.05, x0 + 0.05
        axis = self._axis = state.level_axis()
        y0, y1 = axis.bottom, axis.top
        item.setXRange(x0, x1, padding=0)
        item.setYRange(y0, y1, padding=0)
        for line, x in zip(self.grid_x, np.linspace(x0, x1, HORIZONTAL_DIVISIONS + 1)[1:-1]):
            line.setValue(x)
        inner = np.linspace(y1, y0, axis.divisions + 1)[1:-1]
        for i, line in enumerate(self.grid_y):
            line.setVisible(i < len(inner))                      # 7 lines in LOG, 9 in linear
            if i < len(inner):
                line.setValue(inner[i])
        self.ref_tag.setPos(x0, y1 - axis.ref_division * (y1 - y0) / axis.divisions)

        for i, lbl in enumerate(self.level_labels):
            lbl.setVisible(i < len(axis.labels) and 2 * i != axis.ref_division)   # the REF box is there
            if i < len(axis.labels):
                lbl.setText(axis.labels[i])
        self.lbl_ref.setText(axis.ref_text)
        self.lbl_unit.setText(axis.unit)

        for name, value in (("START", x0), ("STOP", x1), ("CENTER", state.center_nm)):
            self.condition_labels[name].setText(f"{value:.2f}nm")
        self.condition_labels["SPAN"].setText(f"{state.span_nm:.1f}nm")
        self.setting_labels["dB/D"].setText("LIN" if state.is_linear else f"{state.scale_db_div:.1f}")
        self.setting_units["dB/D"].setText("" if state.is_linear else "dB/D")
        self.setting_labels["RES"].setText(f"{state.resolution_nm:.2f}")
        self.setting_labels["SENS"].setText(state.sensitivity)
        self.setting_labels["AVG"].setText(str(state.average))
        self.setting_labels["SMPL"].setText(state.sampling_text)
        self.axis_labels["start"].setText(f"{x0:.2f}")
        self.axis_labels["center"].setText(f"{state.center_nm:.2f}")
        self.axis_labels["div"].setText(f"{state.span_nm / HORIZONTAL_DIVISIONS:.2f}")
        self.axis_labels["stop"].setText(f"{x1:.2f}")

        self._show_markers(state)

        active = state.options["active_trace"]
        for name, lbl in self.trace_rows.items():
            shown = state.trace_shown[name]
            lbl.setText(f"{name}:{state.trace_mode[name]:<8} /{'DSP' if shown else 'BLK'}")
            colour = TRACE_COLOURS[name]
            lbl.setStyleSheet(f"background: {colour}; color: #000000;" if name == active
                              else f"color: {colour};")
            self.curves[name].setVisible(shown)

        for short, name, _tip in SWEEP_BUTTONS:
            self.sweep_buttons[short].setChecked(state.sweep_state == name)
        for name in self._raw:
            self._draw(name)
        self._show_sub_axis()
        self._place_level_labels()

    def set_trace(self, trace: str, wl: np.ndarray, lvl: np.ndarray) -> None:
        """`lvl` is in dBm, as read from the analyzer (the driver converts linear data)."""
        self._raw[trace] = (wl, lvl)
        self._draw(trace)

    def _draw(self, trace: str) -> None:
        wl, lvl = self._raw[trace]
        if trace == "C" and self._c_relative():
            self._sub = sub_scale(lvl, self._axis.divisions, self._sub)
            self.curves[trace].setData(wl, self._on_sub(lvl))
        else:
            self.curves[trace].setData(wl, self._y(lvl))
        if trace == "C":
            self._show_sub_axis()

    def _c_relative(self) -> bool:
        return self._state.c_relative

    def _on_sub(self, db):
        """dB on the sub-scale to the height on the main axis."""
        top, step = self._sub
        bottom = top - self._axis.divisions * step
        a = self._axis
        return a.bottom + (np.asarray(db, dtype=float) - bottom) / (top - bottom) * (a.top - a.bottom)

    def _show_sub_axis(self) -> None:
        shown = (self._c_relative() and self._state.trace_shown["C"] and "C" in self._raw
                 and self._sub is not None)
        self.sub_axis.setVisible(shown)
        if not shown:
            return
        top, step = self._sub
        for i, lbl in enumerate(self.sub_labels):
            lbl.setVisible(2 * i <= self._axis.divisions)
            lbl.setText(f"{top - 2 * i * step:.1f}")
        self.lbl_sub_unit.setText(f"{step:g}dB/D")

    def _y(self, dbm):
        """dBm to the unit of the vertical axis (unchanged in LOG scale)."""
        unit_w = self._axis.unit_w
        return dbm if unit_w is None else 10 ** (np.asarray(dbm, dtype=float) / 10) / 1e3 / unit_w

    def clear_traces(self) -> None:
        self._raw.clear()
        self._sub = None
        for curve in self.curves.values():
            curve.setData([], [])
        self._show_sub_axis()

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

        on_sub = state.options["active_trace"] == "C" and self._c_relative() and self._sub is not None

        def height(dbm: float) -> float:
            """A marker above or below the screen is drawn at the edge; its value stays right (p. 5-39).
            On trace C in dB the marker follows the sub-scale."""
            y = float(self._on_sub(dbm)) if on_sub else float(self._y(dbm))
            return min(self._axis.top, max(self._axis.bottom, y))

        flags = [text for option, text in (("sweep_mkr", "SWP 1-2"), ("auto_search", "AUT SRC"),
                                           ("auto_analysis", "AUT ANA"), ("search_l1l2", "SRC 1-2"))
                 if state.options[option] == "ON"]
        self.lbl_flags.setText("  ".join(flags) and f" {'  '.join(flags)} ")
        self.lbl_flags.setVisible(bool(flags))
        self.moving_marker.setData([moving[0]] if moving else [], [height(moving[1])] if moving else [])
        fixed = [(n, v[0], height(v[1])) for n, v in state.markers.items() if n]
        self.fixed_markers.setData([x for _n, x, _y in fixed], [y for _n, _x, y in fixed])
        while len(self.fixed_marker_names) < len(fixed):
            text = pg.TextItem("", color=MARKER_COLOUR, anchor=(0.5, 1.2))
            self.plot.getPlotItem().addItem(text, ignoreBounds=True)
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
            line.setValue(float(self._y(lines[n])) if level else lines[n])
            label = f"{n} {lines[n]:.2f}dBm" if level else f"{n} {lines[n]:.3f}nm"
            other = {"L2": "L1", "L4": "L3"}.get(n)
            if other in lines:
                diff = lines[n] - lines[other]
                label += f"  {n}-{other} {diff:.2f}dB" if level else f"  {n}-{other} {diff:.3f}nm"
            line.label.setFormat(label)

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
        char = px * 0.56
        self.level_axis.setFixedWidth(int(char * 8))
        self.sub_axis.setFixedWidth(int(char * 8))
        for name, chars in (("dB/D", 5), ("RES", 5), ("SENS", 10), ("AVG", 4), ("SMPL", 6)):
            self.setting_labels[name].setMinimumWidth(int(char * chars))
        for lbl in self.axis_labels.values():
            lbl.setMinimumWidth(int(char * 8))
        f = self.lbl_ref.font()
        f.setFamilies(["Consolas", "DejaVu Sans Mono"])
        f.setPixelSize(px)
        self.ref_tag.setFont(f)

    def _place_level_labels(self) -> None:
        """Put each level label at the height of its grid line."""
        top = self.plot.y() - self.level_axis.y()
        height, width = self.plot.height(), self.level_axis.width()
        h = self._font_px + 5

        def y_of(division: float) -> int:
            y = top + division * height / self._axis.divisions - h / 2
            return int(max(0, min(self.level_axis.height() - h, y)))

        for i, lbl in enumerate(self.level_labels):
            lbl.setGeometry(0, y_of(2 * i), width, h)
        ref_y = y_of(self._axis.ref_division)
        self.lbl_ref.setGeometry(0, ref_y, width, h)
        self.lbl_unit.setGeometry(0, ref_y + h, width, h)
        sub_width = self.sub_axis.width()
        for i, lbl in enumerate(self.sub_labels):
            lbl.setGeometry(2, y_of(2 * i), sub_width - 2, h)
        self.lbl_sub_unit.setGeometry(2, y_of(0) + h, sub_width - 2, h)

    def _tick(self) -> None:
        now = QDateTime.currentDateTime()
        text = QLocale(QLocale.Language.English).toString(now, "yyyy MMM dd HH:mm")
        self.lbl_clock.setText(text)

    def _on_sweep(self, name: str) -> None:
        # The lamp follows the analyzer state, not the click.
        for short, n, _tip in SWEEP_BUTTONS:
            self.sweep_buttons[short].setChecked(self._state.sweep_state == n)
        self.sweep_pressed.emit(name)

    def _on_mouse_moved(self, evt) -> None:
        pos = evt[0]
        if not self.plot.sceneBoundingRect().contains(pos):
            self.lbl_hover.setText("")
            return
        p = self.plot.getPlotItem().vb.mapSceneToView(pos)
        level = f"{p.y():.2f}" if self._axis.unit_w is None else f"{p.y():.3g}"
        self.lbl_hover.setText(f"Pointer: {p.x():.3f}nm  {level}{self._axis.unit}")
