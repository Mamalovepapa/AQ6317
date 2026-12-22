import os
import sys
from pathlib import Path

import pytest

# Run Qt without a screen (CI, WSL). On a Windows desktop this is also fine.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))         # tests/helpers.py


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    from aq6317.app import _ensure_fonts, load_stylesheet

    app = QApplication.instance() or QApplication([])
    _ensure_fonts()
    app.setStyleSheet(load_stylesheet())
    return app


@pytest.fixture
def window(qapp):
    from aq6317.ui.main_window import MainWindow

    w = MainWindow(demo=True)
    w.show()
    qapp.processEvents()
    yield w
    w.close()


@pytest.fixture
def win(qapp, window, monkeypatch):
    """Connected window; the dialogs answer with `win.answers` instead of waiting for a click."""
    from helpers import wait_until

    from aq6317.ui import value_entry

    window.answers = {}
    window.asked = []
    for name in ("ask_number", "ask_linear_level", "ask_choice", "ask_text"):
        def fake(*args, _name=name):
            window.asked.append((_name, args[1:]))
            return window.answers.get(_name)
        monkeypatch.setattr(value_entry, name, fake)
    window.actions_by_name["Connect"].trigger()
    wait_until(qapp, lambda: window.is_connected and window.display.curves["A"].getData()[0] is not None)
    return window
