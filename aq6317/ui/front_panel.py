"""Front-panel key groups on the right, in the order of the real AQ6317B panel.

FUNCTION section layout: manual 5.1 figure (p. 5-3). Keys outside Phase 1
(SPEC 3.3) are shown disabled with the tooltip "Not in this version".
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QDial, QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from aq6317.ui.menus import NOT_IN_VERSION
from aq6317.ui.widgets import Card

# Manual p. 5-3: FUNCTION section, upper and lower blocks.
FUNCTION_ROWS: list[list[str | None]] = [
    ["CENTER", "SPAN", "LEVEL"],
    ["SWEEP", None, None],
    ["SETUP", "DISPLAY", "TRACE"],
    ["MARKER", "PEAK SEARCH", "ANALYSIS"],
]
AUX_ROWS: list[list[str | None]] = [
    ["USER", "MEMORY", "FLOPPY"],
    ["PROGRAM", "ADVANCE", "SYSTEM"],
]
QUICK_SWEEP_KEYS = ("AUTO", "REPEAT", "SINGLE", "STOP")
OTHER_KEYS = ("LOCAL", "COPY", "FEED", "HELP")

# SPEC 3.3 and keys that SPEC 3.2 does not list.
OUT_OF_SCOPE = {"USER", "FLOPPY", "PROGRAM", "ADVANCE", "SYSTEM", "COPY", "FEED", "HELP"}

KEY_H = 30      # height of every normal key, so all rows line up
GAP = 6         # gap between keys


def _key(text: str, role: str, height: int = KEY_H) -> QPushButton:
    b = QPushButton(text)
    b.setProperty("role", role)
    b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    b.setFixedHeight(height)
    if text in OUT_OF_SCOPE:
        b.setEnabled(False)
        b.setToolTip(NOT_IN_VERSION)
    return b


def _grid(columns: int) -> QGridLayout:
    g = QGridLayout()
    g.setContentsMargins(0, 0, 0, 0)
    g.setSpacing(GAP)
    for c in range(columns):
        g.setColumnStretch(c, 1)
    return g


class FrontPanel(QWidget):
    """Emits function_key_pressed(name) for menu keys, sweep_key_pressed(name) for the
    quick sweep keys, data_entry(text) for the ten-key/knob area and local_pressed()."""

    function_key_pressed = Signal(str)
    sweep_key_pressed = Signal(str)
    data_entry = Signal(str)
    local_pressed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("frontPanel")
        self.setFixedWidth(300)
        self.keys: dict[str, QPushButton] = {}

        self._fkey_group = QButtonGroup(self)
        self._fkey_group.setExclusive(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self._function_card())
        layout.addWidget(self._data_entry_card())
        layout.addStretch(1)
        layout.addWidget(self._other_card())
        layout.addWidget(self._sweep_card())

    # ------------------------------------------------------------------ cards
    def _function_card(self) -> Card:
        card = Card("Function")
        grid = _grid(3)
        row_index = 0
        for rows in (FUNCTION_ROWS, AUX_ROWS):
            for row in rows:
                for col, name in enumerate(row):
                    if name is None:
                        continue
                    b = _key(name, "fkey")
                    b.setCheckable(True)
                    self._fkey_group.addButton(b)
                    b.clicked.connect(lambda _=False, n=name: self.function_key_pressed.emit(n))
                    grid.addWidget(b, row_index, col)
                    self.keys[name] = b
                row_index += 1
            if rows is FUNCTION_ROWS:
                grid.setRowMinimumHeight(row_index, 6)   # gap between upper and lower blocks
                row_index += 1
        card.body.addLayout(grid)
        return card

    def _data_entry_card(self) -> Card:
        card = Card("Data entry")

        self.entry = QLineEdit()
        self.entry.setObjectName("entry")
        self.entry.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.entry.setPlaceholderText("value")
        self.entry.setFixedHeight(34)
        card.body.addWidget(self.entry)

        # One 4-column grid for knob, step keys and ten-key pad, so everything lines up.
        g = _grid(4)
        self.knob = QDial()
        self.knob.setObjectName("knob")
        self.knob.setWrapping(True)
        self.knob.setNotchesVisible(True)
        self.knob.setFixedSize(2 * KEY_H + GAP, 2 * KEY_H + GAP)
        self.knob.setToolTip("Rotary knob")
        g.addWidget(self.knob, 0, 0, 2, 2, Qt.AlignmentFlag.AlignCenter)

        for col, name in ((2, "▲"), (3, "▼")):
            b = _key(name, "key")
            b.clicked.connect(lambda _=False, n=name: self.data_entry.emit(n))
            g.addWidget(b, 0, col)
            self.keys[name] = b
        coarse = _key("COARSE", "key")
        coarse.setCheckable(True)
        coarse.clicked.connect(lambda _=False: self.data_entry.emit("COARSE"))
        g.addWidget(coarse, 1, 2, 1, 2)
        self.keys["COARSE"] = coarse

        pad = [  # (name, row, col, rowspan, colspan)
            ("7", 2, 0, 1, 1), ("8", 2, 1, 1, 1), ("9", 2, 2, 1, 1), ("BS", 2, 3, 1, 1),
            ("4", 3, 0, 1, 1), ("5", 3, 1, 1, 1), ("6", 3, 2, 1, 1), ("-", 3, 3, 1, 1),
            ("1", 4, 0, 1, 1), ("2", 4, 1, 1, 1), ("3", 4, 2, 1, 1), ("ENTER", 4, 3, 2, 1),
            ("0", 5, 0, 1, 2), (".", 5, 2, 1, 1),
        ]
        for name, r, c, rs, cs in pad:
            if name == "ENTER":
                b = _key(name, "padEnter", height=2 * KEY_H + GAP)
            else:
                b = _key(name, "pad")
            b.clicked.connect(lambda _=False, n=name: self._on_pad(n))
            g.addWidget(b, r, c, rs, cs)
            self.keys[name] = b
        g.setRowMinimumHeight(2, KEY_H)
        card.body.addLayout(g)
        return card

    def _other_card(self) -> Card:
        card = Card("System")
        row = QHBoxLayout()
        row.setSpacing(GAP)
        for name in OTHER_KEYS:
            b = _key(name, "key")
            if name == "LOCAL":
                b.clicked.connect(self.local_pressed.emit)
            row.addWidget(b)
            self.keys[name] = b
        card.body.addLayout(row)
        return card

    def _sweep_card(self) -> Card:
        card = Card("Sweep")
        row = QHBoxLayout()
        row.setSpacing(GAP)
        for name in QUICK_SWEEP_KEYS:
            b = _key(name, "stop" if name == "STOP" else "sweep", height=38)
            b.clicked.connect(lambda _=False, n=name: self.sweep_key_pressed.emit(n))
            row.addWidget(b)
            self.keys[f"SWEEP:{name}"] = b
        card.body.addLayout(row)
        return card

    # ----------------------------------------------------------------- private
    def _on_pad(self, name: str) -> None:
        if name == "BS":
            self.entry.backspace()
        elif name == "ENTER":
            self.data_entry.emit(f"ENTER {self.entry.text()}")
        else:
            self.entry.insert(name)
