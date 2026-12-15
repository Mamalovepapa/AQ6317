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
Not simulated yet (PLAN step 5): markers, searches, analysis, hold / average / calculated
traces, split display, label, memory. Those codes set CMDERR here.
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
)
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
                             c.AVERAGE.code: 1, c.SAMPLING.code: 1001})
        self._sensitivity = "NORM HOLD"
        self._light = "CW"
        self._pulse = 0                                    # PLMOD?: 0 LPF, 1 EXT TRG
        self._linear = False
        self._ref_dbm = -10.0
        self._log_scale = 10.0
        self._fixed = {"A": False, "B": True, "C": True}
        self._shown = {"A": True, "B": False, "C": False}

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
        }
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
        })
        for t in c.TRACES:
            queries[c.TRACE_MODE_QUERY[t]] = lambda t=t: str(int(self._fixed[t]))
            queries[c.TRACE_DISPLAY_QUERY[t]] = lambda t=t: str(int(self._shown[t]))
            queries[c.LEVEL_DATA[t]] = lambda t=t: self._level_data(t)
            queries[c.WAVELENGTH_DATA[t]] = lambda t=t: self._data("NM", "08.3f", self._trace(t)[0])
        return queries

    def _execute(self, code: str) -> None:
        if code in self._queries:
            self._reply = self._queries[code]() + "\r\n"
            return
        if code in self._actions:
            self._actions[code]()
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
            if name in (c.START.code, c.STOP.code) and self._set_edge(name, value):
                return
        self._set_bits(c.STB_CMDERR)         # wrong code, wrong value, or not simulated yet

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
        level = self._trace(t)[1]
        if self._values[c.LEVEL_UNIT.code]:            # dBm/nm: power in 1 nm instead of one RBW
            level = level - 10 * np.log10(self._values[c.RESOLUTION.code])
        if not self._linear:
            return self._data("DBM", "+07.2f", level)
        watts = 10 ** (level / 10) / 1e3
        return self._data("LNW", ".3E", watts)

    def _set_pulse(self, mode: int) -> None:
        if self._light == "PLS":
            self._pulse = mode
        else:
            self._set_bits(c.STB_WARN)

    def _width_to_span(self) -> None:
        """Δλ → SPAN: spectral width search (RMS 20 dB, K = 6.00) sets center and span (p. 5-14)."""
        wl, level = self._traces[c.TRACES[int(self._values[c.ACTIVE_TRACE.code])]]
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
        d = c.START if name == c.START.code else c.STOP
        start, stop = (value, self._stop_wl) if d is c.START else (self._start_wl, value)
        try:
            d.check(value)
            center, span = c.CENTER.check((start + stop) / 2), c.SPAN.check(stop - start)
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
        return wl, np.round(level, 2)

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
                self._traces[t] = self._pending
        self._pending = None
        self._set_bits(c.STB_DT_RDY)
        if self._values[c.AUTO_CENTER.code]:
            self._peak_to_center()
        if self._values[c.AUTO_REF.code]:
            self._peak_to_ref()

    def _trace(self, t: str) -> tuple[np.ndarray, np.ndarray]:
        """Trace memory. During a sweep the left part is already new, like on the screen."""
        wl, level = self._traces[t]
        if self._pending is None or self._fixed[t]:
            return wl, level
        new_wl, new_level = self._pending
        done = int(len(new_wl) * min(1.0, (self._clock() - self._t0) / self._duration()))
        if len(wl) != len(new_wl) or not np.array_equal(wl, new_wl):
            level = np.full(len(new_wl), -210.0)           # other axis: nothing old to show
        return new_wl, np.concatenate([new_level[:done], level[done:]])

    # --------------------------------------------------------------- actions
    def _peak_of_active(self) -> tuple[float, float]:
        wl, level = self._traces[c.TRACES[int(self._values[c.ACTIVE_TRACE.code])]]
        i = int(np.argmax(level))
        return float(wl[i]), float(level[i])

    def _peak_to_center(self) -> None:
        self._values[c.CENTER.code] = round(min(1750.0, max(600.0, self._peak_of_active()[0])), 2)

    def _peak_to_ref(self) -> None:
        peak = self._peak_of_active()[1]
        if self._linear:
            watts = min(c.LINEAR_MAX_W, max(c.LINEAR_MIN_W, 10 ** (peak / 10) / 1e3))
            self._ref_dbm = float(10 * np.log10(c.linear_level(watts).watts * 1e3))
        else:
            self._ref_dbm = round(float(min(20.0, max(-90.0, peak))), 1)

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
