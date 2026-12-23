"""FBG test report as a one-page PDF: product data, requirement and measurement, and the spectrum.

The contents follow the sample report O/E Land sent on 2026-12-22. Plain layout, no logo.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPageSize, QPainter, QPdfWriter, QPen, QPolygonF

from aq6317.report.fbg_report import FbgReport

W, H = 612.0, 792.0                  # US Letter in points
LEFT, RIGHT = 54.0, W - 54.0
NO_DATA_DB = -200.0                  # the analyzer sends -210 for "no data"
SCALE = 10                           # drawing units per point


def write_pdf(path: str | Path, report: FbgReport, wavelength: np.ndarray | None, level: np.ndarray | None,
              unit: str) -> None:
    """`wavelength` None = no trace: the page says so. Raises OSError if the file cannot be written."""
    with open(path, "wb"):                       # QPdfWriter itself does not report a locked file
        pass
    pdf = QPdfWriter(str(path))
    pdf.setPageSize(QPageSize(QPageSize.PageSizeId.Letter))
    pdf.setPageMargins(QMarginsF(0, 0, 0, 0))
    pdf.setResolution(72 * SCALE)
    pdf.setTitle("FBG test report")
    p = QPainter()
    if not p.begin(pdf):
        raise OSError("the PDF cannot be written")
    try:
        p.scale(SCALE, SCALE)
        y = _head(p, report)
        y = _table(p, report, y + 10)
        _graph(p, QRectF(LEFT + 40, y + 44, RIGHT - LEFT - 40, 230), wavelength, level, unit)
        _foot(p, report)
    finally:
        p.end()


def _text(p: QPainter, x: float, y: float, w: float, text: str, size: float = 9.5, bold: bool = False,
          align=Qt.AlignmentFlag.AlignLeft, colour: str = "#1B2430") -> None:
    font = QFont("Segoe UI")
    font.setPixelSize(100)                       # drawn large and scaled down: exact letter spacing
    font.setBold(bold)
    p.save()
    p.translate(x, y)
    p.scale(size / 100, size / 100)
    p.setFont(font)
    p.setPen(QColor(colour))
    box = QRectF(0, 0, w * 100 / size, 160)
    fitted = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(box.width()))
    p.drawText(box, align | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine, fitted)
    p.restore()


def _head(p: QPainter, r: FbgReport) -> float:
    _text(p, LEFT, 44, 330, r.company or "FBG test report", 17, True, colour="#1F3B6E")
    _text(p, LEFT + 330, 46, RIGHT - LEFT - 330, "Fiber Bragg Grating test report", 10,
          align=Qt.AlignmentFlag.AlignRight)
    p.setPen(QPen(QColor("#1F6FD1"), 1.5))
    p.drawLine(QPointF(LEFT, 76), QPointF(RIGHT, 76))
    y = 86.0
    left = [("Model", r.product), ("Name", r.name), ("S/N", r.serial), ("Package", r.package)]
    right = [("Report date", f"{r.tested_at:%Y-%m-%d}"), ("Temperature", r.temperature_c and f"{r.temperature_c} °C")]
    for i, (name, value) in enumerate(left):
        _text(p, LEFT, y + 15 * i, 60, f"{name}:")
        _text(p, LEFT + 62, y + 15 * i, 260, value or "-")
    for i, (name, value) in enumerate(right):
        _text(p, 392, y + 15 * i, 76, f"{name}:")
        _text(p, 470, y + 15 * i, RIGHT - 470, value or "-")
    return y + 60


def _table(p: QPainter, r: FbgReport, y: float) -> float:
    xs = [LEFT, LEFT + 180, LEFT + 320, LEFT + 440, RIGHT]
    row_h = 18.0
    rows = [("Parameters", "Requirement", "Measurement", "Unit"), *r.table()]
    centre = Qt.AlignmentFlag.AlignHCenter
    p.fillRect(QRectF(LEFT, y, RIGHT - LEFT, row_h), QColor("#DDE3EC"))
    for i, row in enumerate(rows):
        for col, text in enumerate(row):
            pad = 4 if col == 0 else 2
            _text(p, xs[col] + pad, y + i * row_h + 1.4, xs[col + 1] - xs[col] - 2 * pad, text, bold=i == 0,
                  align=centre if col else Qt.AlignmentFlag.AlignLeft)
    bottom = y + len(rows) * row_h
    _text(p, LEFT + 4, bottom + 1.4, 170, "Other")
    _text(p, xs[1] + 4, bottom + 1.4, RIGHT - xs[1] - 8, r.other() or "-")
    p.setPen(QPen(QColor("#1B2430"), 0.7))
    end = bottom + row_h
    for i in range(len(rows) + 2):
        p.drawLine(QPointF(LEFT, y + i * row_h), QPointF(RIGHT, y + i * row_h))
    for i, x in enumerate(xs):
        p.drawLine(QPointF(x, y), QPointF(x, end if i in (0, 1, 4) else bottom))
    return end


def _graph(p: QPainter, box: QRectF, wl: np.ndarray | None, level: np.ndarray | None, unit: str) -> None:
    centre = Qt.AlignmentFlag.AlignHCenter
    _text(p, LEFT, box.top() - 26, RIGHT - LEFT, "FBG spectral response", 11, True, centre)
    good = level[level > NO_DATA_DB] if level is not None else np.array([])
    if wl is None or not len(good) or wl[-1] <= wl[0]:
        _text(p, box.left(), box.center().y(), box.width(), "No trace", align=centre)
        return
    step = next((s for s in (1, 2, 5, 10, 20, 50) if (good.max() - good.min()) / s <= 8), 50)
    top = math.floor(good.max() / step + 1) * step
    low = min(math.ceil(good.min() / step - 1) * step, top - 4 * step)
    x0, x1 = float(wl[0]), float(wl[-1])
    p.setPen(QPen(QColor("#B8C0CC"), 0.4))
    lines = round((top - low) / step)
    for i in range(lines + 1):
        y = box.top() + box.height() * i / lines
        p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
    for i in range(11):
        x = box.left() + box.width() * i / 10
        p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
    for i in range(lines + 1):
        _text(p, box.left() - 44, box.top() + box.height() * i / lines - 6.4, 40, f"{top - i * step:.0f}", 8,
              align=Qt.AlignmentFlag.AlignRight)
    for i in range(0, 11, 2):
        x = box.left() + box.width() * i / 10
        _text(p, x - 35, box.bottom() + 3, 70, f"{x0 + (x1 - x0) * i / 10:.2f}", 8, align=centre)
    _text(p, box.left() - 44, box.top() - 20, 60, unit, 8)
    _text(p, box.left(), box.bottom() + 16, box.width(), "Wavelength (nm)", 8, align=centre)
    p.save()
    p.setClipRect(box)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#1F3B6E"), 0.9))
    xs = box.left() + (wl - x0) / (x1 - x0) * box.width()
    ys = box.top() + (top - np.maximum(level, low - step)) / (top - low) * box.height()
    p.drawPolyline(QPolygonF([QPointF(float(a), float(b)) for a, b in zip(xs, ys)]))
    p.restore()
    p.setPen(QPen(QColor("#1B2430"), 0.8))
    p.drawRect(box)


def _foot(p: QPainter, r: FbgReport) -> None:
    for i, line in enumerate(r.notes()):
        _text(p, LEFT, 640 + 13 * i, RIGHT - LEFT, line, 8, colour="#5A6472")
    _text(p, 340, 716, RIGHT - 340, f"Product accepted by:   {r.accepted_by or '________________'}", 10)
