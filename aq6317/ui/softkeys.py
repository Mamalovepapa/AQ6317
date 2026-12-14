"""Soft-key column next to the screen: 8 keys, like the analyzer."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from aq6317.ui.menus import MENUS, NOT_IN_VERSION, SOFTKEY_SLOTS, Page, SoftKey
from aq6317.ui.widgets import Card


class SoftKeyColumn(Card):
    """Shows one page of a soft-key menu. MORE n/m pages through multi-page menus."""

    soft_key_pressed = Signal(str, str)   # (menu name, soft-key label)

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Soft keys", parent)
        self.setObjectName("softkeys")
        self.setFixedWidth(136)
        self.menu_name: str | None = None
        self.pages: list[Page] = []
        self.page_index = 0

        self.buttons: list[QPushButton] = []
        for i in range(SOFTKEY_SLOTS):
            b = QPushButton("")
            b.setProperty("role", "softkey")
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            b.setMinimumHeight(44)
            b.clicked.connect(lambda _=False, idx=i: self._on_clicked(idx))
            self.body.addWidget(b, 1)
            self.buttons.append(b)
        self.clear()

    # ------------------------------------------------------------------ public
    def show_menu(self, name: str, pages: list[Page] | None = None) -> None:
        self.menu_name = name
        self.pages = pages if pages is not None else MENUS[name]
        self.page_index = 0
        self._render()

    def clear(self) -> None:
        self.menu_name = None
        self.pages = []
        self.page_index = 0
        self.set_title("Soft keys")
        for b in self.buttons:
            self._set_key(b, None)

    def next_page(self) -> None:
        if len(self.pages) > 1:
            self.page_index = (self.page_index + 1) % len(self.pages)
            self._render()

    # ----------------------------------------------------------------- private
    def _render(self) -> None:
        page = list(self.pages[self.page_index])
        multi = len(self.pages) > 1
        usable = SOFTKEY_SLOTS - 1 if multi else SOFTKEY_SLOTS
        if len(page) > usable:
            raise ValueError(f"{self.menu_name} page {self.page_index + 1} has {len(page)} keys, max {usable}")
        page += [None] * (usable - len(page))
        if multi:
            page.append(SoftKey(f"MORE {self.page_index + 1}/{len(self.pages)}"))
        self.set_title(self.menu_name or "Soft keys")
        for b, key in zip(self.buttons, page):
            self._set_key(b, key)

    @staticmethod
    def _set_key(button: QPushButton, key: SoftKey | None) -> None:
        if key is None:
            button.setText("")
            button.setProperty("key_label", "")
            button.setEnabled(False)
            button.setToolTip("")
            button.setCheckable(False)
            button.setProperty("blank", True)
        else:
            # "&" would be read by Qt as a keyboard-shortcut marker ("1&2" -> "12"): escape it.
            button.setText(key.label.replace("&", "&&"))
            button.setProperty("key_label", key.label)
            button.setEnabled(key.phase1)
            button.setToolTip("" if key.phase1 else NOT_IN_VERSION)
            button.setCheckable(key.toggle)
            button.setChecked(False)
            button.setProperty("blank", False)
        button.style().unpolish(button)
        button.style().polish(button)

    def _on_clicked(self, idx: int) -> None:
        label = self.buttons[idx].property("key_label") or ""
        if label.startswith("MORE "):
            self.next_page()
            return
        if self.menu_name and label:
            self.soft_key_pressed.emit(self.menu_name, label.replace("\n", " "))
