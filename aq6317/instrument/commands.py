"""ALL GPIB command strings and their ranges (CLAUDE.md rule 1).

Every entry comes from docs/GPIB_COMMANDS.md, which names the manual page. The test
tests/test_commands.py compares this file with that document. Codes marked VERIFY there
(SMSR*, DTNUM) are left out on purpose until they are tested on hardware.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import NamedTuple

MAX_WRITE = 400          # our limit per write; the analyzer ignores everything after 512 bytes


class RangeError(ValueError):
    """The value is not allowed, so nothing was sent."""


@dataclass(frozen=True)
class Number:
    """`CODE<value>` sets, `CODE?` reads back."""
    code: str
    low: float
    high: float
    decimals: int = 0
    unit: str = ""
    extra: tuple[float, ...] = ()        # allowed values outside low..high (0 = AUTO, -999 = OFF)
    steps: tuple[float, ...] = ()        # only these values are allowed
    label: str = ""
    has_query: bool = True               # False where GPIB_COMMANDS.md lists no `CODE?`

    @property
    def query(self) -> str:
        if not self.has_query:
            raise ValueError(f"{self.code} has no query form in the manual")
        return f"{self.code}?"

    def check(self, value: float) -> float:
        """Round to the analyzer's step and check the range."""
        name = self.label or self.code
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise RangeError(f"{name}: {value!r} is not a number") from None
        if not math.isfinite(v):
            raise RangeError(f"{name}: {value!r} is not a number")
        v = round(v, self.decimals) + 0.0             # + 0.0 turns -0.0 into 0.0
        if self.steps:
            for s in self.steps:
                if math.isclose(v, s, abs_tol=1e-9):
                    return s
            raise RangeError(f"{name}: {v:g} {self.unit} is not one of "
                             + ", ".join(f"{s:g}" for s in self.steps))
        if not (self.low <= v <= self.high or v in self.extra):
            raise RangeError(f"{name}: {v:.{self.decimals}f} {self.unit} is outside "
                             f"{self.low:g} to {self.high:g} {self.unit}".replace("  ", " "))
        return v

    def set(self, value: float) -> str:
        return f"{self.code}{self.check(value):.{self.decimals}f}"


@dataclass(frozen=True)
class Toggle:
    """`CODE0` / `CODE1`. `names` = meaning of 0 and 1."""
    code: str
    names: tuple[str, str] = ("OFF", "ON")

    @property
    def query(self) -> str:
        return f"{self.code}?"

    def set(self, name: str) -> str:
        if name not in self.names:
            raise RangeError(f"{self.code}: {name!r} is not one of {', '.join(self.names)}")
        return f"{self.code}{self.names.index(name)}"


@dataclass(frozen=True)
class Choice:
    """One code per state, one query whose reply is a number."""
    query: str
    codes: dict[str, str]                # state -> code
    replies: dict[int, str]              # reply -> state

    def set(self, name: str) -> str:
        if name not in self.codes:
            raise RangeError(f"{self.query[:-1]}: {name!r} is not one of {', '.join(self.codes)}")
        return self.codes[name]


# ------------------------------------------------------- connect, status, data
IDENTIFY = "*IDN?"
HEADER_OFF, HEADER_ON = "HD0", "HD1"
STRING_DELIMITER_COMMA = "SD0"
BLOCK_DELIMITER_CRLF = "BD0"
SRQ_ON, SRQ_OFF = "SRQ1", "SRQ0"
WARNING_QUERY = "WARN?"
# What the number means, in our own short words (Table 5-4, p. 5-209 to 5-211). Only what can happen
# with the functions of this program; other numbers are shown without a text.
WARNINGS = {
    1: "resolution does not suit the span and the number of samples: a peak can be missed",
    2: "more than 5 dB/div in RANGE HOLD or pulse mode: top and bottom of the screen are not correct",
    3: "peak outside the reference level range: the nearest value was set",
    4: "marker outside the setting range: the nearest value was set",
    5: "AUTO ANALYSIS was switched off",
    6: "AUTO SEARCH was switched off",
    7: "traces A and B were measured with different resolutions",
    8: "HOLD was ended: a trace changed its side of the split screen",
    9: "HOLD was ended: a FIX trace changed its mode",
    100: "not possible during an AUTO sweep",
    101: "traces A, B and C are all FIX: no trace can take a sweep",
    102: "sweep stopped: traces A, B and C are all FIX",
    103: "the active trace has no data",
    104: "traces A and B do not match: they cannot be subtracted",
    107: "memory number not valid, or the memory is empty",
    108: "line markers 1 and 2 are both outside the measured range",
    109: "AUTO sweep found no suitable signal",
    142: "wavelength calibration failed: too little light or too large a deviation",
    200: "fan stopped. HARDWARE FAULT: switch the analyzer off",
    201: "monochromator grating. HARDWARE FAULT: the data is not reliable",
    202: "monochromator. HARDWARE FAULT: the data is not reliable",
    203: "amplifier auto offset. HARDWARE FAULT: the levels are not reliable",
    204: "measuring sequence. HARDWARE FAULT: the sweep was stopped",
}


def warning_text(reply: str) -> str:
    """`WARN?` reply -> "107 (memory number not valid ...)"."""
    m = re.search(r"\d+", reply)
    if m is None:
        return reply.strip()
    meaning = WARNINGS.get(int(m.group()))
    return f"{int(m.group())} ({meaning})" if meaning else str(int(m.group()))

STB_DT_RDY, STB_DONE, STB_WARN, STB_CMDERR, STB_BUFOVR, STB_RQS = 1, 2, 4, 8, 32, 64

TRACES = ("A", "B", "C")
LEVEL_DATA = {t: f"LDAT{t}" for t in TRACES}
WAVELENGTH_DATA = {t: f"WDAT{t}" for t in TRACES}

# ----------------------------------------------------------------------- sweep
SWEEP_CODES = {"AUTO": "AUTO", "REPEAT": "RPT", "SINGLE": "SGL", "STOP": "STP"}
SWEEP_QUERY = "SWEEP?"
SWEEP_STATES = {0: "STOP", 1: "SINGLE", 2: "REPEAT", 3: "AUTO", 4: "SEGMENT MEASURE",
                11: "WL CAL", 12: "OPTICAL ALIGNMENT"}
SWEEP_BETWEEN_MARKERS = Toggle("SWPM")
SWEEP_INTERVAL = Number("SWPI", 0, 99999, 0, "s", label="Sweep interval")

# --------------------------------------------------------------- center / span
CENTER = Number("CTRWL", 600, 1750, 2, "nm", label="Center")
START = Number("STAWL", 0, 1750, 2, "nm", label="Start")
STOP = Number("STPWL", 600, 2350, 2, "nm", label="Stop")
SPAN = Number("SPAN", 0.5, 1200, 1, "nm", extra=(0.0,), label="Span")


def check_edges(start: float, stop: float) -> tuple[float, float]:
    """Start keeps stop and the other way round (p. 5-9), so together they must give a legal
    center and span. Returns (center, span)."""
    start, stop = START.check(start), STOP.check(stop)
    if start >= stop:
        raise RangeError(f"Start {start:.2f} nm must be below stop {stop:.2f} nm")
    return CENTER.check((start + stop) / 2), SPAN.check(stop - start)


ZERO_SPAN_TIME = Number("ZSWPT", 0, 50, 0, "s", label="0 nm sweep time")
AUTO_CENTER = Toggle("ATCTR")
X_UNIT = Toggle("XUNT", ("nm", "THz"))
PEAK_TO_CENTER, WIDTH_TO_SPAN = "CTR=P", "SPN=W"

# ----------------------------------------------------------------------- level
REF_LEVEL = Number("REFL", -90, 20, 1, "dBm", label="Reference level")
LOG_SCALE = Number("LSCL", 0.1, 10, 1, "dB/D", label="Log scale")     # LSCL? -> 0 in linear scale
LINEAR_SCALE = "LSCLLIN"
PEAK_TO_REF = "REF=P"
AUTO_REF = Toggle("ATREF")
LEVEL_UNIT = Toggle("LSUNT", ("dBm", "dBm/nm"))
LINEAR_UNITS = {"PW": 1e-12, "NW": 1e-9, "UW": 1e-6, "MW": 1e-3}      # REFL? in linear scale
POWER_UNITS = (("mW", 1e-3, "REFLM"), ("µW", 1e-6, "REFLU"), ("nW", 1e-9, "REFLN"), ("pW", 1e-12, "REFLP"))
LINEAR_MIN_W, LINEAR_MAX_W = 1e-12, 0.1                               # 1.00 pW to 100 mW (p. 5-22)


class LinearLevel(NamedTuple):
    """A reference level in linear scale, written the way the analyzer takes it."""
    code: str            # e.g. "REFLU5.00"
    unit: str            # "µW"
    unit_w: float        # 1e-6
    mantissa: float      # 5.0
    text: str            # "5.00"
    watts: float         # 5e-06, after rounding to the analyzer's step


def _mantissa_text(m: float, milliwatt: bool) -> str:
    """1.00-9.99 step 0.01, 10.0-99.9 step 0.1, 100-999 step 1 (mW: up to 100.0)."""
    if m < 9.995:
        return f"{m:.2f}"
    if m < 99.95 or milliwatt:
        return f"{m:.1f}"
    return f"{m:.0f}"


def linear_level(watts: float) -> LinearLevel:
    """Choose unit and digits for REFLP / REFLN / REFLU / REFLM (Table 9-2, p. 9-7)."""
    try:
        w = float(watts)
    except (TypeError, ValueError):
        raise RangeError(f"Reference level: {watts!r} is not a number") from None
    if not math.isfinite(w) or not (LINEAR_MIN_W * 0.995 <= w <= LINEAR_MAX_W * 1.0005):
        raise RangeError("Reference level: outside 1.00 pW to 100 mW")
    for name, unit_w, code in POWER_UNITS:
        if w >= unit_w * 0.9995 or code == "REFLP":
            text = _mantissa_text(w / unit_w, code == "REFLM")
            if name != "mW" and float(text) >= 1000:         # rounded up to the next unit
                continue
            m = float(text)
            if name == "mW" and m > 100:
                raise RangeError("Reference level: outside 1.00 pW to 100 mW")
            return LinearLevel(f"{code}{text}", name, unit_w, m, text, m * unit_w)
    raise RangeError("Reference level: outside 1.00 pW to 100 mW")


def parse_linear_level(reply: str) -> float:
    """`UW5.00` -> 5e-06 W (REFL? in linear scale)."""
    reply = reply.strip()
    unit = LINEAR_UNITS.get(reply[:2].upper())
    if unit is None:
        raise ValueError(f"not a linear level: {reply[:40]!r}")
    return float(reply[2:]) * unit

# ----------------------------------------------------------------------- setup
RESOLUTION = Number("RESLN", 0.01, 2.0, 2, "nm", label="Resolution",
                    steps=(0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0))
SENSITIVITY = Choice(
    "SENS?",
    {"NORM HOLD": "SNHD", "NORM AUTO": "SNAT", "MID": "SMID",
     "HIGH1": "SHI1", "HIGH2": "SHI2", "HIGH3": "SHI3"},
    {1: "HIGH1", 2: "HIGH2", 3: "HIGH3", 4: "NORM HOLD", 5: "NORM AUTO", 6: "MID"})
AVERAGE = Number("AVG", 1, 1000, label="Average")
SAMPLING = Number("SMPL", 11, 20001, extra=(0,), label="Sampling points")   # 0 = AUTO
LIGHT_MODE = Choice("CWPLS?", {"CW": "CLMES", "PLS": "PLMES"}, {1: "CW", 0: "PLS"})
PULSE_LPF, PULSE_EXT_TRIGGER = "LPF", "EXTRG"
PULSE_MODE_QUERY = "PLMOD?"          # 0 LPF, 1 EXT TRG, 2 + hold time = PEAK HOLD (reply not clear)
PULSE_REPLIES = {0: "LPF", 1: "EXT TRG"}
RESOLUTION_CORRECTION = Toggle("RESCOR")
WAVELENGTH_BASIS = Toggle("MESWL", ("AIR", "VAC"))

# ---------------------------------------------------------------------- marker
MARKER = Number("WMKR", 0, 2350, 3, "nm", label="Marker", has_query=False)
MARKER_QUERY = "MKR?"
FIXED_MARKER_QUERIES = {1: "MKR1?", 2: "MKR2?"}
SET_FIXED_MARKER = Number("MKR", 1, 200, label="Marker number", has_query=False)
CLEAR_FIXED_MARKER = Number("MCLR", 1, 200, label="Marker number", has_query=False)
MARKER_TO_CENTER, MARKER_TO_REF, CLEAR_MARKERS = "CTR=M", "REF=M", "MKCL"
LINE_MARKER_1 = Number("L1MK", 0, 2350, 3, "nm", label="Line marker 1")
LINE_MARKER_2 = Number("L2MK", 0, 2350, 3, "nm", label="Line marker 2")
LINE_MARKER_3 = Number("L3DBM", -150, 40, 2, "dBm", label="Line marker 3", has_query=False)
LINE_MARKER_4 = Number("L4DBM", -150, 40, 2, "dBm", label="Line marker 4", has_query=False)
LINE_LEVEL_QUERIES = {3: "L3MK?", 4: "L4MK?"}
LINE_MARKERS = {1: LINE_MARKER_1, 2: LINE_MARKER_2, 3: LINE_MARKER_3, 4: LINE_MARKER_4}
LINE_MARKERS_TO_SPAN, CLEAR_LINE_MARKERS = "SP=LM", "LMKCL"
SEARCH_BETWEEN_MARKERS = Toggle("SRLMK")
MULTI_MARKER = Toggle("MLTMKR")
MARKER_DIFFERENCE = Toggle("MKROS", ("OFFSET", "SPACING"))
MARKER_DIGITS = Number("FIG", 0, 2, label="Level digits")                # 0 = 1 digit
MARKER_AUTO_UPDATE = Toggle("MKRUP")
MARKER_UNIT = Toggle("MKUNT", ("nm", "THz"))
LEVEL_DECIMALS = {2: "LDTDIG2", 3: "LDTDIG3"}                            # decimals of level and marker data


def fixed_marker_query(number: int) -> str:
    """`MKR?***`: wavelength and level of fixed marker 1 to 200."""
    return f"{MARKER_QUERY}{int(SET_FIXED_MARKER.check(number))}"


# ----------------------------------------------------------------- peak search
PEAK_SEARCH, BOTTOM_SEARCH = "PKSR", "BTSR"
SEARCH_KIND_QUERY = "PKSR?"
SEARCH_KINDS = {1: "PEAK", 0: "BOTTOM"}
NEXT_SEARCH, NEXT_RIGHT, NEXT_LEFT = "NSR", "NSRR", "MSRL"               # MSRL: as printed
AUTO_SEARCH = Toggle("ATSR")
MODE_DIFFERENCE = Number("MODIF", 0.01, 50, 2, "dB", label="Mode difference")

# -------------------------------------------------------------------- analysis
SPECTRAL_WIDTH = Number("SW", 0, 4, label="Spectral width method")
WIDTH_METHODS = ("ENVELOPE", "THRESH", "RMS", "PEAK RMS", "NOTCH")       # SW0 ... SW4
WIDTH_ENVELOPE = Number("SWENV", 0.01, 50, 2, "dB", has_query=False)
WIDTH_THRESHOLD = Number("SWTHR", 0.01, 50, 2, "dB", has_query=False)
WIDTH_RMS = Number("SWRMS", 0.01, 50, 2, "dB", has_query=False)
WIDTH_PEAK_RMS = Number("SWPRM", 0.01, 50, 2, "dB", has_query=False)
ENVELOPE_TH1 = Number("ENVT1", 0.01, 50, 2, "dB", label="ENV TH1")
ENVELOPE_TH2 = Number("ENVT2", 0.01, 50, 2, "dB", label="ENV TH2")
ENVELOPE_K = Number("ENVK", 1, 10, 2, label="ENV K")
THRESHOLD_TH = Number("THRTH", 0.01, 50, 2, "dB", label="THRESH TH")
THRESHOLD_K = Number("THRK", 1, 10, 2, label="THRESH K")
MODE_FIT = Toggle("MODFT")                                               # 1 = edges on the mode peaks
RMS_TH = Number("RMSTH", 0.01, 50, 1, "dB", label="RMS TH")
RMS_K = Number("RMSK", 1, 10, 2, label="RMS K")
PEAK_RMS_TH = Number("PRMTH", 0.01, 50, 1, "dB", label="PK RMS TH")
PEAK_RMS_K = Number("PRMK", 1, 10, 2, label="PK RMS K")
NOTCH_TH = Number("NCHTH", 0.01, 50, 1, "dB", label="NOTCH TH")
NOTCH_SIDE = Toggle("NCHMOD", ("PEAK", "BOTTOM"))
# SPEC THR is the TH (envelope: TH1) of the selected method (p. 5-48): method -> (code that sets it
# and measures, the setting it changes). NOTCH has no such code: NCHTH, then SW4.
WIDTH_THRESHOLDS = {"ENVELOPE": (WIDTH_ENVELOPE, ENVELOPE_TH1), "THRESH": (WIDTH_THRESHOLD, THRESHOLD_TH),
                    "RMS": (WIDTH_RMS, RMS_TH), "PEAK RMS": (WIDTH_PEAK_RMS, PEAK_RMS_TH),
                    "NOTCH": (None, NOTCH_TH)}
# The settings of each method's PARAMETER menu (p. 5-49 ... 5-52).
WIDTH_PARAMETERS = {"ENVELOPE": (ENVELOPE_TH1, ENVELOPE_TH2, ENVELOPE_K),
                    "THRESH": (THRESHOLD_TH, THRESHOLD_K, MODE_FIT), "RMS": (RMS_TH, RMS_K),
                    "PEAK RMS": (PEAK_RMS_TH, PEAK_RMS_K), "NOTCH": (NOTCH_TH, NOTCH_SIDE)}
SMSR_MASK = Number("SSMSK", 0, 99.99, 2, "nm")
POWER, FP_LD, DFB_LD, LED = "PWR", "FPAN", "DFBAN", "LEDAN"
# ANALYSIS1 choices of Phase 1: SMSR is left out (VERIFY), PMD is not in Phase 1.
ANALYSIS1 = {"POWER": POWER, "FP-LD": FP_LD, "DFB-LD": DFB_LD, "LED": LED}
POWER_OFFSET = Number("POFS", -10, 10, 2, "dB", label="PWR OFSET")
AUTO_ANALYSIS = Toggle("ATANA")
ANALYSIS_QUERY = "ANA?"

# ----------------------------------------------------------------------- trace
TRACE_WRITE = {t: f"WRT{t}" for t in TRACES}
TRACE_FIX = {t: f"FIX{t}" for t in TRACES}
TRACE_HOLD = {"A": "MAXA", "B": "MINB"}
ROLLING_AVERAGE = {t: Number(f"RAV{t}", 2, 100, label=f"ROLL AVG {t}", has_query=False) for t in "AB"}  # TR?
TRACE_MODE_QUERY = {t: f"TR{t}?" for t in TRACES}
TRACE_DISPLAY = {t: f"DSP{t}" for t in TRACES}
TRACE_BLANK = {t: f"BLK{t}" for t in TRACES}
TRACE_DISPLAY_QUERY = {t: f"DSP{t}?" for t in TRACES}
ACTIVE_TRACE = Number("ACTV", 0, 2, label="Active trace")                # 0 A, 1 B, 2 C
CALCULATE_C = {"A-B": "A-BC", "B-A": "B-AC", "A-B(LIN)": "A-BCL", "B-A(LIN)": "B-ACL",
               "A+B(LIN)": "A+BCL"}
NORMALIZE_C = "NORMC"
CURVE_FIT_C = Number("CVFTC", 0, 99, 0, "dB", label="CURVE FIT C", has_query=False)          # TRC? gives it
CURVE_FIT_PEAK_C = Number("CVPKC", 0, 99, 0, "dB", label="CURVE FIT PK C", has_query=False)
COPY_TRACE = {(src, dst): f"{dst}={src}" for src in TRACES for dst in TRACES if src != dst}
# TRA? / TRB? / TRC? reply after each trace code (p. 9-23, 9-24); ROLL AVG and CURVE FIT add their number.
TRACE_MODE_REPLY = {
    **{code: 0 for code in TRACE_WRITE.values()}, **{code: 1 for code in TRACE_FIX.values()},
    **{code: 2 for code in TRACE_HOLD.values()},
    **{code: 2 + i for i, code in enumerate(CALCULATE_C.values())}, NORMALIZE_C: 7,
}
TRACE_NUMBER_BASE = {ROLLING_AVERAGE["A"].code: 3, ROLLING_AVERAGE["B"].code: 3,
                     CURVE_FIT_C.code: 10, CURVE_FIT_PEAK_C.code: 110}
RELATIVE_C = ("A-B", "B-A", "NORM")      # trace C in dB, not dBm: drawn against the sub-scale


def trace_codes(trace: str) -> list[str]:
    """The codes without a value that set the mode of one trace."""
    codes = [TRACE_WRITE[trace], TRACE_FIX[trace]]
    if trace in TRACE_HOLD:
        codes.append(TRACE_HOLD[trace])
    if trace == "C":
        codes += [*CALCULATE_C.values(), NORMALIZE_C]
    return codes


def trace_numbers(trace: str) -> list[Number]:
    """ROLL AVG (A, B) and CURVE FIT (C): a trace mode with a number."""
    return [ROLLING_AVERAGE[trace]] if trace in ROLLING_AVERAGE else [CURVE_FIT_C, CURVE_FIT_PEAK_C]

# ------------------------------------------------------------- display, memory
DISPLAY_MODE = Choice("DISP?", {"NORMAL": "NORMD", "SPLIT": "SPLIT"}, {0: "NORMAL", 1: "SPLIT", 2: "3D"})
SPLIT_POSITION = {t: Toggle(f"ULTR{t}", ("LOW", "UP")) for t in TRACES}
UPPER_HOLD, LOWER_HOLD = Toggle("UHLD"), Toggle("LHLD")
CLEAR_LABEL, CLEAR_GRAPH = "LBLCL", "CLR"
LABEL_QUERY = "LBL?"                     # reply: the label text (p. 9-27)
LABEL_MAX = 50
_LABEL = "LBL"                             # LBL'text' (p. 9-27): built by label_code()
LABEL_PATTERN = re.compile(rf"{_LABEL}'([^']*)'")      # for the simulator: one LBL'text' code
NOISE_MASK = Number("NMSK", -100, 0, 0, "dBm", extra=(-999.0,), label="Noise mask")
MASK_LINE = Toggle("MSKL", ("VERT", "HRZN"))
SAVE_TRACE = {t: Number(f"SAVE{t}", 0, 31, label="Memory", has_query=False) for t in TRACES}
RECALL_TRACE = {t: Number(f"RCL{t}", 0, 31, label="Memory", has_query=False) for t in TRACES}

# Codes that run something and have no value: the driver's execute() accepts only these.
ACTIONS = frozenset({
    PEAK_TO_CENTER, WIDTH_TO_SPAN, PEAK_TO_REF, LINEAR_SCALE, PULSE_LPF, PULSE_EXT_TRIGGER,
    MARKER_TO_CENTER, MARKER_TO_REF, LINE_MARKERS_TO_SPAN,
    PEAK_SEARCH, BOTTOM_SEARCH, NEXT_SEARCH, NEXT_RIGHT, NEXT_LEFT,
})


def label_code(text: str) -> str:
    """`LBL'text'` (p. 9-27): at most 50 printable characters. A quote or a comma would end
    the text or the command early, so they are refused (the screen editor has neither)."""
    bad = sorted({ch for ch in text if not " " <= ch <= "~" or ch in "',"})
    if bad:
        raise RangeError("Label: these characters are not allowed: " + " ".join(repr(ch) for ch in bad))
    if not text.strip():
        raise RangeError("Label: empty (use LABEL CLEAR)")
    if len(text) > LABEL_MAX:
        raise RangeError(f"Label: {len(text)} characters, at most {LABEL_MAX}")
    return f"{_LABEL}'{text}'"


def trace_mode_name(trace: str, reply: int) -> str:
    """Text for a TRA? / TRB? / TRC? reply (at most 8 characters, for the screen)."""
    if reply in (0, 1):
        return ("WRITE", "FIX")[reply]
    if trace in ("A", "B"):
        if reply == 2:
            return "MAX HOLD" if trace == "A" else "MIN HOLD"
        return "ROLL AVG"
    if 2 <= reply <= 6:
        return list(CALCULATE_C)[reply - 2]
    if reply == 7:
        return "NORM"
    return "CRV FIT" if reply < 110 else "CRV PK"


def batches(codes: list[str]) -> list[str]:
    """Join codes with commas into writes that are never longer than MAX_WRITE."""
    out: list[str] = []
    for code in codes:
        if len(code) > MAX_WRITE:
            raise ValueError(f"command longer than {MAX_WRITE} bytes")
        if out and len(out[-1]) + 1 + len(code) <= MAX_WRITE:
            out[-1] += f",{code}"
        else:
            out.append(code)
    return out


def definitions() -> list[object]:
    """Every command in this module: plain code strings, Number, Toggle, Choice."""
    def flatten(v):
        if isinstance(v, dict):
            for item in v.values():
                yield from flatten(item)
        else:
            yield v

    skip = {"SWEEP_STATES", "WARNINGS", "LINEAR_UNITS", "POWER_UNITS", "PULSE_REPLIES", "SEARCH_KINDS", "ACTIONS",
            "WIDTH_THRESHOLDS", "WIDTH_PARAMETERS", "TRACE_MODE_REPLY", "TRACE_NUMBER_BASE", "LINEAR_MIN_W", "LINEAR_MAX_W",
            "STB_DT_RDY", "STB_DONE", "STB_WARN", "STB_CMDERR", "STB_BUFOVR", "STB_RQS"}
    found = []
    for name, value in globals().items():
        if (name.isupper() and not name.startswith("_") and name not in skip
                and isinstance(value, (str, dict, Number, Toggle, Choice))):
            found.extend(flatten(value))
    return found
