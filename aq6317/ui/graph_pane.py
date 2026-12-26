"""One graph of the analyzer screen: settings bar, level scale, plot, sub-scale, wavelength line.

The screen shows one (NORMAL DISPLAY) or two of them, upper and lower (SPLIT DISPLAY, p. 5-86).
A pane that is held (UPPER / LOWER HOLD, p. 5-89) keeps its scale and its waveforms.
A trace loaded from a CSV file (view only, PLAN step 6) is drawn as one more curve, "FILE".
"""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QWidget

from aq6317.model.state import HORIZONTAL_DIVISIONS, LIN_DIVISIONS, TRACES, InstrumentState, LevelAxis
from aq6317.ui.widgets import ValueBox

SCREEN_BG = "#000000"
GRID = "#5A5A5A"
SCREEN_TEXT = "#FFFFFF"
TRACE_COLOURS = {"A": "#FFFF00", "B": "#FF4FD8", "C": "#00E676"}
FILE_COLOUR = "#4FC3F7"            # a trace loaded from a CSV file (docs/UI_STYLE.md)

# Sub-scale for trace C in dB (A-B, B-A, NORMALIZE). The analyzer's SUB LOG settings are not in
# Phase 1, so the PC scales it itself (as with AUTO SUB SCALE): dB/D from the SUB LOG range.
SUB_STEPS = (0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0)
NO_DATA_DB = -200.0                # below this: no data
NO_DATA_DBM = -210.0               # the analyzer's "no data": the lowest level (zero power)

LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
CENTER = Qt.AlignmentFlag.AlignCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


def screen_label(text: str = "", name: str = "", align=LEFT) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setAlignment(align)
    lbl.setTextFormat(Qt.TextFormat.PlainText)
    # The text must never force the window to stay wide: long text is clipped instead.
    lbl.setMinimumWidth(1)
    return lbl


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


def noise_masked(level: np.ndarray, mask_dbm: float | None, mask_line: str) -> np.ndarray:
    """NOISE MSK (p. 5-88): below the mask, VERT shows zero power (no data), HRZN the mask level.
    The PC applies it when drawing, so it looks the same whether or not the data was masked."""
    if mask_dbm is None:
        return level
    level = np.asarray(level, dtype=float)
    return np.where(level < mask_dbm, mask_dbm if mask_line == "HRZN" else NO_DATA_DBM, level)


class GraphPane(QWidget):
    """Left column: level labels. Middle: settings bar, plot, wavelength line. Right: sub-scale."""

    box_clicked = Signal(str)            # a white value box: a name in key_actions.VALUE_BOXES

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.held = False
        self.traces: set[str] = set(TRACES)            # the traces this pane shows
        self.state: InstrumentState | None = None
        self.axis: LevelAxis | None = None
        self.font_px = 12
        self._sub: tuple[float, float] | None = None
        self._raw: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._file: tuple[np.ndarray, np.ndarray] | None = None

        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(4)
        g.setVerticalSpacing(3)

        self.boxes: dict[str, ValueBox] = {}
        self.setting_labels: dict[str, QLabel] = {}
        self.setting_units: dict[str, QLabel] = {}
        bar = QHBoxLayout()
        bar.setSpacing(4)
        for i, (name, caption, unit, stretch) in enumerate((
                ("dB/D", "", "dB/D", 3), ("RES", "RES:", "nm", 3), ("SENS", "SENS:", "", 6),
                ("AVG", "AVG:", "", 2), ("SMPL", "SMPL:", "", 3))):
            if i:
                bar.addStretch(1)
            self._setting(bar, name, caption, unit, stretch)
        g.addLayout(bar, 0, 1)

        self.plot = pg.PlotWidget(background=SCREEN_BG)
        self.plot.setFrameShape(QFrame.Shape.NoFrame)
        self.plot.setMinimumSize(200, 80)
        # A right-click must reach the screen, not pyqtgraph's own menu.
        self.plot.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        item = self.item = self.plot.getPlotItem()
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
        self.level_labels = [screen_label("", "", RIGHT) for _ in range(LIN_DIVISIONS // 2 + 1)]
        for lbl in self.level_labels:
            lbl.setParent(self.level_axis)
        self.lbl_ref = self._box("REF")
        self.lbl_ref.setParent(self.level_axis)
        self.lbl_unit = screen_label("dBm", "", RIGHT)
        self.lbl_unit.setParent(self.level_axis)
        # The axis starts one row higher so the top label has room above the plot's first line.
        g.addWidget(self.level_axis, 0, 0, 3, 1)

        self.sub_axis = QWidget()             # right: the sub-scale of trace C in dB
        self.sub_axis.setObjectName("levelAxis")
        self.sub_labels = [screen_label("", "", LEFT) for _ in range(LIN_DIVISIONS // 2 + 1)]
        for lbl in self.sub_labels:
            lbl.setParent(self.sub_axis)
        self.lbl_sub_unit = screen_label("", "", LEFT)
        self.lbl_sub_unit.setParent(self.sub_axis)
        self.sub_axis.hide()
        g.addWidget(self.sub_axis, 0, 2, 3, 1)

        grid_pen = pg.mkPen(GRID, style=Qt.PenStyle.DashLine)
        self.grid_x = [pg.InfiniteLine(angle=90, pen=grid_pen) for _ in range(HORIZONTAL_DIVISIONS - 1)]
        self.grid_y = [pg.InfiniteLine(angle=0, pen=grid_pen) for _ in range(LIN_DIVISIONS - 1)]
        for line in (*self.grid_x, *self.grid_y):
            item.addItem(line, ignoreBounds=True)
        self.ref_tag = pg.TextItem("REF", color=SCREEN_TEXT, anchor=(0, 0))
        item.addItem(self.ref_tag, ignoreBounds=True)
        self.curves = {t: item.plot([], [], pen=pg.mkPen(colour, width=1.3), name=t)
                       for t, colour in TRACE_COLOURS.items()}
        self.file_curve = item.plot([], [], pen=pg.mkPen(FILE_COLOUR, width=1.0), name="FILE")
        self.file_tag = pg.TextItem("", color=FILE_COLOUR, anchor=(1, 0))
        item.addItem(self.file_tag, ignoreBounds=True)

        axis = QHBoxLayout()
        axis.setSpacing(4)
        self.axis_labels: dict[str, QLabel] = {}
        for i, (name, unit) in enumerate((("start", "nm"), ("center", "nm"), ("div", "nm/D"), ("stop", "nm"))):
            if i:
                axis.addStretch(2)
            value = self._box(name)
            axis.addWidget(value, 4)
            u = screen_label(unit)
            u.setMinimumWidth(0)
            axis.addWidget(u)
            self.axis_labels[name] = value
        g.addLayout(axis, 2, 1)
        g.setRowStretch(1, 1)
        g.setColumnStretch(1, 1)

    def _box(self, name: str) -> ValueBox:
        box = self.boxes[name] = ValueBox()
        box.clicked.connect(lambda: self.box_clicked.emit(name))
        return box

    def set_held(self, held: bool) -> None:
        """A held pane shows old settings, so its boxes cannot be clicked."""
        if held != self.held:
            self.held = held
            for box in self.boxes.values():
                box.set_clickable(not held)

    def _setting(self, row: QHBoxLayout, name: str, caption: str, unit: str, stretch: int) -> None:
        if caption:
            lbl = screen_label(caption)
            lbl.setMinimumWidth(0)
            row.addWidget(lbl)
        value = self._box(name)
        row.addWidget(value, stretch)
        if unit:
            lbl = screen_label(unit)
            lbl.setMinimumWidth(0)
            row.addWidget(lbl)
            self.setting_units[name] = lbl
        self.setting_labels[name] = value

    # ------------------------------------------------------------------ public
    def apply(self, state: InstrumentState, traces: set[str]) -> None:
        """Scale, grid and settings bar from the settings mirror. A held pane keeps its own."""
        if self.held:
            return
        self.state, self.traces = state, set(traces)
        x0, x1 = state.start_nm, state.stop_nm
        if x1 <= x0:                         # 0 nm span: the axis still needs a width to draw
            x0, x1 = x0 - 0.05, x0 + 0.05
        axis = self.axis = state.level_axis()
        y0, y1 = axis.bottom, axis.top
        self.item.setXRange(x0, x1, padding=0)
        self.item.setYRange(y0, y1, padding=0)
        for line, x in zip(self.grid_x, np.linspace(x0, x1, HORIZONTAL_DIVISIONS + 1)[1:-1]):
            line.setValue(x)
        inner = np.linspace(y1, y0, axis.divisions + 1)[1:-1]
        for i, line in enumerate(self.grid_y):
            line.setVisible(i < len(inner))                      # 7 lines in LOG, 9 in linear
            if i < len(inner):
                line.setValue(inner[i])
        self.ref_tag.setPos(x0, y1 - axis.ref_division * (y1 - y0) / axis.divisions)
        self.file_tag.setPos(x1, y1)

        for i, lbl in enumerate(self.level_labels):
            lbl.setVisible(i < len(axis.labels) and 2 * i != axis.ref_division)   # the REF box is there
            if i < len(axis.labels):
                lbl.setText(axis.labels[i])
        self.lbl_ref.setText(axis.ref_text)
        self.lbl_unit.setText(axis.unit)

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

        for t, curve in self.curves.items():
            curve.setVisible(state.trace_shown[t] and t in self.traces)
        for t in self._raw:
            self._draw(t)
        self._draw_file()
        self.show_sub_axis()

    def set_file(self, name: str, wl: np.ndarray, lvl: np.ndarray) -> None:
        """A trace from a CSV file, levels as saved (dBm). It stays until clear_file()."""
        self._file = (wl, lvl)
        self.file_tag.setText(f"FILE: {name}")
        self._draw_file()

    def clear_file(self) -> None:
        self._file = None
        self.file_tag.setText("")
        self.file_curve.setData([], [])

    def set_trace(self, trace: str, wl: np.ndarray, lvl: np.ndarray) -> None:
        """`lvl` in dBm (dB for trace C after A-B, B-A, NORMALIZE). A held pane ignores new data."""
        if self.held:
            return
        self._raw[trace] = (wl, lvl)
        if self.state is not None:
            self._draw(trace)
            if trace == "C":
                self.show_sub_axis()

    def clear(self) -> None:
        self._raw.clear()
        self._sub = None
        for curve in self.curves.values():
            curve.setData([], [])
        self.show_sub_axis()

    def c_relative(self) -> bool:
        """Trace C holds dB and is drawn in this pane: it uses the sub-scale."""
        return self.state is not None and self.state.c_relative and "C" in self.traces

    def y(self, dbm):
        """dBm to the unit of the vertical axis (unchanged in LOG scale)."""
        unit_w = self.axis.unit_w
        return dbm if unit_w is None else 10 ** (np.asarray(dbm, dtype=float) / 10) / 1e3 / unit_w

    def on_sub(self, db):
        """dB on the sub-scale to the height on the main axis."""
        top, step = self._sub
        bottom = top - self.axis.divisions * step
        a = self.axis
        return a.bottom + (np.asarray(db, dtype=float) - bottom) / (top - bottom) * (a.top - a.bottom)

    def marker_height(self, dbm: float, on_trace_c: bool) -> float:
        """A marker above or below the screen is drawn at the edge; its value stays right (p. 5-39).
        On trace C in dB the marker follows the sub-scale."""
        sub = on_trace_c and self.c_relative() and self._sub is not None
        y = float(self.on_sub(dbm)) if sub else float(self.y(dbm))
        return min(self.axis.top, max(self.axis.bottom, y))

    def show_sub_axis(self) -> None:
        shown = (self.c_relative() and self.state.trace_shown["C"] and "C" in self._raw
                 and self._sub is not None)
        self.sub_axis.setVisible(shown)
        if not shown:
            return
        top, step = self._sub
        for i, lbl in enumerate(self.sub_labels):
            lbl.setVisible(2 * i <= self.axis.divisions)
            lbl.setText(f"{top - 2 * i * step:.1f}")
        self.lbl_sub_unit.setText(f"{step:g}dB/D")

    def scale(self, px: int) -> None:
        """Widths that follow the font size of the screen."""
        self.font_px = px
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
        self.file_tag.setFont(f)

    def place_labels(self) -> None:
        """Put each level label at the height of its grid line."""
        if self.axis is None:
            return
        top = self.plot.y() - self.level_axis.y()
        height, width = self.plot.height(), self.level_axis.width()
        h = self.font_px + 5

        def y_of(division: float) -> int:
            y = top + division * height / self.axis.divisions - h / 2
            return int(max(0, min(self.level_axis.height() - h, y)))

        for i, lbl in enumerate(self.level_labels):
            lbl.setGeometry(0, y_of(2 * i), width, h)
        ref_y = y_of(self.axis.ref_division)
        self.lbl_ref.setGeometry(0, ref_y, width, h)
        self.lbl_unit.setGeometry(0, ref_y + h, width, h)
        sub_width = self.sub_axis.width()
        for i, lbl in enumerate(self.sub_labels):
            lbl.setGeometry(2, y_of(2 * i), sub_width - 2, h)
        self.lbl_sub_unit.setGeometry(2, y_of(0) + h, sub_width - 2, h)

    # ----------------------------------------------------------------- private
    def _draw(self, trace: str) -> None:
        if trace not in self.traces:         # the other pane draws it; apply() draws it when it moves here
            return
        wl, lvl = self._raw[trace]
        if trace == "C" and self.c_relative():
            self._sub = sub_scale(lvl, self.axis.divisions, self._sub)
            self.curves[trace].setData(wl, self.on_sub(lvl))
        else:
            s = self.state
            self.curves[trace].setData(wl, self.y(noise_masked(lvl, s.noise_mask_dbm, s.options["mask_line"])))

    def _draw_file(self) -> None:
        if self._file is not None and self.axis is not None:
            wl, lvl = self._file
            self.file_curve.setData(wl, self.y(lvl))
