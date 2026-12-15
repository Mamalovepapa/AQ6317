"""ALL GPIB command strings and their ranges (CLAUDE.md rule 1).

Every entry comes from docs/GPIB_COMMANDS.md, which names the manual page. The test
tests/test_commands.py compares this file with that document. Codes marked VERIFY there
(SMSR*, DTNUM) are left out on purpose until they are tested on hardware.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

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

    @property
    def query(self) -> str:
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
PULSE_PEAK_HOLD = Number("PKHLD", 1, 9999, 0, "ms", label="Peak hold")
RESOLUTION_CORRECTION = Toggle("RESCOR")
WAVELENGTH_BASIS = Toggle("MESWL", ("AIR", "VAC"))

# ---------------------------------------------------------------------- marker
MARKER = Number("WMKR", 0, 2350, 3, "nm", label="Marker")
MARKER_QUERY = "MKR?"
FIXED_MARKER_QUERIES = {1: "MKR1?", 2: "MKR2?"}
SET_FIXED_MARKER = Number("MKR", 1, 200, label="Marker number")
CLEAR_FIXED_MARKER = Number("MCLR", 1, 200, label="Marker number")
MARKER_TO_CENTER, MARKER_TO_REF, CLEAR_MARKERS = "CTR=M", "REF=M", "MKCL"
LINE_MARKER_1 = Number("L1MK", 0, 2350, 3, "nm", label="Line marker 1")
LINE_MARKER_2 = Number("L2MK", 0, 2350, 3, "nm", label="Line marker 2")
LINE_MARKER_3 = Number("L3DBM", -150, 40, 2, "dBm", label="Line marker 3")
LINE_MARKER_4 = Number("L4DBM", -150, 40, 2, "dBm", label="Line marker 4")
LINE_LEVEL_QUERIES = {3: "L3MK?", 4: "L4MK?"}
LINE_MARKERS_TO_SPAN, CLEAR_LINE_MARKERS = "SP=LM", "LMKCL"
SEARCH_BETWEEN_MARKERS = Toggle("SRLMK")
MULTI_MARKER = Toggle("MLTMKR")
MARKER_DIFFERENCE = Toggle("MKROS", ("OFFSET", "SPACING"))
MARKER_DIGITS = Number("FIG", 0, 2, label="Level digits")                # 0 = 1 digit
MARKER_AUTO_UPDATE = Toggle("MKRUP")

# ----------------------------------------------------------------- peak search
PEAK_SEARCH, BOTTOM_SEARCH = "PKSR", "BTSR"
NEXT_SEARCH, NEXT_RIGHT, NEXT_LEFT = "NSR", "NSRR", "MSRL"               # MSRL: as printed
AUTO_SEARCH = Toggle("ATSR")
MODE_DIFFERENCE = Number("MODIF", 0.01, 50, 2, "dB", label="Mode difference")

# -------------------------------------------------------------------- analysis
SPECTRAL_WIDTH = Number("SW", 0, 4, label="Spectral width method")
WIDTH_METHODS = ("ENVELOPE", "THRESH", "RMS", "PEAK RMS", "NOTCH")       # SW0 ... SW4
WIDTH_ENVELOPE = Number("SWENV", 0.01, 50, 2, "dB")
WIDTH_THRESHOLD = Number("SWTHR", 0.01, 50, 2, "dB")
WIDTH_RMS = Number("SWRMS", 0.01, 50, 2, "dB")
WIDTH_PEAK_RMS = Number("SWPRM", 0.01, 50, 2, "dB")
ENVELOPE_TH1 = Number("ENVT1", 0.01, 50, 2, "dB")
ENVELOPE_TH2 = Number("ENVT2", 0.01, 50, 2, "dB")
ENVELOPE_K = Number("ENVK", 1, 10, 2)
THRESHOLD_TH = Number("THRTH", 0.01, 50, 2, "dB")
THRESHOLD_K = Number("THRK", 1, 10, 2)
MODE_FIT = Toggle("MODFT")
RMS_TH = Number("RMSTH", 0.01, 50, 1, "dB")
RMS_K = Number("RMSK", 1, 10, 2)
PEAK_RMS_TH = Number("PRMTH", 0.01, 50, 1, "dB")
PEAK_RMS_K = Number("PRMK", 1, 10, 2)
NOTCH_TH = Number("NCHTH", 0.01, 50, 1, "dB")
NOTCH_SIDE = Toggle("NCHMOD", ("PEAK", "BOTTOM"))
SMSR_MASK = Number("SSMSK", 0, 99.99, 2, "nm")
POWER, FP_LD, DFB_LD, LED = "PWR", "FPAN", "DFBAN", "LEDAN"
POWER_OFFSET = Number("POFS", -10, 10, 2, "dB")
AUTO_ANALYSIS = Toggle("ATANA")
ANALYSIS_QUERY = "ANA?"

# ----------------------------------------------------------------------- trace
TRACE_WRITE = {t: f"WRT{t}" for t in TRACES}
TRACE_FIX = {t: f"FIX{t}" for t in TRACES}
TRACE_HOLD = {"A": "MAXA", "B": "MINB"}
ROLLING_AVERAGE = {t: Number(f"RAV{t}", 2, 100, label="Rolling average") for t in "AB"}
TRACE_MODE_QUERY = {t: f"TR{t}?" for t in TRACES}
TRACE_DISPLAY = {t: f"DSP{t}" for t in TRACES}
TRACE_BLANK = {t: f"BLK{t}" for t in TRACES}
TRACE_DISPLAY_QUERY = {t: f"DSP{t}?" for t in TRACES}
ACTIVE_TRACE = Number("ACTV", 0, 2, label="Active trace")                # 0 A, 1 B, 2 C
CALCULATE_C = {"A-B": "A-BC", "B-A": "B-AC", "A-B(LIN)": "A-BCL", "B-A(LIN)": "B-ACL",
               "A+B(LIN)": "A+BCL"}
NORMALIZE_C = "NORMC"
CURVE_FIT_C = Number("CVFTC", 0, 99, 0, "dB")
CURVE_FIT_PEAK_C = Number("CVPKC", 0, 99, 0, "dB")
COPY_TRACE = {(src, dst): f"{dst}={src}" for src in TRACES for dst in TRACES if src != dst}

# ------------------------------------------------------------- display, memory
DISPLAY_MODE = Choice("DISP?", {"NORMAL": "NORMD", "SPLIT": "SPLIT"}, {0: "NORMAL", 1: "SPLIT", 2: "3D"})
SPLIT_POSITION = {t: Toggle(f"ULTR{t}", ("LOW", "UP")) for t in TRACES}
UPPER_HOLD, LOWER_HOLD = Toggle("UHLD"), Toggle("LHLD")
CLEAR_LABEL, CLEAR_GRAPH = "LBLCL", "CLR"
NOISE_MASK = Number("NMSK", -100, 0, 0, "dBm", extra=(-999.0,), label="Noise mask")
MASK_LINE = Toggle("MSKL", ("VERT", "HRZN"))
SAVE_TRACE = {t: Number(f"SAVE{t}", 0, 31, label="Memory") for t in TRACES}
RECALL_TRACE = {t: Number(f"RCL{t}", 0, 31, label="Memory") for t in TRACES}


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

    skip = {"SWEEP_STATES", "LINEAR_UNITS"}
    found = []
    for name, value in globals().items():
        if name.isupper() and name not in skip and isinstance(value, (str, dict, Number, Toggle, Choice)):
            found.extend(flatten(value))
    return found
