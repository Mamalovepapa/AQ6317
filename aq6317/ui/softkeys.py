"""Soft-key column right of the screen: 8 soft keys, the menu name and the MORE key."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from aq6317.model.state import InstrumentState
from aq6317.ui.menus import MENUS, NOT_IN_VERSION, SOFTKEY_SLOTS, Menu, SoftKey, analysis_menu, trace_menu

COLUMN_WIDTH = 118

KEY = QColor("#5C62C4")
KEY_HOVER = QColor("#6D73D2")
KEY_PRESSED = QColor("#4A4FA8")
KEY_ACTIVE = QColor("#0B0D38")        # latched key (e.g. STOP when stopped)
KEY_BLANK = QColor("#51569F")
EDGE_LIGHT = QColor("#C5C9F2")
EDGE_DARK = QColor("#1C1E4A")
TEXT = QColor("#FFFFFF")
TEXT_OFF = QColor("#9296D6")
VALUE = QColor("#FFE94A")
STATE_ON_BG = QColor("#FF9A1F")       # highlighted state of a toggle key
STATE_ON_TEXT = QColor("#14153A")


class SoftKeyButton(QPushButton):
    """Painted key: label at the top left, value or toggle states at the bottom right."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.key: SoftKey | None = None
        self.value = ""
        self.latched = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(30)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def set_key(self, key: SoftKey | None, value: str = "", latched: bool = False) -> None:
        self.key, self.value, self.latched = key, value, latched
        if key is None:
            self.setText("")
            self.setProperty("key_label", "")
            self.setEnabled(False)
            self.setToolTip("")
        else:
            # "&" would be read by Qt as a keyboard-shortcut marker ("1&2" -> "12"): escape it.
            self.setText(key.label.replace("&", "&&"))
            self.setProperty("key_label", key.label)
            self.setEnabled(key.phase1)
            self.setToolTip("" if key.phase1 else NOT_IN_VERSION)
        self.update()

    # ---------------------------------------------------------------- painting
    def _outline(self) -> QPolygonF:
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        notch = 6.0
        if self.key is not None and self.key.entry:      # pointed left edge: takes a value
            mid = r.center().y()
            return QPolygonF([QPointF(r.left() + notch, r.top()), r.topRight(), r.bottomRight(),
                              QPointF(r.left() + notch, r.bottom()), QPointF(r.left(), mid)])
        return QPolygonF([QPointF(r.left() + notch, r.top()), r.topRight(), r.bottomRight(),
                          QPointF(r.left() + notch, r.bottom())])

    def _fitted_font(self, lines: list[str], rows: int) -> QFont:
        px = max(8, min(14, int((self.height() - 6) / (max(rows, 3) * 1.2))))
        width = self.width() - 18
        while True:
            f = QFont("Consolas")
            f.setStyleHint(QFont.StyleHint.Monospace)
            f.setPixelSize(px)
            fm = QFontMetricsF(f)
            if px <= 7 or all(fm.horizontalAdvance(t) <= width for t in lines):
                return f
            px -= 1

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        key = self.key
        if key is None:
            fill = KEY_BLANK
        elif self.latched:
            fill = KEY_ACTIVE
        elif self.isDown():
            fill = KEY_PRESSED
        elif self.underMouse() and self.isEnabled():
            fill = KEY_HOVER
        else:
            fill = KEY
        shape = self._outline()
        p.setPen(QPen(EDGE_DARK, 1))
        p.setBrush(fill)
        p.drawPolygon(shape)
        p.setPen(QPen(EDGE_LIGHT, 1))
        p.drawLine(shape[0], shape[1])
        p.drawLine(shape[0], shape[4] if len(shape) == 5 else shape[3])
        if key is None:
            return

        if key.sub is not None:                          # corner mark: opens a sub-level
            c = QRectF(self.rect()).adjusted(1, 1, -2, -2).bottomRight()
            p.setBrush(EDGE_LIGHT if self.isEnabled() else TEXT_OFF)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPolygon(QPolygonF([c, QPointF(c.x() - 8, c.y()), QPointF(c.x(), c.y() - 8)]))

        lines = key.label.split("\n")
        own_states = tuple(lines) == key.states          # the label itself is the two states
        bottom = " ".join(key.states) if key.states else self.value
        has_bottom = bool(bottom) and not own_states
        p.setFont(self._fitted_font(lines + ([bottom] if has_bottom else []),
                                    len(lines) + int(has_bottom)))
        fm = QFontMetricsF(p.font())
        x0, right, h = 11.0, self.width() - 6.0, fm.height()
        text = TEXT if self.isEnabled() else TEXT_OFF

        y = 3.0
        for line in lines:
            on = own_states and line == self.value and self.isEnabled()
            self._text(p, x0, y, line, STATE_ON_TEXT if on else text, STATE_ON_BG if on else None)
            y += h
        if not has_bottom:
            return
        y = self.height() - h - 3.0
        if not key.states:
            colour = VALUE if self.isEnabled() else TEXT_OFF
            self._text(p, right - fm.horizontalAdvance(bottom), y, bottom, colour)
            return
        x = right - fm.horizontalAdvance(bottom)
        for state in key.states:
            on = state == self.value and self.isEnabled()
            colour = STATE_ON_TEXT if on else (VALUE if self.isEnabled() else TEXT_OFF)
            self._text(p, x, y, state, colour, STATE_ON_BG if on else None)
            x += fm.horizontalAdvance(state + " ")

    @staticmethod
    def _text(p: QPainter, x: float, y: float, s: str, colour: QColor, bg: QColor | None = None) -> None:
        fm = QFontMetricsF(p.font())
        if bg is not None:
            p.fillRect(QRectF(x - 2, y, fm.horizontalAdvance(s) + 4, fm.height()), bg)
        p.setPen(colour)
        p.drawText(QPointF(x, y + fm.ascent()), s)


class SoftKeyColumn(QFrame):
    """Shows one page of a menu. MORE pages through it; keys may open a sub-level."""

    soft_key_pressed = Signal(str, str)   # (menu name, soft-key label)
    option_changed = Signal(str, str)     # (option id, new state)

    def __init__(self, state: InstrumentState | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("softkeys")
        self.setFixedWidth(COLUMN_WIDTH)
        self.state = state or InstrumentState()
        self._levels: list[tuple[Menu, int]] = []      # [(menu, page index), sub-level ...]
        # Set by the window: called with (menu name, key) before the key acts on its own.
        # Returning True means "handled, do not flip the toggle yourself".
        self.intercept: Callable[[str, SoftKey], bool] | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 2, 0)
        layout.setSpacing(4)
        self.buttons: list[SoftKeyButton] = []
        for i in range(SOFTKEY_SLOTS):
            b = SoftKeyButton()
            b.clicked.connect(lambda _=False, idx=i: self._on_clicked(idx))
            layout.addWidget(b, 1)
            self.buttons.append(b)
        self.title = QLabel("")
        self.title.setObjectName("menuName")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setFixedHeight(26)
        layout.addWidget(self.title)
        self.more = SoftKeyButton()
        self.more.clicked.connect(lambda _=False: self.next_page())
        layout.addWidget(self.more, 1)
        self._render()

    # ------------------------------------------------------------------ public
    @property
    def menu_name(self) -> str | None:
        """Name of the main menu (the function key), also inside a sub-level."""
        return self._levels[0][0].name if self._levels else None

    @property
    def current(self) -> Menu | None:
        return self._levels[-1][0] if self._levels else None

    def show_menu(self, name: str) -> None:
        self._levels = [(self._main_menu(name), 0)]
        self._render()

    def clear(self) -> None:
        self._levels = []
        self._render()

    def next_page(self) -> None:
        if self._levels:
            menu, index = self._levels[-1]
            self._levels[-1] = (menu, (index + 1) % len(menu.pages))
            self._render()

    def back(self) -> None:
        if len(self._levels) > 1:
            self._levels.pop()
            self._render()

    def apply_state(self, state: InstrumentState) -> None:
        """Redraw values and latched keys from the settings mirror."""
        self.state = state
        if self._levels:
            menu, index = self._levels[0]
            self._levels[0] = (self._main_menu(menu.name), index)
        self._render()

    # ----------------------------------------------------------------- private
    def _main_menu(self, name: str) -> Menu:
        if name == "TRACE":
            return trace_menu(self.state.value_text("active_trace"))
        if name == "ANALYSIS":
            first = "analysis1" if self.state.value_text("analysis_kind") == "ANALYSIS1" else "spec_width_method"
            return analysis_menu(self.state.value_text(first))
        return MENUS[name]

    def _render(self) -> None:
        if not self._levels:
            page, menu, index = [], None, 0
        else:
            menu, index = self._levels[-1]
            page = list(menu.pages[index])
            if len(page) > SOFTKEY_SLOTS:
                raise ValueError(f"{menu.name} page {index + 1} has {len(page)} keys")
        page += [None] * (SOFTKEY_SLOTS - len(page))
        for b, key in zip(self.buttons, page):
            if key is None:
                b.set_key(None)
                continue
            value = self.state.value_text(key.value) if key.value else ""
            latched = bool(key.active) and self.state.value_text(key.active[0]) == key.active[1]
            b.set_key(key, value, latched)
        self.title.setText(menu.name if menu else "")
        if menu and len(menu.pages) > 1:
            self.more.set_key(SoftKey(f"MORE {index + 1}/{len(menu.pages)}"))
        else:
            self.more.set_key(None)

    def _on_clicked(self, idx: int) -> None:
        key = self.buttons[idx].key
        if key is None or not self._levels:
            return
        menu_name = self._levels[-1][0].name
        self.soft_key_pressed.emit(menu_name, key.label.replace("\n", " "))
        if self.intercept is not None and self.intercept(menu_name, key):
            return
        if key.states:
            now = self.state.value_text(key.value)
            new = key.states[(key.states.index(now) + 1) % len(key.states)]
            self.state.select_option(key.value, new)
            self.apply_state(self.state)
            self.option_changed.emit(key.value, new)
        elif key.sub is not None:
            self._levels.append((key.sub, 0))
            self._render()
        elif key.back:
            self.back()
