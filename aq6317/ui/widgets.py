"""Small shared widgets."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


class ValueBox(QLabel):
    """White box with a setting on the analyzer screen. A left click asks to change the value."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("valueBox")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setMinimumWidth(1)              # the text must never force the window to stay wide
        self.set_clickable(True)

    def set_clickable(self, on: bool) -> None:
        self._clickable = on
        self._pressed = False
        self.setToolTip("Click to change" if on else "")
        self.setCursor(Qt.CursorShape.PointingHandCursor if on else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event) -> None:
        self._pressed = self._clickable and event.button() == Qt.MouseButton.LeftButton
        event.setAccepted(self._pressed)

    def mouseReleaseEvent(self, event) -> None:
        pressed, self._pressed = self._pressed, False
        if pressed and event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()


class Card(QFrame):
    """White rounded panel with a small uppercase title and a thin divider.

    Use `card.body` (a QVBoxLayout) to add content. One style for every panel,
    so titles line up the same way everywhere.
    """

    def __init__(self, title: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("card")
        self.title_label = QLabel()
        self.title_label.setObjectName("cardTitle")
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(6)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 10, 10)
        outer.setSpacing(8)
        outer.addWidget(self.title_label)
        outer.addLayout(self.body, 1)
        self.set_title(title)

    def set_title(self, title: str) -> None:
        self.title_label.setText(title.upper())
