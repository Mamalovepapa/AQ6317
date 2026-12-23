"""Where the PC saves its files, and the file dialogs (one place, so tests can replace them).

Files go to Documents\\AQ6317 the first time (docs/ARCHITECTURE.md "Files the app writes"); after
that the dialogs start in the last folder used.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QFileDialog, QWidget

CSV_FILTER = "CSV files (*.csv)"
PNG_FILTER = "PNG images (*.png)"
TRACE_FILTER = "Trace files (*.csv *.txt)"          # .txt: saved by the analyzer itself
PDF_FILTER = "PDF files (*.pdf)"
TXT_FILTER = "Text files (*.txt)"


def default_folder() -> Path:
    """Documents\\AQ6317. It is made when the first file is saved."""
    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return Path(docs or Path.home()) / "AQ6317"


def file_name(kind: str, extension: str, when: datetime | None = None) -> str:
    """"AQ6317_A_20261222_180512.csv", "AQ6317_screen_20261222_180512.png" ..."""
    return f"AQ6317_{kind}_{(when or datetime.now()):%Y%m%d_%H%M%S}.{extension}"


def ask_save_path(parent: QWidget | None, title: str, folder: Path, name: str, filter_: str) -> Path | None:
    """The file the user picks, with the extension of `filter_` added if it was left out."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass                                      # the dialog then starts somewhere else
    path, _ = QFileDialog.getSaveFileName(parent, title, str(folder / name), filter_)
    if not path:
        return None
    p = Path(path)
    extension = filter_[filter_.index("*") + 1:filter_.index(")")]
    return p if p.suffix.lower() == extension else p.with_name(p.name + extension)


def ask_open_path(parent: QWidget | None, title: str, folder: Path, filter_: str) -> Path | None:
    path, _ = QFileDialog.getOpenFileName(parent, title, str(folder), filter_)
    return Path(path) if path else None
