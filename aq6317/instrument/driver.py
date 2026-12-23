"""AQ6317 driver: checks ranges, builds commands, reads back, parses replies.

Plain blocking Python without Qt. In the program it runs only inside worker.py.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable, NamedTuple

import numpy as np

from aq6317.instrument import commands as c
from aq6317.instrument.transport import Transport, TransportTimeout

IDENTIFY_TIMEOUT_MS = 3000          # older units may not answer *IDN?
OPTIONAL_TIMEOUT_MS = 3000          # for codes that an older unit may not know
DATA_TIMEOUT_MS = 10_000            # 20001 points are about 180 KB
POLL_SECONDS = 0.2
SWEEP_CHECK_SECONDS = 2.0           # how often SWEEP? backs up the status byte
MODELS = ("AQ6317B", "AQ6317")      # the user's choice when *IDN? gets no answer (SPEC 3.4)
NOT_IDENTIFIED = "AQ6317 (not identified)"
# FBG report. O/E Land measures in transmission (Maria, 2026-12-22): SPEC WD NOTCH, 3 dB below the
# top (p. 5-183). In reflection: SPEC WD THRESH at 3 dB with K 1.00 gives the full width at half
# maximum (p. 8-9); MODE FIT OFF: the width ends on the 3 dB points. In both the center is the middle
# of the width. MARKERS: the values of the markers, like O/E Land's old program.
TRANSMISSION, REFLECTION, MARKERS = "transmission", "reflection", "markers"
FBG_SETUPS = (TRANSMISSION, REFLECTION, MARKERS)
UNEVEN_DB = 1.0                     # beside the dip: more than this below the highest level = warning
NO_DATA_DB = -200.0                 # the analyzer sends -210 for "no data"
FBG_THRESHOLD_DB = 3.0
FBG_K = 1.0


class InstrumentError(Exception):
    """The analyzer answered something unexpected or refused a command."""


class AnalysisResult(NamedTuple):
    """The last analysis run from the PC, as `ANA?` gave it."""
    kind: str                        # a width method (ENVELOPE ... NOTCH) or an ANALYSIS1 kind (POWER ...)
    threshold: float | None          # dB: TH of the width method (envelope: TH1); None for ANALYSIS1
    values: tuple[float, ...]        # in the order of the ANA? reply (GPIB_COMMANDS.md "ANA? replies");
                                     # POWER: power in dBm (converted from W in linear scale)


class FbgResult(NamedTuple):
    center_nm: float
    fwhm_nm: float
    loss_db: float | None            # highest level minus the bottom of the dip; None in reflection
    reflectivity_pct: float | None
    method: str                      # for the report


# Fields of the ANA? reply of each ANALYSIS1 kind (Table 9-4 5/17, 12/17, 13/17).
ANALYSIS1_FIELDS = {"POWER": 1, "FP-LD": 6, "DFB-LD": 5, "LED": 5}


# Soft-key value ids (model/state.py) of the PARAMETER settings.
PARAMETER_IDS = {c.ENVELOPE_TH1: "env_th1", c.ENVELOPE_TH2: "env_th2", c.ENVELOPE_K: "env_k",
                 c.THRESHOLD_TH: "thr_th", c.THRESHOLD_K: "thr_k", c.MODE_FIT: "mode_fit",
                 c.RMS_TH: "rms_th", c.RMS_K: "rms_k", c.PEAK_RMS_TH: "prm_th", c.PEAK_RMS_K: "prm_k",
                 c.NOTCH_TH: "notch_th", c.NOTCH_SIDE: "notch_side"}


@dataclass(frozen=True)
class Trace:
    name: str
    wavelength: np.ndarray           # nm
    level: np.ndarray                # dBm


# --------------------------------------------------------------------- parsing
def parse_number(reply: str, command: str) -> float:
    try:
        value = float(reply)
    except ValueError:
        raise InstrumentError(f"{command}: unexpected reply {reply[:40]!r}") from None
    if not np.isfinite(value):
        raise InstrumentError(f"{command}: unexpected reply {reply[:40]!r}")
    return value


def parse_data(reply: str, command: str) -> np.ndarray:
    """`<count>,<v1>,...,<vN>`: the first field is the point count, not data."""
    fields = reply.strip().split(",")
    try:
        count = int(fields[0])
        values = np.array([float(f) for f in fields[1:]])
    except ValueError:
        raise InstrumentError(f"{command}: unexpected reply {reply[:40]!r}") from None
    if count != len(values):
        raise InstrumentError(f"{command}: the analyzer announced {count} points but sent {len(values)}")
    if count == 0 or not np.all(np.isfinite(values)):
        raise InstrumentError(f"{command}: no usable data in the reply")
    return values


def parse_marker(reply: str, command: str) -> tuple[float, float]:
    """`****.***,+***.**` (LOG) or `****.***,*.***E+**` (linear, W) -> nm, dBm."""
    fields = reply.strip().split(",")
    if len(fields) != 2:
        raise InstrumentError(f"{command}: unexpected reply {reply[:40]!r}")
    return parse_number(fields[0], command), parse_level(fields[1], command)


def parse_level(text: str, command: str) -> float:
    """One level in dBm. With an exponent it is in W (linear scale)."""
    value = parse_number(text, command)
    return float(watts_to_dbm(value)) if "E" in text.upper() else value


def parse_fields(reply: str, count: int, command: str) -> tuple[float, ...]:
    """A reply of exactly `count` numbers separated by commas (`ANA?`)."""
    fields = reply.strip().split(",")
    if len(fields) != count:
        raise InstrumentError(f"{command}: expected {count} values, got {reply.strip()[:60]!r}")
    return tuple(parse_number(f, command) for f in fields)


def watts_to_dbm(watts: np.ndarray | float) -> np.ndarray:
    """Zero or negative power (possible in linear scale) becomes -210 dBm, the lowest level."""
    return np.maximum(10 * np.log10(np.maximum(np.asarray(watts, dtype=float), 1e-30) * 1e3), -210.0)


def reflectivity_pct(loss_db: float) -> float:
    """What a grating does not transmit it reflects: R = 1 - 10^(-loss/10)."""
    return 100.0 * (1.0 - 10 ** (-loss_db / 10))


def dip_edges(wl: np.ndarray, level: np.ndarray, line: float) -> tuple[float, float] | None:
    """Where the trace crosses `line` first, going out from its lowest point to each side."""
    low = int(np.argmin(level))
    edges = []
    for step in (-1, 1):
        i = low
        while 0 <= i < len(level) and level[i] < line:
            i += step
        if i == low or not 0 <= i < len(level):
            return None
        a, b = i - step, i                       # a is below the line, b is not
        edges.append(float(wl[a] + (line - level[a]) * (wl[b] - wl[a]) / (level[b] - level[a])))
    return edges[0], edges[1]


class AQ6317:
    def __init__(self, transport: Transport, log: Callable[[str], None] = lambda text: None,
                 warn: Callable[[str], None] = lambda text: None,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self._t = transport
        self._log, self._warn = log, warn
        self._clock, self._sleep = clock, sleep
        self._unsupported: set[str] = set()
        self._timeout_ms = DATA_TIMEOUT_MS
        self._sweep_seen = False
        self._next_check = 0.0
        self._held = 0                   # status bits read early, still to be reported by poll()
        self._relative_c = False         # trace C holds dB, not dBm (after A-B, B-A, NORMALIZE)
        self._memory_db: dict[int, bool] = {}     # memories saved from here: True = trace C in dB
        self._forget_markers()

    # --------------------------------------------------------------- connection
    def connect(self, address: int, timeout_ms: int, model: str = "") -> str:
        """Open, identify, set the data format. Returns the model name. `model`: the one chosen in
        the connection settings ("" = auto); it is used only when *IDN? gets no answer."""
        self._unsupported.clear()
        self._held = 0
        self._memory_db.clear()
        self._forget_markers()
        self._timeout_ms = timeout_ms
        self._t.open(address, timeout_ms)
        try:
            model = self._identify(model)
            self._write(f"{c.HEADER_OFF},{c.STRING_DELIMITER_COMMA},{c.BLOCK_DELIMITER_CRLF}")
            self._write(c.SRQ_ON)
            self._t.read_stb()                       # clear an old status byte (p. 9-61 (3))
            self._number(c.CENTER.query)             # proves that an OSA is listening
            return model
        except Exception:
            self._t.close()
            raise

    def disconnect(self) -> None:
        try:
            self._t.go_to_local()
        finally:
            self._t.close()

    def go_to_local(self) -> None:
        self._log("GTL (go to local)")
        self._t.go_to_local()

    def _identify(self, chosen: str = "") -> str:
        if chosen and chosen not in MODELS:
            raise ValueError(f"model {chosen!r} is not one of {', '.join(MODELS)}")
        try:
            reply = self._query(c.IDENTIFY, IDENTIFY_TIMEOUT_MS)
        except TransportTimeout:
            self._after_no_reply()
            if chosen:
                self._warn(f"No answer to *IDN? (normal for some older units); using the model "
                           f"chosen in Connection settings: {chosen}")
                return chosen
            self._warn("No answer to *IDN? (normal for some older units); model not known. "
                       "It can be chosen in Connection settings")
            return NOT_IDENTIFIED
        fields = [f.strip() for f in reply.split(",")]
        if len(fields) < 2 or not fields[1].startswith("AQ6317"):
            raise InstrumentError(f"This address is not an AQ6317: {reply.strip()[:60]!r}")
        if chosen and fields[1] != chosen:
            self._warn(f"The analyzer answers {fields[1]}; Connection settings say {chosen}. "
                       f"Using {fields[1]}")
        return fields[1]

    # ------------------------------------------------------------------ settings
    def set_center(self, nm: float) -> float:
        return self.set_number(c.CENTER, nm)

    def set_span(self, nm: float) -> float:
        return self.set_number(c.SPAN, nm)

    def set_start(self, nm: float) -> float:
        return self.set_number(c.START, nm)

    def set_stop(self, nm: float) -> float:
        return self.set_number(c.STOP, nm)

    def set_ref_level(self, dbm: float) -> float:
        return self.set_number(c.REF_LEVEL, dbm)

    def set_log_scale(self, db_per_div: float) -> float:
        return self.set_number(c.LOG_SCALE, db_per_div)

    def set_resolution(self, nm: float) -> float:
        return self.set_number(c.RESOLUTION, nm)

    def set_average(self, times: int) -> float:
        return self.set_number(c.AVERAGE, times)

    def set_sampling(self, points: int) -> float:
        """0 = AUTO."""
        return self.set_number(c.SAMPLING, points)

    def set_sensitivity(self, name: str) -> None:
        self.set_choice(c.SENSITIVITY, name)

    def set_number(self, command: c.Number, value: float) -> float:
        """Send, then read back: the analyzer ignores wrong codes without any message."""
        text = command.set(value)                    # raises RangeError before sending
        wanted = command.check(value)
        self._write(text)
        actual = self._number(command.query)
        if abs(actual - wanted) > 0.5 * 10 ** -command.decimals:
            self._warn(f"{command.label or command.code}: asked for {wanted:g}, "
                       f"the analyzer uses {actual:g} {command.unit}")
        return actual

    def set_linear_ref(self, watts: float) -> float:
        """Reference level in linear scale (pW to mW). Returns the level in W."""
        level = c.linear_level(watts)
        self._write(level.code)
        actual = self._linear_ref()
        if abs(actual - level.watts) > 0.006 * level.watts:
            self._warn(f"Reference level: asked for {level.text} {level.unit}, "
                       f"the analyzer uses {actual / level.unit_w:.3g} {level.unit}")
        return actual

    def execute(self, code: str) -> None:
        """Run a code without a value (PEAK to CENTER and so on). Only codes from commands.ACTIONS."""
        if code not in c.ACTIONS:
            raise ValueError(f"{code!r} is not an action code of commands.py")
        if code in (c.MARKER_TO_CENTER, c.MARKER_TO_REF, c.NEXT_SEARCH, c.NEXT_RIGHT, c.NEXT_LEFT):
            self._need_marker()
        elif code == c.LINE_MARKERS_TO_SPAN:
            self._need_lines()
        search = code in (c.PEAK_SEARCH, c.BOTTOM_SEARCH)
        if search:
            self._marker_unit_nm()
        self._write(code)
        if search:                                   # these put the moving marker on the trace
            self._moving = True
        if code in (c.PEAK_SEARCH, c.BOTTOM_SEARCH, c.NEXT_SEARCH, c.NEXT_RIGHT, c.NEXT_LEFT):
            self._analysis = None                    # the data area shows the marker again

    def set_pulse_mode(self, name: str) -> None:
        """LPF or EXT TRG. Only valid in pulse light measurement."""
        code = {"LPF": c.PULSE_LPF, "EXT TRG": c.PULSE_EXT_TRIGGER}.get(name)
        if code is None:
            raise c.RangeError(f"pulse mode {name!r} is not one of LPF, EXT TRG")
        self.execute(code)
        actual = c.PULSE_REPLIES.get(int(self._number(c.PULSE_MODE_QUERY)))
        if actual != name:
            self._warn(f"Pulse mode: asked for {name}, the analyzer uses {actual or 'PEAK HOLD'}")

    # ------------------------------------------------------------------- markers
    # The manual does not say what `MKR?` answers when no marker is set (VERIFY in
    # GPIB_COMMANDS.md). So the driver remembers what the PC has set and asks only for that.
    def _forget_markers(self) -> None:
        self._moving = False
        self._fixed: dict[int, tuple[float, float]] = {}     # number -> (nm, dBm), last reply
        self._lines: set[int] = set()
        self._nm_sent = False
        self._auto_update = False
        self._auto_search = False
        self._guessed = False           # moving marker assumed from AUTO SEARCH in REPEAT, not yet seen
        self._analysis: AnalysisResult | None = None
        self._selected: str | None = None   # the analysis last run from the PC (AUTO ANALYSIS repeats it)
        self._auto_analysis = False
        self._result_due = False        # a sweep ended with AUTO ANALYSIS: read ANA? again
        self._auto_failed = False       # AUTO ANALYSIS gave no result: stop asking until the next sweep end

    def _sweep_done(self) -> None:
        """A sweep has ended: AUTO SEARCH set the moving marker, AUTO ANALYSIS made a new result."""
        if self._auto_search:
            self._marker_unit_nm()
            self._moving = True
            self._analysis = None
        if self._auto_analysis and self._selected:
            self._result_due, self._auto_failed = True, False

    def _sweeps_running(self) -> None:
        """REPEAT / AUTO: the next sweep clears DT RDY at once (p. 9-60), so a sweep end is never
        seen. Assume one happened: look for the AUTO SEARCH marker and the AUTO ANALYSIS result."""
        if self._auto_search:
            self._analysis = None                    # each sweep's search puts the marker in the data area
            if not self._moving:
                self._marker_unit_nm()
                self._moving = self._guessed = True
        if self._auto_analysis and self._selected and not self._auto_failed:
            self._result_due = True

    def _need_marker(self) -> None:
        if not self._moving:
            raise InstrumentError("No moving marker. Press MARKER first")

    def _need_lines(self) -> None:
        if not {1, 2} <= self._lines:
            raise InstrumentError("Set LINE MARKER 1 and LINE MARKER 2 first")

    def _marker_unit_nm(self) -> None:
        """Marker replies must be in nm, not THz. Sent once, before the first marker."""
        if not self._nm_sent:
            self._write(c.MARKER_UNIT.set("nm"))
            self._nm_sent = True

    def set_marker(self, nm: float) -> None:
        """Moving marker. The analyzer puts it on a point of the active trace."""
        text = c.MARKER.set(nm)
        self._marker_unit_nm()
        self._write(text)
        self._moving = True
        self._analysis = None

    def set_fixed_marker(self, number: int) -> None:
        """Put fixed marker 1 to 200 where the moving marker is."""
        text = c.SET_FIXED_MARKER.set(number)
        self._need_marker()
        self._write(text)
        n = int(number)
        self._fixed[n] = self._read_marker(c.fixed_marker_query(n))
        self._analysis = None                        # the data area shows the markers again

    def set_marker_1_2(self) -> None:
        """SET MARKER 1&2: number 1 if it is free, else number 2 (manual p. 5-33 (4))."""
        self.set_fixed_marker(2 if 1 in self._fixed else 1)

    def clear_fixed_marker(self, number: int) -> None:
        text = c.CLEAR_FIXED_MARKER.set(number)
        if int(number) not in self._fixed:       # the analyzer would clear the moving marker (p. 5-37)
            raise InstrumentError(f"Marker {int(number)} is not set")
        self._write(text)
        del self._fixed[int(number)]
        self._analysis = None

    def clear_markers(self) -> None:
        """Moving marker and all fixed markers."""
        self._write(c.CLEAR_MARKERS)
        self._moving = False
        self._fixed.clear()
        self._analysis = None

    def set_line_marker(self, number: int, value: float) -> None:
        """1, 2: wavelength in nm. 3, 4: level in dBm, LOG scale only."""
        command = {1: c.LINE_MARKER_1, 2: c.LINE_MARKER_2, 3: c.LINE_MARKER_3, 4: c.LINE_MARKER_4}[number]
        text = command.set(value)
        if number >= 3 and self._number(c.LOG_SCALE.query) == 0:
            raise InstrumentError(f"{command.label} can be set in LOG scale only")
        self._marker_unit_nm()
        self._write(text)
        self._lines.add(number)

    def clear_line_markers(self) -> None:
        self._write(c.CLEAR_LINE_MARKERS)
        self._lines.clear()

    def set_marker_digits(self, digits: int) -> None:
        """1 to 3 decimals for marker levels. 3 also needs 3 decimals in the data."""
        self.set_number(c.MARKER_DIGITS, int(digits) - 1)
        self._write(c.LEVEL_DECIMALS[3 if int(digits) == 3 else 2])

    def _read_marker(self, query: str) -> tuple[float, float]:
        return parse_marker(self._query(query), query)

    def _marker_or_gone(self, query: str, quiet: bool = False) -> tuple[float, float] | None:
        """None = no reply: the marker was cleared on the analyzer itself. Do not ask for it again.
        quiet: the marker was only assumed (AUTO SEARCH in REPEAT), so no reply is no surprise."""
        try:
            return self._read_marker(query)
        except TransportTimeout:
            self._after_no_reply()
            if not quiet:
                self._warn(f"{query}: no reply. The marker is no longer set on the analyzer")
            return None

    def read_markers(self, all_fixed: bool = True) -> dict[str, Any]:
        """Markers as fields of InstrumentState. A fixed marker changes only with MKR AUTO UPDATE."""
        markers: dict[str, tuple[float, float]] = {}
        if self._moving:
            value = self._marker_or_gone(c.MARKER_QUERY, quiet=self._guessed)
            self._guessed = False
            if value is None:
                self._moving = False
            else:
                markers[""] = value
        if all_fixed:
            replies = {n: self._marker_or_gone(c.fixed_marker_query(n)) for n in self._fixed}
            self._fixed = {n: value for n, value in replies.items() if value is not None}
        markers.update({f"{n:02d}": value for n, value in sorted(self._fixed.items())})
        lines = {}
        for n in sorted(self._lines):
            query = {1: c.LINE_MARKER_1.query, 2: c.LINE_MARKER_2.query, **c.LINE_LEVEL_QUERIES}[n]
            lines[f"L{n}"] = parse_level(self._query(query).strip(), query)
        return {"markers": markers, "line_markers": lines}

    # ------------------------------------------------------------------ analysis
    # The manual does not say what `ANA?` answers before any analysis or after a failed one, so
    # it is asked only after an analysis that this program ran (or AUTO ANALYSIS repeated).
    def measure_width(self, method: str) -> AnalysisResult:
        """SPEC WD: choose the method (ENVELOPE ... NOTCH); the analyzer measures at once."""
        if method not in c.WIDTH_METHODS:
            raise c.RangeError(f"spectral width method {method!r} is not one of {', '.join(c.WIDTH_METHODS)}")
        return self._run(method, c.SPECTRAL_WIDTH.set(c.WIDTH_METHODS.index(method)))

    def set_spec_threshold(self, value: float) -> AnalysisResult:
        """SPEC THR: the threshold of the selected method, then measure (p. 5-48)."""
        method = self.width_method()
        code, setting = c.WIDTH_THRESHOLDS[method]
        wanted = setting.check(value)                # raises RangeError before sending
        if code is None:                             # NOTCH: no code that sets and measures
            self.set_number(c.NOTCH_TH, wanted)
            result = self._run(method, c.SPECTRAL_WIDTH.set(c.WIDTH_METHODS.index(method)))
        else:
            result = self._run(method, code.set(wanted))
            if abs(result.threshold - wanted) > 0.5 * 10 ** -setting.decimals + 1e-9:
                self._warn(f"SPEC THR: asked for {wanted:g}, the analyzer uses {result.threshold:g} dB")
        return result

    def run_analysis1(self, kind: str) -> AnalysisResult:
        """ANALYSIS1 POWER, FP-LD, DFB-LD or LED on the active trace."""
        if kind not in c.ANALYSIS1:
            raise c.RangeError(f"ANALYSIS1 {kind!r} is not one of {', '.join(c.ANALYSIS1)}")
        return self._run(kind, c.ANALYSIS1[kind])

    def measure_fbg(self, setup: str) -> FbgResult:
        """FBG report (SPEC 3.4) on the active trace. The analyzer keeps the settings, as if they were
        set on its keys; they are changed only if they differ."""
        if setup == TRANSMISSION:
            return self._fbg_transmission()
        if setup == MARKERS:
            return self._fbg_markers()
        if setup != REFLECTION:
            raise ValueError(f"unknown FBG setup {setup!r}")
        try:
            r = self._fbg_peak()
        except InstrumentError as e:
            raise InstrumentError(f"{e}. The reflection setup needs a peak on the active trace") from None
        return FbgResult(r.values[0], r.values[1], None, None,
                         f"reflection, SPEC WD THRESH {r.threshold:.2f} dB, K {FBG_K:.2f}")

    def _fbg_transmission(self) -> FbgResult:
        if abs(self._number(c.NOTCH_TH.query) - FBG_THRESHOLD_DB) > 0.5 * 10 ** -c.NOTCH_TH.decimals:
            self.set_number(c.NOTCH_TH, FBG_THRESHOLD_DB)
        if int(self._number(c.NOTCH_SIDE.query)):
            self.set_toggle(c.NOTCH_SIDE, "PEAK")
        try:
            r = self.measure_width("NOTCH")
        except InstrumentError as e:
            raise InstrumentError(f"{e}. The transmission setup needs a dip on the active trace") from None
        center, width = r.values
        trace = self.read_trace(c.TRACES[int(self._number(c.ACTIVE_TRACE.query))])
        valid = trace.level > NO_DATA_DB
        inside = np.abs(trace.wavelength - center) <= width / 2
        top = float(trace.level[valid].max()) if np.any(valid) else 0.0
        own = dip_edges(trace.wavelength, trace.level, top - FBG_THRESHOLD_DB)
        if own is None or not np.any(valid & inside):   # a peak: the analyzer may still give a number
            raise InstrumentError("The trace is not a dip with both 3 dB points on the screen. The transmission "
                                  "setup needs a dip. If a side is more than 3 dB lower, use the Markers setup")
        loss = top - float(trace.level[valid & inside].min())
        if np.any(inside & ~valid):
            self._warn("The bottom of the dip is below what the analyzer can measure: the loss is at least "
                       f"{loss:.2f} dB. A higher sensitivity can help")
        self._check_shoulders(trace, center, width, top, own)
        return FbgResult(center, width, loss, reflectivity_pct(loss),
                         f"transmission, SPEC WD NOTCH {r.threshold:.2f} dB")

    def _check_shoulders(self, trace: Trace, center: float, width: float, top: float,
                         own: tuple[float, float]) -> None:
        """The analyzer takes the outermost points 3 dB below the higher side (p. 5-183). When the light
        source is not flat, those can lie on the slope beside the dip and the width comes out too wide."""
        wl, level = trace.wavelength, trace.level
        step = float(wl[-1] - wl[0]) / max(1, len(wl) - 1)
        left, right = center - width / 2, center + width / 2
        beside = [level[(wl >= left - width) & (wl <= left)], level[(wl >= right) & (wl <= right + width)]]
        lower = max((top - float(side.max()) for side in beside if len(side)), default=0.0)
        if lower > UNEVEN_DB or abs((own[1] - own[0]) - width) > max(3 * step, 0.05 * width):
            self._warn(f"The trace is uneven beside the dip (up to {lower:.1f} dB): the width {width:.3f} nm may be "
                       "wrong. Check it on the screen, or place markers and use the Markers setup")

    def _fbg_markers(self) -> FbgResult:
        """Marker 1 at the bottom of the dip, marker 2 on the highest transmission, line markers L1 and
        L2 on the 3 dB points. They may also have been set on the analyzer itself."""
        self._marker_unit_nm()
        bottom, top = (self._asked_marker(c.fixed_marker_query(n), f"fixed marker {n}", parse_marker)[1]
                       for n in (1, 2))
        left, right = (self._asked_marker(d.query, f"line marker {n} (L{n})", parse_number)
                       for n, d in ((1, c.LINE_MARKER_1), (2, c.LINE_MARKER_2)))
        left, right = sorted((left, right))
        if left <= 0 or right <= left:
            raise InstrumentError("Set line markers 1 and 2 on the two 3 dB points")
        if top <= bottom:
            raise InstrumentError("Marker 1 must be at the bottom of the dip and marker 2 on the highest level")
        loss = top - bottom
        return FbgResult((left + right) / 2, right - left, loss, reflectivity_pct(loss),
                         "transmission, markers 1, 2 and L1, L2")

    def _asked_marker(self, query: str, name: str, parse: Callable[[str, str], Any]) -> Any:
        try:
            return parse(self._query(query, min(OPTIONAL_TIMEOUT_MS, self._timeout_ms)), query)
        except TransportTimeout:
            self._after_no_reply()
            raise InstrumentError(f"Set {name} first: marker 1 at the bottom of the dip, marker 2 on the "
                                  "highest level, L1 and L2 on the 3 dB points") from None

    def _fbg_peak(self) -> AnalysisResult:
        if abs(self._number(c.THRESHOLD_K.query) - FBG_K) > 0.5 * 10 ** -c.THRESHOLD_K.decimals:
            self.set_number(c.THRESHOLD_K, FBG_K)
        if int(self._number(c.MODE_FIT.query)):
            self.set_toggle(c.MODE_FIT, "OFF")
        return self._run("THRESH", c.WIDTH_THRESHOLD.set(FBG_THRESHOLD_DB))

    def width_method(self) -> str:
        reply = int(self._number(c.SPECTRAL_WIDTH.query))
        if not 0 <= reply < len(c.WIDTH_METHODS):
            raise InstrumentError(f"{c.SPECTRAL_WIDTH.query}: unexpected reply {reply}")
        return c.WIDTH_METHODS[reply]

    def _run(self, kind: str, text: str) -> AnalysisResult:
        """Send the code that analyzes, then read the result.

        SWEEP? comes first: the analyzer works through its input in order, so after that reply the
        analysis is done and a WARN bit (nothing to analyze) is already set."""
        name = f"SPEC WD {kind}" if kind in c.WIDTH_METHODS else f"ANALYSIS1 {kind}"
        self._analysis = None
        self._held |= self.poll() & c.STB_DT_RDY     # old bits must not be taken for this analysis
        self._marker_unit_nm()                       # ANA? gives THz when the marker is in THz
        self._write(text)
        self.sweep_state()
        stb = self.poll()
        self._held |= stb & c.STB_DT_RDY             # a sweep end belongs to the sweep watcher
        if stb & c.STB_CMDERR:
            raise InstrumentError(f"{name}: the analyzer refused {text} (command error)")
        if stb & c.STB_WARN:
            why = "no width at this threshold" if kind in c.WIDTH_METHODS else "nothing to analyze"
            raise InstrumentError(f"{name}: no result. The trace has {why}")
        self._selected = kind
        self._result_due = self._auto_failed = False
        self._analysis = self._read_result(kind)
        return self._analysis

    def _read_result(self, kind: str) -> AnalysisResult:
        if kind in c.WIDTH_METHODS:
            threshold = self._number(c.WIDTH_THRESHOLDS[kind][1].query)
            values = parse_fields(self._query(c.ANALYSIS_QUERY), 2 if kind == "NOTCH" else 3, c.ANALYSIS_QUERY)
            return AnalysisResult(kind, threshold, values)
        reply = self._query(c.ANALYSIS_QUERY)
        if kind == "POWER":                          # PDBM ±***.** or PLNW *.***E±** (W)
            return AnalysisResult(kind, None, (parse_level(reply.strip(), c.ANALYSIS_QUERY),))
        return AnalysisResult(kind, None, parse_fields(reply, ANALYSIS1_FIELDS[kind], c.ANALYSIS_QUERY))

    def _auto_result(self) -> None:
        """AUTO ANALYSIS: the analyzer ran the selected analysis again after the sweep."""
        if not self._result_due or self._selected is None:
            return
        self._result_due = False
        try:
            self._analysis = self._read_result(self._selected)
        except (TransportTimeout, InstrumentError) as e:
            if isinstance(e, TransportTimeout):
                self._after_no_reply()
            self._analysis, self._auto_failed = None, True
            self._warn(f"AUTO ANALYSIS: no result after the sweep ({e})")

    def _read_width_settings(self, key_values: dict[str, str], options: dict[str, str]) -> None:
        """The method and the settings of its PARAMETER menu (only that one: fewer queries)."""
        number = self._optional(c.SPECTRAL_WIDTH.query)
        if number is None or not 0 <= number < len(c.WIDTH_METHODS):
            return
        method = c.WIDTH_METHODS[number]
        key_values["spec_width_method"] = method
        for d in c.WIDTH_PARAMETERS[method]:
            if isinstance(d, c.Toggle):
                value = self._optional(d.query)
                if value is not None:
                    options[PARAMETER_IDS[d]] = d.names[1 if value else 0]
                continue
            reply = self._ask_optional(d.query)
            if reply is None:
                continue
            number = parse_number(reply, d.query)
            key_values[PARAMETER_IDS[d]] = f"{number:.{d.decimals}f}{d.unit}"
            if d is c.WIDTH_THRESHOLDS[method][1]:
                key_values["spec_threshold"] = key_values[PARAMETER_IDS[d]]

    def set_toggle(self, command: c.Toggle, name: str) -> None:
        if name == "ON" and command in (c.SWEEP_BETWEEN_MARKERS, c.SEARCH_BETWEEN_MARKERS):
            self._need_lines()
        if name == "ON" and command is c.AUTO_ANALYSIS and self._selected is None:
            raise InstrumentError("Run SPEC WD or ANALYSIS1 first: AUTO ANALYSIS repeats it after each sweep")
        text = command.set(name)
        display = command in c.SPLIT_POSITION.values() or command in (c.UPPER_HOLD, c.LOWER_HOLD)
        if display:
            self._report_warning("")                    # an older WARN must not get the reason below
        self._write(text)
        actual = int(self._number(command.query))
        if actual != command.names.index(name):
            self._warn(f"{command.code}: the analyzer did not accept {name}")
        if command is c.AUTO_ANALYSIS:               # it switches AUTO SEARCH off and back (p. 5-48)
            self._auto_analysis, self._auto_failed = bool(actual), False
        elif command is c.AUTO_SEARCH:
            self._auto_search = bool(actual)
        elif display and command in c.SPLIT_POSITION.values():
            self._report_warning("a trace changed side, so UPPER / LOWER HOLD ended")
        elif display:
            self._report_warning("a trace mode was changed during the hold, or the display is not split")

    def set_choice(self, command: c.Choice, name: str) -> None:
        self._write(command.set(name))
        actual = command.replies.get(int(self._number(command.query)))
        if actual != name:
            self._warn(f"{command.query[:-1]}: asked for {name}, the analyzer uses {actual}")
        if command is c.DISPLAY_MODE:
            self._report_warning("")

    # ------------------------------------------------------------------- traces
    def set_trace_mode(self, trace: str, code: str) -> None:
        """WRITE, FIX, MAX / MIN HOLD, CALCULATE C, NORMALIZE C. TRx? tells whether it was taken."""
        if trace not in c.TRACES or code not in c.trace_codes(trace):
            raise c.RangeError(f"{code!r} is not a mode of trace {trace}")
        self._write(code)
        self._check_mode(trace, c.TRACE_MODE_REPLY[code], code)

    def set_trace_number(self, trace: str, command: c.Number, value: float) -> None:
        """ROLL AVG A / B (2 ... 100 times), CURVE FIT C and CURVE FIT PK C (0 ... 99 dB)."""
        if trace not in c.TRACES or command not in c.trace_numbers(trace):
            raise c.RangeError(f"{command.code} is not a setting of trace {trace}")
        text = command.set(value)                    # raises RangeError before sending
        self._write(text)
        self._check_mode(trace, c.TRACE_NUMBER_BASE[command.code] + int(command.check(value)), text)

    def copy_trace(self, source: str, target: str) -> None:
        """TRACE A→B and so on. The target becomes FIX (p. 5-80)."""
        code = c.COPY_TRACE.get((source, target))
        if code is None:
            raise c.RangeError(f"no copy from trace {source!r} to trace {target!r}")
        self._write(code)
        if target == "C":
            self._relative_c = False                 # A and B hold dBm
        self._check_mode(target, c.TRACE_MODE_REPLY[c.TRACE_FIX[target]], code)

    def set_trace_shown(self, trace: str, shown: bool) -> None:
        if trace not in c.TRACES:
            raise c.RangeError(f"unknown trace {trace!r}")
        code = (c.TRACE_DISPLAY if shown else c.TRACE_BLANK)[trace]
        self._write(code)
        actual = self._optional(c.TRACE_DISPLAY_QUERY[trace])
        if actual is not None and bool(actual) != shown:
            self._warn(f"TRACE {trace}: the analyzer did not take {code}")

    def set_active_trace(self, trace: str) -> None:
        if trace not in c.TRACES:
            raise c.RangeError(f"unknown trace {trace!r}")
        self.set_number(c.ACTIVE_TRACE, c.TRACES.index(trace))

    # ------------------------------------------------------------------ display
    def set_label(self, text: str) -> None:
        """LABEL: the text in the top line of the screen. Empty text clears it (LBLCL)."""
        code = c.label_code(text) if text else c.CLEAR_LABEL      # raises RangeError before sending
        self._write(code)
        actual = self._optional_text(c.LABEL_QUERY)
        if actual is not None and actual.rstrip() != text.rstrip():
            self._warn(f"LABEL: asked for {text!r}, the analyzer shows {actual!r}")

    def clear_graph(self) -> None:
        """GRAPH CLEAR: traces A, B and C get no data (p. 5-88)."""
        self._write(c.CLEAR_GRAPH)

    # ------------------------------------------------------------------- memory
    def save_trace(self, trace: str, number: float) -> bool:
        """SAVE A / B / C → MEM 0 ... 31. There is no query: the status byte shows a refusal."""
        command = c.SAVE_TRACE.get(trace)
        if command is None:
            raise c.RangeError(f"unknown trace {trace!r}")
        text = command.set(number)                      # raises RangeError before sending
        self._report_warning("")                        # an older WARN must not count for this code
        self._write(text)
        if self._report_warning(f"memory {int(command.check(number))} was not written"):
            return False
        self._memory_db[int(command.check(number))] = trace == "C" and self._relative_c
        return True

    def recall_trace(self, trace: str, number: float) -> bool:
        """RECALL MEM 0 ... 31 → A / B / C. An empty memory gives WARNING (error 107)."""
        command = c.RECALL_TRACE.get(trace)
        if command is None:
            raise c.RangeError(f"unknown trace {trace!r}")
        text = command.set(number)
        self._report_warning("")                        # an older WARN must not count for this code
        self._write(text)
        n = int(command.check(number))
        if self._report_warning(f"memory {n} holds no waveform, trace {trace} is unchanged"):
            return False
        if trace == "C":                    # dB or dBm: known only for memories saved from here (VERIFY)
            self._relative_c = self._memory_db.get(n, False)
        return True

    def _read_display(self, state: dict[str, Any], options: dict[str, str], key_values: dict[str, str]) -> None:
        """NORMAL / SPLIT, the side of each trace, the holds, the noise mask and the label."""
        mode = self._optional(c.DISPLAY_MODE.query)
        if mode is not None:
            options["display_mode"] = c.DISPLAY_MODE.replies.get(mode, "NORMAL")
        if options.get("display_mode") == "SPLIT":     # the sides and holds matter only here
            for t, command in c.SPLIT_POSITION.items():
                side = self._optional(command.query)
                if side in (0, 1):
                    options[f"split_{t.lower()}"] = command.names[side]
            for option, command in (("upper_hold", c.UPPER_HOLD), ("lower_hold", c.LOWER_HOLD)):
                hold = self._optional(command.query)
                if hold in (0, 1):
                    options[option] = command.names[hold]
        else:
            options["upper_hold"] = options["lower_hold"] = "OFF"   # NORMAL ends both (p. 5-86)
        mask = self._optional(c.NOISE_MASK.query)
        if mask is not None:
            off = mask == -999
            key_values["noise_mask"] = "OFF" if off else f"{mask}dBm"
            state["noise_mask_dbm"] = None if off else float(mask)
        line = self._optional(c.MASK_LINE.query)
        if line in (0, 1):
            options["mask_line"] = c.MASK_LINE.names[line]
        label = self._optional_text(c.LABEL_QUERY)
        if label is not None:
            state["label"] = label.rstrip()

    def _check_mode(self, trace: str, wanted: int, text: str) -> None:
        actual = self._optional(c.TRACE_MODE_QUERY[trace])
        if actual is None:
            return
        if trace == "C" and actual != 1:             # FIX keeps what C holds
            self._relative_c = c.trace_mode_name("C", actual) in c.RELATIVE_C
        if actual != wanted:
            self._warn(f"TRACE {trace}: the analyzer did not take {text} "
                       f"(it reports {c.trace_mode_name(trace, actual)})")

    def read_state(self, quick: bool = False) -> dict[str, Any]:
        """Settings shown on the screen, as fields of model.state.InstrumentState.

        quick=True asks only what can change by itself during a sweep (AUTO CENTER, AUTO REF
        LEVEL): sweep state, center, span, level. That keeps the live refresh short.
        """
        if not quick:                    # a CMDERR of an earlier command must not count for a query here
            self._held |= self._t.read_stb()
        # The screen edges, not center and span: SPAN? has one decimal only, which would move the
        # edges by up to 0.05 nm. STAWL? and STPWL? have two.
        start, stop = self._number(c.START.query), self._number(c.STOP.query)
        state: dict[str, Any] = {
            "center_nm": round((start + stop) / 2, 3), "span_nm": round(stop - start, 3),
            "sweep_state": self.sweep_state(),
        }
        if state["sweep_state"] in ("REPEAT", "AUTO"):
            self._sweeps_running()
        options: dict[str, str] = {}

        scale = self._number(c.LOG_SCALE.query)      # 0 = linear scale
        options["level_scale"] = "LOG" if scale else "LIN"
        if scale:
            state["scale_db_div"] = scale
        state["ref_level_w"] = self._ref_level_w()
        state["ref_level_dbm"] = round(float(watts_to_dbm(state["ref_level_w"])), 1)
        state.update(self.read_markers(all_fixed=not quick or self._auto_update))
        self._auto_result()
        state["analysis"] = self._analysis
        if quick:
            return {**state, "options": options}
        state.update({
            "resolution_nm": self._number(c.RESOLUTION.query),
            "average": int(self._number(c.AVERAGE.query)),
            "sampling_points": int(self._number(c.SAMPLING.query)),
        })
        options["sampling_mode"] = "MANU" if state["sampling_points"] else "AUTO"

        sensitivity = self._optional(c.SENSITIVITY.query)
        if sensitivity is not None:
            state["sensitivity"] = c.SENSITIVITY.replies.get(sensitivity, "?")
        for option, command in (("auto_center", c.AUTO_CENTER), ("auto_ref", c.AUTO_REF),
                                ("x_unit", c.X_UNIT), ("level_unit", c.LEVEL_UNIT),
                                ("resolution_correct", c.RESOLUTION_CORRECTION),
                                ("meas_wl", c.WAVELENGTH_BASIS),
                                ("sweep_mkr", c.SWEEP_BETWEEN_MARKERS),
                                ("search_l1l2", c.SEARCH_BETWEEN_MARKERS),
                                ("multi_marker", c.MULTI_MARKER), ("marker_diff", c.MARKER_DIFFERENCE),
                                ("marker_update", c.MARKER_AUTO_UPDATE),
                                ("auto_search", c.AUTO_SEARCH), ("auto_analysis", c.AUTO_ANALYSIS)):
            value = self._optional(command.query)
            if value is not None:
                options[option] = command.names[1 if value else 0]
        self._auto_update = options.get("marker_update") == "ON"
        self._auto_search = options.get("auto_search") == "ON"
        self._auto_analysis = options.get("auto_analysis") == "ON"
        kind = self._optional(c.SEARCH_KIND_QUERY)
        if kind in c.SEARCH_KINDS:
            options["search_kind"] = c.SEARCH_KINDS[kind]
        light = self._optional(c.LIGHT_MODE.query)
        if light is not None:
            options["light_mode"] = c.LIGHT_MODE.replies.get(light, "CW")
            if options["light_mode"] == "PLS":
                pulse = self._optional(c.PULSE_MODE_QUERY)
                options["pulse_mode"] = c.PULSE_REPLIES.get(pulse, "PEAK HOLD") if pulse is not None else "LPF"
        key_values: dict[str, str] = {}
        for name, command in (("sweep_interval", c.SWEEP_INTERVAL), ("zero_span_time", c.ZERO_SPAN_TIME)):
            seconds = self._optional(command.query)
            if seconds is not None:
                key_values[name] = "MINIMUM" if seconds == 0 else f"{seconds}s"
        digits = self._optional(c.MARKER_DIGITS.query)
        if digits is not None:
            key_values["level_digit"] = str(digits + 1)
        key_values["mode_diff"] = f"{self._number(c.MODE_DIFFERENCE.query):.2f}dB"
        self._read_width_settings(key_values, options)
        if self._selected in c.ANALYSIS1:              # the analyzer has no query for this choice
            options["analysis_kind"], key_values["analysis1"] = "ANALYSIS1", self._selected
        elif self._selected is not None:
            options["analysis_kind"] = "SPEC WD"
        if self._selected == "POWER":
            key_values["pwr_offset"] = f"{self._number(c.POWER_OFFSET.query):.2f}dB"
        active = self._optional(c.ACTIVE_TRACE.query)
        if active is not None and 0 <= active < len(c.TRACES):
            options["active_trace"] = c.TRACES[active]

        modes, shown = {}, {}
        for t in c.TRACES:
            mode = self._optional(c.TRACE_MODE_QUERY[t])
            if mode is not None:
                modes[t] = c.trace_mode_name(t, mode)
                self._trace_number_values(t, mode, key_values)
            on = self._optional(c.TRACE_DISPLAY_QUERY[t])
            if on is not None:
                shown[t] = bool(on)
        if modes.get("C", "FIX") != "FIX":           # FIX keeps what C holds: dB after A-B, B-A, NORMALIZE
            self._relative_c = modes["C"] in c.RELATIVE_C
        self._read_display(state, options, key_values)
        return {**state, "trace_mode": modes, "trace_shown": shown, "options": options,
                "key_values": key_values, "c_relative": self._relative_c}

    @staticmethod
    def _trace_number_values(trace: str, mode: int, key_values: dict[str, str]) -> None:
        """The number of ROLL AVG and CURVE FIT is only in the TRx? reply (3 + n, 10 + n, 110 + n)."""
        if trace in c.ROLLING_AVERAGE and mode >= 3:
            key_values[f"roll_avg_{trace.lower()}"] = str(mode - 3)
        elif trace == "C" and 10 <= mode < 110:
            key_values["curve_fit_c"] = f"{mode - 10}dB"
        elif trace == "C" and mode >= 110:
            key_values["curve_fit_pk_c"] = f"{mode - 110}dB"

    def _ref_level_w(self) -> float:
        """The reference level query gives dBm in LOG scale and `UW5.00` style text in linear scale. Returns W."""
        reply = self._query(c.REF_LEVEL.query).strip()
        if reply[:2].upper() in c.LINEAR_UNITS:
            try:
                return c.parse_linear_level(reply)
            except ValueError:
                raise InstrumentError(f"{c.REF_LEVEL.query}: unexpected reply {reply[:40]!r}") from None
        return 10 ** (parse_number(reply, c.REF_LEVEL.query) / 10) / 1e3

    def _linear_ref(self) -> float:
        return self._ref_level_w()

    # --------------------------------------------------------------------- sweep
    def start_sweep(self, kind: str) -> None:
        """AUTO, REPEAT or SINGLE. Returns at once; see sweep_finished()."""
        if kind not in ("AUTO", "REPEAT", "SINGLE"):
            raise c.RangeError(f"unknown sweep {kind!r}")
        self.poll()                                  # old status must not look like a sweep end
        self._write(c.SWEEP_CODES[kind])
        self._sweep_seen = self.sweep_state() != "STOP"
        self._next_check = self._clock() + SWEEP_CHECK_SECONDS

    def stop_sweep(self) -> None:
        self._write(c.SWEEP_CODES["STOP"])
        self.poll()

    def sweep_state(self) -> str:
        code = int(self._number(c.SWEEP_QUERY))
        return c.SWEEP_STATES.get(code, f"STATE {code}")

    def poll(self) -> int:
        """Serial poll. This also clears the byte, so errors are reported here."""
        stb = self._t.read_stb() | self._held
        self._held = 0
        if stb & c.STB_DT_RDY:
            self._sweep_done()
        if stb & c.STB_CMDERR:
            self._warn("The analyzer reports a command error (CMDERR)")
        if stb & c.STB_BUFOVR:
            self._warn("The analyzer reports a full input buffer (BUFOVR)")
        if stb & c.STB_WARN:
            self._warn(f"The analyzer shows warning {c.warning_text(self._query(c.WARNING_QUERY))}")
        return stb

    def sweep_finished(self) -> bool:
        """For SINGLE: True when the sweep has ended. Call it every POLL_SECONDS.

        The status byte decides. SWEEP? is the backup for adapters that swallow the byte. A
        long sweep (high sensitivity, many averages) is not an error, so there is no time limit.
        """
        if self.poll() & c.STB_DT_RDY:
            return True
        if self._clock() < self._next_check:
            return False
        self._next_check = self._clock() + SWEEP_CHECK_SECONDS
        if self.sweep_state() != "STOP":
            self._sweep_seen = True
            return False
        if self.poll() & c.STB_DT_RDY:               # it ended between the two questions
            return True
        if not self._sweep_seen:
            raise InstrumentError("The analyzer did not start the sweep")
        self._sweep_done()
        self._warn("Sweep end found with SWEEP?; the status byte did not report it")
        return True

    def single_sweep(self) -> None:
        """Sweep once and wait for the end (scripts and tests; the program uses worker.py)."""
        self.start_sweep("SINGLE")
        while not self.sweep_finished():
            self._sleep(POLL_SECONDS)

    # ---------------------------------------------------------------------- data
    def read_trace(self, name: str) -> Trace:
        """Call after the sweep has ended (or on purpose during REPEAT, for a live picture)."""
        if name not in c.TRACES:
            raise c.RangeError(f"unknown trace {name!r}")
        level_code, wl_code = c.LEVEL_DATA[name], c.WAVELENGTH_DATA[name]
        timeout = max(DATA_TIMEOUT_MS, self._timeout_ms)
        reply = self._query(level_code, timeout)
        level = parse_data(reply, level_code)
        if "E" in reply:                             # LIN scale data is in W: *.***E±**
            # A-B, B-A, NORMALIZE in C: a ratio, shown in dB (VERIFY the format on the analyzer)
            level = watts_to_dbm(level / 1e3) if name == "C" and self._relative_c else watts_to_dbm(level)
        wl = parse_data(self._query(wl_code, timeout), wl_code)
        if len(wl) != len(level):
            raise InstrumentError(f"Trace {name}: {len(level)} levels but {len(wl)} wavelengths")
        return Trace(name, wl, level)

    # ----------------------------------------------------------------------- I/O
    def _write(self, text: str) -> None:
        self._log(text)
        self._t.write(text)

    def _query(self, text: str, timeout_ms: int | None = None) -> str:
        try:
            reply = self._t.query(text, timeout_ms)
        except TransportTimeout:
            self._log(f"{text} -> no reply")
            raise
        shown = reply if len(reply) <= 60 else f"{reply[:48]}... ({len(reply)} characters)"
        self._log(f"{text} -> {shown.strip()}")
        return reply

    def _report_warning(self, reason: str) -> bool:
        """Settings that the analyzer refuses or takes with WARNING (display p. 5-89, memory
        error 107): say so now, not at the next sweep. The other status bits wait for poll().
        True = WARN was set."""
        try:
            stb = self._t.read_stb()
        except TransportTimeout:
            return False
        self._held |= stb & ~c.STB_WARN
        if stb & c.STB_WARN:
            number = c.warning_text(self._query(c.WARNING_QUERY))
            self._warn(f"The analyzer shows warning {number}" + (f": {reason}" if reason else ""))
        return bool(stb & c.STB_WARN)

    def _after_no_reply(self) -> bool:
        """A query the analyzer does not know also sets CMDERR: then True. The caller reports it, so
        drop that bit (no second message from poll). The other bits are kept for poll()."""
        try:
            stb = self._t.read_stb()
        except TransportTimeout:
            return False
        self._held |= stb & ~c.STB_CMDERR
        return bool(stb & c.STB_CMDERR)

    def _ask_optional(self, query: str) -> str | None:
        """For codes an older AQ6317 may not have: ask with a short timeout, and leave the code alone
        only when the analyzer says it does not know it, or when it answers other queries but not
        this one. A dead connection stays an error (TransportTimeout)."""
        if query in self._unsupported:
            return None
        timeout = min(OPTIONAL_TIMEOUT_MS, self._timeout_ms)
        try:
            return self._query(query, timeout)
        except TransportTimeout:
            unknown = self._after_no_reply()
        if not unknown:
            self._number(c.CENTER.query)             # is the analyzer still there?
            try:
                return self._query(query, timeout)   # it was only busy
            except TransportTimeout:
                self._after_no_reply()
        self._unsupported.add(query)
        self._warn(f"{query}: no reply, not supported by this analyzer")
        return None

    def _number(self, query: str) -> float:
        return parse_number(self._query(query), query)

    def _optional_text(self, query: str) -> str | None:
        """A text reply (LBL?). Quotes around it are taken off (the reply format is VERIFY)."""
        reply = self._ask_optional(query)
        if reply is None:
            return None
        if len(reply) >= 2 and reply[0] == reply[-1] and reply[0] in "'\"":
            reply = reply[1:-1]
        return reply

    def _optional(self, query: str) -> int | None:
        reply = self._ask_optional(query)
        return None if reply is None else int(parse_number(reply, query))
