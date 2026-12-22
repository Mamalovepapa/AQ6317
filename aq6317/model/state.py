"""Current settings mirror (center, span, ref level ...).

The values below are only start values. After connecting, update() fills them from the
analyzer's `?` replies (driver.read_state()).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, NamedTuple

from aq6317.instrument import commands

TRACES = ("A", "B", "C")            # the AQ6317B has three traces

HORIZONTAL_DIVISIONS = 10
LOG_DIVISIONS = 8                   # LOG scale: 8 DIV (manual p. 5-21)
LIN_DIVISIONS = 10                  # linear scale: 10 DIV, REF at the top, base level 0 (p. 5-21)
# LOG scale: the AQ6317B draws REF 2 divisions below the top line (p. 5-21; confirmed by the
# client 2026-12-16). In linear scale REF is the top line.
REF_DIVISIONS_FROM_TOP = 2


def _default_options() -> dict[str, str]:
    """Two/three-state soft keys: option id -> the state that is on now."""
    return {
        "sweep_mkr": "OFF", "auto_center": "OFF", "x_unit": "nm",
        "auto_ref": "OFF", "level_unit": "dBm", "level_scale": "LOG",
        "sampling_mode": "MANU", "light_mode": "CW", "pulse_mode": "LPF",
        "resolution_correct": "OFF", "tls_sync": "OFF", "meas_wl": "AIR",
        "search_l1l2": "OFF", "multi_marker": "ON", "marker_diff": "OFFSET",
        "marker_update": "OFF", "marker_unit": "nm",
        "auto_search": "OFF", "search_kind": "PEAK",
        "analysis_kind": "SPEC WD", "auto_analysis": "OFF", "mode_fit": "OFF",
        "notch_side": "PEAK", "smsr_mode": "1",
        "active_trace": "A",
        "display_mode": "NORMAL", "mask_line": "VERT",
        "split_a": "UP", "split_b": "UP", "split_c": "LOW",
        "upper_hold": "OFF", "lower_hold": "OFF", "memory_list": "LBL",
    }


class LevelAxis(NamedTuple):
    top: float                  # value of the top line, in `unit` (dBm, or the linear unit)
    bottom: float
    divisions: int              # 8 in LOG scale, 10 in linear scale
    ref_division: int           # how many divisions below the top the REF line is
    labels: tuple[str, ...]     # one per 2 divisions, from the top
    ref_text: str
    unit: str                   # "dBm", "dBm/nm", "mW", "µW/nm" ...
    unit_w: float | None        # W per unit for a linear axis, None in LOG scale


def _digits(v: float) -> str:
    return f"{v:.2f}" if abs(v) < 10 else f"{v:.1f}" if abs(v) < 100 else f"{v:.0f}"


@dataclass
class InstrumentState:
    center_nm: float = 1550.00
    span_nm: float = 10.0
    ref_level_dbm: float = -20.0
    ref_level_w: float = 1e-5          # the same level in W; exact in linear scale
    scale_db_div: float = 10.0         # LOG scale; in linear scale 1/10 of the reference level per division
    resolution_nm: float = 0.05
    sensitivity: str = "NORM HOLD"
    average: int = 1
    sampling_points: int = 1001
    sweep_state: str = "STOP"
    trace_mode: dict[str, str] = field(
        default_factory=lambda: {"A": "WRITE", "B": "FIX", "C": "FIX"})
    trace_shown: dict[str, bool] = field(
        default_factory=lambda: {"A": True, "B": False, "C": False})
    c_relative: bool = False           # trace C holds dB (A-B, B-A, NORMALIZE, or FIX after them)
    label: str = ""                    # LBL?: shown in the top line instead of the title
    noise_mask_dbm: float | None = None   # NMSK?, None = OFF
    # Markers that are set -> (wavelength nm, level dBm). "" = moving marker, "01" ... "200" = fixed.
    markers: dict[str, tuple[float, float]] = field(default_factory=dict)
    line_markers: dict[str, float] = field(default_factory=dict)     # L1, L2 in nm; L3, L4 in dBm
    # Last analysis run from the PC (driver.AnalysisResult: kind, threshold dB, values), None = none.
    analysis: Any = None
    options: dict[str, str] = field(default_factory=_default_options)
    # Values shown on soft keys only.
    key_values: dict[str, str] = field(default_factory=lambda: {
        "sweep_interval": "MINIMUM", "segment_point": "1", "zero_span_time": "MINIMUM",
        "base_level": "0.0mW", "peak_hold": "1ms", "level_digit": "2", "mode_diff": "3.00dB",
        "spec_width_method": "ENVELOPE", "analysis1": "POWER", "analysis2": "EDFA NF", "pwr_offset": "0.00dB",
        "spec_threshold": "3.00dB", "noise_mask": "OFF", "roll_avg_a": "5", "roll_avg_b": "5",           # Table 5-3
        "curve_fit_c": "20dB", "curve_fit_pk_c": "20dB",                  # as on the keys on p. 5-84
        # PARAMETER settings of the width methods: start values printed in the manual (p. 5-49 ... 5-52)
        "env_th1": "3.00dB", "env_th2": "10.00dB", "env_k": "1.00", "thr_th": "10.00dB", "thr_k": "1.00",
        "rms_th": "20.0dB", "rms_k": "2.35", "prm_th": "20.0dB", "prm_k": "2.35", "notch_th": "3.0dB",
    })

    def update(self, values: dict[str, Any]) -> None:
        """Take over values read from the analyzer. Dictionaries are merged, except the markers:
        one that is missing has been cleared."""
        for name, value in values.items():
            current = getattr(self, name)            # AttributeError for an unknown name
            if isinstance(current, dict) and name not in ("markers", "line_markers"):
                current.update(value)
            else:
                setattr(self, name, value)

    @property
    def start_nm(self) -> float:
        return self.center_nm - self.span_nm / 2

    @property
    def stop_nm(self) -> float:
        return self.center_nm + self.span_nm / 2

    @property
    def is_linear(self) -> bool:
        return self.options["level_scale"] == "LIN"

    @property
    def top_dbm(self) -> float:
        return self.ref_level_dbm + REF_DIVISIONS_FROM_TOP * self.scale_db_div

    @property
    def bottom_dbm(self) -> float:
        return self.top_dbm - LOG_DIVISIONS * self.scale_db_div

    def level_axis(self) -> LevelAxis:
        """Everything the screen needs for the vertical axis, in LOG or linear scale."""
        per_nm = "/nm" if self.options["level_unit"] == "dBm/nm" else ""
        if not self.is_linear:
            top, div = self.top_dbm, self.scale_db_div
            labels = tuple(f"{top - 2 * i * div:.1f}" for i in range(LOG_DIVISIONS // 2 + 1))
            return LevelAxis(top, self.bottom_dbm, LOG_DIVISIONS, REF_DIVISIONS_FROM_TOP, labels,
                             f"{self.ref_level_dbm:.1f}", "dBm" + per_nm, None)
        watts = min(commands.LINEAR_MAX_W, max(commands.LINEAR_MIN_W, self.ref_level_w))
        level = commands.linear_level(watts)
        top = watts / level.unit_w
        labels = tuple(_digits(top * (1 - 2 * i / LIN_DIVISIONS)) for i in range(LIN_DIVISIONS // 2 + 1))
        return LevelAxis(top, 0.0, LIN_DIVISIONS, 0, labels, level.text, level.unit + per_nm, level.unit_w)

    # ------------------------------------------------------------------- markers
    def marker_rows(self) -> list[tuple[str, tuple[float, float], tuple[float, float] | None]]:
        """Fixed markers for the data area: name, value, difference (nm, dB or W).

        Multi-marker display: the first three, with the difference to the moving marker (OFFSET) or
        to the marker before (SPACING). Otherwise only marker 1 and 2, without it (p. 5-35, 5-36).
        """
        fixed = sorted(((n, v) for n, v in self.markers.items() if n), key=lambda item: int(item[0]))
        if self.options["multi_marker"] != "ON":
            return [(n, v, None) for n, v in fixed if int(n) <= 2]
        rows, before = [], self.markers.get("")
        for n, v in fixed[:3]:
            rows.append((n, v, (v[0] - before[0], self._level_difference(v[1], before[1])) if before else None))
            if self.options["marker_diff"] == "SPACING":
                before = v
        return rows

    def analysis_rows(self) -> list[tuple[str, str, str]]:
        """The data area while an analysis result is shown: (name, value, second column) per row."""
        if self.analysis is None:
            return []
        kind, threshold, v = self.analysis
        nm, dbm = (lambda x: f"{x:.3f}nm"), (lambda x: f"{x:.2f}dBm")
        if kind in commands.WIDTH_METHODS:
            decimals = commands.WIDTH_THRESHOLDS[kind][1].decimals
            rows = [("SPEC WD:", f"{kind}  {threshold:.{decimals}f}dB", ""),
                    ("λc  :", nm(v[0]), ""), ("Δλ  :", nm(v[1]), "")]
            if kind in ("ENVELOPE", "THRESH", "PEAK RMS"):     # the manual shows MODE for these
                rows.append(("MODE:", str(int(v[2])), ""))
            return rows
        title = ("ANALYSIS1:", kind, "")
        if kind == "POWER":
            power = self._power_text(10 ** (v[0] / 10) / 1e3) if self.is_linear else dbm(v[0])
            return [title, ("POWER:", power, f"OFFSET {self.key_values['pwr_offset']}")]
        if kind == "DFB-LD":                     # width, peak WL, peak level, mode offset, SMSR
            return [title, ("PK WL :", nm(v[1]), f"SMSR    : {v[4]:.2f}dB"),
                    ("PK LVL:", dbm(v[2]), f"MODE OFS: {nm(v[3])}"), ("SPEC WD:", nm(v[0]), "")]
        # FP-LD, LED: width, peak WL, peak level, mean WL, total power (, modes)
        rows = [title, ("MEAN WL:", nm(v[3]), f"PK WL : {nm(v[1])}"),
                ("SPEC WD:", nm(v[0]), f"PK LVL: {dbm(v[2])}"), ("TOTAL  :", dbm(v[4]), "")]
        if kind == "FP-LD":
            rows[3] = ("TOTAL  :", dbm(v[4]), f"MODE  : {int(v[5])}")
        return rows

    def _level_difference(self, a: float, b: float) -> float:
        return 10 ** (a / 10) / 1e3 - 10 ** (b / 10) / 1e3 if self.is_linear else a - b

    def marker_text(self, value: tuple[float, float]) -> str:
        per_nm = "/nm" if self.options["level_unit"] == "dBm/nm" else ""
        if self.is_linear:
            level = self._power_text(10 ** (value[1] / 10) / 1e3)
        else:
            level = f"{value[1]:.{int(self.key_values['level_digit'])}f}dBm"
        return f"{value[0]:.3f}nm  {level}{per_nm}"

    def difference_text(self, value: tuple[float, float]) -> str:
        level = (self._power_text(value[1]) if self.is_linear
                 else f"{value[1]:.{int(self.key_values['level_digit'])}f}dB")
        return f"{value[0]:.3f}nm  {level}"

    def _power_text(self, watts: float) -> str:
        unit, unit_w = next(((name, w) for name, w, _code in sorted(commands.POWER_UNITS, key=lambda u: -u[1])
                             if abs(watts) >= w), ("pW", 1e-12))
        return f"{watts / unit_w:.{int(self.key_values['level_digit'])}f}{unit}"

    def _marker_default(self, name: str) -> str:
        """Where a new marker goes when nothing is typed (manual p. 5-32 to 5-34)."""
        moving = self.markers.get("")
        if name in self.line_markers:
            return f"{self.line_markers[name]:.{3 if name in ('L1', 'L2') else 2}f}"
        quarter, height = self.span_nm / 4, self.top_dbm - self.bottom_dbm
        return {
            "": lambda: f"{moving[0] if moving else self.center_nm:.3f}",
            "L1": lambda: f"{moving[0] if moving else self.start_nm + quarter:.3f}",
            "L2": lambda: f"{moving[0] if moving else self.stop_nm - quarter:.3f}",
            "L3": lambda: f"{self.top_dbm - height / 4:.2f}",
            "L4": lambda: f"{moving[1] if moving else self.bottom_dbm + height / 4:.2f}",
        }[name]()

    @property
    def _free_marker(self) -> int:
        return next(n for n in range(1, 201) if f"{n:02d}" not in self.markers or n == 200)

    @property
    def sampling_text(self) -> str:
        return str(self.sampling_points) if self.sampling_points else "AUTO"

    def value_text(self, name: str) -> str:
        """Text for a soft-key value or option id (ids are used in ui/menus.py)."""
        measured = {
            "center": f"{self.center_nm:.2f}nm",
            "start": f"{self.start_nm:.2f}nm",
            "stop": f"{self.stop_nm:.2f}nm",
            "span": f"{self.span_nm:.1f}nm",
            "ref_level": f"{self.ref_level_dbm:.1f}dBm",
            "log_scale": f"{self.scale_db_div:.1f}dB/D",
            "resolution": f"{self.resolution_nm:.2f}nm",
            "sensitivity": self.sensitivity,
            "average": str(self.average),
            "sampling": self.sampling_text,
            "sweep_state": self.sweep_state,
            "marker": self._marker_default(""),
            **{f"line_{n}": self._marker_default(n) for n in ("L1", "L2", "L3", "L4")},
            "free_marker": str(self._free_marker),
            "first_marker": next((str(int(n)) for n in sorted(self.markers, key=lambda n: int(n or 999)) if n), ""),
        }
        if self.is_linear:
            axis = self.level_axis()
            measured["ref_level"] = f"{axis.ref_text}{axis.unit}"
        if name in measured:
            return measured[name]
        if name.startswith("trace_mode_"):
            return self.trace_mode[name[-1].upper()]
        if name.startswith("trace_shown_"):
            t = name[-1].upper()
            return f"DISPLAY {t}" if self.trace_shown[t] else f"BLANK {t}"
        if name in self.options:
            return self.options[name]
        return self.key_values[name]

    def select_option(self, name: str, value: str) -> None:
        """Change a toggle in the mirror (display only until the driver exists)."""
        if name.startswith("trace_shown_"):
            self.trace_shown[name[-1].upper()] = value.startswith("DISPLAY")
        elif name in self.options:
            self.options[name] = value
        else:
            raise KeyError(name)
