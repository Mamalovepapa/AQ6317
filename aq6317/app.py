"""Entry point.

    python -m aq6317.app --demo                     # demo mode (built-in simulator)
    python -m aq6317.app --gpib                     # real analyzer over GPIB
    python -m aq6317.app                            # last used mode (demo the first time)
    python -m aq6317.app --demo --screenshot out.png [--size 1600x960 | --maximized] [--front-panel]
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QTimer, Signal
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

STYLE_FILE = Path(__file__).parent / "ui" / "style.qss"
ICON_DIR = Path(__file__).parent / "ui" / "icons"
# Only used when Qt has no system fonts: under WSL, and in Qt's "offscreen" mode on Windows (tests).
FONT_FOLDERS = (Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts", Path("/mnt/c/Windows/Fonts"))


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="aq6317", description="AQ6317 / AQ6317B PC control program")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="demo mode with the built-in simulator")
    mode.add_argument("--gpib", action="store_true", help="connect to a real analyzer over GPIB")
    p.add_argument("--screenshot", metavar="PNG", help="save a screenshot of the main window and exit")
    p.add_argument("--size", metavar="WxH", help="window size (default: last size, or half the screen)")
    p.add_argument("--maximized", action="store_true", help="start maximized")
    p.add_argument("--front-panel", action="store_true", help="start with the front panel shown")
    return p.parse_args(argv)


def _ensure_fonts() -> None:
    """Segoe UI / Consolas come with Windows. Where Qt does not see them (WSL, or the offscreen
    mode the tests use on Windows), load them from the Windows font folder."""
    if "Segoe UI" in set(QFontDatabase.families()):
        return
    folder = next((f for f in FONT_FOLDERS if f.is_dir()), None)
    if folder is None:
        return
    for name in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf", "consola.ttf", "consolab.ttf"):
        f = folder / name
        if f.is_file():
            QFontDatabase.addApplicationFont(str(f))


def load_stylesheet() -> str:
    """Read style.qss and point its icon urls at the icon folder."""
    return STYLE_FILE.read_text(encoding="utf-8").replace("@ICONS@", ICON_DIR.as_posix())


class ErrorRelay(QObject):
    """Unexpected Python errors go to the window's log in red (CLAUDE.md: never swallow errors).
    The .exe has no console, so without this they would be lost. The signal carries them to the
    UI thread from whichever thread they happen in."""
    raised = Signal(str, str)                 # one line, full traceback

    def __init__(self, window) -> None:
        super().__init__(window)
        self.raised.connect(self._show)
        self._window = window
        self._previous = sys.excepthook

    def install(self) -> None:
        sys.excepthook = self.hook

    def uninstall(self) -> None:
        if sys.excepthook == self.hook:
            sys.excepthook = self._previous

    def hook(self, kind, value, tb) -> None:
        if sys.stderr is not None:            # a console (python -m aq6317.app): print it there too
            self._previous(kind, value, tb)
        self.raised.emit(f"Unexpected error: {kind.__name__}: {value}",
                         "".join(traceback.format_exception(kind, value, tb)).rstrip())

    def _show(self, line: str, details: str) -> None:
        self._window.log(line, error=True)
        for text in details.splitlines():
            self._window._append_log(text, error=True)


def save_screenshot(window, path: str | Path) -> bool:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return window.grab().save(str(path))


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    demo = True if args.demo else False if args.gpib else None     # None: last used mode

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("AQ6317 Control")
    app.setOrganizationName("OE Land")
    _ensure_fonts()
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(load_stylesheet())

    from aq6317.ui.main_window import MainWindow   # after QApplication exists

    # Screenshots always start from the defaults and change no saved settings.
    win = MainWindow(demo=demo, settings=None if args.screenshot else QSettings())
    ErrorRelay(win).install()
    if args.size:
        w, h = (int(v) for v in args.size.lower().split("x"))
        win.resize(w, h)
    if args.maximized:
        win.showMaximized()
    else:
        win.show()
    if args.front_panel:
        win.panel_dock.show()
    if win.connection.demo:              # the simulator is always there: connect at once
        win.connect_instrument()

    if args.screenshot:
        def shoot() -> None:
            ok = save_screenshot(win, args.screenshot)
            print(f"screenshot {'saved' if ok else 'FAILED'}: {args.screenshot}")
            win.close()
            app.exit(0 if ok else 1)
        QTimer.singleShot(1500, shoot)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
