"""Function keys in two compact forms: a row under the screen and a right-click pop-up."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QGridLayout, QMenu, QPushButton, QSizePolicy, QWidget

from aq6317.ui.menus import NOT_IN_VERSION

FUNCTION_KEYS = ("CENTER", "SPAN", "LEVEL", "SETUP", "SWEEP", "TRACE", "DISPLAY", "MARKER",
                 "PEAK SEARCH", "ANALYSIS", "MEMORY", "LOCAL")
# SPEC 3.3 and keys that SPEC 3.2 does not list.
OUT_OF_SCOPE_KEYS = ("USER", "FLOPPY", "PROGRAM", "ADVANCE", "SYSTEM", "COPY", "FEED", "HELP")

WIDE_KEY = 84       # key width needed for 10 columns; below this the row reflows


class FunctionKeyBar(QWidget):
    """All function keys in rows that reflow with the width."""

    key_pressed = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("functionKeys")
        self.keys: dict[str, QPushButton] = {}
        self._columns = 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(3)
        for name in (*FUNCTION_KEYS, *OUT_OF_SCOPE_KEYS):
            b = QPushButton(name)
            b.setProperty("role", "barKey")
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            b.setFixedHeight(24)
            if name in OUT_OF_SCOPE_KEYS:
                b.setEnabled(False)
                b.setToolTip(NOT_IN_VERSION)
            else:
                b.setCheckable(name != "LOCAL")
                b.clicked.connect(lambda _=False, n=name: self.key_pressed.emit(n))
            self.keys[name] = b
        self._reflow(10)

    def set_current(self, name: str | None) -> None:
        for key, b in self.keys.items():
            b.setChecked(key == name)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow(10 if self.width() >= 10 * WIDE_KEY else 7)

    def _reflow(self, columns: int) -> None:
        if columns == self._columns:
            return
        for c in range(max(self._columns, columns)):
            self._grid.setColumnStretch(c, 1 if c < columns else 0)
        self._columns = columns
        for i, b in enumerate(self.keys.values()):
            self._grid.addWidget(b, i // columns, i % columns)


def build_key_menu(parent: QWidget, on_key, current: str | None = None) -> QMenu:
    """The right-click pop-up: the same keys, the out-of-scope ones greyed."""
    menu = QMenu(parent)
    menu.setToolTipsVisible(True)
    for name in FUNCTION_KEYS:
        if name == "LOCAL":
            menu.addSeparator()
        a = QAction(name, menu)
        a.setCheckable(name != "LOCAL")
        a.setChecked(name == current)
        a.triggered.connect(lambda _=False, n=name: on_key(n))
        menu.addAction(a)
    menu.addSeparator()
    for name in OUT_OF_SCOPE_KEYS:
        a = QAction(name, menu)
        a.setEnabled(False)
        a.setToolTip(NOT_IN_VERSION)
        menu.addAction(a)
    return menu
