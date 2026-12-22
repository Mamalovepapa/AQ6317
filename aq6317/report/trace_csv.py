"""Trace files: File > Save CSV and File > Load CSV (SPEC 3.4).

One trace per file. A short block of settings comes first (two columns, so Excel shows it as a
table), then an empty line, then "Wavelength (nm),Level (<unit>)" and one row per point. Levels are
written as the analyzer sent them: dBm (dB for trace C after A-B, B-A, NORMALIZE); -210 means no
data. Reading checks that the number of rows equals "Points" and never pads or cuts (CLAUDE.md
rule 5, the same rule as for the analyzer's own data).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

TITLE = "AQ6317 trace"
DATA_HEADER = "Wavelength (nm)"


class TraceFileError(ValueError):
    """The file is not a trace file of this program, or it is damaged."""


@dataclass
class TraceFile:
    trace: str
    wavelength: np.ndarray
    level: np.ndarray
    unit: str = "dBm"
    settings: dict[str, str] = field(default_factory=dict)      # shown in the settings block


def write_trace(path: str | Path, data: TraceFile) -> None:
    if len(data.wavelength) != len(data.level):
        raise TraceFileError(f"{len(data.wavelength)} wavelengths but {len(data.level)} levels")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([TITLE, data.trace])
        for name, value in data.settings.items():
            w.writerow([name, value])
        w.writerow(["Points", len(data.level)])
        w.writerow([])
        w.writerow([DATA_HEADER, f"Level ({data.unit})"])
        for x, y in zip(data.wavelength, data.level):
            w.writerow([f"{x:.3f}", f"{y:.3f}"])


def read_trace(path: str | Path) -> TraceFile:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    if not rows or len(rows[0]) < 2 or rows[0][0] != TITLE:
        raise TraceFileError("not a trace file saved by this program")
    settings: dict[str, str] = {}
    i = 1
    while i < len(rows) and rows[i]:
        if len(rows[i]) >= 2:
            settings[rows[i][0]] = rows[i][1]
        i += 1
    i += 1                                                       # the empty line
    if i >= len(rows) or not rows[i] or rows[i][0] != DATA_HEADER or len(rows[i]) < 2:
        raise TraceFileError("the data header is missing")
    unit = rows[i][1].removeprefix("Level (").removesuffix(")")
    body = [r for r in rows[i + 1:] if r]
    try:
        values = np.array([[float(r[0]), float(r[1])] for r in body], dtype=float).reshape(-1, 2)
    except (ValueError, IndexError):
        raise TraceFileError("a data row is not two numbers") from None
    try:
        points = int(settings.pop("Points"))
    except (KeyError, ValueError):
        raise TraceFileError("the number of points is missing") from None
    if not len(values):
        raise TraceFileError("the file has no data rows")
    if points != len(values):
        raise TraceFileError(f"the file says {points} points but has {len(values)} rows")
    return TraceFile(rows[0][1], values[:, 0], values[:, 1], unit, settings)
