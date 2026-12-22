"""Worker thread: all instrument I/O happens here, never in the UI thread (CLAUDE.md rule 3).

The UI calls the public methods; they only put a job in a queue. Results come back as signals.
Connect the signals to methods of a QObject (not to lambdas), so Qt delivers them in the UI thread.
"""

from __future__ import annotations

import queue
import time
import traceback
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

from aq6317.instrument.commands import STB_DT_RDY, RangeError
from aq6317.instrument.driver import AQ6317, POLL_SECONDS, InstrumentError
from aq6317.instrument.transport import Transport, TransportError, TransportTimeout, VisaTransport

# REPEAT / AUTO: the next sweep clears the "sweep done" bit at once (manual p. 9-60), so the
# status byte alone would miss most sweeps. Read the trace at least this often.
LIVE_REFRESH_SECONDS = 1.0
MAX_TIMEOUTS = 3                     # this many in a row while polling = connection lost
# Driver methods that change trace data or which traces are shown: read the traces again
# (during a sweep the next refresh does that anyway).
TRACE_METHODS = frozenset({"set_trace_mode", "set_trace_number", "copy_trace", "set_trace_shown",
                           "clear_graph", "recall_trace"})
MEMORY_METHODS = frozenset({"save_trace", "recall_trace"})      # True from the driver = done

_QUIT = object()


class InstrumentWorker(QThread):
    connected = Signal(str)                      # model
    disconnected = Signal()
    state_changed = Signal(dict)                 # fields of InstrumentState
    sweep_state = Signal(str)
    trace_ready = Signal(str, object, object)    # trace, wavelength nm, level dBm
    log = Signal(str)                            # commands and replies
    warning = Signal(str)
    error = Signal(str)
    memory_done = Signal(str, str, int)          # "save_trace" / "recall_trace", trace, memory number
    fbg_measured = Signal(object)                # driver.AnalysisResult of measure_fbg
    instruments_found = Signal(list, str)        # [(board, address), ...] on the GPIB adapters, error text

    def __init__(self, parent=None, clock: Callable[[], float] = time.monotonic):
        super().__init__(parent)
        self._jobs: queue.Queue = queue.Queue()
        self._clock = clock
        self._driver: AQ6317 | None = None       # used only inside the thread
        self._sweeping: str | None = None
        self._last_refresh = 0.0
        self._timeouts = 0
        self._shown: dict[str, bool] = {}        # traces to read after a sweep
        self._modes: dict[str, str] = {}         # trace modes of the last full read
        self._fix_read: set[str] = set()         # FIX traces that the PC already has
        self._full_next = False                  # a sweep was started: read all settings once

    # ------------------------------------------------- called from the UI thread
    def connect_instrument(self, transport: Transport, address: int, timeout_ms: int, model: str = "") -> None:
        """`model`: chosen in the connection settings, used if *IDN? gets no answer ("" = auto)."""
        self._submit(self._connect, transport, address, timeout_ms, model)

    def disconnect_instrument(self) -> None:
        self._submit(self._disconnect)

    def find_instruments(self, transport: VisaTransport) -> None:
        """Look on all GPIB adapters of the PC. The answer comes as instruments_found."""
        self._submit(self._find, transport)

    def sweep(self, kind: str) -> None:
        """AUTO, REPEAT, SINGLE or STOP."""
        self._submit(self._sweep, kind)

    def go_to_local(self) -> None:
        self._submit(self._local)

    def call(self, method: str, *args: Any) -> None:
        """Run a driver method by name, e.g. call("set_center", 1550.0), then refresh the state."""
        self._submit(self._call_driver, method, args)

    def shutdown(self) -> None:
        """Disconnect and end the thread. Waits for a running read (at most its timeout)."""
        if self.isRunning():
            self._jobs.put(_QUIT)
            self.wait()

    def _submit(self, job: Callable, *args: Any) -> None:
        self._jobs.put((job, args))
        if not self.isRunning():
            self.start()

    # ------------------------------------------------------------ in the thread
    def run(self) -> None:
        while True:
            try:
                item = self._jobs.get(timeout=POLL_SECONDS if self._sweeping else None)
            except queue.Empty:
                item = (self._poll, ())
            if item is _QUIT:
                self._guard(self._disconnect)
                return
            job, args = item
            self._guard(job, *args)

    def _guard(self, job: Callable, *args: Any) -> None:
        """No exception may end the thread, and none is hidden."""
        try:
            job(*args)
            self._timeouts = 0
        except (RangeError, InstrumentError) as e:
            if job == self._poll:
                self._sweeping = None            # do not repeat the same error 5 times a second
            self.error.emit(str(e))
        except TransportTimeout as e:
            self.error.emit(f"No reply from the analyzer: {e}")
            self._timeouts += 1
            if self._timeouts >= MAX_TIMEOUTS:
                self._lost()
        except TransportError as e:
            self.error.emit(f"Connection error: {e}")
            self._lost()
        except Exception as e:                   # a bug: show it, keep running
            self._sweeping = None
            self.log.emit(traceback.format_exc())
            self.error.emit(f"Internal error: {type(e).__name__}: {e}")

    def _lost(self) -> None:
        driver, self._driver, self._sweeping, self._timeouts = self._driver, None, None, 0
        if driver is None:
            return
        try:
            driver.disconnect()
        except TransportError as e:
            self.log.emit(f"while closing: {e}")
        self.disconnected.emit()

    def _find(self, transport: VisaTransport) -> None:
        try:
            self.instruments_found.emit(transport.find(), "")
        except TransportError as e:              # not an error of the open connection
            self.instruments_found.emit([], str(e))

    def _connect(self, transport: Transport, address: int, timeout_ms: int, model: str) -> None:
        self._disconnect()
        driver = AQ6317(transport, log=self.log.emit, warn=self.warning.emit, clock=self._clock)
        model = driver.connect(address, timeout_ms, model)
        self._driver = driver
        self._modes, self._fix_read = {}, set()
        self.connected.emit(model)
        state = self._refresh()
        if state["sweep_state"] in ("SINGLE", "REPEAT", "AUTO"):     # it was already sweeping
            self._watch("REPEAT" if state["sweep_state"] == "SINGLE" else state["sweep_state"])

    def _disconnect(self) -> None:
        driver, self._driver, self._sweeping = self._driver, None, None
        self._shown = {}
        if driver is not None:
            try:
                driver.disconnect()
            finally:
                self.disconnected.emit()

    def _require(self) -> AQ6317:
        if self._driver is None:
            raise InstrumentError("Not connected")
        return self._driver

    def _sweep(self, kind: str) -> None:
        driver = self._require()
        if kind == "STOP":
            driver.stop_sweep()
            self._sweeping = None
            self._refresh()                      # the traces too: what is saved must be what the analyzer shows
        else:
            driver.start_sweep(kind)
            self._watch(kind)
            # Somebody may have used the keys of the analyzer (LOCAL) since the last full read.
            self._full_next = True
            self._fix_read.clear()
            self.sweep_state.emit(kind)

    def _watch(self, kind: str) -> None:
        self._sweeping = kind
        self._last_refresh = self._clock()

    def _local(self) -> None:
        """Stop polling too: the next command would take the analyzer back to REMOTE."""
        driver = self._require()
        self._sweeping = None
        driver.go_to_local()

    def _call_driver(self, method: str, args: tuple) -> None:
        driver = self._require()
        self._fix_read.clear()                   # this call may change what a FIX trace holds
        try:
            result = getattr(driver, method)(*args)
            if method in MEMORY_METHODS and result is True:
                self.memory_done.emit(method, args[0], int(round(args[1])))
            elif method == "measure_fbg":
                self.fbg_measured.emit(result)
        finally:
            if self._driver is driver:
                self._refresh(traces=method in TRACE_METHODS and self._sweeping is None)

    def _poll(self) -> None:
        driver = self._require()
        if self._sweeping == "SINGLE":
            if driver.sweep_finished():
                self._sweeping = None
                self._refresh()
            return
        done = driver.poll() & STB_DT_RDY
        if done or self._clock() - self._last_refresh >= LIVE_REFRESH_SECONDS:
            if self._refresh(traces=False, quick=not self._full_next)["sweep_state"] == "STOP":
                self._sweeping = None
            if self._read_traces():
                self._last_refresh = self._clock()

    def _refresh(self, traces: bool = True, quick: bool = False) -> dict[str, Any]:
        """Read the settings (quick: only what a sweep can change) and the displayed traces."""
        driver = self._require()
        state = driver.read_state(quick=quick)
        if not quick:
            self._full_next = False
        if "trace_shown" in state:
            self._shown, self._modes = state["trace_shown"], state["trace_mode"]
        self.state_changed.emit(state)
        if traces:
            self._read_traces()
        return state

    def _read_traces(self) -> bool:
        """Read the displayed traces. One trace of 20001 points can take seconds over GPIB, so
        during REPEAT / AUTO: let a waiting job (STOP) go first (returns False; the rest is read
        at the next refresh), and do not read a FIX trace again when nothing changed it."""
        driver, live = self._require(), self._sweeping is not None
        for name in [n for n, shown in self._shown.items() if shown]:
            if live and name in self._fix_read:
                continue
            if live and not self._jobs.empty():
                return False
            t = driver.read_trace(name)
            self.trace_ready.emit(t.name, t.wavelength, t.level)
            if self._modes.get(name) == "FIX":
                self._fix_read.add(name)
        return True
