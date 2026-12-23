"""Fake AQ6317B for demo mode and tests.

Honest by design (CLAUDE.md rule 9): it knows only codes from commands.py, replies in the
format of the manual (Table 9-4) and copies the traps of the real unit:
- wrong codes get no reply; only the CMDERR status bit shows them;
- status bits exist only after SRQ1; a serial poll AND the start of a sweep clear them (p. 9-60),
  so in REPEAT the "sweep done" bit is gone again at once;
- codes sent during a sweep act immediately;
- input after 512 bytes is lost (BUFOVR).
- codes for a function that is switched off (REFL in linear scale, REFLP.. in LOG scale) are
  ignored and set the WARN bit (manual p. 9-61 (1)).
- a marker that is not set gets no reply here (CMDERR): the manual does not say what the real
  unit answers, so the driver must never ask.
- spectral width and notch width follow the algorithms of manual 5.4 (p. 5-179 ... 5-184);
  POWER follows p. 5-44, 5-45; FP-LD, DFB-LD and LED use the default parameters of their
  windows (p. 5-59). When there is nothing to analyze the WARN bit is set and there is no result.
- AUTO ANALYSIS repeats the last analysis after each sweep; it and AUTO SEARCH switch each
  other off (p. 5-48).
- traces (p. 5-73 ... 5-84): MAX / MIN HOLD, ROLL AVG (on the dB values, p. 5-75), CALCULATE C
  (LOG in dB, LIN in mW) from A and B as they are, NORMALIZE C, CURVE FIT C (least-squares
  quadratic of dB over optical frequency, p. 5-164; the limit is taken below the highest point),
  copies (the target becomes FIX). FIX of all three traces stops the sweep and sets WARN (p. 5-74).
  NORMALIZE and CURVE FIT act at once and after each sweep.
- display (p. 5-85 ... 5-88): NORMAL / SPLIT, the side of each trace, UPPER / LOWER HOLD (the traces
  of that side become FIX; when the hold ends they get their mode back - VERIFY), label, noise mask
  and mask line are kept and read back. A new side for a trace ends the holds with WARNING; SPLIT
  and NORMAL end them too. A hold in NORMAL display is ignored with WARNING (VERIFY). The noise mask
  is a screen function: LDATA stays unmasked here (VERIFY); the PC masks the drawing.
- memory (p. 5-94 ... 5-99): 32 memories, empty at the start. SAVEx keeps what trace x holds now;
  RCLx puts it into trace x, which becomes FIX (VERIFY). An empty memory gives WARN (error 107).
  CALCULATE C follows a recalled A or B (p. 5-82).
Not simulated yet: SMSR, LMEM / WMEM (memory data output). Those codes set CMDERR here.
"""

from __future__ import annotations

import re
import time
from typing import Callable

import numpy as np

from aq6317.instrument import commands as c

SPECTRA = ("FBG", "FBG transmission", "DFB laser", "Broadband", "Notch filter", "FP laser")
SWEEP_SECONDS = 1.2                  # with AVG1; more averages take longer, up to 10 s
BUFFER = 512
NO_DATA = -210.0                     # dBm: no data (after GRAPH CLEAR, outside the sweep); the lowest level
C_NM_THZ = 299792.458                # nm * THz: optical frequency = C_NM_THZ / wavelength
FLOOR = {"NORM HOLD": -65.0, "NORM AUTO": -67.0, "MID": -72.0,
         "HIGH1": -77.0, "HIGH2": -82.0, "HIGH3": -87.0}       # dBm, demo values

_STORED = (                          # settings that only need to be kept and read back
    c.CENTER, c.SPAN, c.ZERO_SPAN_TIME, c.AUTO_CENTER, c.AUTO_REF,
    c.LEVEL_UNIT, c.RESOLUTION, c.AVERAGE, c.SAMPLING, c.RESOLUTION_CORRECTION,
    c.WAVELENGTH_BASIS, c.SWEEP_INTERVAL, c.ACTIVE_TRACE, c.X_UNIT,
    c.SWEEP_BETWEEN_MARKERS, c.SEARCH_BETWEEN_MARKERS, c.MULTI_MARKER, c.MARKER_DIFFERENCE,
    c.MARKER_DIGITS, c.MARKER_AUTO_UPDATE, c.MARKER_UNIT, c.AUTO_SEARCH, c.MODE_DIFFERENCE,
    c.AUTO_ANALYSIS, c.POWER_OFFSET, c.NOISE_MASK, c.MASK_LINE,
    *(d for group in c.WIDTH_PARAMETERS.values() for d in group),
)
# Start values of the width settings, as printed on the keys in the manual (p. 5-49 ... 5-52).
_WIDTH_DEFAULTS = {c.ENVELOPE_TH1: 3.0, c.ENVELOPE_TH2: 10.0, c.ENVELOPE_K: 1.0, c.THRESHOLD_TH: 10.0,
                   c.THRESHOLD_K: 1.0, c.RMS_TH: 20.0, c.RMS_K: 2.35, c.PEAK_RMS_TH: 20.0,
                   c.PEAK_RMS_K: 2.35, c.NOTCH_TH: 3.0}
_WIDTH_CODES = {d.code: method for method, (d, _setting) in c.WIDTH_THRESHOLDS.items() if d is not None}
_WIDTH_HEADERS = {"ENVELOPE": "SEEN", "THRESH": "SWTH", "RMS": "SWRM", "PEAK RMS": "SWPR", "NOTCH": "SWNC"}
_CODES_WITH_DIGIT = [d for d in _STORED if d.code[-1].isdigit()]          # ENVT1, ENVT2
_ANALYSIS1_HEADERS = {"FP-LD": "FPLD", "DFB-LD": "DFB", "LED": "LED"}
# Default parameters of the FP-LD, DFB-LD and LED windows (p. 5-59); the PC does not change them (Phase 1).
# Keyed by code, like the analyzer's own settings in Simulator._values (spectral_width() reads both).
_FP_LD = {c.PEAK_RMS_TH.code: 20.0, c.PEAK_RMS_K.code: 2.0}        # SPEC WIDTH and MEAN WL: PK RMS 20 dB, K 2.00
_FP_LD_MODES = {c.PEAK_RMS_TH.code: 20.0, c.PEAK_RMS_K.code: 1.0}  # MODE NO.: PK RMS 20 dB
_DFB_LD = {c.THRESHOLD_TH.code: 20.0, c.THRESHOLD_K.code: 1.0,     # X dB WIDTH: THRESH 20 dB, MODE FIT OFF
           c.MODE_FIT.code: 0}
_DFB_LD_MASK = 0.0                                                 # SMSR1, mask ±0.00 nm
_LED_WIDTH = {c.THRESHOLD_TH.code: 3.0, c.THRESHOLD_K.code: 1.0,   # SPEC WIDTH: THRESH 3 dB
              c.MODE_FIT.code: 0}
_LED_MEAN = {c.RMS_TH.code: 20.0, c.RMS_K.code: 2.0}               # MEAN WL: RMS 20 dB
_WINDOW_MODE_DIFF = 3.0
# Ri of the power formula (p. 5-45) is the "effective resolution": the width of a flat filter that
# passes the same power. For the Gaussian filter of this simulator that is 1.064 x its FWHM.
EFFECTIVE_RESOLUTION = float(np.sqrt(np.pi / (4 * np.log(2))))
_LINE_MARKERS = {1: c.LINE_MARKER_1, 2: c.LINE_MARKER_2, 3: c.LINE_MARKER_3, 4: c.LINE_MARKER_4}
_LINEAR_REF_CODES = {code: unit_w for _name, unit_w, code in c.POWER_UNITS}


def split_codes(text: str) -> list[str]:
    """Codes are separated by commas; spaces are ignored, except inside a 'quoted' label."""
    codes, part, quoted = [], [], False
    for ch in text:
        if ch == "'":
            quoted = not quoted
        elif not quoted and ch == ",":
            codes.append("".join(part))
            part = []
            continue
        elif not quoted and ch == " ":
            continue
        part.append(ch)
    codes.append("".join(part))
    return codes


def _peak(wl: np.ndarray, center: float, fwhm: float, level: float) -> np.ndarray:
    """Gaussian line in mW."""
    return 10 ** (level / 10) * np.exp(-4 * np.log(2) * ((wl - center) / fwhm) ** 2)


def spectrum_dbm(kind: str, wl: np.ndarray, resolution: float, floor: float,
                 noise: np.ndarray) -> np.ndarray:
    """Test spectra of docs/ARCHITECTURE.md, widened by the resolution."""
    def width(w: float) -> float:
        return float(np.hypot(w, resolution))

    if kind == "FBG":
        power = _peak(wl, 1550.00, width(0.20), -20)
    elif kind == "FBG transmission":                   # lamp light through a strong, 2 nm wide grating
        dip = np.exp(-np.log(2) * (2 * np.abs(wl - 1550.0) / width(1.9)) ** 12)
        power = _peak(wl, 1550.0, width(200), -30) * (1 - (1 - 10 ** -2.7) * dip)
    elif kind == "DFB laser":
        power = (_peak(wl, 1550.12, width(0.001), -5)
                 + _peak(wl, 1549.02, width(0.001), -40) + _peak(wl, 1551.22, width(0.001), -40))
    elif kind == "Broadband":
        power = _peak(wl, 1550.0, width(40), -30)
    elif kind == "FP laser":                           # modes every 0.8 nm under a 4 nm wide envelope
        power = sum(_peak(wl, m, width(0.001), -10 - 12 * ((m - 1550.0) / 4.0) ** 2)
                    for m in np.arange(1550.0 - 4.8, 1550.0 + 4.81, 0.8))
    elif kind == "Notch filter":                       # broadband light through a 0.4 nm notch
        dip = np.exp(-4 * np.log(2) * ((wl - 1550.0) / width(0.40)) ** 2)
        power = _peak(wl, 1550.0, width(40), -30) * (1 - 0.99 * dip)
    else:
        raise ValueError(f"unknown spectrum {kind!r}")
    # The noise is additive power: strong near the floor, invisible on the peak.
    return 10 * np.log10(power + 10 ** (floor / 10) * 10 ** (noise / 10))


def modes(level: np.ndarray, difference: float) -> list[int]:
    """Positions of the peaks that stand at least `difference` dB above the valleys next to them."""
    found: list[int] = []
    up, low, high, high_at = False, level[0], level[0], 0
    for i, v in enumerate(level.tolist()):
        if not up:
            if v < low:
                low = v
            elif v - low >= difference:
                up, high, high_at = True, v, i
        elif v > high:
            high, high_at = v, i
        elif high - v >= difference:
            found.append(high_at)
            up, low = False, v
    return found


def calculate(mode: int, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """CALCULATE C, TRC? mode 2 ... 6: A-B, B-A in dB; A-B, B-A, A+B in mW, back to dBm.
    A point without data, or a power that is not above 0, has no data in C."""
    missing = (a <= NO_DATA + 1) | (b <= NO_DATA + 1)
    if mode in (2, 3):
        out = a - b if mode == 2 else b - a
    else:
        pa, pb = 10 ** (a / 10), 10 ** (b / 10)
        power = {4: pa - pb, 5: pb - pa, 6: pa + pb}[mode]
        out = np.where(power > 0, 10 * np.log10(np.where(power > 0, power, 1.0)), NO_DATA)
    return np.round(np.where(missing, NO_DATA, out), 3)


def curve_fit(wl: np.ndarray, level: np.ndarray, limit: float, peaks_only: bool,
              difference: float) -> np.ndarray | None:
    """CURVE FIT C (p. 5-164): least-squares quadratic of the level in dB over optical frequency,
    through the points (or only the mode peaks) within `limit` dB of the highest point, drawn over
    the whole trace. None when there are too few points: then C stays as it is."""
    valid = level > NO_DATA + 1
    if valid.sum() < 3:
        return None
    use = np.flatnonzero(valid & (level >= level[valid].max() - limit))
    if peaks_only:
        use = np.intersect1d(use, modes(level, difference))
    if len(use) < 3:
        return None
    nu = C_NM_THZ / wl
    x0 = float(nu[use].mean())                   # centred: a better conditioned fit
    fit = np.polyval(np.polyfit(nu[use] - x0, level[use], 2), nu - x0)
    return np.round(np.maximum(fit, NO_DATA), 3)


def _crossing(wl: np.ndarray, level: np.ndarray, start: int, step: int, threshold: float) -> float | None:
    """From `start`, walk one way (step -1 or 1) to the first point below `threshold`. Returns the
    wavelength where the trace crosses it (straight line between the points), None at the end."""
    i = start
    if level[i] < threshold:
        return float(wl[i])
    while 0 <= i + step < len(level):
        j = i + step
        if level[j] < threshold:
            f = (level[i] - threshold) / (level[i] - level[j])
            return float(wl[i] + f * (wl[j] - wl[i]))
        i = j
    return None


def _edges(wl: np.ndarray, level: np.ndarray, left: int, right: int, threshold: float) -> tuple[float, float] | None:
    a, b = _crossing(wl, level, left, -1, threshold), _crossing(wl, level, right, 1, threshold)
    return None if a is None or b is None else (a, b)


def _envelope(wl: np.ndarray, level: np.ndarray, peaks: list[int], top: int, threshold: float, step: int) -> float:
    """Follow the straight lines between mode peaks from the top outward, to where they cross the
    threshold. No crossing: the last mode peak (p. 5-179, 5-180)."""
    j = peaks.index(top)
    while 0 <= j + step < len(peaks):
        hi, lo = peaks[j], peaks[j + step]
        if level[lo] < threshold:
            f = (level[hi] - threshold) / (level[hi] - level[lo])
            return float(wl[hi] + f * (wl[lo] - wl[hi]))
        j += step
    return float(wl[peaks[j]])


def spectral_width(method: str, wl: np.ndarray, level: np.ndarray, setting: dict[str, float],
                   mode_difference: float) -> tuple[float, float, int] | None:
    """Manual 5.4.1 ... 5.4.3. `setting` = values by code (ENVT1 ...). Returns mean (center) nm,
    width nm and number of modes, or None when the trace has nothing to measure."""
    if len(wl) < 3 or not np.all(np.isfinite(level)):
        return None
    top = int(np.argmax(level))
    peaks = sorted(set(modes(level, mode_difference)) | {top})
    if method in ("RMS", "PEAK RMS"):
        th_code, k_code = (c.RMS_TH, c.RMS_K) if method == "RMS" else (c.PEAK_RMS_TH, c.PEAK_RMS_K)
        th, k = setting[th_code.code], setting[k_code.code]
        limit = level[top] - th
        use = np.flatnonzero(level >= limit) if method == "RMS" else np.array([i for i in peaks if level[i] >= limit])
        power, w = 10 ** (level[use] / 10), wl[use]
        mean = float((power * w).sum() / power.sum())
        sigma = float(np.sqrt((power * (w - mean) ** 2).sum() / power.sum()))
        return mean, k * sigma, len(use) if method == "PEAK RMS" else 0
    if method == "THRESH":
        k, threshold = setting[c.THRESHOLD_K.code], level[top] - setting[c.THRESHOLD_TH.code]
        above = [i for i in peaks if level[i] >= threshold]
        if len(above) >= 2 and setting[c.MODE_FIT.code]:
            edges = (float(wl[above[0]]), float(wl[above[-1]]))
        else:
            edges = _edges(wl, level, above[0], above[-1], threshold)
        if edges is None:
            return None
        count = sum(1 for i in peaks if wl[above[0]] <= wl[i] <= wl[above[-1]])
    elif method == "ENVELOPE":
        k, threshold = setting[c.ENVELOPE_K.code], level[top] - setting[c.ENVELOPE_TH1.code]
        above = [i for i in peaks if level[i] >= level[top] - setting[c.ENVELOPE_TH2.code]]
        if len(above) <= 1:
            edges = _edges(wl, level, top, top, threshold)
            if edges is None:
                return None
        else:
            edges = (_envelope(wl, level, above, top, threshold, -1), _envelope(wl, level, above, top, threshold, 1))
        count = len(above)
    else:
        raise ValueError(f"unknown method {method!r}")
    a, b = edges
    return (a + b) / 2, k * (b - a), max(count, 1)


def notch_width(wl: np.ndarray, level: np.ndarray, threshold: float, side: str) -> tuple[float, float] | None:
    """Manual 5.4.4: center and width of the notch around the lowest point. PEAK: `threshold` dB
    below the higher shoulder; BOTTOM: `threshold` dB above the bottom."""
    if len(wl) < 3:
        return None
    low = int(np.argmin(level))
    if side == "PEAK":
        if low == 0 or low == len(wl) - 1:
            return None
        left, right = int(np.argmax(level[:low])), low + int(np.argmax(level[low:]))
        line = max(level[left], level[right]) - threshold
        if level[low] >= line:
            return None
        a = _crossing(wl, level, left, 1, line)
        b = _crossing(wl, level, right, -1, line)
    else:
        line = level[low] + threshold
        a = _crossing(wl, -level, low, -1, -line)
        b = _crossing(wl, -level, low, 1, -line)
    if a is None or b is None:
        return None
    return (a + b) / 2, b - a


class Simulator:
    def __init__(self, spectrum: str = "FBG", clock: Callable[[], float] = time.monotonic,
                 seed: int | None = None):
        if spectrum not in SPECTRA:
            raise ValueError(f"unknown spectrum {spectrum!r}")
        self.spectrum = spectrum
        self._clock = clock
        self._rng = np.random.default_rng(seed)
        self._reply: str | None = None
        self._stb = 0
        self._srq = False
        self._header = False
        self._values: dict[str, float] = {d.code: 0 for d in _STORED}
        self._values.update({c.CENTER.code: 1550.0, c.SPAN.code: 10.0, c.RESOLUTION.code: 0.05,
                             c.AVERAGE.code: 1, c.SAMPLING.code: 1001,
                             c.MULTI_MARKER.code: 1, c.MARKER_DIGITS.code: 1,
                             c.MODE_DIFFERENCE.code: 3.0, c.SPECTRAL_WIDTH.code: 0,
                             c.NOISE_MASK.code: -999})
        self._values.update({d.code: v for d, v in _WIDTH_DEFAULTS.items()})
        self._sensitivity = "NORM HOLD"
        self._light = "CW"
        self._pulse = 0                                    # PLMOD?: 0 LPF, 1 EXT TRG
        self._linear = False
        self._ref_dbm = -10.0
        self._log_scale = 10.0
        self._mode = {"A": 0, "B": 1, "C": 1}             # TRA? / TRB? / TRC? reply: 0 WRITE, 1 FIX ...
        self._raw_c: tuple[np.ndarray, np.ndarray] | None = None   # NORMALIZE / CURVE FIT: C before it
        self._c_db = False                                 # C holds dB (A-B, B-A, NORMALIZE; FIX keeps it)
        self._shown = {"A": True, "B": False, "C": False}
        self._split = False                                # DISP?: 0 NORMAL, 1 SPLIT (Table 5-3: NORMAL)
        self._upper = {"A": True, "B": True, "C": False}   # ULTRx?: 1 UP, 0 LOW
        self._holds: dict[bool, dict[str, int]] = {}       # side (True = upper) -> modes before the hold
        self._label = ""
        self._memory: dict[int, tuple[np.ndarray, np.ndarray, bool]] = {}   # number -> (nm, level, C in dB)

        self._marker: float | None = None                  # moving marker, nm; it sits on the active trace
        self._fixed_markers: dict[int, tuple[float, float]] = {}       # number -> (nm, dBm)
        self._lines: dict[int, float] = {}                 # line marker 1, 2 in nm; 3, 4 in dBm
        self._search_kind = "PEAK"
        self._decimals = 2                                 # LDTDIG
        self._analysis: tuple[str, str] | None = None      # (header, values) of the last analysis
        self._selected: str | None = None                  # the last analysis run: AUTO ANALYSIS repeats it

        self._sweep = "STOP"
        self._t0 = 0.0                                     # start of the current sweep
        self._pending: tuple[np.ndarray, np.ndarray] | None = None
        wl, level = self._measure()                        # left over from an earlier sweep
        self._traces = {t: (wl.copy(), level.copy()) for t in c.TRACES}

        self._actions = self._build_actions()
        self._queries = self._build_queries()

    # ------------------------------------------------------------- GPIB side
    def receive(self, text: str) -> None:
        """Bytes arriving from the PC, with the CR LF at the end."""
        self._advance()
        if len(text) > BUFFER:
            self._set_bits(c.STB_BUFOVR)
            text = text[:BUFFER]
        for code in split_codes(text.strip("\r\n")):
            if code:
                self._execute(code)

    def talk(self) -> str | None:
        """The analyzer is addressed to talk. None = it has nothing to say."""
        reply, self._reply = self._reply, None
        return reply

    def serial_poll(self) -> int:
        self._advance()
        stb, self._stb = self._stb, 0
        return stb

    # -------------------------------------------------------------- commands
    def _build_actions(self) -> dict[str, Callable[[], None]]:
        def put(attr, value):
            return lambda: setattr(self, attr, value)

        actions: dict[str, Callable[[], None]] = {
            c.HEADER_OFF: put("_header", False), c.HEADER_ON: put("_header", True),
            c.STRING_DELIMITER_COMMA: lambda: None, c.BLOCK_DELIMITER_CRLF: lambda: None,
            c.SRQ_ON: put("_srq", True), c.SRQ_OFF: put("_srq", False),
            c.SWEEP_CODES["SINGLE"]: lambda: self._start("SINGLE"),
            c.SWEEP_CODES["REPEAT"]: lambda: self._start("REPEAT"),
            c.SWEEP_CODES["AUTO"]: self._auto,
            c.SWEEP_CODES["STOP"]: self._stop,
            c.PEAK_TO_CENTER: self._peak_to_center, c.PEAK_TO_REF: self._peak_to_ref,
            c.WIDTH_TO_SPAN: self._width_to_span, c.LINEAR_SCALE: put("_linear", True),
            c.PULSE_LPF: lambda: self._set_pulse(0), c.PULSE_EXT_TRIGGER: lambda: self._set_pulse(1),
            c.CLEAR_GRAPH: self._clear, c.CLEAR_LABEL: put("_label", ""),
            **{code: (lambda split=(name == "SPLIT"): self._set_split(split))
               for name, code in c.DISPLAY_MODE.codes.items()},
            c.MARKER_TO_CENTER: self._marker_to_center, c.MARKER_TO_REF: self._marker_to_ref,
            c.CLEAR_MARKERS: self._clear_markers, c.CLEAR_LINE_MARKERS: lambda: self._lines.clear(),
            c.LINE_MARKERS_TO_SPAN: self._lines_to_span,
            c.PEAK_SEARCH: lambda: self._search("PEAK"), c.BOTTOM_SEARCH: lambda: self._search("BOTTOM"),
            c.NEXT_SEARCH: lambda: self._next_search(0), c.NEXT_RIGHT: lambda: self._next_search(1),
            c.NEXT_LEFT: lambda: self._next_search(-1),
            **{code: (lambda kind=kind: self._analyze(kind)) for kind, code in c.ANALYSIS1.items()},
        }
        for decimals, code in c.LEVEL_DECIMALS.items():
            actions[code] = put("_decimals", decimals)
        for name, code in c.SENSITIVITY.codes.items():
            actions[code] = put("_sensitivity", name)
        for name, code in c.LIGHT_MODE.codes.items():
            actions[code] = put("_light", name)
        for t in c.TRACES:
            for code in c.trace_codes(t):
                actions[code] = lambda t=t, code=code: self._set_mode(t, c.TRACE_MODE_REPLY[code])
            actions[c.TRACE_FIX[t]] = lambda t=t: self._fix(t)
            actions[c.TRACE_DISPLAY[t]] = lambda t=t: self._shown.update({t: True})
            actions[c.TRACE_BLANK[t]] = lambda t=t: self._shown.update({t: False})
        for (src, dst), code in c.COPY_TRACE.items():
            actions[code] = lambda src=src, dst=dst: self._copy(src, dst)
        return actions

    def _build_queries(self) -> dict[str, Callable[[], str]]:
        def key_of(table: dict, value) -> str:
            return str(next(k for k, v in table.items() if v == value))

        def stored(d):
            decimals = getattr(d, "decimals", 0)
            return lambda: f"{self._values[d.code]:.{decimals}f}"

        queries: dict[str, Callable[[], str]] = {d.query: stored(d) for d in _STORED}
        queries.update({
            c.IDENTIFY: lambda: "ANDO,AQ6317B,00000000,SIMULATOR       ",
            c.SWEEP_QUERY: lambda: key_of(c.SWEEP_STATES, self._sweep),
            c.WARNING_QUERY: lambda: ("WARN " if self._header else "") + "0",
            c.REF_LEVEL.query: self._ref_reply,
            c.LOG_SCALE.query: lambda: "0" if self._linear else f"{self._log_scale:.1f}",
            c.PULSE_MODE_QUERY: lambda: str(self._pulse),
            c.START.query: lambda: f"{self._start_wl:.2f}",
            c.STOP.query: lambda: f"{self._stop_wl:.2f}",
            c.SENSITIVITY.query: lambda: key_of(c.SENSITIVITY.replies, self._sensitivity),
            c.LIGHT_MODE.query: lambda: key_of(c.LIGHT_MODE.replies, self._light),
            c.MARKER_QUERY: self._marker_reply,
            c.SEARCH_KIND_QUERY: lambda: key_of(c.SEARCH_KINDS, self._search_kind),
            c.LINE_MARKER_1.query: lambda: self._line_reply(1),
            c.LINE_MARKER_2.query: lambda: self._line_reply(2),
            c.LINE_LEVEL_QUERIES[3]: lambda: self._line_reply(3),
            c.LINE_LEVEL_QUERIES[4]: lambda: self._line_reply(4),
            c.SPECTRAL_WIDTH.query: lambda: f"{self._values[c.SPECTRAL_WIDTH.code]:.0f}",
            c.ANALYSIS_QUERY: self._analysis_reply,
            c.DISPLAY_MODE.query: lambda: str(int(self._split)),
            c.UPPER_HOLD.query: lambda: str(int(True in self._holds)),
            c.LOWER_HOLD.query: lambda: str(int(False in self._holds)),
            c.LABEL_QUERY: lambda: self._label,
        })
        for t in c.TRACES:
            queries[c.TRACE_MODE_QUERY[t]] = lambda t=t: str(self._mode[t])
            queries[c.TRACE_DISPLAY_QUERY[t]] = lambda t=t: str(int(self._shown[t]))
            queries[c.LEVEL_DATA[t]] = lambda t=t: self._level_data(t)
            queries[c.WAVELENGTH_DATA[t]] = lambda t=t: self._data("NM", "08.3f", self._trace(t)[0])
            queries[c.SPLIT_POSITION[t].query] = lambda t=t: str(int(self._upper[t]))
        return queries

    def _execute(self, code: str) -> None:
        if code in self._queries:
            self._answer(self._queries[code]())
            return
        if code in self._actions:
            self._actions[code]()
            return
        label = c.LABEL_PATTERN.fullmatch(code)
        if label:
            if len(label.group(1)) <= c.LABEL_MAX:
                self._label = label.group(1)
            else:
                self._set_bits(c.STB_CMDERR)
            return
        if code.startswith(c.MARKER_QUERY) and code[len(c.MARKER_QUERY):].isdigit():
            self._answer(self._fixed_reply(int(code[len(c.MARKER_QUERY):])))
            return
        for d in _CODES_WITH_DIGIT:
            if code.startswith(d.code):
                try:
                    if self._store(d, float(code[len(d.code):])):
                        return
                except ValueError:
                    pass
                self._set_bits(c.STB_CMDERR)
                return
        for n, d in _LINE_MARKERS.items():
            if code.startswith(d.code):
                if not self._set_line(n, d, code[len(d.code):]):
                    self._set_bits(c.STB_CMDERR)
                return
        m = re.fullmatch(r"([A-Z]+?)(-?\d+(?:\.\d+)?)", code)
        if m:
            name, value = m.group(1), float(m.group(2))
            if name in (c.REF_LEVEL.code, c.LOG_SCALE.code) or name in _LINEAR_REF_CODES:
                if not self._set_level(name, value):
                    self._set_bits(c.STB_CMDERR)
                return
            for d in _STORED:
                if d.code == name and self._store(d, value):
                    return
            if self._set_marker(name, value):
                return
            if self._set_width(name, value):
                return
            if self._set_trace_number(name, value):
                return
            if self._set_display(name, value):
                return
            if self._memory_operation(name, value):
                return
            if name in (c.START.code, c.STOP.code) and self._set_edge(name, value):
                return
        self._set_bits(c.STB_CMDERR)         # wrong code, wrong value, or not simulated yet

    # -------------------------------------------------------------- searches
    def _screen_part(self, low: float | None = None, high: float | None = None) -> tuple[np.ndarray, np.ndarray]:
        """The active trace between `low` and `high` nm (default: the visible part)."""
        wl, level = self._trace(self._active)
        low = self._start_wl if low is None else low
        high = self._stop_wl if high is None else high
        inside = (wl >= low - 1e-6) & (wl <= high + 1e-6)
        return wl[inside], level[inside]

    def _search_area(self) -> tuple[np.ndarray, np.ndarray]:
        """The visible part of the active trace, or the part between L1 and L2. Bottom search: upside down."""
        low = high = None
        if self._values[c.SEARCH_BETWEEN_MARKERS.code] and {1, 2} <= self._lines.keys():
            low, high = sorted((self._lines[1], self._lines[2]))
        wl, level = self._screen_part(low, high)
        return wl, level if self._search_kind == "PEAK" else -level

    def _search(self, kind: str) -> None:
        self._search_kind = kind
        wl, height = self._search_area()
        if len(wl):
            self._marker = float(wl[np.argmax(height)])
        else:
            self._set_bits(c.STB_WARN)

    def _next_search(self, side: int) -> None:
        """0: the next lower peak. 1 / -1: the highest peak on the right / left (p. 9-13).
        Nothing found: the marker stays (p. 5-39)."""
        if self._marker is None:
            self._set_bits(c.STB_WARN)
            return
        wl, height = self._search_area()
        if not len(wl):
            return
        now = self._marker_level() * (1 if self._search_kind == "PEAK" else -1)
        found = [i for i in modes(height, self._values[c.MODE_DIFFERENCE.code])
                 if (height[i] < now if side == 0 else (wl[i] - self._marker) * side > 1e-6)]
        if found:
            self._marker = float(wl[max(found, key=lambda i: height[i])])

    def _answer(self, reply: str | None) -> None:
        if reply is None:
            self._set_bits(c.STB_CMDERR)
        else:
            self._reply = reply + "\r\n"

    # -------------------------------------------------------------- analysis
    def _set_width(self, name: str, value: float) -> bool:
        """SW* (method) and SWENV / SWTHR / SWRMS / SWPRM (threshold of that method): set and measure."""
        try:
            if name == c.SPECTRAL_WIDTH.code:
                method = c.WIDTH_METHODS[int(c.SPECTRAL_WIDTH.check(value))]
            elif name in _WIDTH_CODES:
                method = _WIDTH_CODES[name]
                code, setting = c.WIDTH_THRESHOLDS[method]
                self._values[setting.code] = setting.check(code.check(value))
            else:
                return False
        except c.RangeError:
            return False
        self._values[c.SPECTRAL_WIDTH.code] = c.WIDTH_METHODS.index(method)
        self._analyze(method)
        return True

    def _analyze(self, kind: str) -> None:
        """Run a width method or an ANALYSIS1 kind; it becomes the one AUTO ANALYSIS repeats."""
        self._selected = kind
        if kind in c.WIDTH_METHODS:
            self._measure_width(kind)
            return
        wl, level = self._trace(self._active)              # FP-LD, DFB-LD, LED: the whole trace (p. 5-46)
        found = self._power() if kind == "POWER" else self._analysis1(kind, wl, level)
        if found is None:
            self._analysis = None
            self._set_bits(c.STB_WARN)
        else:
            self._analysis = found

    def _power(self) -> tuple[str, str] | None:
        """P = S x Σ(Pi / Ri) + offset (p. 5-45). Between L1 and L2 with SEARCH L1-L2, else the screen;
        with only one of them set, from it to the edge of the screen (Fig. 5-1)."""
        low = high = None
        if self._values[c.SEARCH_BETWEEN_MARKERS.code]:
            ends = [self._lines.get(1), self._lines.get(2)]
            if all(e is not None for e in ends):
                ends.sort()
            low, high = ends
            if all(e is not None and not self._start_wl <= e <= self._stop_wl for e in ends):
                return None                                 # both out of the screen: no data (p. 5-44)
        dbm = self._integrated(*self._screen_part(low, high))
        if dbm is None:
            return None
        dbm += self._values[c.POWER_OFFSET.code]
        if self._linear:
            return "PLNW", f"{10 ** (dbm / 10) / 1e3:.3E}"
        return "PDBM", self._dbm_text(dbm)

    def _integrated(self, wl: np.ndarray, level: np.ndarray) -> float | None:
        if len(wl) == 0:
            return None
        step = self._values[c.SPAN.code] / max(1, len(self._trace(self._active)[0]) - 1)   # SPAN / (points - 1)
        ri = EFFECTIVE_RESOLUTION * self._values[c.RESOLUTION.code]
        total = step * float((10 ** (level / 10) / ri).sum())
        return 10 * np.log10(total) if total > 0 else None

    def _analysis1(self, kind: str, wl: np.ndarray, level: np.ndarray) -> tuple[str, str] | None:
        if len(wl) < 3:
            return None
        top = int(np.argmax(level))
        peak = f"{wl[top]:08.3f},{self._dbm_text(level[top])}"
        total = self._integrated(wl, level)                  # OFST LEVEL 0.00 dB
        if kind == "FP-LD":
            width = spectral_width("PEAK RMS", wl, level, _FP_LD, _WINDOW_MODE_DIFF)
            count = spectral_width("PEAK RMS", wl, level, _FP_LD_MODES, _WINDOW_MODE_DIFF)
            if width is None or count is None or total is None:
                return None
            text = f"{width[1]:08.3f},{peak},{width[0]:08.3f},{self._dbm_text(total)},{count[2]:04d}"
        elif kind == "DFB-LD":
            width = spectral_width("THRESH", wl, level, _DFB_LD, _WINDOW_MODE_DIFF)
            side = [i for i in set(modes(level, _WINDOW_MODE_DIFF)) | {top}
                    if i != top and abs(wl[i] - wl[top]) > _DFB_LD_MASK]
            if width is None or not side:
                return None                                  # SMSR1 needs a second mode peak
            second = max(side, key=lambda i: level[i])
            text = (f"{width[1]:08.3f},{peak},{abs(wl[second] - wl[top]):08.3f},"
                    f"{self._dbm_text(level[top] - level[second])}")
        else:                                                # LED
            width = spectral_width("THRESH", wl, level, _LED_WIDTH, _WINDOW_MODE_DIFF)
            mean = spectral_width("RMS", wl, level, _LED_MEAN, _WINDOW_MODE_DIFF)
            if width is None or mean is None or total is None:
                return None
            text = f"{width[1]:08.3f},{peak},{mean[0]:08.3f},{self._dbm_text(total)}"
        return _ANALYSIS1_HEADERS[kind], text

    def _dbm_text(self, dbm: float) -> str:
        return f"{dbm:+0{5 + self._decimals}.{self._decimals}f}"

    def _measure_width(self, method: str) -> None:
        """On the visible part of the active trace."""
        wl, level = self._screen_part()
        v = self._values
        if method == "NOTCH":
            found = notch_width(wl, level, v[c.NOTCH_TH.code], c.NOTCH_SIDE.names[int(v[c.NOTCH_SIDE.code])])
            text = found and f"{found[0]:08.3f},{found[1]:08.3f}"
        else:
            found = spectral_width(method, wl, level, v, v[c.MODE_DIFFERENCE.code])
            text = found and f"{found[0]:08.3f},{found[1]:08.3f},{found[2]:03d}"
        if not text:
            self._analysis = None
            self._set_bits(c.STB_WARN)
        else:
            self._analysis = (_WIDTH_HEADERS[method], text)

    def _analysis_reply(self) -> str | None:
        if self._analysis is None:
            return None                    # the manual does not say; the driver never asks then
        header, text = self._analysis
        return (f"{header} " if self._header else " ") + text

    # --------------------------------------------------------------- markers
    def _set_marker(self, name: str, value: float) -> bool:
        """Codes with a number: moving marker, set and clear a fixed marker. False = not one of them."""
        try:
            if name == c.MARKER.code:
                wl = self._trace(self._active)[0]
                self._marker = float(wl[np.argmin(np.abs(wl - c.MARKER.check(value)))])
            elif name == c.SET_FIXED_MARKER.code and self._marker is not None:
                self._fixed_markers[int(c.SET_FIXED_MARKER.check(value))] = (self._marker, self._marker_level())
            elif name == c.CLEAR_FIXED_MARKER.code:
                if self._fixed_markers.pop(int(c.CLEAR_FIXED_MARKER.check(value)), None) is None:
                    self._marker = None           # "if not provided, it clears the moving marker" (p. 5-37)
            else:
                return False
        except c.RangeError:
            return False
        return True

    def _set_line(self, n: int, d, text: str) -> bool:
        if n in (3, 4) and self._linear:
            self._set_bits(c.STB_WARN)            # the dBm code belongs to the LOG scale
            return True
        try:
            self._lines[n] = d.check(float(text))
        except ValueError:                        # also RangeError
            return False
        return True

    @property
    def _active(self) -> str:
        return c.TRACES[int(self._values[c.ACTIVE_TRACE.code])]

    def _level_at(self, nm: float) -> float:
        wl, level = self._trace(self._active)
        return float(level[np.argmin(np.abs(wl - nm))])

    def _marker_level(self) -> float:
        return self._level_at(self._marker)

    def _level_text(self, dbm: float) -> str:
        if self._linear:
            return f"{10 ** (dbm / 10) / 1e3:.3E}"
        return f"{dbm:+0{5 + self._decimals}.{self._decimals}f}"

    def _marker_reply(self) -> str | None:
        if self._marker is None:
            return None
        return f"{self._marker:08.3f},{self._level_text(self._in_unit(self._marker_level()))}"

    def _fixed_reply(self, n: int) -> str | None:
        if n not in self._fixed_markers:
            return None
        nm, dbm = self._fixed_markers[n]
        return f"{nm:08.3f},{self._level_text(self._in_unit(dbm))}"

    def _line_reply(self, n: int) -> str | None:
        if n not in self._lines:
            return None
        return f"{self._lines[n]:08.3f}" if n in (1, 2) else self._level_text(self._lines[n])

    def _marker_to_center(self) -> None:
        if self._marker is None:
            self._set_bits(c.STB_WARN)
        else:
            self._values[c.CENTER.code] = round(min(1750.0, max(600.0, self._marker)), 2)

    def _marker_to_ref(self) -> None:
        if self._marker is None:
            self._set_bits(c.STB_WARN)
        else:
            self._set_ref(self._marker_level())

    def _clear_markers(self) -> None:
        self._marker = None
        self._fixed_markers.clear()

    def _lines_to_span(self) -> None:
        try:
            start, stop = sorted((self._lines[1], self._lines[2]))
            c.check_edges(start, stop)
        except (KeyError, c.RangeError):
            self._set_bits(c.STB_WARN)
            return
        self._keep_edges(start, stop)

    def _store(self, d, value: float) -> bool:
        if isinstance(d, c.Toggle):
            if value not in (0, 1):
                return False
        else:
            try:
                value = d.check(value)
            except c.RangeError:
                return False
        self._values[d.code] = value
        if value and d is c.AUTO_ANALYSIS:                 # the two clear each other (p. 5-48)
            self._values[c.AUTO_SEARCH.code] = 0
        elif value and d is c.AUTO_SEARCH:
            self._values[c.AUTO_ANALYSIS.code] = 0
        return True

    def _set_level(self, name: str, value: float) -> bool:
        """Reference level (LOG or linear codes) and log scale. Returns False for a bad value."""
        if name == c.LOG_SCALE.code:
            try:
                self._log_scale = c.LOG_SCALE.check(value)
            except c.RangeError:
                return False
            self._linear = False                       # a number switches to the LOG display
            return True
        if name == c.REF_LEVEL.code:
            if self._linear:
                self._set_bits(c.STB_WARN)             # disabled in this state: ignored + WARNING
                return True
            try:
                self._ref_dbm = c.REF_LEVEL.check(value)
            except c.RangeError:
                return False
            return True
        if not self._linear:
            self._set_bits(c.STB_WARN)
            return True
        unit_w = _LINEAR_REF_CODES[name]
        if not (1.0 <= value <= (100.0 if unit_w == 1e-3 else 999.0)):
            return False                               # 1.00 to 999 (mW: to 100) in each unit
        self._ref_dbm = 10 * np.log10(value * unit_w * 1e3)
        return True

    def _ref_reply(self) -> str:
        if not self._linear:
            return f"{self._ref_dbm:.1f}"
        level = c.linear_level(10 ** (self._ref_dbm / 10) / 1e3)
        prefix = {"mW": "MW", "µW": "UW", "nW": "NW", "pW": "PW"}[level.unit]
        return prefix + level.text

    def _level_data(self, t: str) -> str:
        """Level data as the analyzer sends it: dBm, or W in linear scale (p. 9-42).
        A-B, B-A and NORMALIZE in C are dB; in linear scale a ratio (VERIFY)."""
        relative = t == "C" and self._c_db
        level = self._trace(t)[1] if relative else self._in_unit(self._trace(t)[1])
        if not self._linear:
            return self._data("DBM", f"+0{5 + self._decimals}.{self._decimals}f", level)
        return self._data("LNW", ".3E", 10 ** (level / 10) / (1.0 if relative else 1e3))

    def _in_unit(self, level):
        """dBm/nm: power in 1 nm instead of one resolution width."""
        if self._values[c.LEVEL_UNIT.code]:
            return level - 10 * np.log10(self._values[c.RESOLUTION.code])
        return level

    def _set_pulse(self, mode: int) -> None:
        if self._light == "PLS":
            self._pulse = mode
        else:
            self._set_bits(c.STB_WARN)

    def _width_to_span(self) -> None:
        """Δλ → SPAN: spectral width search (RMS 20 dB, K = 6.00) sets center and span (p. 5-14)."""
        wl, level = self._trace(self._active)
        power = 10 ** (level / 10)
        total = power.sum()
        if total <= 0 or len(wl) < 2:
            return
        keep = level >= level.max() - 20
        p, w = power[keep], wl[keep]
        mean = float((p * w).sum() / p.sum())
        sigma = float(np.sqrt((p * (w - mean) ** 2).sum() / p.sum()))
        span = min(1200.0, max(0.5, round(6.0 * sigma * 2, 1)))
        self._values[c.CENTER.code] = round(min(1750.0, max(600.0, mean)), 2)
        self._values[c.SPAN.code] = span

    def _set_edge(self, name: str, value: float) -> bool:
        """START keeps STOP and the other way round; center and span follow (p. 5-9)."""
        start, stop = (value, self._stop_wl) if name == c.START.code else (self._start_wl, value)
        try:
            c.check_edges(start, stop)
        except c.RangeError:
            return False
        self._keep_edges(c.START.check(start), c.STOP.check(stop))
        return True

    def _keep_edges(self, start: float, stop: float) -> None:
        """The analyzer keeps the edges exactly; CTRWL? and SPAN? only show them rounded."""
        self._values[c.CENTER.code], self._values[c.SPAN.code] = (start + stop) / 2, stop - start

    def _set_bits(self, bits: int) -> None:
        if self._srq:
            self._stb |= bits | c.STB_RQS

    @property
    def _start_wl(self) -> float:
        return self._values[c.CENTER.code] - self._values[c.SPAN.code] / 2

    @property
    def _stop_wl(self) -> float:
        return self._values[c.CENTER.code] + self._values[c.SPAN.code] / 2

    def _data(self, header: str, fmt: str, values: np.ndarray) -> str:
        head = f"{header:<4}" if self._header else " "
        return head + ",".join([str(len(values)), *(format(v, fmt) for v in values)])

    # ----------------------------------------------------------------- sweep
    def _duration(self) -> float:
        return min(10.0, SWEEP_SECONDS * (1 + 0.1 * (self._values[c.AVERAGE.code] - 1)))

    def _measure(self) -> tuple[np.ndarray, np.ndarray]:
        span, resolution = self._values[c.SPAN.code], self._values[c.RESOLUTION.code]
        points = int(self._values[c.SAMPLING.code])
        if points == 0:                       # AUTO: about 5 points per resolution width
            points = int(np.clip(span / resolution * 5 + 1, 101, 20001))
        wl = np.round(np.linspace(self._start_wl, self._stop_wl, points), 3)
        noise = self._rng.normal(0, 0.6 / np.sqrt(self._values[c.AVERAGE.code]), points)
        level = spectrum_dbm(self.spectrum, wl, resolution, FLOOR[self._sensitivity], noise)
        return wl, np.round(level, 3)

    def _start(self, kind: str) -> None:
        self._sweep = kind
        self._begin(self._clock())

    def _begin(self, t0: float) -> None:
        self._t0 = t0
        self._pending = self._measure()
        self._stb = 0                         # "at a start of measurement" (p. 9-60)

    def _stop(self) -> None:
        drawn = {t: self._trace(t) for t in c.TRACES}      # keep what was drawn so far
        self._traces.update(drawn)
        self._sweep, self._pending = "STOP", None

    def _advance(self) -> None:
        """Finish the sweeps that ended since the last call."""
        now = self._clock()
        while self._sweep != "STOP" and now >= self._t0 + self._duration():
            end = self._t0 + self._duration()
            if self._pending is not None:
                self._finish()
            if self._sweep == "SINGLE":
                self._sweep = "STOP"
                return
            start = max(end, self._t0 + self._values[c.SWEEP_INTERVAL.code])
            if start > now:                   # waiting for the next repeat sweep
                return
            # After a long pause only the newest sweep matters.
            self._begin(start if now - start < 2 * self._duration() else now)

    def _finish(self) -> None:
        pending, self._pending = self._pending, None
        for t in c.TRACES:
            if self._swept(t):
                self._traces[t] = self._after_sweep(t, *pending)
        if self._effect:
            self._raw_c = self._traces["C"]
            self._traces["C"] = (self._raw_c[0], self._effect_of(*self._raw_c))
        self._set_bits(c.STB_DT_RDY)
        if self._values[c.MARKER_AUTO_UPDATE.code]:
            self._fixed_markers = {n: (nm, self._level_at(nm)) for n, (nm, _old) in self._fixed_markers.items()}
        if self._values[c.AUTO_SEARCH.code]:
            self._search(self._search_kind)
        if self._values[c.AUTO_ANALYSIS.code] and self._selected:
            self._analyze(self._selected)
        plain = self._mode[self._active] <= 1             # not with HOLD, ROLL AVG, CALC, EFFECT (p. 5-6)
        if self._values[c.AUTO_CENTER.code] and plain:
            self._peak_to_center()
        if self._values[c.AUTO_REF.code] and plain:
            self._peak_to_ref()

    def _merged(self, t: str, new_wl: np.ndarray, new_level: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """SWEEP MKR L1-L2: only the part between line markers 1 and 2 is measured again."""
        if not self._values[c.SWEEP_BETWEEN_MARKERS.code] or not {1, 2} <= self._lines.keys():
            return new_wl, new_level
        wl, level = self._traces[t]
        if not np.array_equal(wl, new_wl):
            level = np.full(len(new_wl), NO_DATA)
        low, high = sorted((self._lines[1], self._lines[2]))
        return new_wl, np.where((new_wl >= low) & (new_wl <= high), new_level, level)

    def _trace(self, t: str) -> tuple[np.ndarray, np.ndarray]:
        """Trace memory. During a sweep the left part is already new, like on the screen.
        CALCULATE C follows A and B; EFFECT C shows its result when the sweep has ended (p. 5-80)."""
        if t == "C" and self._calculating:
            return self._calculated()
        if self._pending is None or not self._swept(t) or (t == "C" and self._effect):
            return self._traces[t]
        new_wl, new_level = self._after_sweep(t, *self._pending)
        done = int(len(new_wl) * min(1.0, (self._clock() - self._t0) / self._duration()))
        old = self._old_level(t, new_wl)
        return new_wl, np.concatenate([new_level[:done], old[done:]])

    def _old_level(self, t: str, wl: np.ndarray) -> np.ndarray:
        old_wl, old = self._traces[t]
        if len(old_wl) != len(wl) or not np.array_equal(old_wl, wl):
            return np.full(len(wl), NO_DATA)                # other axis: nothing old to show
        return old

    def _after_sweep(self, t: str, new_wl: np.ndarray, new_level: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """What a sweep writes into trace t: the new data, or MAX / MIN HOLD or ROLL AVG of it
        with the old data (p. 5-75, 5-77). Points without old data take the new value."""
        wl, new = self._merged(t, new_wl, new_level)
        mode = self._mode[t]
        if t == "C" or mode == 0:
            return wl, new
        old = self._old_level(t, wl)
        if mode == 2:
            out = np.maximum(old, new) if t == "A" else np.minimum(old, new)
        else:                                               # ROLL AVG n: W = W_old (n-1)/n + W_new / n
            n = mode - 3
            out = old * (n - 1) / n + new / n
        return wl, np.round(np.where(old <= NO_DATA + 1, new, out), 3)

    # ------------------------------------------------------------ trace modes
    @property
    def _calculating(self) -> bool:
        return 2 <= self._mode["C"] <= 6

    @property
    def _effect(self) -> bool:
        return self._mode["C"] == 7 or self._mode["C"] >= 10

    def _swept(self, t: str) -> bool:
        """The sweep writes into this trace (not FIX, not CALCULATE C)."""
        return self._mode[t] != 1 and not (t == "C" and self._calculating)

    def _calculated(self) -> tuple[np.ndarray, np.ndarray]:
        """CALCULATE C from A and B as they are now, on the wavelengths of A (p. 5-82, 5-83)."""
        (wa, la), (wb, lb) = self._trace("A"), self._trace("B")
        if not np.array_equal(wa, wb):
            lb = np.interp(wa, wb, lb, left=NO_DATA, right=NO_DATA) if len(wb) else np.full(len(wa), NO_DATA)
        return wa, calculate(self._mode["C"], la, lb)

    def _effect_of(self, wl: np.ndarray, level: np.ndarray) -> np.ndarray:
        """NORMALIZE C: the highest point becomes 0 dB. CURVE FIT C: the fitted curve (p. 5-84, 5-164)."""
        mode, valid = self._mode["C"], level > NO_DATA + 1
        if mode == 7:
            return np.round(np.where(valid, level - level[valid].max(), NO_DATA), 3) if valid.any() else level
        peaks = mode >= 110
        fit = curve_fit(wl, level, mode - (110 if peaks else 10), peaks, self._values[c.MODE_DIFFERENCE.code])
        return level if fit is None else fit

    def _set_mode(self, t: str, mode: int) -> None:
        if t == "C":
            if self._calculating:                           # the last result stays as the data of C
                self._traces["C"] = self._calculated()
            was_effect = self._effect
            self._mode["C"] = mode
            if not self._effect:
                self._raw_c = None
            else:
                if not was_effect:
                    self._raw_c = self._traces["C"]
                self._traces["C"] = (self._raw_c[0], self._effect_of(*self._raw_c))
            if mode != 1:
                self._c_db = mode in (2, 3, 7)
        self._mode[t] = mode

    def _fix(self, t: str) -> None:
        """FIX during a sweep keeps what is drawn. All three FIX: the sweep stops, WARNING (p. 5-74)."""
        self._traces[t] = self._trace(t)
        self._set_mode(t, 1)
        if self._sweep != "STOP" and all(m == 1 for m in self._mode.values()):
            self._stop()
            self._set_bits(c.STB_WARN)

    def _copy(self, src: str, dst: str) -> None:
        """TRACE A→B etc.: the target gets the data and becomes FIX (p. 5-80, 5-81)."""
        wl, level = self._trace(src)
        self._set_mode(dst, 1)
        self._traces[dst] = (wl.copy(), level.copy())
        if dst == "C":
            self._c_db = False

    def _set_trace_number(self, name: str, value: float) -> bool:
        """RAVA / RAVB (2 ... 100) and CVFTC / CVPKC (0 ... 99 dB): a trace mode with a number."""
        base = c.TRACE_NUMBER_BASE.get(name)
        if base is None:
            return False
        trace = name[-1]                                    # RAVA, RAVB, CVFTC, CVPKC
        command = next(d for d in c.trace_numbers(trace) if d.code == name)
        try:
            number = command.check(value)
        except c.RangeError:
            return False
        if number != int(number):
            return False
        self._set_mode(trace, base + int(number))
        return True

    # ---------------------------------------------------------------- display
    def _set_split(self, split: bool) -> None:
        """NORMAL / SPLIT: turning SPLIT on or off ends both holds (p. 5-86). The same mode
        again changes nothing here (VERIFY)."""
        if split != self._split:
            self._end_holds()
            self._split = split

    def _set_display(self, name: str, value: float) -> bool:
        """ULTRA / ULTRB / ULTRC (side of a trace) and UHLD / LHLD (hold of a side): 0 or 1."""
        if value not in (0, 1):
            return False
        on = bool(value)
        for t, command in c.SPLIT_POSITION.items():
            if name == command.code:
                if self._upper[t] != on:
                    self._upper[t] = on
                    if self._holds:                           # a new side ends the holds (p. 5-89)
                        self._end_holds()
                        self._set_bits(c.STB_WARN)
                return True
        if name not in (c.UPPER_HOLD.code, c.LOWER_HOLD.code):
            return False
        side = name == c.UPPER_HOLD.code
        if not self._split:
            self._set_bits(c.STB_WARN)                        # no upper or lower side (VERIFY)
        elif on and side not in self._holds:
            traces = [t for t in c.TRACES if self._upper[t] == side]
            self._holds[side] = {t: self._mode[t] for t in traces}
            for t in traces:
                if self._mode[t] != 1:
                    self._fix(t)
        elif not on:
            self._end_hold(side)
        return True

    def _end_holds(self) -> None:
        for side in list(self._holds):
            self._end_hold(side)

    def _end_hold(self, side: bool) -> None:
        """The traces of that side get back the mode they had before the hold (VERIFY). A trace
        whose mode was changed during the hold keeps it, with WARNING (p. 5-89 (11))."""
        for t, mode in self._holds.pop(side, {}).items():
            if self._mode[t] != 1:
                self._set_bits(c.STB_WARN)
            elif mode != 1:
                self._set_mode(t, mode)

    # ----------------------------------------------------------------- memory
    def _memory_operation(self, name: str, value: float) -> bool:
        """SAVEA / SAVEB / SAVEC and RCLA / RCLB / RCLC with a memory number 0 ... 31."""
        for operation, table in (("save", c.SAVE_TRACE), ("recall", c.RECALL_TRACE)):
            for t, command in table.items():
                if name != command.code:
                    continue
                try:
                    number = command.check(value)
                except c.RangeError:
                    return False
                if number != int(number):
                    return False
                if operation == "save":
                    self._save(t, int(number))
                else:
                    self._recall(t, int(number))
                return True
        return False

    def _save(self, t: str, number: int) -> None:
        wl, level = self._trace(t)
        self._memory[number] = (wl.copy(), level.copy(), t == "C" and self._c_db)

    def _recall(self, t: str, number: int) -> None:
        if number not in self._memory:
            self._set_bits(c.STB_WARN)                   # error 107: the memory holds no waveform
            return
        wl, level, db = self._memory[number]
        self._set_mode(t, 1)
        self._traces[t] = (wl.copy(), level.copy())
        if t == "C":
            self._c_db = db

    # --------------------------------------------------------------- actions
    def _peak_of_active(self) -> tuple[float, float]:
        wl, level = self._trace(self._active)
        i = int(np.argmax(level))
        return float(wl[i]), float(level[i])

    def _peak_to_center(self) -> None:
        self._values[c.CENTER.code] = round(min(1750.0, max(600.0, self._peak_of_active()[0])), 2)

    def _peak_to_ref(self) -> None:
        self._set_ref(self._peak_of_active()[1])

    def _set_ref(self, dbm: float) -> None:
        """The nearest allowed reference level."""
        if self._linear:
            watts = min(c.LINEAR_MAX_W, max(c.LINEAR_MIN_W, 10 ** (dbm / 10) / 1e3))
            self._ref_dbm = float(10 * np.log10(c.linear_level(watts).watts * 1e3))
        else:
            self._ref_dbm = round(float(min(20.0, max(-90.0, dbm))), 1)

    def _auto(self) -> None:
        """AUTO finds the signal, chooses the settings and repeats."""
        center, span, ref = {"FBG": (1550.0, 5.0, -10.0), "DFB laser": (1550.1, 5.0, 0.0),
                             "Broadband": (1550.0, 200.0, -20.0),
                             "FBG transmission": (1550.0, 10.0, -20.0),
                             "Notch filter": (1550.0, 5.0, -20.0), "FP laser": (1550.0, 12.0, -10.0)}[self.spectrum]
        self._values.update({c.CENTER.code: center, c.SPAN.code: span})
        self._ref_dbm, self._log_scale, self._linear = ref, 10.0, False
        self._start("AUTO")

    def _clear(self) -> None:
        for t in c.TRACES:
            wl, level = self._traces[t]
            self._traces[t] = (wl, np.full(len(level), NO_DATA))
        if self._raw_c is not None:
            self._raw_c = self._traces["C"]
