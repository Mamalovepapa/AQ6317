"""AQ6317 driver: checks ranges, builds commands, reads back, parses replies.

Plain blocking Python without Qt. In the program it runs only inside worker.py.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from aq6317.instrument import commands as c
from aq6317.instrument.transport import Transport, TransportTimeout

IDENTIFY_TIMEOUT_MS = 3000          # older units may not answer *IDN?
DATA_TIMEOUT_MS = 10_000            # 20001 points are about 180 KB
POLL_SECONDS = 0.2
SWEEP_CHECK_SECONDS = 2.0           # how often SWEEP? backs up the status byte


class InstrumentError(Exception):
    """The analyzer answered something unexpected or refused a command."""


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


def watts_to_dbm(watts: np.ndarray | float) -> np.ndarray:
    """Zero or negative power (possible in linear scale) becomes -210 dBm, the lowest level."""
    return np.maximum(10 * np.log10(np.maximum(np.asarray(watts, dtype=float), 1e-30) * 1e3), -210.0)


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

    # --------------------------------------------------------------- connection
    def connect(self, address: int, timeout_ms: int) -> str:
        """Open, identify, set the data format. Returns the model name."""
        self._unsupported.clear()
        self._timeout_ms = timeout_ms
        self._t.open(address, timeout_ms)
        try:
            model = self._identify()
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

    def _identify(self) -> str:
        try:
            reply = self._query(c.IDENTIFY, IDENTIFY_TIMEOUT_MS)
        except TransportTimeout:
            self._warn("No answer to *IDN? (normal for some older units); model not known")
            return "AQ6317 (not identified)"
        fields = [f.strip() for f in reply.split(",")]
        if len(fields) < 2 or not fields[1].startswith("AQ6317"):
            raise InstrumentError(f"This address is not an AQ6317: {reply.strip()[:60]!r}")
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

    def set_toggle(self, command: c.Toggle, name: str) -> None:
        self._write(command.set(name))
        actual = int(self._number(command.query))
        if actual != command.names.index(name):
            self._warn(f"{command.code}: the analyzer did not accept {name}")

    def set_choice(self, command: c.Choice, name: str) -> None:
        self._write(command.set(name))
        actual = command.replies.get(int(self._number(command.query)))
        if actual != name:
            self._warn(f"{command.query[:-1]}: asked for {name}, the analyzer uses {actual}")

    def read_state(self) -> dict[str, Any]:
        """All settings shown on the screen, as fields of model.state.InstrumentState."""
        state: dict[str, Any] = {
            "center_nm": self._number(c.CENTER.query), "span_nm": self._number(c.SPAN.query),
            "resolution_nm": self._number(c.RESOLUTION.query),
            "average": int(self._number(c.AVERAGE.query)),
            "sampling_points": int(self._number(c.SAMPLING.query)),
            "sweep_state": self.sweep_state(),
        }
        options: dict[str, str] = {
            "sampling_mode": "MANU" if state["sampling_points"] else "AUTO"}

        scale = self._number(c.LOG_SCALE.query)      # 0 = linear scale
        options["level_scale"] = "LOG" if scale else "LIN"
        if scale:
            state["scale_db_div"] = scale
        state["ref_level_dbm"] = self._ref_level()

        sensitivity = self._optional(c.SENSITIVITY.query)
        if sensitivity is not None:
            state["sensitivity"] = c.SENSITIVITY.replies.get(sensitivity, "?")
        for option, command in (("auto_center", c.AUTO_CENTER), ("auto_ref", c.AUTO_REF),
                                ("x_unit", c.X_UNIT)):
            value = self._optional(command.query)
            if value is not None:
                options[option] = command.names[1 if value else 0]
        active = self._optional(c.ACTIVE_TRACE.query)
        if active is not None and 0 <= active < len(c.TRACES):
            options["active_trace"] = c.TRACES[active]

        modes, shown = {}, {}
        for t in c.TRACES:
            mode = self._optional(c.TRACE_MODE_QUERY[t])
            if mode is not None:
                modes[t] = c.trace_mode_name(t, mode)
            on = self._optional(c.TRACE_DISPLAY_QUERY[t])
            if on is not None:
                shown[t] = bool(on)
        return {**state, "trace_mode": modes, "trace_shown": shown, "options": options}

    def _ref_level(self) -> float:
        reply = self._query(c.REF_LEVEL.query).strip()
        unit = c.LINEAR_UNITS.get(reply[:2].upper())
        if unit is None:
            return parse_number(reply, c.REF_LEVEL.query)
        return round(float(watts_to_dbm(parse_number(reply[2:], c.REF_LEVEL.query) * unit)), 1)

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
        stb = self._t.read_stb()
        if stb & c.STB_CMDERR:
            self._warn("The analyzer reports a command error (CMDERR)")
        if stb & c.STB_BUFOVR:
            self._warn("The analyzer reports a full input buffer (BUFOVR)")
        if stb & c.STB_WARN:
            self._warn(f"The analyzer shows warning {self._query(c.WARNING_QUERY).strip()}")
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
            level = watts_to_dbm(level)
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

    def _number(self, query: str) -> float:
        return parse_number(self._query(query), query)

    def _optional(self, query: str) -> int | None:
        """For codes an older AQ6317 may not have: ask once, then leave it alone."""
        if query in self._unsupported:
            return None
        try:
            return int(self._number(query))
        except TransportTimeout:
            self._unsupported.add(query)
            self._warn(f"{query}: no reply, not supported by this analyzer")
            return None
