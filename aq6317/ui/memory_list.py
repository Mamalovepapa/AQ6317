"""MEMORY LIST. The analyzer lists its 32 memories (label list or condition list) in its own window,
and GPIB has no code for that list. So the PC keeps its own: what it saved since it connected, with
the label and the measuring conditions of the trace at that moment (p. 5-94 ... 5-99).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from aq6317.instrument import commands as c
from aq6317.model.state import InstrumentState
from aq6317.ui.trace_list import TraceRecord

MEMORIES = int(c.SAVE_TRACE["A"].high) + 1            # 0 ... 31
# ATTR column: the kind of waveform in a memory (Table 5-1), from the trace mode when the data was made.
ATTR = {"WRITE": "MEAS", "FIX": "MEAS", "MAX HOLD": "MAX_H", "MIN HOLD": "MIN_H", "ROLL AVG": "R_AVG",
        "A-B": "A-B", "B-A": "B-A", "A-B(LIN)": "A-B_L", "B-A(LIN)": "B-A_L", "A+B(LIN)": "A+B_L",
        "NORM": "NORM", "CRV FIT": "CVFT", "CRV PK": "CVFTP"}
COLUMNS = {
    "LBL": ("NO.", "ATTR", "LABEL", "FROM", "SAVED AT"),
    "CONDTN": ("NO.", "ATTR", "START nm", "STOP nm", "POINTS", "RES nm", "SENS", "AVG"),
}
NOTE = ("The analyzer has no GPIB code for its memory list. This list shows the memories saved from "
        "this program since it connected; memories saved earlier are not known here.")


@dataclass(frozen=True)
class MemoryRecord:
    trace: str                       # saved from this trace
    attr: str
    label: str
    time: str
    data: TraceRecord | None         # measuring conditions of the saved data, if the PC knew them


class MemoryBook:
    def __init__(self) -> None:
        self.records: dict[int, MemoryRecord] = {}

    def saved(self, number: int, trace: str, state: InstrumentState, data: TraceRecord | None) -> None:
        mode = data.mode if data is not None and data.mode else state.trace_mode[trace]
        self.records[number] = MemoryRecord(trace, ATTR.get(mode, mode), state.label,
                                            datetime.now().strftime("%H:%M:%S"), data)

    def clear(self) -> None:
        self.records.clear()

    def rows(self, kind: str) -> list[tuple[str, ...]]:
        out = []
        for n in range(MEMORIES):
            r = self.records.get(n)
            if r is None:
                out.append((f"{n:02d}",) + ("",) * (len(COLUMNS[kind]) - 1))
            elif kind == "LBL":
                out.append((f"{n:02d}", r.attr, r.label, f"trace {r.trace}", r.time))
            else:
                d = r.data
                if d is None or not d.known:
                    out.append((f"{n:02d}", r.attr, "", "", "", "", "", ""))
                else:
                    out.append((f"{n:02d}", r.attr, f"{d.start_nm:.2f}", f"{d.stop_nm:.2f}", str(d.points),
                                f"{d.resolution_nm:.2f}", d.sensitivity, str(d.average)))
        return out


class MemoryListDialog(QDialog):
    """Not modal, like the TRACE LIST. refresh() fills it again."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.kind = "LBL"
        self.table = QTableWidget(MEMORIES, len(COLUMNS["LBL"]))
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.note = QLabel(NOTE)
        self.note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addWidget(self.note)
        layout.addWidget(buttons)

    def refresh(self, kind: str, rows: list[tuple[str, ...]]) -> None:
        self.kind = kind
        self.setWindowTitle(f"MEMORY LIST ({'label list' if kind == 'LBL' else 'condition list'})")
        columns = COLUMNS[kind]
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                self.table.setItem(i, j, QTableWidgetItem(text))
        self.table.resizeColumnsToContents()
        width = sum(self.table.columnWidth(j) for j in range(len(columns))) + 40
        self.resize(max(self.width(), width, 460), max(self.height(), 520))
