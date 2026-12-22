"""PLAN step 7: what the .exe build relies on (aq6317.spec, run_aq6317.py, app.ErrorRelay)."""

import re
import sys
from pathlib import Path

from aq6317 import app

ROOT = Path(__file__).resolve().parents[1]


def test_the_files_the_build_copies_exist():
    spec = (ROOT / "aq6317.spec").read_text(encoding="utf-8")
    sources = re.findall(r'\("(aq6317/[^"]+)", "aq6317/[^"]*"\)', spec)
    assert sources == ["aq6317/ui/style.qss", "aq6317/ui/icons"]
    for s in sources:
        assert (ROOT / s).exists(), s
    assert app.STYLE_FILE == ROOT / sources[0] and app.ICON_DIR == ROOT / sources[1]


def test_the_start_script_runs_the_app_main():
    text = (ROOT / "run_aq6317.py").read_text(encoding="utf-8")
    assert "from aq6317.app import main" in text and "sys.exit(main())" in text
    assert '["run_aq6317.py"]' in (ROOT / "aq6317.spec").read_text(encoding="utf-8")


def test_an_unexpected_error_shows_in_the_log_in_red(qapp, window, monkeypatch):
    relay = app.ErrorRelay(window)
    relay.install()
    monkeypatch.setattr(sys, "stderr", None)            # as in the .exe: no console
    try:
        try:
            {}["missing"]
        except KeyError:
            sys.excepthook(*sys.exc_info())
        qapp.processEvents()
    finally:
        relay.uninstall()
    assert sys.excepthook is not relay.hook
    status = window.status_labels["message"]
    assert status.text() == "Unexpected error: KeyError: 'missing'" and "D23A3A" in status.styleSheet()
    log = window.log_view.toPlainText()
    assert "Traceback (most recent call last)" in log and "test_package.py" in log
