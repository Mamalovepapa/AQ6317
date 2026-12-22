"""PLAN step 5, part 5: DISPLAY (normal / split, holds, label, noise mask, graph clear)."""

import numpy as np
import pytest
from helpers import press, wait_until
from test_instrument import Clock, Rig

from aq6317.instrument import commands as c
from aq6317.instrument.simulator import NO_DATA, Simulator, split_codes
from aq6317.ui.display import DEFAULT_TITLE
from aq6317.ui.graph_pane import noise_masked


@pytest.fixture
def sim():
    s = Simulator("FBG", clock=Clock(), seed=1)
    s.receive("SRQ1\r\n")
    return s


def click(win, label):
    """A key of the soft-key column as it is now (inside a sub-menu)."""
    for b in win.softkeys.buttons:
        if b.property("key_label") == label:
            b.click()
            return
    raise AssertionError(f"{label} not on the screen")


def ask(sim, query):
    sim.receive(query + "\r\n")
    reply = sim.talk()
    return None if reply is None else reply.removesuffix("\r\n")


# -------------------------------------------------------------------- commands
def test_label_code_checks_the_text():
    assert c.label_code("FBG 1550 test #3") == "LBL'FBG 1550 test #3'"
    assert c.label_code("x" * 50) == "LBL'" + "x" * 50 + "'"
    for bad in ("x" * 51, "it's", "a,b", "1.3µm", "tab\there", "", "   "):
        with pytest.raises(c.RangeError):
            c.label_code(bad)


def test_display_defaults_follow_table_5_3(sim):
    assert ask(sim, "DISP?") == "0"                                       # NORMAL
    assert [ask(sim, f"ULTR{t}?") for t in c.TRACES] == ["1", "1", "0"]   # A UP, B UP, C LOW
    assert ask(sim, "UHLD?") == "0" and ask(sim, "LHLD?") == "0"
    assert ask(sim, "NMSK?") == "-999" and ask(sim, "MSKL?") == "0"       # OFF, VERT
    assert ask(sim, "LBL?") == ""


# ------------------------------------------------------------------- simulator
def test_codes_are_split_on_commas_outside_quotes():
    assert split_codes("HD0, LBL'my label' ,SGL") == ["HD0", "LBL'my label'", "SGL"]
    assert split_codes("LBL'a, b'") == ["LBL'a, b'"]


def test_label_is_kept_with_its_spaces(sim):
    sim.receive("LBL'1.3um FP-LD  run 2'\r\n")
    assert ask(sim, "LBL?") == "1.3um FP-LD  run 2"
    sim.receive("LBLCL\r\n")
    assert ask(sim, "LBL?") == ""
    sim.receive("LBL'" + "x" * 51 + "'\r\n")                             # too long: refused
    assert sim.serial_poll() & c.STB_CMDERR and ask(sim, "LBL?") == ""


def test_noise_mask_range(sim):
    sim.receive("NMSK-60\r\n")
    assert ask(sim, "NMSK?") == "-60"
    sim.receive("NMSK-101\r\n")
    assert sim.serial_poll() & c.STB_CMDERR and ask(sim, "NMSK?") == "-60"
    sim.receive("NMSK-999,MSKL1\r\n")
    assert ask(sim, "NMSK?") == "-999" and ask(sim, "MSKL?") == "1"


def test_upper_hold_fixes_the_upper_traces_and_gives_their_modes_back(sim):
    sim.receive("WRTB,SPLIT\r\n")
    assert ask(sim, "DISP?") == "1"
    sim.receive("UHLD1\r\n")                                               # A and B are on the upper side
    assert (ask(sim, "TRA?"), ask(sim, "TRB?"), ask(sim, "TRC?"), ask(sim, "UHLD?")) == ("1", "1", "1", "1")
    sim.receive("UHLD0\r\n")
    assert (ask(sim, "TRA?"), ask(sim, "TRB?"), ask(sim, "UHLD?")) == ("0", "0", "0")
    assert not sim.serial_poll() & c.STB_WARN


def test_a_hold_ends_with_a_new_side_or_a_new_display_mode(sim):
    sim.receive("SPLIT,UHLD1\r\n")
    sim.serial_poll()
    sim.receive("ULTRA1\r\n")                                              # same side: nothing changes
    assert ask(sim, "UHLD?") == "1" and not sim.serial_poll() & c.STB_WARN
    sim.receive("ULTRA0\r\n")                                              # A moves down (p. 5-89)
    assert ask(sim, "UHLD?") == "0" and ask(sim, "TRA?") == "0" and sim.serial_poll() & c.STB_WARN
    sim.receive("LHLD1\r\n")
    assert ask(sim, "TRA?") == "1"
    sim.receive("NORMD\r\n")                                               # NORMAL ends it too (p. 5-86)
    assert ask(sim, "LHLD?") == "0" and ask(sim, "TRA?") == "0" and ask(sim, "DISP?") == "0"


def test_a_trace_changed_during_the_hold_keeps_its_mode_with_a_warning(sim):
    sim.receive("SPLIT,UHLD1,RAVA10\r\n")
    sim.serial_poll()
    sim.receive("UHLD0\r\n")
    assert ask(sim, "TRA?") == "13" and sim.serial_poll() & c.STB_WARN    # p. 5-89 (11)


def test_split_again_keeps_the_hold(sim):
    sim.receive("SPLIT,UHLD1,SPLIT\r\n")
    assert ask(sim, "UHLD?") == "1"


def test_a_hold_needs_the_split_display(sim):
    sim.receive("UHLD1\r\n")
    assert ask(sim, "UHLD?") == "0" and ask(sim, "TRA?") == "0" and sim.serial_poll() & c.STB_WARN


# ---------------------------------------------------------------------- driver
def test_driver_reads_the_display_settings():
    r = Rig()
    state = r.osa.read_state()
    assert state["options"]["display_mode"] == "NORMAL"
    assert state["noise_mask_dbm"] is None and state["key_values"]["noise_mask"] == "OFF"
    assert state["label"] == ""
    r.osa.set_choice(c.DISPLAY_MODE, "SPLIT")
    r.osa.set_toggle(c.SPLIT_POSITION["B"], "LOW")
    r.osa.set_toggle(c.LOWER_HOLD, "ON")
    r.osa.set_number(c.NOISE_MASK, -55)
    r.osa.set_toggle(c.MASK_LINE, "HRZN")
    r.osa.set_label("Test run 7")
    state = r.osa.read_state()
    assert {k: state["options"][k] for k in ("display_mode", "split_a", "split_b", "split_c",
                                             "upper_hold", "lower_hold", "mask_line")} == {
        "display_mode": "SPLIT", "split_a": "UP", "split_b": "LOW", "split_c": "LOW",
        "upper_hold": "OFF", "lower_hold": "ON", "mask_line": "HRZN"}
    assert state["trace_mode"] == {"A": "WRITE", "B": "FIX", "C": "FIX"}
    assert state["noise_mask_dbm"] == -55.0 and state["key_values"]["noise_mask"] == "-55dBm"
    assert state["label"] == "Test run 7"
    assert not r.warnings


def test_driver_label_clear_and_bad_text():
    r = Rig()
    r.osa.set_label("abc")
    r.io.clear()
    r.osa.set_label("")
    assert r.io[0] == c.CLEAR_LABEL
    r.io.clear()
    with pytest.raises(c.RangeError):
        r.osa.set_label("a,b")
    assert r.io == []                                                      # nothing was sent


def test_graph_clear_leaves_no_data():
    r = Rig()
    r.osa.single_sweep()
    assert r.osa.read_trace("A").level.max() > -30
    r.osa.clear_graph()
    assert np.all(r.osa.read_trace("A").level == NO_DATA)


# --------------------------------------------------------------------- drawing
def test_noise_mask_vert_and_hrzn():
    level = np.array([-20.0, -49.9, -50.0, -60.0, NO_DATA])
    assert noise_masked(level, None, "VERT") is level
    assert noise_masked(level, -50.0, "VERT").tolist() == [-20.0, -49.9, -50.0, NO_DATA, NO_DATA]
    assert noise_masked(level, -50.0, "HRZN").tolist() == [-20.0, -49.9, -50.0, -50.0, -50.0]
    once = noise_masked(level, -50.0, "HRZN")
    assert noise_masked(once, -50.0, "HRZN").tolist() == once.tolist()   # masked data stays the same


def test_split_display_moves_traces_between_panes(qapp, win):
    d = win.display
    assert not d.lower.isVisible()
    press(win, "DISPLAY", "SPLIT\nDISPLAY")
    wait_until(qapp, lambda: d.lower.isVisible())
    assert win.softkeys.current.name == "SPLIT"
    assert d.upper.curves["A"].isVisible() and not d.lower.curves["A"].isVisible()
    click(win, "TRACE A")
    wait_until(qapp, lambda: win.state.options["split_a"] == "LOW")
    assert d.lower.curves["A"].isVisible() and not d.upper.curves["A"].isVisible()
    assert d.marker_pane is d.lower                                        # A is the active trace
    press(win, "DISPLAY", "NORMAL\nDISPLAY")
    wait_until(qapp, lambda: not d.lower.isVisible())
    assert d.upper.curves["A"].isVisible() and d.marker_pane is d.upper


def test_upper_hold_keeps_the_upper_scale(qapp, win):
    d = win.display
    press(win, "DISPLAY", "SPLIT\nDISPLAY")
    wait_until(qapp, lambda: d.lower.isVisible())
    click(win, "UPPER\nHOLD")
    wait_until(qapp, lambda: d.upper.held)
    assert win.state.trace_mode["A"] == "FIX"
    win.answers["ask_number"] = -30.0
    press(win, "LEVEL", "REF LEVEL")
    wait_until(qapp, lambda: d.lower.lbl_ref.text() == "-30.0")
    assert d.upper.lbl_ref.text() == "-10.0"                               # held
    press(win, "DISPLAY", "SPLIT\nDISPLAY")
    click(win, "UPPER\nHOLD")
    wait_until(qapp, lambda: not d.upper.held and d.upper.lbl_ref.text() == "-30.0")
    assert win.state.trace_mode["A"] == "WRITE"


def test_label_key_sets_and_clears_the_title(qapp, win):
    win.answers["ask_text"] = "FBG lot 42"
    press(win, "DISPLAY", "LABEL")
    wait_until(qapp, lambda: win.display.lbl_title.text() == "FBG lot 42")
    assert ("ask_text", ("Label", "")) in win.asked
    win.answers["ask_text"] = ""
    press(win, "DISPLAY", "LABEL")
    wait_until(qapp, lambda: win.display.lbl_title.text() == DEFAULT_TITLE)


def test_noise_mask_key_masks_the_drawing_and_shows_the_flag(qapp, win):
    d = win.display
    win.answers["ask_number"] = -50.0
    press(win, "DISPLAY", "NOISE MSK")
    wait_until(qapp, lambda: "NOI MSK" in d.lbl_flags.text())
    y = d.curves["A"].getData()[1]
    assert np.all((y >= -50.0) | (y == NO_DATA))                          # VERT: below the mask = no data
    press(win, "DISPLAY", "MASK LINE")
    wait_until(qapp, lambda: win.state.options["mask_line"] == "HRZN")
    assert d.curves["A"].getData()[1].min() == -50.0                       # HRZN: the mask level
    win.answers["ask_number"] = -999.0
    press(win, "DISPLAY", "NOISE MSK")
    wait_until(qapp, lambda: not d.lbl_flags.isVisible())
    assert d.curves["A"].getData()[1].min() < -55


def test_graph_clear_key(qapp, win):
    press(win, "DISPLAY", "GRAPH\nCLEAR")
    wait_until(qapp, lambda: np.all(win.display.curves["A"].getData()[1] == NO_DATA))


def test_a_hold_ended_by_a_new_side_is_reported_at_once():
    r = Rig()
    r.osa.set_choice(c.DISPLAY_MODE, "SPLIT")
    r.osa.set_toggle(c.UPPER_HOLD, "ON")
    assert not r.warnings
    r.osa.set_toggle(c.SPLIT_POSITION["A"], "LOW")                     # no sweep runs: no poll
    assert any("changed side" in text for text in r.warnings)
    assert r.osa.read_state()["options"]["upper_hold"] == "OFF"


def test_an_old_warning_does_not_get_the_hold_reason():
    r = Rig()
    r.osa.set_choice(c.DISPLAY_MODE, "SPLIT")
    r.osa.set_pulse_mode("LPF")                                          # WARN waits in the status byte
    r.osa.set_toggle(c.SPLIT_POSITION["A"], "LOW")                       # no hold: no new warning
    assert r.warnings and not any("changed side" in w for w in r.warnings)
