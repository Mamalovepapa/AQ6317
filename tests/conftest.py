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
