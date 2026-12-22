"""PLAN step 5, part 6: MEMORY (save, recall, the PC's memory list)."""

import numpy as np
import pytest
from helpers import press, wait_until
from test_instrument import Clock, Rig

from aq6317.instrument import commands as c
from aq6317.instrument.simulator import Simulator
from aq6317.ui.memory_list import MEMORIES


@pytest.fixture
def sim():
    s = Simulator("FBG", clock=Clock(), seed=1)
    s.receive("SRQ1\r\n")
    return s


def ask(sim, query):
    sim.receive(query + "\r\n")
    reply = sim.talk()
    return None if reply is None else reply.removesuffix("\r\n")


def click(win, label):
    for b in win.softkeys.buttons:
        if b.property("key_label") == label:
            b.click()
            return
    raise AssertionError(f"{label} not on the screen")


# ------------------------------------------------------------------- simulator
def test_save_and_recall_make_the_target_fix(sim):
    a = ask(sim, "LDATA")
    sim.receive("SAVEA5,RCLB5\r\n")
    assert ask(sim, "TRB?") == "1" and ask(sim, "LDATB") == a
    assert not sim.serial_poll() & (c.STB_WARN | c.STB_CMDERR)


def test_recall_of_an_empty_memory_is_a_warning(sim):
    b = ask(sim, "LDATB")
    sim.receive("RCLB7\r\n")
    assert sim.serial_poll() & c.STB_WARN                                 # error 107
    assert ask(sim, "LDATB") == b and ask(sim, "TRB?") == "1"


@pytest.mark.parametrize("code", ["SAVEA32", "RCLA-1", "SAVEA", "RCLD3"])
def test_memory_numbers_outside_0_to_31_are_refused(sim, code):
    sim.receive(code + "\r\n")
    assert sim.serial_poll() & c.STB_CMDERR


def test_calculate_c_follows_a_recalled_trace(sim):
    sim.receive("SAVEA0,A-BC\r\n")
    sim.receive("CTRWL1549.00,SGL\r\n")                                   # A changes
    sim._clock.now += 30
    sim.receive("RCLA0\r\n")
    a = np.array(ask(sim, "LDATA").split(",")[1:], float)
    b = np.array(ask(sim, "LDATB").split(",")[1:], float)
    cc = np.array(ask(sim, "LDATC").split(",")[1:], float)
    valid = (a > -200) & (b > -200)
    assert np.allclose(cc[valid], (a - b)[valid], atol=0.011)


def test_a_c_trace_in_db_comes_back_in_db(sim):
    sim.receive("A-BC,FIXC,SAVEC3,WRTC,RCLC3\r\n")
    assert sim._c_db and ask(sim, "TRC?") == "1"


# ---------------------------------------------------------------------- driver
def test_driver_save_and_recall():
    r = Rig()
    assert r.osa.save_trace("A", 12) is True
    assert r.osa.recall_trace("B", 12) is True
    assert r.osa.read_state()["trace_mode"]["B"] == "FIX"
    assert np.array_equal(r.osa.read_trace("B").level, r.osa.read_trace("A").level)
    assert not r.warnings


def test_driver_reports_an_empty_memory_at_once():
    r = Rig()
    assert r.osa.recall_trace("A", 30) is False
    assert any("memory 30 holds no waveform" in w for w in r.warnings)
    assert r.osa.read_state()["trace_mode"]["A"] == "WRITE"


def test_driver_checks_the_number_before_sending():
    r = Rig()
    r.io.clear()
    for bad in (32, -1):
        with pytest.raises(c.RangeError):
            r.osa.save_trace("A", bad)
        with pytest.raises(c.RangeError):
            r.osa.recall_trace("A", bad)
    with pytest.raises(c.RangeError):
        r.osa.save_trace("D", 1)
    assert r.io == []


def test_driver_knows_a_c_in_db_that_it_saved():
    r = Rig()
    r.osa.set_trace_mode("C", c.CALCULATE_C["A-B"])
    r.osa.save_trace("C", 4)
    r.osa.set_trace_mode("C", c.TRACE_WRITE["C"])
    assert r.osa.read_state()["c_relative"] is False
    r.osa.recall_trace("C", 4)
    assert r.osa.read_state()["c_relative"] is True


# ---------------------------------------------------------------------- window
def test_save_shows_the_memory_list_and_records_the_save(qapp, win):
    press(win, "MEMORY", "SAVE")
    wait_until(qapp, lambda: win.memory_list is not None and win.memory_list.isVisible())
    assert win.softkeys.current.name == "SAVE" and win.memory_list.table.rowCount() == MEMORIES
    win.answers["ask_number"] = 12.0
    click(win, "SAVE\nA→MEM")
    wait_until(qapp, lambda: "A → MEM12" in win.log_view.toPlainText())
    assert win.memory_book.rows("LBL")[12][:2] == ("12", "MEAS")
    assert win.memory_list.table.item(12, 1).text() == "MEAS"
    click(win, "LBL LIST\nCONDTN")
    assert win.state.options["memory_list"] == "CONDTN" and win.memory_list.kind == "CONDTN"
    row = win.memory_book.rows("CONDTN")[12]
    assert row[4] == "1001" and float(row[3]) > float(row[2])            # points, stop > start
    click(win, "ENTER")
    assert not win.memory_list.isVisible() and win.softkeys.current.name == "MEMORY"


def test_recall_into_b_keeps_the_saved_conditions(qapp, win):
    press(win, "MEMORY", "SAVE")
    win.answers["ask_number"] = 3.0
    click(win, "SAVE\nA→MEM")
    wait_until(qapp, lambda: 3 in win.memory_book.records)
    win.worker.call("set_trace_shown", "B", True)
    press(win, "MEMORY", "RECALL")
    click(win, "RECALL\nMEM→B")
    wait_until(qapp, lambda: "MEM03 → B" in win.log_view.toPlainText()
               and win.trace_book.records.get("B") is not None
               and win.trace_book.records["B"].source == "MEM03")
    wait_until(qapp, lambda: win.state.trace_mode["B"] == "FIX")
    assert np.array_equal(win.display._raw["B"][1], win.display._raw["A"][1])
    row_b = win.trace_book.rows(win.state)[1]
    assert row_b[-1].endswith("(MEM03)") and row_b[6] == "0.05"


def test_recall_of_an_empty_memory_changes_nothing(qapp, win):
    win.answers["ask_number"] = 30.0
    press(win, "MEMORY", "RECALL")
    click(win, "RECALL\nMEM→A")
    wait_until(qapp, lambda: "memory 30 holds no waveform" in win.log_view.toPlainText())
    assert "MEM30 → A" not in win.log_view.toPlainText()
    assert win.state.trace_mode["A"] == "WRITE"


def test_an_old_warning_is_not_taken_for_an_empty_memory():
    r = Rig()
    r.osa.save_trace("A", 2)
    r.osa.set_pulse_mode("LPF")                  # ignored in CW light: WARN waits in the status byte
    assert r.osa.recall_trace("B", 2) is True
    assert not any("holds no waveform" in w for w in r.warnings)
    assert any("warning" in w for w in r.warnings)                       # the old one is still reported
