"""TRACE LIST. The analyzer shows the measuring conditions of traces A, B and C in its own window,
and GPIB has no code for that list. So the PC keeps its own: when the data of a trace changes,
it notes the settings that were in use at that moment. Data recalled from a memory keeps the
conditions it was saved with, when the PC knows them (ui/memory_list.py).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

import numpy as np
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

from aq6317.model.state import InstrumentState

NO_DATA_DBM = -209.0                  # the analyzer's "no data" is -210 dBm
COLUMNS = ("TRACE", "MODE", "DISPLAY", "START nm", "STOP nm", "POINTS", "RES nm", "SENS", "AVG", "DATA AT")


@dataclass(frozen=True)
class TraceRecord:
    start_nm: float
    stop_nm: float
    points: int
    resolution_nm: float
    sensitivity: str
    average: int
    time: str
    has_data: bool
    mode: str = ""                   # trace mode when the data was made (for the memory ATTR)
    source: str = ""                 # "MEM12": recalled from that memory
    known: bool = True               # False: recalled data whose conditions the PC does not know


class TraceBook:
    """The settings in use when the data of each trace last changed."""

    def __init__(self) -> None:
        self.records: dict[str, TraceRecord] = {}
        self._data: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._recalled: dict[str, tuple[TraceRecord | None, str]] = {}

    def recalled(self, trace: str, data: TraceRecord | None, source: str) -> None:
        """The next data of this trace comes from a memory: it keeps the conditions it was saved with."""
        self._recalled[trace] = (data, source)

    def note(self, trace: str, wl: np.ndarray, level: np.ndarray, state: InstrumentState) -> None:
        old = self._data.get(trace)
        recalled = self._recalled.pop(trace, None)
        if recalled is None and old is not None and np.array_equal(old[0], wl) and np.array_equal(old[1], level):
            return                                           # same data (FIX): keep its conditions
        self._data[trace] = (wl, level)
        start, stop = (float(wl[0]), float(wl[-1])) if len(wl) else (0.0, 0.0)
        has_data = bool(len(level)) and bool(np.nanmax(level) > NO_DATA_DBM)
        now = datetime.now().strftime("%H:%M:%S")
        if recalled is not None:
            data, source = recalled
            if data is None:
                data = TraceRecord(start, stop, len(wl), 0.0, "", 0, now, has_data, known=False)
            self.records[trace] = replace(data, start_nm=start, stop_nm=stop, points=len(wl), time=now,
                                          has_data=has_data, source=source)
            return
        self.records[trace] = TraceRecord(start, stop, len(wl), state.resolution_nm, state.sensitivity,
                                          state.average, now, has_data, state.trace_mode[trace])

    def data(self, trace: str) -> tuple[np.ndarray, np.ndarray] | None:
        """(wavelength nm, level) of the trace as read from the analyzer; None = not read, or no data."""
        record = self.records.get(trace)
        return self._data.get(trace) if record is not None and record.has_data else None

    def clear(self) -> None:
        self.records.clear()
        self._data.clear()
        self._recalled.clear()

    def rows(self, state: InstrumentState) -> list[tuple[str, ...]]:
        rows = []
        for t in ("A", "B", "C"):
            r = self.records.get(t)
            shown = "DSP" if state.trace_shown[t] else "BLK"
            if r is None:
                rows.append((t, state.trace_mode[t], shown, "", "", "", "", "", "", "not read"))
                continue
            when = r.time if r.has_data else "no data"
            rows.append((t, state.trace_mode[t], shown, f"{r.start_nm:.2f}", f"{r.stop_nm:.2f}", str(r.points),
                         f"{r.resolution_nm:.2f}" if r.known else "", r.sensitivity, str(r.average) if r.known else "",
                         f"{when} ({r.source})" if r.source else when))
        return rows


class TraceListDialog(QDialog):
    """Not modal: it can stay open while the analyzer sweeps. refresh() fills it again."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("TRACE LIST")
        self.table = QTableWidget(3, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addWidget(buttons)

    def refresh(self, rows: list[tuple[str, ...]]) -> None:
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                self.table.setItem(i, j, QTableWidgetItem(text))
        self.table.resizeColumnsToContents()
        width = sum(self.table.columnWidth(j) for j in range(len(COLUMNS))) + 40
        self.resize(max(self.width(), width), self.sizeHint().height())
