"""Behaviour that matters only with a real analyzer and a real GPIB adapter: late replies, codes an
older AQ6317 does not know, the board number, FIND, warning texts, STOP during long data reads."""

import threading
import time

import pytest
from helpers import wait_until
from pyvisa import errors
from pyvisa.constants import StatusCode

from aq6317.instrument import commands as c
from aq6317.instrument.driver import AQ6317
from aq6317.instrument.simulator import Simulator
from aq6317.instrument.transport import (
    SimTransport, TransportError, TransportTimeout, VisaTransport, create_transport,
)
from aq6317.instrument.worker import InstrumentWorker
from aq6317.ui.connection_dialog import ConnectionDialog, ConnectionSettings


class SlowInstrument:
    """A GPIB resource whose replies wait in the output until they are read, like the real one.
    A query in `late` times out first; its reply comes afterwards."""

    def __init__(self, sim=None):
        self.sim, self.timeout = sim or Simulator(seed=1), 10_000
        self.output, self.late = [], set()

    def _read(self):
        if not self.output:
            raise errors.VisaIOError(StatusCode.error_timeout)
        return self.output.pop(0)

    def write(self, cmd):
        self.sim.receive(cmd + "\r\n")
        reply = self.sim.talk()
        if reply is not None:
            self.output.append(reply)

    def query(self, cmd):
        self.write(cmd)
        if cmd in self.late:
            self.late.discard(cmd)
            raise errors.VisaIOError(StatusCode.error_timeout)
        return self._read().removesuffix("\r\n")

    def read_raw(self):
        return self._read().encode()

    def read_stb(self):
        return self.sim.serial_poll()

    def control_ren(self, mode):
        pass

    def close(self):
        pass


class Manager:
    def __init__(self, inst=None, found=()):
        self.inst, self.found, self.name, self.asked = inst, found, None, None

    def open_resource(self, name, **options):
        self.name, self.inst.timeout = name, options["timeout"]
        return self.inst

    def list_resources(self, query):
        self.asked = query
        return self.found


def driver_with(transport):
    warnings, io = [], []
    return AQ6317(transport, log=io.append, warn=warnings.append), warnings, io


# --------------------------------------------------------------- late replies
def test_a_late_reply_is_not_taken_for_the_next_answer():
    inst = SlowInstrument()
    t = VisaTransport(Manager(inst))
    t.open(1, 1000)
    inst.late.add("CTRWL?")
    with pytest.raises(TransportTimeout):
        t.query("CTRWL?")
    assert float(t.query("SPAN?")) == inst.sim._values["SPAN"]    # not the 1550.00 of CTRWL?
    assert inst.timeout == 1000


# ------------------------------------------------- codes an older unit lacks
class OldUnit(SimTransport):
    """Answers nothing to some queries. `cmderr`: it says so in the status byte."""

    def __init__(self, unknown=(), cmderr=True, dead=False):
        super().__init__(Simulator(seed=1))
        self.unknown, self.cmderr, self.dead = set(unknown), cmderr, dead
        self.asked, self.once = [], set()

    def query(self, cmd, timeout_ms=None):
        self.asked.append((cmd, timeout_ms))
        if cmd in self.unknown and self.cmderr:
            self.simulator._set_bits(c.STB_CMDERR)
        if self.dead or cmd in self.unknown:
            raise TransportTimeout(f"no reply to {cmd}")
        if cmd in self.once:
            self.once.discard(cmd)
            raise TransportTimeout(f"no reply to {cmd}")
        return super().query(cmd, timeout_ms)


def test_unknown_code_is_asked_once_with_a_short_timeout():
    t = OldUnit({c.RESOLUTION_CORRECTION.query})
    osa, warnings, _ = driver_with(t)
    osa.connect(1, 30_000)
    osa.read_state()
    osa.read_state()
    asked = [ms for q, ms in t.asked if q == c.RESOLUTION_CORRECTION.query]
    assert len(asked) == 1 and asked[0] <= 3000
    assert sum("not supported" in w for w in warnings) == 1


def test_one_missed_reply_does_not_mark_a_code_unsupported():
    t = OldUnit()
    osa, warnings, _ = driver_with(t)
    osa.connect(1, 10_000)
    t.once.add(c.SENSITIVITY.query)                                # busy for a moment
    assert "sensitivity" in osa.read_state()
    assert not any("not supported" in w for w in warnings)


def test_one_missed_reply_keeps_the_spectral_width_settings():
    t = OldUnit()
    osa, warnings, _ = driver_with(t)
    osa.connect(1, 10_000)
    method = c.WIDTH_METHODS[int(t.query(c.SPECTRAL_WIDTH.query))]
    number = next(d for d in c.WIDTH_PARAMETERS[method] if isinstance(d, c.Number))
    t.once.add(number.query)
    osa.read_state()
    assert not any("not supported" in w for w in warnings)


def test_an_old_command_error_does_not_count_for_a_missed_reply():
    t = OldUnit()
    osa, warnings, _ = driver_with(t)
    osa.connect(1, 10_000)
    t.simulator._set_bits(c.STB_CMDERR)                            # from an earlier command
    t.once.add(c.SENSITIVITY.query)
    assert "sensitivity" in osa.read_state()
    assert not any("not supported" in w for w in warnings)
    osa.poll()
    assert any("CMDERR" in w for w in warnings)                    # still reported


def test_no_status_and_no_reply_twice_is_unsupported():
    t = OldUnit({c.LABEL_QUERY}, cmderr=False)
    osa, warnings, _ = driver_with(t)
    osa.connect(1, 10_000)
    assert "label" not in osa.read_state()
    assert any("not supported" in w for w in warnings)


def test_a_dead_connection_is_an_error_not_an_unsupported_code():
    t = OldUnit()
    osa, warnings, _ = driver_with(t)
    osa.connect(1, 10_000)
    t.dead = True
    with pytest.raises(TransportTimeout):
        osa._optional(c.SENSITIVITY.query)
    assert not any("not supported" in w for w in warnings)


# ------------------------------------------------------------------- warnings
@pytest.mark.parametrize("reply, text", [("200", "200 (fan"), (" 107", "107 (memory"), ("WARN 1", "1 (resolution"),
                                         ("55", "55")])
def test_warning_numbers_are_explained(reply, text):
    class Warns(SimTransport):
        def query(self, cmd, timeout_ms=None):
            return reply if cmd == c.WARNING_QUERY else super().query(cmd, timeout_ms)

    t = Warns(Simulator(seed=1))
    osa, warnings, _ = driver_with(t)
    osa.connect(1, 1000)
    t.simulator._set_bits(c.STB_WARN)
    osa.poll()
    assert text.lower() in warnings[-1].lower()


def test_hardware_fault_warnings_say_stop():
    for number in range(200, 205):
        assert "fault" in c.warning_text(str(number)).lower()


# ------------------------------------------------------------ board and FIND
def test_board_number_is_in_the_resource_name():
    manager = Manager(SlowInstrument())
    VisaTransport(manager, board=1).open(7, 1000)
    assert manager.name == "GPIB1::7::INSTR"
    assert create_transport(False, board=2).board == 2
    assert ConnectionSettings(demo=False, address=5, board=1).target == "GPIB1::5"


def test_find_lists_gpib_instruments_only():
    manager = Manager(found=("GPIB0::1::INSTR", "GPIB1::14::INSTR", "GPIB0::3::9::INSTR"))
    assert VisaTransport(manager).find() == [(0, 1), (1, 14)]
    assert manager.asked.startswith("GPIB")


def test_find_runs_in_the_worker_and_fills_the_dialog(qapp, window, monkeypatch):
    seen = []

    class Finds(VisaTransport):
        def find(self):
            seen.append(threading.get_ident())
            return [(1, 7)]

    monkeypatch.setattr("aq6317.ui.main_window.create_transport", lambda *a: Finds())
    dialog = window.connection_dialog()
    dialog.mode.setCurrentIndex(1)
    dialog.find_button.click()
    wait_until(qapp, lambda: dialog.address.value() == 7)
    assert dialog.board.value() == 1 and "GPIB1::7" in dialog.found.text()
    assert seen[0] != threading.get_ident()
    assert dialog.find_button.isEnabled()


def test_find_without_a_driver_or_without_an_instrument_says_so(qapp, window, monkeypatch):
    class Finds(VisaTransport):
        result = TransportError("No VISA driver found")

        def find(self):
            if isinstance(self.result, Exception):
                raise self.result
            return self.result

    monkeypatch.setattr("aq6317.ui.main_window.create_transport", lambda *a: Finds())
    dialog = window.connection_dialog()
    dialog.mode.setCurrentIndex(1)
    dialog.find_button.click()
    wait_until(qapp, lambda: "No VISA driver" in dialog.found.text())
    Finds.result = []
    dialog.find_button.click()
    wait_until(qapp, lambda: "GP-IB 1" in dialog.found.text())     # the port that controls the analyzer


def test_board_is_off_in_demo_mode_and_kept_in_the_settings(qapp, tmp_path):
    from PySide6.QtCore import QSettings

    from aq6317.ui.main_window import MainWindow

    dialog = ConnectionDialog(ConnectionSettings())
    assert not dialog.board.isEnabled() and not dialog.find_button.isEnabled()
    store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    w = MainWindow(settings=store)
    w.apply_connection_settings(ConnectionSettings(demo=False, address=3, board=2))
    w.close()
    w = MainWindow(settings=store)
    assert (w.connection.board, w.connection.address) == (2, 3)
    w.close()


# ------------------------------------------------------------- long data reads
class SlowData(SimTransport):
    def __init__(self):
        super().__init__(Simulator(seed=1))
        self.reads, self.slow = [], 0.0

    def query(self, cmd, timeout_ms=None):
        if cmd in c.LEVEL_DATA.values():
            self.reads.append(cmd)
            time.sleep(self.slow)
        return super().query(cmd, timeout_ms)

    def write(self, cmd):
        if cmd == "STP":
            self.reads.append(cmd)
        super().write(cmd)


@pytest.fixture
def slow(qapp):
    worker, t = InstrumentWorker(), SlowData()
    done = []
    worker.trace_ready.connect(lambda *_: done.append(1))
    worker.connect_instrument(t, 1, 1000)
    wait_until(qapp, lambda: done)
    yield worker, t
    worker.shutdown()


def test_stop_does_not_wait_for_all_traces(qapp, slow):
    worker, t = slow
    for name in "BC":
        worker.call("set_trace_shown", name, True)
    worker.sweep("REPEAT")
    wait_until(qapp, lambda: worker._sweeping == "REPEAT")
    t.slow = 0.3
    t.reads.clear()
    wait_until(qapp, lambda: t.reads)                              # a refresh has begun
    worker.sweep("STOP")
    wait_until(qapp, lambda: "STP" in t.reads)
    assert t.reads.index("STP") == 1                               # B and C were left for later


def test_after_stop_the_pc_has_the_same_traces_as_the_analyzer(qapp, slow):
    worker, t = slow
    worker.call("set_trace_shown", "B", True)
    worker.sweep("REPEAT")
    wait_until(qapp, lambda: worker._sweeping == "REPEAT")
    wait_until(qapp, lambda: t.reads.count("LDATA") >= 2)
    worker.sweep("STOP")
    wait_until(qapp, lambda: "STP" in t.reads)
    wait_until(qapp, lambda: t.reads[t.reads.index("STP") + 1:] == ["LDATA", "LDATB"], timeout=3)


def test_fix_trace_is_not_read_again_and_again_in_repeat(qapp, slow):
    worker, t = slow
    worker.call("copy_trace", "A", "B")                            # B becomes FIX
    worker.call("set_trace_shown", "B", True)
    worker.sweep("REPEAT")
    wait_until(qapp, lambda: worker._sweeping == "REPEAT")
    t.reads.clear()
    wait_until(qapp, lambda: t.reads.count("LDATA") >= 3)
    assert t.reads.count("LDATB") <= 1
    worker.call("copy_trace", "A", "B")                            # new contents: read once more
    before = t.reads.count("LDATB")
    wait_until(qapp, lambda: t.reads.count("LDATB") == before + 1)


# -------------------------------------- settings changed on the analyzer's own front panel
@pytest.mark.parametrize("kind", ["SINGLE", "REPEAT"])
def test_a_sweep_picks_up_what_was_changed_on_the_front_panel(qapp, slow, kind):
    worker, t = slow
    states = []
    worker.state_changed.connect(states.append)
    worker.call("copy_trace", "A", "B")                            # the PC knows: B is FIX
    worker.call("set_trace_shown", "B", True)
    worker.go_to_local()
    wait_until(qapp, lambda: states and states[-1].get("trace_shown", {}).get("B"))
    wait_until(qapp, lambda: worker._jobs.empty())
    for code in ("WRTB", "FIXA", "RESLN0.5"):                      # by hand, on the analyzer
        t.simulator.receive(code + "\r\n")
    states.clear()
    t.reads.clear()
    worker.sweep(kind)
    wait_until(qapp, lambda: any("resolution_nm" in s for s in states))
    full = next(s for s in states if "resolution_nm" in s)
    assert full["resolution_nm"] == 0.5 and full["trace_mode"]["B"] == "WRITE"
    if kind == "REPEAT":
        wait_until(qapp, lambda: t.reads.count("LDATB") >= 3)      # it is live again
        assert t.reads.count("LDATA") <= 1


# ------------------------------------------------------- old 32-bit VISA driver
@pytest.mark.parametrize("old_driver, words", [(True, "32-bit"), (False, "No 64-bit VISA driver found")])
def test_no_usable_visa_driver_says_what_to_install(monkeypatch, tmp_path, old_driver, words):
    """O/E Land's PC has NI-VISA 4.2 (32-bit): NI MAX lists it, but a 64-bit program cannot use it."""
    import pyvisa
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    if old_driver:
        (tmp_path / "SysWOW64").mkdir()
        (tmp_path / "SysWOW64" / "visa32.dll").write_bytes(b"")

    def missing():
        raise ValueError("Could not locate a VISA implementation")
    monkeypatch.setattr(pyvisa, "ResourceManager", missing)
    with pytest.raises(TransportError) as e:
        VisaTransport().find()
    text = str(e.value)
    assert words in text and "64-bit" in text and "NI-488.2" in text and "restart" in text


def test_board_hint_tells_gpib0_from_the_port_name(qapp):
    dialog = ConnectionDialog(ConnectionSettings(demo=False))
    assert "GPIB0" in dialog.board.toolTip() and "GP-IB 1" in dialog.board.toolTip()
    dialog.show_found([], "")
    assert "GPIB0" in dialog.found.text()
    dialog.close()
