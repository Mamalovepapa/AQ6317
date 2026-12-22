"""Pop-ups for soft keys that take a value (the number keypad lives in the hidden front panel).

Both dialogs check the value with the same rules the driver uses (commands.py), so a wrong
value is refused here and nothing is sent (CLAUDE.md rule 7).
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from aq6317.instrument import commands as c


def _buttons(dialog: QDialog) -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


def range_text(command: c.Number) -> str:
    unit = f" {command.unit}" if command.unit else ""
    text = f"{command.low:g} to {command.high:g}{unit}"
    extras = {0: "0 = AUTO" if command.code == c.SAMPLING.code else "0",
              -999: "-999 = OFF"}
    more = [extras.get(int(v), f"{v:g}") for v in command.extra if not (command.code == c.SPAN.code)]
    if command.code == c.SPAN.code:
        more = ["0 nm"]
    if command.decimals:
        text += f", step {10 ** -command.decimals:g}"
    return text + (f" (or {', '.join(more)})" if more else "")


class NumberDialog(QDialog):
    """One number with its unit and allowed range. OK stays disabled until the value is legal.
    `also` is an extra check that raises RangeError (start must stay below stop)."""

    def __init__(self, title: str, command: c.Number, current: str = "", parent: QWidget | None = None,
                 also: Callable[[float], object] | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.command = command
        self._also = also
        self.value: float | None = None

        self.edit = QLineEdit(current)
        self.edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.edit.setMinimumWidth(200)
        self.edit.selectAll()
        self.hint = QLabel(f"Allowed: {range_text(command)}")
        self.hint.setObjectName("entryHint")
        self.problem = QLabel("")
        self.problem.setStyleSheet("color: #D23A3A;")
        self.problem.setWordWrap(True)
        self.buttons = _buttons(self)

        form = QFormLayout()
        form.addRow(f"{command.label or command.code} ({command.unit})" if command.unit
                    else (command.label or command.code), self.edit)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.addLayout(form)
        layout.addWidget(self.hint)
        layout.addWidget(self.problem)
        layout.addWidget(self.buttons)

        self.edit.textChanged.connect(self._check)
        self._check()

    def _check(self) -> None:
        text = self.edit.text().strip().replace(",", ".")
        ok = False
        self.value = None
        if text:
            try:
                value = self.command.check(float(text))
                if self._also is not None:
                    self._also(value)
                self.value, ok = value, True
                self.problem.setText("")
            except (ValueError, c.RangeError) as e:
                self.problem.setText(str(e) if isinstance(e, c.RangeError) else "Not a number")
        else:
            self.problem.setText("")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ok)


class LinearLevelDialog(QDialog):
    """Reference level in linear scale: a number and its unit (pW, nW, µW, mW; manual p. 5-25)."""

    def __init__(self, title: str, current: c.LinearLevel, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.value: float | None = None
        self.edit = QLineEdit(current.text)
        self.edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.edit.selectAll()
        self.unit = QComboBox()
        self.unit.addItems([name for name, _w, _code in reversed(c.POWER_UNITS)])
        self.unit.setCurrentText(current.unit)
        self.hint = QLabel("Allowed: 1.00 pW to 100 mW")
        self.problem = QLabel("")
        self.problem.setStyleSheet("color: #D23A3A;")
        self.problem.setWordWrap(True)
        self.buttons = _buttons(self)

        form = QFormLayout()
        form.addRow("Reference level", self.edit)
        form.addRow("Unit", self.unit)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.addLayout(form)
        layout.addWidget(self.hint)
        layout.addWidget(self.problem)
        layout.addWidget(self.buttons)
        self.edit.textChanged.connect(self._check)
        self.unit.currentIndexChanged.connect(self._check)
        self._check()

    def _check(self) -> None:
        units = {name: w for name, w, _code in c.POWER_UNITS}
        ok, self.value = False, None
        try:
            mantissa = float(self.edit.text().strip().replace(",", "."))
            level = c.linear_level(mantissa * units[self.unit.currentText()])
            limit = 100.0 if self.unit.currentText() == "mW" else 999.0
            if not 1.0 <= mantissa <= limit:
                raise c.RangeError(f"{mantissa:g} {self.unit.currentText()} is outside 1.00 to {limit:g}")
            self.value, ok = level.watts, True
            self.problem.setText("")
        except ValueError as e:                              # also RangeError
            self.problem.setText(str(e) if isinstance(e, c.RangeError) else "Not a number")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ok)


class TextDialog(QDialog):
    """The label: up to 50 characters, checked with the label rules of commands.py.
    An empty text clears the label."""

    def __init__(self, title: str, current: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.value: str | None = None
        self.edit = QLineEdit(current)
        self.edit.setMaxLength(c.LABEL_MAX)
        self.edit.setMinimumWidth(360)
        self.edit.selectAll()
        self.hint = QLabel(f"Up to {c.LABEL_MAX} characters, no ' or comma. Empty = clear the label.")
        self.hint.setObjectName("entryHint")
        self.problem = QLabel("")
        self.problem.setStyleSheet("color: #D23A3A;")
        self.problem.setWordWrap(True)
        self.buttons = _buttons(self)
        form = QFormLayout()
        form.addRow("Label", self.edit)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.addLayout(form)
        layout.addWidget(self.hint)
        layout.addWidget(self.problem)
        layout.addWidget(self.buttons)
        self.edit.textChanged.connect(self._check)
        self._check()

    def _check(self) -> None:
        text = self.edit.text()
        self.value = None
        try:
            if text.strip():
                c.label_code(text)
            self.value = text if text.strip() else ""
            self.problem.setText("")
        except c.RangeError as e:
            self.problem.setText(str(e))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.value is not None)


class ChoiceDialog(QDialog):
    """A list of allowed values (resolution steps, sensitivity)."""

    def __init__(self, title: str, label: str, names: list[str], current: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.combo = QComboBox()
        self.combo.addItems(names)
        if current in names:
            self.combo.setCurrentText(current)
        form = QFormLayout(self)
        form.setContentsMargins(16, 16, 16, 12)
        form.addRow(label, self.combo)
        form.addRow(_buttons(self))

    @property
    def value(self) -> str:
        return self.combo.currentText()


def ask_number(parent: QWidget, title: str, command: c.Number, current: str = "",
               also: Callable[[float], object] | None = None) -> float | None:
    dialog = NumberDialog(title, command, current, parent, also)
    return dialog.value if dialog.exec() and dialog.value is not None else None


def ask_linear_level(parent: QWidget, title: str, current_w: float) -> float | None:
    dialog = LinearLevelDialog(title, c.linear_level(min(c.LINEAR_MAX_W, max(c.LINEAR_MIN_W, current_w))), parent)
    return dialog.value if dialog.exec() and dialog.value is not None else None


def ask_choice(parent: QWidget, title: str, label: str, names: list[str], current: str) -> str | None:
    dialog = ChoiceDialog(title, label, names, current, parent)
    return dialog.value if dialog.exec() else None


def ask_text(parent: QWidget, title: str, current: str = "") -> str | None:
    """None = cancelled; "" = clear the label."""
    dialog = TextDialog(title, current, parent)
    return dialog.value if dialog.exec() and dialog.value is not None else None
