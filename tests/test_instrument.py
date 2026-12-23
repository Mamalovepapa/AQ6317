"""Simulator, transports and driver (PLAN step 3). Time is faked, so the tests are fast."""

import numpy as np
import pytest
from pyvisa import errors
from pyvisa.constants import RENLineOperation, StatusCode

from aq6317.instrument import commands as c
from aq6317.instrument.driver import AQ6317, InstrumentError, parse_data, watts_to_dbm
from aq6317.instrument.simulator import SPECTRA, SWEEP_SECONDS, Simulator
from aq6317.instrument.transport import (
    SimTransport, Transport, TransportError, TransportTimeout, VisaTransport, create_transport,
)
from aq6317.model.state import InstrumentState


class Clock:
    now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Rig:
    """Driver + simulator on a fake clock, with everything that was written."""

    def __init__(self, spectrum="FBG", connect=True):
        self.clock = Clock()
        self.sim = Simulator(spectrum, clock=self.clock, seed=1)
        self.transport = SimTransport(self.sim)
        self.warnings, self.io = [], []
        self.osa = AQ6317(self.transport, self.io.append, self.warnings.append, self.clock, self.clock.sleep)
        if connect:
            self.model = self.osa.connect(1, 10_000)


@pytest.fixture
def rig():
    return Rig()


# --------------------------------------------------------------------- parser
def test_first_field_is_the_count():
    assert parse_data(" 3,-010.00,-020.50,+001.00", "x").tolist() == [-10.0, -20.5, 1.0]


@pytest.mark.parametrize("reply", [
    "3,-10.00,-20.50", "2,-10.00,-20.50,-30.00", "0", "", "abc", "2,-10.00,", "2,-10.00,xx",
    "DBM 2,-10.00,-20.00", "2,-10.00,nan"])
def test_wrong_data_is_an_error_never_padded(reply):
    with pytest.raises(InstrumentError):
        parse_data(reply, "x")


def test_watts_to_dbm():
    assert watts_to_dbm(np.array([1e-3, 1e-6, 0.0])).tolist() == pytest.approx([0, -30, -210])


# ------------------------------------------------------------------ simulator
def test_reply_formats():
    sim = Simulator(clock=Clock())

    def ask(q):
        sim.receive(q + "\r\n")
        return sim.talk()

    assert ask("CTRWL?") == "1550.00\r\n"
    assert ask("SPAN?") == "10.0\r\n"
    assert ask("SMPL11") is None
    sim.receive("SGL\r\n")
    sim._clock.sleep(5)
    reply = ask("LDATA")
    assert reply.startswith(" 11,-") and reply.endswith("\r\n") and reply.count(",") == 11
    assert ask("WDATA").startswith(" 11,1545.000,")
    assert ask("*IDN?").startswith("ANDO,AQ6317B,")


def test_wrong_code_is_silent_and_sets_cmderr_only_with_srq():
    sim = Simulator(clock=Clock())
    sim.receive("NONSENSE5\r\n")
    assert sim.talk() is None and sim.serial_poll() == 0
    sim.receive("SRQ1,NONSENSE5\r\n")
    assert sim.serial_poll() == c.STB_CMDERR | c.STB_RQS
    assert sim.serial_poll() == 0                              # polling clears it


def test_input_after_512_bytes_is_lost():
    sim = Simulator(clock=Clock())
    sim.receive("SRQ1\r\n")
    sim.receive(",".join(["AVG5"] * 102 + ["AVG7"] * 5) + "\r\n")
    assert sim.serial_poll() & c.STB_BUFOVR
    sim.receive("AVG?\r\n")
    assert sim.talk() == "5\r\n"


def test_aq6370_commands_are_unknown():
    sim = Simulator(clock=Clock())
    sim.receive(":DISP:TRAC:X:CENT?\r\n")
    assert sim.talk() is None


def test_repeat_clears_the_sweep_done_bit():
    """Manual p. 9-60: the byte is cleared at the start of a measurement."""
    clock = Clock()
    sim = Simulator(clock=clock)
    sim.receive("SRQ1,RPT\r\n")
    clock.sleep(SWEEP_SECONDS * 1.5)
    assert sim.serial_poll() == 0
    sim.receive("STP,SGL\r\n")
    clock.sleep(SWEEP_SECONDS * 1.5)
    assert sim.serial_poll() == 65                             # the value in the manual's example


# ----------------------------------------------------------------- transports
def test_both_transports_have_the_same_methods():
    names = {n for n in vars(Transport) if not n.startswith("_")}
    assert names == {"open", "close", "write", "query", "read_stb", "go_to_local"}
    for cls in (SimTransport, VisaTransport):
        assert names <= set(dir(cls))
    assert isinstance(create_transport(True), SimTransport)
    assert isinstance(create_transport(False), VisaTransport)


def test_long_writes_are_refused(rig):
    with pytest.raises(ValueError):
        rig.transport.write("AVG1," * 100)


class FakeInstrument:
    """Stands in for a PyVISA GPIB resource; the simulator answers behind it."""

    def __init__(self, sim):
        self.sim, self.timeout, self.calls, self.fail = sim, 10_000, [], None

    def _maybe_fail(self):
        if self.fail:
            raise errors.VisaIOError(self.fail)

    def write(self, cmd):
        self._maybe_fail()
        self.sim.receive(cmd + "\r\n")

    def query(self, cmd):
        self.write(cmd)
        self.calls.append((cmd, self.timeout))
        reply = self.sim.talk()
        if reply is None:
            raise errors.VisaIOError(StatusCode.error_timeout)
        return reply.removesuffix("\r\n")

    def read_stb(self):
        self._maybe_fail()
        return self.sim.serial_poll()

    def control_ren(self, mode):
        self.calls.append(mode)

    def close(self):
        self.calls.append("close")

    def clear(self):
        raise AssertionError("device clear resets the analyzer")


class FakeManager:
    def __init__(self, inst):
        self.inst, self.opened = inst, None

    def open_resource(self, name, **options):
        self.opened = (name, options)
        self.inst.timeout = options["timeout"]
        return self.inst


def test_driver_works_through_the_visa_transport():
    clock = Clock()
    inst = FakeInstrument(Simulator(clock=clock, seed=1))
    manager = FakeManager(inst)
    osa = AQ6317(VisaTransport(manager), clock=clock, sleep=clock.sleep)
    assert osa.connect(7, 5000) == "AQ6317B"
    name, options = manager.opened
    assert name == "GPIB0::7::INSTR"
    assert options["read_termination"] == options["write_termination"] == "\r\n"
    osa.single_sweep()
    assert len(osa.read_trace("A").level) == 1001
    assert ("LDATA", 10_000) in inst.calls and inst.timeout == 5000     # longer, then restored
    osa.disconnect()
    assert inst.calls[-2:] == [RENLineOperation.address_gtl, "close"]


def test_visa_errors_become_transport_errors():
    inst = FakeInstrument(Simulator())
    t = VisaTransport(FakeManager(inst))
    t.open(1, 1000)
    with pytest.raises(TransportTimeout):
        t.query("NONSENSE?")
    inst.fail = StatusCode.error_connection_lost
    with pytest.raises(TransportError) as e:
        t.read_stb()
    assert not isinstance(e.value, TransportTimeout)


# --------------------------------------------------------------------- driver
def test_connect_sequence(rig):
    assert rig.model == "AQ6317B"
    assert [t for t in rig.io if "->" not in t] == ["HD0,SD0,BD0", "SRQ1"]


def test_connect_refuses_another_instrument():
    rig = Rig(connect=False)
    rig.sim._queries[c.IDENTIFY] = lambda: "HEWLETT-PACKARD,8562A,0,1"
    with pytest.raises(InstrumentError, match="not an AQ6317"):
        rig.osa.connect(1, 1000)
    with pytest.raises(TransportError):                        # closed again
        rig.transport.read_stb()
    assert not any("HD0" in t for t in rig.io)                 # nothing was set on it


def test_older_unit_without_idn():
    rig = Rig(connect=False)
    del rig.sim._queries[c.IDENTIFY]
    del rig.sim._queries[c.X_UNIT.query]
    assert "not identified" in rig.osa.connect(1, 1000)
    rig.osa.read_state()
    rig.osa.read_state()
    assert sum("XUNT?" in w for w in rig.warnings) == 1        # asked once, then left alone


@pytest.mark.parametrize("method,value,query,reply", [
    ("set_center", 1310, "CTRWL?", "1310.00"), ("set_span", 2, "SPAN?", "2.0"),
    ("set_ref_level", -15, "REFL?", "-15.0"), ("set_log_scale", 5, "LSCL?", "5.0"),
    ("set_resolution", 0.1, "RESLN?", "0.10"), ("set_average", 10, "AVG?", "10"),
    ("set_sampling", 501, "SMPL?", "501"), ("set_sensitivity", "HIGH1", "SENS?", "1")])
def test_set_and_read_back(rig, method, value, query, reply):
    getattr(rig.osa, method)(value)
    assert rig.transport.query(query) == reply
    assert rig.warnings == []


def test_out_of_range_sends_nothing(rig):
    rig.io.clear()
    with pytest.raises(c.RangeError):
        rig.osa.set_center(2000)
    assert rig.io == []


def test_ignored_setting_is_reported(rig):
    rig.sim._store = lambda d, value: True                     # accepts, but does not change
    rig.osa.set_center(1310)
    assert "the analyzer uses 1550" in rig.warnings[0]


def test_start_keeps_stop(rig):
    rig.osa.set_start(1540)
    state = rig.osa.read_state()
    assert (state["center_nm"], state["span_nm"]) == (1547.5, 15.0)


def test_single_sweep_waits_for_the_status_byte(rig):
    t0 = rig.clock.now
    rig.osa.single_sweep()
    assert SWEEP_SECONDS <= rig.clock.now - t0 <= SWEEP_SECONDS + 0.4
    assert rig.warnings == []


def test_slow_sweep_is_not_an_error(rig):
    rig.osa.set_average(500)
    rig.osa.single_sweep()
    assert rig.clock.now >= 10 and rig.warnings == []


def test_sweep_end_without_status_byte_uses_sweep_query(rig):
    rig.transport.read_stb = lambda: 0                         # adapter swallows the byte
    rig.osa.single_sweep()
    assert "SWEEP?" in rig.warnings[0]


def test_sweep_that_never_starts_is_an_error(rig):
    rig.sim._actions[c.SWEEP_CODES["SINGLE"]] = lambda: None
    with pytest.raises(InstrumentError, match="did not start"):
        rig.osa.single_sweep()


@pytest.mark.parametrize("spectrum,peak_nm,peak_dbm", [
    ("FBG", 1550.00, -20), ("DFB laser", 1550.12, -5), ("Broadband", 1550.0, -30)])
def test_spectra(spectrum, peak_nm, peak_dbm):
    rig = Rig(spectrum)
    rig.osa.single_sweep()
    t = rig.osa.read_trace("A")
    i = int(np.argmax(t.level))
    assert t.level[i] == pytest.approx(peak_dbm, abs=0.1)
    if spectrum != "Broadband":
        assert t.wavelength[i] == pytest.approx(peak_nm, abs=0.011)
        assert np.median(t.level) == pytest.approx(-65, abs=0.5)
    assert set(SPECTRA) == {"FBG", "FBG transmission", "DFB laser", "Broadband", "Notch filter", "FP laser"}


def test_fbg_width_is_about_0_2_nm(rig):
    rig.osa.set_span(1)
    rig.osa.single_sweep()
    t = rig.osa.read_trace("A")
    above = t.wavelength[t.level >= t.level.max() - 3.01]
    assert above[-1] - above[0] == pytest.approx(0.20, abs=0.02)


def test_20001_points(rig):
    rig.osa.set_sampling(20001)
    rig.osa.single_sweep()
    t = rig.osa.read_trace("A")
    assert len(t.level) == len(t.wavelength) == 20001


def test_linear_scale_data_is_converted(rig):
    rig.sim._queries["LDATA"] = lambda: " 2,1.000E-03,1.000E-06"
    rig.sim._queries["WDATA"] = lambda: " 2,1550.000,1551.000"
    rig.sim._queries["REFL?"] = lambda: "UW1.00"
    rig.sim._queries["LSCL?"] = lambda: "0"
    assert rig.osa.read_trace("A").level.tolist() == pytest.approx([0, -30])
    state = rig.osa.read_state()
    assert state["ref_level_dbm"] == -30.0 and state["options"]["level_scale"] == "LIN"
    assert "scale_db_div" not in state


def test_level_and_wavelength_must_match(rig):
    rig.sim._queries["WDATA"] = lambda: " 2,1550.000,1551.000"
    with pytest.raises(InstrumentError, match="1001 levels but 2"):
        rig.osa.read_trace("A")


def test_state_fits_the_screen_model(rig):
    rig.transport.write("SMPL0,FIXA,ACTV1,DSPC")
    state = InstrumentState()
    state.update(rig.osa.read_state())
    assert state.ref_level_dbm == -10.0
    assert state.trace_mode == {"A": "FIX", "B": "FIX", "C": "FIX"}
    assert state.trace_shown == {"A": True, "B": False, "C": True}
    assert state.value_text("active_trace") == "B"
    assert state.value_text("sampling") == "AUTO" and state.value_text("sampling_mode") == "AUTO"


# ------------------------------------------------------------ step 4 additions
def test_linear_scale_round_trip(rig):
    rig.osa.execute(c.LINEAR_SCALE)
    assert rig.osa.set_linear_ref(5e-6) == pytest.approx(5e-6)
    assert rig.transport.query("REFL?") == "UW5.00"
    assert rig.transport.query("LSCL?") == "0"
    state = rig.osa.read_state()
    assert state["options"]["level_scale"] == "LIN"
    assert state["ref_level_w"] == pytest.approx(5e-6)
    assert state["ref_level_dbm"] == pytest.approx(-23.0)
    rig.osa.single_sweep()
    t = rig.osa.read_trace("A")                                # W in the reply, dBm out
    assert t.level.max() == pytest.approx(-20, abs=0.1)
    assert "E-" in rig.sim._level_data("A") and rig.sim._level_data("A").startswith(" 1001,")


def test_log_scale_number_leaves_linear_scale(rig):
    rig.osa.execute(c.LINEAR_SCALE)
    rig.osa.set_log_scale(5)
    assert rig.osa.read_state()["options"]["level_scale"] == "LOG"


def test_level_codes_of_the_other_scale_are_ignored_with_warning(rig):
    rig.transport.write("LSCLLIN")
    rig.osa.poll()
    rig.transport.write("REFL-30.0")
    assert rig.osa.poll() & c.STB_WARN
    assert rig.osa.read_state()["ref_level_dbm"] == pytest.approx(-10.0)
    rig.transport.write("LSCL5.0")
    rig.transport.write("REFLM1.00")
    assert rig.osa.poll() & c.STB_WARN


@pytest.mark.parametrize("code", ["REFLM0.50", "REFLM101", "REFLP1000", "REFLU0.99"])
def test_bad_linear_ref_is_cmderr(rig, code):
    rig.transport.write("LSCLLIN")
    rig.osa.poll()
    rig.transport.write(code)
    assert rig.osa.poll() & c.STB_CMDERR


def test_dbm_per_nm_changes_the_data(rig):
    rig.osa.single_sweep()
    before = rig.osa.read_trace("A").level.max()
    rig.osa.set_toggle(c.LEVEL_UNIT, "dBm/nm")
    after = rig.osa.read_trace("A").level.max()
    assert after - before == pytest.approx(-10 * np.log10(0.05), abs=0.02)


def test_execute_only_takes_action_codes(rig):
    rig.io.clear()
    with pytest.raises(ValueError):
        rig.osa.execute("CTRWL1550.00")
    assert rig.io == []


def test_peak_to_center_and_ref(rig):
    rig.osa.set_center(1549)
    rig.osa.single_sweep()
    assert rig.osa.read_state()["center_nm"] == 1549.0
    rig.osa.execute(c.PEAK_TO_CENTER)
    rig.osa.execute(c.PEAK_TO_REF)
    state = rig.osa.read_state()
    assert state["center_nm"] == pytest.approx(1550.0, abs=0.02)
    assert state["ref_level_dbm"] == pytest.approx(-20.0, abs=0.2)


def test_width_to_span(rig):
    rig.osa.set_span(5)
    rig.osa.single_sweep()
    rig.osa.execute(c.WIDTH_TO_SPAN)
    state = rig.osa.read_state()
    assert state["center_nm"] == pytest.approx(1550.0, abs=0.02) and 0.5 <= state["span_nm"] < 3


def test_pulse_mode(rig):
    rig.osa.set_choice(c.LIGHT_MODE, "PLS")
    rig.osa.set_pulse_mode("EXT TRG")
    assert rig.osa.read_state()["options"]["pulse_mode"] == "EXT TRG"
    rig.osa.set_choice(c.LIGHT_MODE, "CW")
    rig.osa.set_pulse_mode("LPF")                              # ignored in CW light: WARN
    assert rig.osa.read_state()["options"]["light_mode"] == "CW"
    with pytest.raises(c.RangeError):
        rig.osa.set_pulse_mode("PEAK HOLD")


def test_quick_state_is_short_and_full_state_is_complete(rig):
    rig.io.clear()
    quick = rig.osa.read_state(quick=True)
    assert len([t for t in rig.io if "->" in t]) <= 6
    assert {"center_nm", "span_nm", "ref_level_w", "sweep_state"} <= set(quick)
    full = rig.osa.read_state()
    assert {"resolution_nm", "average", "trace_mode", "key_values"} <= set(full)
    assert full["key_values"] == {"sweep_interval": "MINIMUM", "zero_span_time": "MINIMUM", "level_digit": "2",
                                  "mode_diff": "3.00dB", "spec_width_method": "ENVELOPE", "spec_threshold": "3.00dB",
                                  "env_th1": "3.00dB", "env_th2": "10.00dB", "env_k": "1.00", "noise_mask": "OFF"}
    state = InstrumentState()
    state.update(full)
    assert state.value_text("sweep_interval") == "MINIMUM"


def test_auto_center_and_auto_ref_follow_the_signal(rig):
    rig.osa.set_center(1549)
    rig.osa.set_toggle(c.AUTO_CENTER, "ON")
    rig.osa.set_toggle(c.AUTO_REF, "ON")
    rig.osa.single_sweep()
    rig.osa.single_sweep()
    state = rig.osa.read_state(quick=True)
    assert state["center_nm"] == pytest.approx(1550.0, abs=0.02)
    assert state["ref_level_dbm"] == pytest.approx(-20.0, abs=0.2)
