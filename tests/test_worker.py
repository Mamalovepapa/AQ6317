"""Worker thread and its connection to the window (PLAN step 3). Uses real time and threads."""

import threading
import time

import numpy as np
import pytest
from PySide6.QtCore import QObject, QTimer

from aq6317.instrument.simulator import Simulator
from aq6317.instrument.transport import SimTransport, TransportError, TransportTimeout
from aq6317.instrument.worker import InstrumentWorker
from aq6317.ui.connection_dialog import ConnectionSettings


def wait_until(qapp, condition, timeout=8.0):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        qapp.processEvents()
        time.sleep(0.005)


class Recorder(QObject):
    """Collects the signals and the thread they arrive in."""

    def __init__(self, worker):
        super().__init__()
        self.events, self.threads = [], set()
        worker.connected.connect(self.on_connected)
        worker.disconnected.connect(self.on_disconnected)
        worker.error.connect(self.on_error)
        worker.trace_ready.connect(self.on_trace)

    def _add(self, *event):
        self.events.append(event)
        self.threads.add(threading.get_ident())

    def on_connected(self, model): self._add("connected", model)
    def on_disconnected(self): self._add("disconnected")
    def on_error(self, text): self._add("error", text)
    def on_trace(self, name, wl, level): self._add("trace", name, len(wl), level)

    def count(self, kind):
        return sum(e[0] == kind for e in self.events)


@pytest.fixture
def rig(qapp):
    worker = InstrumentWorker()
    recorder = Recorder(worker)
    transport = SimTransport(Simulator(seed=1))
    worker.connect_instrument(transport, 1, 1000)
    wait_until(qapp, lambda: recorder.count("trace") == 1)       # trace on screen at connect
    yield worker, recorder, transport
    worker.shutdown()
    assert not worker.isRunning()


def test_signals_arrive_in_the_ui_thread(qapp, rig):
    _worker, recorder, _t = rig
    assert recorder.threads == {threading.get_ident()}
    assert recorder.events[0] == ("connected", "AQ6317B")


def test_single_sweep_delivers_one_new_trace(qapp, rig):
    worker, recorder, _t = rig
    worker.sweep("SINGLE")
    wait_until(qapp, lambda: recorder.count("trace") == 2)
    first, second = (e[3] for e in recorder.events if e[0] == "trace")
    assert not np.array_equal(first, second)
    wait_until(qapp, lambda: worker._sweeping is None)


def test_repeat_keeps_updating_until_stop(qapp, rig):
    worker, recorder, transport = rig
    worker.sweep("REPEAT")
    wait_until(qapp, lambda: recorder.count("trace") >= 4)
    worker.sweep("STOP")
    wait_until(qapp, lambda: transport.simulator._sweep == "STOP" and worker._sweeping is None)
    qapp.processEvents()
    n = recorder.count("trace")
    t0 = time.monotonic()
    wait_until(qapp, lambda: time.monotonic() > t0 + 1.5)
    assert recorder.count("trace") == n
    assert recorder.count("error") == 0


def test_ui_stays_responsive_during_a_slow_read(qapp, rig):
    worker, recorder, transport = rig
    query = transport.query

    def slow(cmd, timeout_ms=None):
        if cmd == "LDATA":
            time.sleep(0.8)
        return query(cmd, timeout_ms)

    transport.query = slow
    ticks = []
    timer = QTimer(interval=20)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    timer.start()
    worker.sweep("SINGLE")
    wait_until(qapp, lambda: recorder.count("trace") == 2)
    assert max(b - a for a, b in zip(ticks, ticks[1:])) < 0.4


def test_errors_do_not_end_the_worker(qapp, rig):
    worker, recorder, _t = rig
    worker.call("set_center", 2000)
    worker.call("no_such_method")
    wait_until(qapp, lambda: recorder.count("error") == 2)
    assert "outside 600 to 1750" in recorder.events[-2][1]
    assert "Internal error" in recorder.events[-1][1]
    worker.sweep("SINGLE")
    wait_until(qapp, lambda: recorder.count("trace") == 2)


def test_unplugged_adapter_then_reconnect(qapp, rig):
    worker, recorder, transport = rig
    worker.sweep("REPEAT")

    def fail(*_):
        raise TransportError("adapter removed")

    transport.read_stb = fail
    wait_until(qapp, lambda: recorder.count("disconnected") == 1)
    assert any("adapter removed" in str(e) for e in recorder.events)
    worker.connect_instrument(SimTransport(Simulator()), 1, 1000)
    wait_until(qapp, lambda: recorder.count("connected") == 2)


def test_repeated_timeouts_mean_the_connection_is_lost(qapp, rig):
    worker, recorder, transport = rig

    def fail(*_):
        raise TransportTimeout("no answer")

    transport.read_stb = fail
    worker.sweep("SINGLE")                                       # the first timeout
    worker.sweep("SINGLE")
    worker.sweep("SINGLE")
    wait_until(qapp, lambda: recorder.count("disconnected") == 1)


def test_commands_without_connection_give_an_error(qapp):
    worker = InstrumentWorker()
    recorder = Recorder(worker)
    worker.sweep("SINGLE")
    wait_until(qapp, lambda: recorder.count("error") == 1)
    worker.shutdown()


# --------------------------------------------------------------------- window
@pytest.fixture
def connected(qapp, window):
    window.actions_by_name["Connect"].trigger()
    wait_until(qapp, lambda: window.display.curves["A"].getData()[0] is not None)
    return window


def test_connect_and_disconnect_from_the_menu(qapp, connected):
    w, menu = connected, connected.actions_by_name
    assert w.status_labels["connection"].text() == "Status: CONNECTED"
    assert not menu["Connect"].isEnabled() and not menu["Connection settings..."].isEnabled()
    assert w.display.setting_labels["dB/D"].text() == "10.0"
    assert w.display.lbl_ref.text() == "-10.0"                   # read from the simulator
    log = w.log_view.toPlainText()
    assert "HD0,SD0,BD0" in log and "CTRWL? -> 1550.00" in log
    menu["Disconnect"].trigger()
    wait_until(qapp, lambda: not w.is_connected)
    assert w.status_labels["connection"].text() == "Status: DISCONNECTED"
    assert menu["Connect"].isEnabled() and menu["Connection settings..."].isEnabled()


def test_sweep_button_lights_follow_the_sweep(qapp, connected):
    w = connected
    before = w.display.curves["A"].getData()[1].copy()
    w.display.sweep_buttons["SGL"].click()
    wait_until(qapp, lambda: w.display.sweep_buttons["SGL"].isChecked())
    wait_until(qapp, lambda: w.display.sweep_buttons["STP"].isChecked())
    assert len(w.display.curves["A"].getData()[0]) == 1001
    wait_until(qapp, lambda: not np.array_equal(before, w.display.curves["A"].getData()[1]))


def test_sweep_soft_keys_do_the_same(qapp, connected):
    connected.open_menu("SWEEP")
    connected.softkeys.buttons[1].click()                        # REPEAT
    wait_until(qapp, lambda: connected.state.sweep_state == "REPEAT")
    connected.softkeys.buttons[3].click()                        # STOP
    wait_until(qapp, lambda: connected.state.sweep_state == "STOP")


def test_failed_gpib_connect_can_be_retried(qapp, window, monkeypatch):
    from aq6317.instrument.transport import VisaTransport

    class NoDriver(VisaTransport):
        def open(self, address, timeout_ms):
            raise TransportError("No VISA driver found")

    monkeypatch.setattr("aq6317.ui.main_window.create_transport", lambda *a: NoDriver())
    window.display.set_trace("A", np.array([1.0]), np.array([1.0]))
    window.apply_connection_settings(ConnectionSettings(demo=False))
    window.connect_instrument()
    wait_until(qapp, lambda: "No VISA driver" in window.status_labels["message"].text())
    assert window.actions_by_name["Connect"].isEnabled()
    assert window.display.curves["A"].getData()[0] is None       # no old demo trace


def test_closing_during_repeat_ends_the_thread(qapp, connected):
    connected.worker.sweep("REPEAT")
    connected.close()
    assert not connected.worker.isRunning()
