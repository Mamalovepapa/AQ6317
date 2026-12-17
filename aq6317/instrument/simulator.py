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
Not simulated yet (PLAN step 5): analysis, hold / average / calculated traces, split
display, label, memory. Those codes set CMDERR here.
"""

from __future__ import annotations

import re
import time
from typing import Callable

import numpy as np

from aq6317.instrument import commands as c

SPECTRA = ("FBG", "DFB laser", "Broadband")
SWEEP_SECONDS = 1.2                  # with AVG1; more averages take longer, up to 10 s
BUFFER = 512
FLOOR = {"NORM HOLD": -65.0, "NORM AUTO": -67.0, "MID": -72.0,
         "HIGH1": -77.0, "HIGH2": -82.0, "HIGH3": -87.0}       # dBm, demo values

_STORED = (                          # settings that only need to be kept and read back
    c.CENTER, c.SPAN, c.ZERO_SPAN_TIME, c.AUTO_CENTER, c.AUTO_REF,
    c.LEVEL_UNIT, c.RESOLUTION, c.AVERAGE, c.SAMPLING, c.RESOLUTION_CORRECTION,
    c.WAVELENGTH_BASIS, c.SWEEP_INTERVAL, c.ACTIVE_TRACE, c.X_UNIT,
    c.SWEEP_BETWEEN_MARKERS, c.SEARCH_BETWEEN_MARKERS, c.MULTI_MARKER, c.MARKER_DIFFERENCE,
    c.MARKER_DIGITS, c.MARKER_AUTO_UPDATE, c.MARKER_UNIT, c.AUTO_SEARCH, c.MODE_DIFFERENCE,
)
_LINE_MARKERS = {1: c.LINE_MARKER_1, 2: c.LINE_MARKER_2, 3: c.LINE_MARKER_3, 4: c.LINE_MARKER_4}
_LINEAR_REF_CODES = {code: unit_w for _name, unit_w, code in c.POWER_UNITS}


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
    elif kind == "DFB laser":
        power = (_peak(wl, 1550.12, width(0.001), -5)
                 + _peak(wl, 1549.02, width(0.001), -40) + _peak(wl, 1551.22, width(0.001), -40))
    elif kind == "Broadband":
        power = _peak(wl, 1550.0, width(40), -30)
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
                             c.MODE_DIFFERENCE.code: 3.0})
        self._sensitivity = "NORM HOLD"
        self._light = "CW"
        self._pulse = 0                                    # PLMOD?: 0 LPF, 1 EXT TRG
        self._linear = False
        self._ref_dbm = -10.0
        self._log_scale = 10.0
        self._fixed = {"A": False, "B": True, "C": True}
        self._shown = {"A": True, "B": False, "C": False}

        self._marker: float | None = None                  # moving marker, nm; it sits on the active trace
        self._fixed_markers: dict[int, tuple[float, float]] = {}       # number -> (nm, dBm)
        self._lines: dict[int, float] = {}                 # line marker 1, 2 in nm; 3, 4 in dBm
        self._search_kind = "PEAK"
        self._decimals = 2                                 # LDTDIG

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
        text = text.replace(" ", "")
        if len(text) > BUFFER:
            self._set_bits(c.STB_BUFOVR)
            text = text[:BUFFER]
        for code in text.strip("\r\n").split(","):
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
            c.CLEAR_GRAPH: self._clear,
            c.MARKER_TO_CENTER: self._marker_to_center, c.MARKER_TO_REF: self._marker_to_ref,
            c.CLEAR_MARKERS: self._clear_markers, c.CLEAR_LINE_MARKERS: lambda: self._lines.clear(),
            c.LINE_MARKERS_TO_SPAN: self._lines_to_span,
            c.PEAK_SEARCH: lambda: self._search("PEAK"), c.BOTTOM_SEARCH: lambda: self._search("BOTTOM"),
            c.NEXT_SEARCH: lambda: self._next_search(0), c.NEXT_RIGHT: lambda: self._next_search(1),
            c.NEXT_LEFT: lambda: self._next_search(-1),
        }
        for decimals, code in c.LEVEL_DECIMALS.items():
            actions[code] = put("_decimals", decimals)
        for name, code in c.SENSITIVITY.codes.items():
            actions[code] = put("_sensitivity", name)
        for name, code in c.LIGHT_MODE.codes.items():
            actions[code] = put("_light", name)
        for t in c.TRACES:
            actions[c.TRACE_WRITE[t]] = lambda t=t: self._fixed.update({t: False})
            actions[c.TRACE_FIX[t]] = lambda t=t: self._fixed.update({t: True})
            actions[c.TRACE_DISPLAY[t]] = lambda t=t: self._shown.update({t: True})
            actions[c.TRACE_BLANK[t]] = lambda t=t: self._shown.update({t: False})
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
        })
        for t in c.TRACES:
            queries[c.TRACE_MODE_QUERY[t]] = lambda t=t: str(int(self._fixed[t]))
            queries[c.TRACE_DISPLAY_QUERY[t]] = lambda t=t: str(int(self._shown[t]))
            queries[c.LEVEL_DATA[t]] = lambda t=t: self._level_data(t)
            queries[c.WAVELENGTH_DATA[t]] = lambda t=t: self._data("NM", "08.3f", self._trace(t)[0])
        return queries

    def _execute(self, code: str) -> None:
        if code in self._queries:
            self._answer(self._queries[code]())
            return
        if code in self._actions:
            self._actions[code]()
            return
        if code.startswith(c.MARKER_QUERY) and code[len(c.MARKER_QUERY):].isdigit():
            self._answer(self._fixed_reply(int(code[len(c.MARKER_QUERY):])))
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
            if name in (c.START.code, c.STOP.code) and self._set_edge(name, value):
                return
        self._set_bits(c.STB_CMDERR)         # wrong code, wrong value, or not simulated yet

    # -------------------------------------------------------------- searches
    def _search_area(self) -> tuple[np.ndarray, np.ndarray]:
        """The visible part of the active trace, or the part between L1 and L2. Bottom search: upside down."""
        wl, level = self._trace(self._active)
        low, high = self._start_wl, self._stop_wl
        if self._values[c.SEARCH_BETWEEN_MARKERS.code] and {1, 2} <= self._lines.keys():
            low, high = sorted((self._lines[1], self._lines[2]))
        inside = (wl >= low - 1e-6) & (wl <= high + 1e-6)
        return wl[inside], level[inside] if self._search_kind == "PEAK" else -level[inside]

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
            center, span = c.check_edges(*sorted((self._lines[1], self._lines[2])))
        except (KeyError, c.RangeError):
            self._set_bits(c.STB_WARN)
            return
        self._values[c.CENTER.code], self._values[c.SPAN.code] = center, span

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
        """Level data as the analyzer sends it: dBm, or W in linear scale (p. 9-42)."""
        level = self._in_unit(self._trace(t)[1])
        if not self._linear:
            return self._data("DBM", f"+0{5 + self._decimals}.{self._decimals}f", level)
        watts = 10 ** (level / 10) / 1e3
        return self._data("LNW", ".3E", watts)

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
        wl, level = self._traces[self._active]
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
            center, span = c.check_edges(start, stop)
        except c.RangeError:
            return False
        self._values[c.CENTER.code], self._values[c.SPAN.code] = center, span
        return True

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
        for t in c.TRACES:                    # keep what was drawn so far
            self._traces[t] = self._trace(t)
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
        for t in c.TRACES:
            if not self._fixed[t]:
                self._traces[t] = self._merged(t, *self._pending)
        self._pending = None
        self._set_bits(c.STB_DT_RDY)
        if self._values[c.MARKER_AUTO_UPDATE.code]:
            self._fixed_markers = {n: (nm, self._level_at(nm)) for n, (nm, _old) in self._fixed_markers.items()}
        if self._values[c.AUTO_SEARCH.code]:
            self._search(self._search_kind)
        if self._values[c.AUTO_CENTER.code]:
            self._peak_to_center()
        if self._values[c.AUTO_REF.code]:
            self._peak_to_ref()

    def _merged(self, t: str, new_wl: np.ndarray, new_level: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """SWEEP MKR L1-L2: only the part between line markers 1 and 2 is measured again."""
        if not self._values[c.SWEEP_BETWEEN_MARKERS.code] or not {1, 2} <= self._lines.keys():
            return new_wl, new_level
        wl, level = self._traces[t]
        if not np.array_equal(wl, new_wl):
            level = np.full(len(new_wl), -210.0)
        low, high = sorted((self._lines[1], self._lines[2]))
        return new_wl, np.where((new_wl >= low) & (new_wl <= high), new_level, level)

    def _trace(self, t: str) -> tuple[np.ndarray, np.ndarray]:
        """Trace memory. During a sweep the left part is already new, like on the screen."""
        wl, level = self._traces[t]
        if self._pending is None or self._fixed[t]:
            return wl, level
        new_wl, new_level = self._merged(t, *self._pending)
        done = int(len(new_wl) * min(1.0, (self._clock() - self._t0) / self._duration()))
        if len(wl) != len(new_wl) or not np.array_equal(wl, new_wl):
            level = np.full(len(new_wl), -210.0)           # other axis: nothing old to show
        return new_wl, np.concatenate([new_level[:done], level[done:]])

    # --------------------------------------------------------------- actions
    def _peak_of_active(self) -> tuple[float, float]:
        wl, level = self._traces[self._active]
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
                             "Broadband": (1550.0, 200.0, -20.0)}[self.spectrum]
        self._values.update({c.CENTER.code: center, c.SPAN.code: span})
        self._ref_dbm, self._log_scale, self._linear = ref, 10.0, False
        self._start("AUTO")

    def _clear(self) -> None:
        for t in c.TRACES:
            wl, level = self._traces[t]
            self._traces[t] = (wl, np.full(len(level), -210.0))
