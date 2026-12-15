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
# Divisions between the top line and the REF line. 0 = REF is the top line (requested for
# step 2b). The real AQ6317B draws REF 2 divisions below the top in LOG scale (p. 5-21).
REF_DIVISIONS_FROM_TOP = 0


def _default_options() -> dict[str, str]:
    """Two/three-state soft keys: option id -> the state that is on now."""
    return {
        "sweep_mkr": "OFF", "auto_center": "OFF", "x_unit": "nm",
        "auto_ref": "OFF", "level_unit": "dBm", "level_scale": "LOG",
        "sampling_mode": "MANU", "light_mode": "CW", "pulse_mode": "LPF",
        "resolution_correct": "OFF", "tls_sync": "OFF", "meas_wl": "AIR",
        "search_l1l2": "OFF", "multi_marker": "OFF", "marker_diff": "OFFSET",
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
    # Marker name -> (wavelength nm, level dBm) or None when not set.
    markers: dict[str, tuple[float, float] | None] = field(
        default_factory=lambda: {"": None, "01": None, "02": None, "03": None})
    options: dict[str, str] = field(default_factory=_default_options)
    # Values shown on soft keys only.
    key_values: dict[str, str] = field(default_factory=lambda: {
        "sweep_interval": "MINIMUM", "segment_point": "1", "zero_span_time": "MINIMUM",
        "base_level": "0.0mW", "peak_hold": "1ms", "level_digit": "2", "mode_diff": "3.00dB",
        "spec_width_method": "ENVELOPE", "analysis1": "SMSR", "analysis2": "EDFA NF",
        "spec_threshold": "3.0dB", "noise_mask": "OFF", "roll_avg_a": "100", "roll_avg_b": "100",
    })

    def update(self, values: dict[str, Any]) -> None:
        """Take over values read from the analyzer. Dictionaries are merged."""
        for name, value in values.items():
            current = getattr(self, name)            # AttributeError for an unknown name
            if isinstance(current, dict):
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
