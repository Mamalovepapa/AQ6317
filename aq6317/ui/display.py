"""Analyzer display screen: dark screen, 10 x 10 grid, traces A/B/C, on-screen labels.

Colours and fonts: docs/UI_STYLE.md "Display screen".
"""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from aq6317.model.state import InstrumentState

SCREEN_BG = "#0B1420"
GRID = "#2A3A4D"
SCREEN_TEXT = "#C9D3DE"
TRACE_COLOURS = {"A": "#F2C94C", "B": "#56CCF2", "C": "#EB5757"}
MARKER_COLOUR = "#FFFFFF"
LINE_MARKER_COLOUR = "#9AA7B6"
DIVISIONS = 10

pg.setConfigOptions(antialias=True)


def _screen_font(pt: int = 9) -> QFont:
    f = QFont("Consolas", pt)
    f.setStyleHint(QFont.StyleHint.Monospace)
    return f


def _screen_label(text: str = "", align=Qt.AlignmentFlag.AlignLeft) -> QLabel:
    lbl = QLabel(text)
    lbl.setFont(_screen_font())
    lbl.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
    lbl.setStyleSheet(f"color: {SCREEN_TEXT}; background: transparent;")
    return lbl


def placeholder_trace(state: InstrumentState) -> tuple[np.ndarray, np.ndarray]:
    """Static FBG-like curve so the step-2 layout is not empty.

    Replaced by real data from the simulator / analyzer in PLAN step 3.
    """
    wl = np.linspace(state.start_nm, state.stop_nm, state.sampling_points)
    rng = np.random.default_rng(1)
    peak = -25.0 + 10 * np.log10(np.exp(-4 * np.log(2) * ((wl - state.center_nm) / 0.20) ** 2) + 1e-12)
    floor = -62.0 + rng.normal(0, 0.6, wl.size)
    lvl = 10 * np.log10(10 ** (peak / 10) + 10 ** (floor / 10))
    return wl, lvl


class SpectrumDisplay(QFrame):
    """The instrument screen. Labels above and below the grid like the analyzer."""

    def __init__(self, state: InstrumentState, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("screen")
        self.setStyleSheet(f"#screen {{ background: {SCREEN_BG}; border-radius: 6px; }}")
        self._state = state

        # --- top line: reference level, scale, sweep state
        self.lbl_ref = _screen_label()
        self.lbl_scale = _screen_label()
        self.lbl_sweep = _screen_label(align=Qt.AlignmentFlag.AlignRight)
        top = QHBoxLayout()
        top.addWidget(self.lbl_ref)
        top.addSpacing(24)
        top.addWidget(self.lbl_scale)
        top.addStretch(1)
        top.addWidget(self.lbl_sweep)

        # --- the plot
        self.plot = pg.PlotWidget(background=SCREEN_BG)
        item = self.plot.getPlotItem()
        item.hideButtons()
        item.setMenuEnabled(False)
        item.setMouseEnabled(x=False, y=False)
        item.showGrid(x=True, y=True, alpha=0.9)
        for name in ("left", "bottom"):
            axis = item.getAxis(name)
            axis.setPen(pg.mkPen(GRID))
            axis.setTextPen(pg.mkPen(SCREEN_TEXT))
            axis.setStyle(tickFont=_screen_font(8), tickLength=0)
        item.getAxis("left").setWidth(52)
        item.setLabel("bottom", "Wavelength (nm)", color=SCREEN_TEXT)
        item.setLabel("left", "Level (dBm)", color=SCREEN_TEXT)

        self.curves = {
            t: item.plot([], [], pen=pg.mkPen(c, width=1.4), name=t)
            for t, c in TRACE_COLOURS.items()
        }
        self.moving_marker = pg.ScatterPlotItem(
            size=11, symbol="t", pen=pg.mkPen(MARKER_COLOUR), brush=pg.mkBrush(MARKER_COLOUR))
        item.addItem(self.moving_marker)
        dash = pg.mkPen(LINE_MARKER_COLOUR, style=Qt.PenStyle.DashLine)
        self.line_markers = {
            "L1": pg.InfiniteLine(angle=90, pen=dash, movable=False),
            "L2": pg.InfiniteLine(angle=90, pen=dash, movable=False),
            "L3": pg.InfiniteLine(angle=0, pen=dash, movable=False),
            "L4": pg.InfiniteLine(angle=0, pen=dash, movable=False),
        }
        for line in self.line_markers.values():
            line.hide()
            item.addItem(line)

        # --- bottom line: horizontal axis settings and measurement conditions
        self.lbl_start = _screen_label()
        self.lbl_center = _screen_label(align=Qt.AlignmentFlag.AlignHCenter)
        self.lbl_stop = _screen_label(align=Qt.AlignmentFlag.AlignRight)
        axis_row = QHBoxLayout()
        axis_row.addWidget(self.lbl_start, 1)
        axis_row.addWidget(self.lbl_center, 1)
        axis_row.addWidget(self.lbl_stop, 1)

        self.lbl_conditions = _screen_label()
        self.lbl_hover = _screen_label(align=Qt.AlignmentFlag.AlignRight)
        cond_row = QHBoxLayout()
        cond_row.addWidget(self.lbl_conditions, 1)
        cond_row.addWidget(self.lbl_hover)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
        layout.addLayout(top)
        layout.addWidget(self.plot, 1)
        layout.addLayout(axis_row)
        layout.addLayout(cond_row)

        self._hover_proxy = pg.SignalProxy(
            self.plot.scene().sigMouseMoved, rateLimit=30, slot=self._on_mouse_moved)

        self.apply_state(state)

    # ------------------------------------------------------------------ public
    def apply_state(self, state: InstrumentState) -> None:
        """Set grid, axis ranges and on-screen labels from the settings mirror."""
        self._state = state
        item = self.plot.getPlotItem()
        x0, x1 = state.start_nm, state.stop_nm
        y1, y0 = state.ref_level_dbm, state.bottom_dbm
        item.setXRange(x0, x1, padding=0)
        item.setYRange(y0, y1, padding=0)

        xs = np.linspace(x0, x1, DIVISIONS + 1)
        ys = np.linspace(y0, y1, DIVISIONS + 1)
        item.getAxis("bottom").setTicks([[(x, f"{x:.2f}") for x in xs[::2]], [(x, "") for x in xs]])
        item.getAxis("left").setTicks([[(y, f"{y:.1f}") for y in ys[::2]], [(y, "") for y in ys]])

        self.lbl_ref.setText(f"REF {state.ref_level_dbm:.1f}dBm")
        self.lbl_scale.setText(f"{state.scale_db_div:.1f}dB/D")
        self.lbl_sweep.setText(state.sweep_state)
        self.lbl_start.setText(f"{x0:.2f}nm")
        self.lbl_center.setText(f"{state.center_nm:.2f}nm   {state.span_nm / DIVISIONS:.2f}nm/D")
        self.lbl_stop.setText(f"{x1:.2f}nm")
        self.lbl_conditions.setText(
            f"RES:{state.resolution_nm:.2f}nm   SENS:{state.sensitivity}   "
            f"AVG:{state.average}   SMPL:{state.sampling_points}")

    def set_trace(self, trace: str, wl: np.ndarray, lvl: np.ndarray) -> None:
        self.curves[trace].setData(wl, lvl)

    def set_moving_marker(self, wl: float | None, lvl: float | None = None) -> None:
        if wl is None or lvl is None:
            self.moving_marker.setData([], [])
        else:
            self.moving_marker.setData([wl], [lvl])

    # ----------------------------------------------------------------- private
    def _on_mouse_moved(self, evt) -> None:
        pos = evt[0]
        vb = self.plot.getPlotItem().vb
        if not self.plot.sceneBoundingRect().contains(pos):
            self.lbl_hover.setText("")
            return
        p = vb.mapSceneToView(pos)
        self.lbl_hover.setText(f"{p.x():.3f}nm  {p.y():.2f}dBm")
