"""Mouse on the screen (Maria's requests of 2026-12-25): click a white value box, drag a line marker."""

import pytest
from helpers import wait_until
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest

from aq6317.instrument import commands as c

BOXES = {"REF": c.REF_LEVEL, "dB/D": c.LOG_SCALE, "RES": c.RESOLUTION, "AVG": c.AVERAGE, "SMPL": c.SAMPLING,
         "start": c.START, "center": c.CENTER, "stop": c.STOP, "div": c.SPAN}
LEFT = Qt.MouseButton.LeftButton


def click(box, button=LEFT):
    QTest.mouseClick(box, button)


def idle(qapp, win):
    """Wait until every job sent so far is done and its state is on the screen."""
    done = []
    win.worker.state_changed.connect(done.append)
    win.worker.call("set_number", c.AVERAGE, 1)
    wait_until(qapp, lambda: done)
    win.worker.state_changed.disconnect(done.append)


def set_line(qapp, win, number, value):
    win.worker.call("set_line_marker", number, value)
    wait_until(qapp, lambda: win.state.line_markers.get(f"L{number}") == pytest.approx(value))
    qapp.processEvents()


def pixel(win, x, y) -> QPoint:
    pane = win.display.marker_pane
    return pane.plot.mapFromScene(pane.item.vb.mapViewToScene(QPointF(x, y)))


def drag(qapp, win, start, end, release=True):
    """Real mouse events, in steps, from one point of the graph to another (nm, height)."""
    port = win.display.marker_pane.plot.viewport()
    a, b = pixel(win, *start), pixel(win, *end)
    QTest.mouseMove(port, a)
    qapp.processEvents()
    QTest.mousePress(port, LEFT, pos=a)
    for i in range(1, 11):
        QTest.mouseMove(port, a + (b - a) * i / 10, 15)
        qapp.processEvents()
    QTest.qWait(50)                                    # the plot skips moves less than 10 ms apart
    QTest.mouseMove(port, b)
    qapp.processEvents()
    if release:
        QTest.mouseRelease(port, LEFT, pos=b)
        qapp.processEvents()


def middle(win):
    a = win.display.marker_pane.axis
    return (a.top + a.bottom) / 2


@pytest.fixture
def sent(win):
    lines = []
    win.worker.log.connect(lines.append)
    return lines


def markers_sent(lines):
    return [s for s in lines if any(k in s for k in ("L1MK1", "L2MK1", "L3DBM", "L4DBM"))]


# ----------------------------------------------------------------- value boxes
@pytest.mark.parametrize("name", BOXES)
def test_a_click_opens_the_dialog_of_that_value(win, name):
    click(win.display.upper.boxes[name])
    assert len(win.asked) == 1
    kind, args = win.asked[0]
    if name == "RES":                                  # steps: a list to choose from
        assert kind == "ask_choice" and "Resolution" in args[0]
    else:
        assert kind == "ask_number" and args[1] is BOXES[name]


def test_a_click_on_sensitivity_opens_its_list(win):
    click(win.display.upper.boxes["SENS"])
    assert win.asked[0][0] == "ask_choice" and list(c.SENSITIVITY.codes) in win.asked[0][1]


def test_the_value_goes_to_the_analyzer_and_back_to_the_box(qapp, win):
    win.answers["ask_number"] = 1551.0
    box = win.display.upper.boxes["center"]
    click(box)
    wait_until(qapp, lambda: box.text() == "1551.00")
    assert win.state.center_nm == 1551.0


def test_not_connected_opens_no_dialog(window, monkeypatch):
    from aq6317.ui import value_entry
    monkeypatch.setattr(value_entry, "ask_number", lambda *a: pytest.fail("dialog opened"))
    click(window.display.upper.boxes["center"])
    assert "Not connected" in window.status_labels["message"].text()


def test_only_a_left_click_inside_the_box_counts(win):
    box = win.display.upper.boxes["AVG"]
    click(box, Qt.MouseButton.RightButton)
    QTest.mousePress(box, LEFT, pos=QPoint(2, 2))
    QTest.mouseRelease(box, LEFT, pos=QPoint(2, box.height() + 40))
    assert win.asked == []


def test_linear_scale_box_does_not_switch_to_log(qapp, win, sent):
    win.worker.call("execute", c.LINEAR_SCALE)
    wait_until(qapp, lambda: win.state.is_linear)
    click(win.display.upper.boxes["dB/D"])
    assert win.asked == [] and win.state.is_linear
    assert "LOG SCALE" in win.status_labels["message"].text()
    click(win.display.upper.boxes["REF"])              # the reference level is then in watts
    assert win.asked[0][0] == "ask_linear_level"


def test_held_graph_shows_old_settings_so_its_boxes_do_not_open(qapp, win):
    win.worker.call("set_choice", c.DISPLAY_MODE, "SPLIT")
    wait_until(qapp, lambda: win.state.options["display_mode"] == "SPLIT")
    win.worker.call("set_toggle", c.UPPER_HOLD, "ON")
    wait_until(qapp, lambda: win.display.upper.held)
    click(win.display.upper.boxes["AVG"])
    assert win.asked == []
    click(win.display.lower.boxes["AVG"])
    assert len(win.asked) == 1


# ---------------------------------------------------------------- line markers
def test_drag_line_marker_1_sends_one_value_on_release(qapp, win, sent):
    set_line(qapp, win, 1, 1548.0)
    sent.clear()
    y = middle(win)
    drag(qapp, win, (1548.0, y), (1551.0, y), release=False)
    line = win.display.line_markers["L1"]
    assert line.value() == pytest.approx(1551.0, abs=0.05)
    assert f"L1 {line.value():.3f}nm" in line.label.format           # the value follows the mouse
    idle(qapp, win)
    assert markers_sent(sent) == []                                   # nothing while the button is down
    assert line.value() == pytest.approx(1551.0, abs=0.05)            # new data does not pull it away
    port = win.display.marker_pane.plot.viewport()
    QTest.mouseRelease(port, LEFT, pos=pixel(win, 1551.0, y))
    wait_until(qapp, lambda: win.state.line_markers["L1"] == pytest.approx(1551.0, abs=0.05))
    assert len(markers_sent(sent)) == 1


def test_drag_level_line_marker(qapp, win, sent):
    set_line(qapp, win, 3, -30.0)
    sent.clear()
    drag(qapp, win, (1547.0, -30.0), (1547.0, -40.0))
    wait_until(qapp, lambda: win.state.line_markers["L3"] == pytest.approx(-40.0, abs=0.5))
    assert len(markers_sent(sent)) == 1


def test_a_marker_stays_on_the_screen(qapp, win):
    set_line(qapp, win, 2, 1554.0)
    y = middle(win)
    drag(qapp, win, (1554.0, y), (1560.0, y))
    wait_until(qapp, lambda: win.state.line_markers["L2"] == pytest.approx(win.state.stop_nm, abs=0.001))


def test_only_the_dragged_marker_moves(qapp, win):
    set_line(qapp, win, 1, 1548.0)
    set_line(qapp, win, 2, 1552.0)
    y = middle(win)
    drag(qapp, win, (1552.0, y), (1553.0, y))
    wait_until(qapp, lambda: win.state.line_markers["L2"] == pytest.approx(1553.0, abs=0.05))
    assert win.state.line_markers["L1"] == 1548.0


def test_a_click_without_moving_sends_nothing(qapp, win, sent):
    set_line(qapp, win, 1, 1548.0)
    sent.clear()
    port = win.display.marker_pane.plot.viewport()
    QTest.mouseClick(port, LEFT, pos=pixel(win, 1548.0, middle(win)))
    idle(qapp, win)
    assert markers_sent(sent) == [] and win.state.line_markers["L1"] == 1548.0


def test_level_markers_cannot_be_dragged_in_linear_scale(qapp, win):
    set_line(qapp, win, 1, 1548.0)
    set_line(qapp, win, 3, -30.0)
    lines = win.display.line_markers
    assert lines["L1"].movable and lines["L3"].movable
    win.worker.call("execute", c.LINEAR_SCALE)
    wait_until(qapp, lambda: win.state.is_linear)
    qapp.processEvents()
    assert lines["L1"].movable and not lines["L3"].movable


def test_a_drop_after_the_connection_is_gone_goes_back(qapp, win):
    set_line(qapp, win, 1, 1548.0)
    y = middle(win)
    drag(qapp, win, (1548.0, y), (1551.0, y), release=False)
    win.actions_by_name["Disconnect"].trigger()
    wait_until(qapp, lambda: not win.is_connected)
    QTest.mouseRelease(win.display.marker_pane.plot.viewport(), LEFT, pos=pixel(win, 1551.0, y))
    qapp.processEvents()
    assert win.display.line_markers["L1"].value() == 1548.0


def test_a_refused_value_puts_the_marker_back(qapp, win):
    set_line(qapp, win, 1, 1548.0)
    win.display.line_markers["L1"].setValue(1551.0)
    win.worker.error.emit("refused")
    qapp.processEvents()
    assert win.display.line_markers["L1"].value() == 1548.0


def test_drag_in_the_lower_graph_of_the_split_display(qapp, win):
    win.worker.call("set_choice", c.DISPLAY_MODE, "SPLIT")
    win.worker.call("set_toggle", c.SPLIT_POSITION["A"], "LOW")
    wait_until(qapp, lambda: win.display.marker_pane is win.display.lower)
    qapp.processEvents()
    set_line(qapp, win, 1, 1548.0)
    y = middle(win)
    drag(qapp, win, (1548.0, y), (1550.0, y))
    wait_until(qapp, lambda: win.state.line_markers["L1"] == pytest.approx(1550.0, abs=0.05))
