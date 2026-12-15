"""Soft-key menu tree (ui/menus.py) and soft-key column (ui/softkeys.py)."""

import re

import pytest

from aq6317.model.state import InstrumentState
from aq6317.ui.menus import MENU_KEYS, MENUS, NOT_IN_VERSION, SOFTKEY_SLOTS, trace_menu, walk
from aq6317.ui.softkeys import SoftKeyColumn

ALL_MENUS = [m for t in (*MENUS.values(), trace_menu("B"), trace_menu("C")) for m in walk(t)]
ALL_KEYS = [k for m in ALL_MENUS for page in m.pages for k in page if k is not None]


@pytest.fixture
def column(qapp):
    c = SoftKeyColumn(InstrumentState())
    c.resize(c.width(), 500)
    c.show()
    yield c
    c.close()


def press(column, label):
    b = next(b for b in column.buttons if b.property("key_label") == label)
    b.click()
    return b


def test_every_menu_key_has_a_menu():
    assert set(MENUS) == set(MENU_KEYS)


def test_pages_have_at_most_8_keys():
    for menu in ALL_MENUS:
        for page in menu.pages:
            assert 1 <= len(page) <= SOFTKEY_SLOTS, menu.name


def test_every_value_id_is_known_to_the_state():
    state = InstrumentState()
    for k in ALL_KEYS:
        if k.value:
            text = state.value_text(k.value)
            assert not k.states or text in k.states, k.label
        if k.active:
            state.value_text(k.active[0])


def test_menus_hold_labels_only():
    """No GPIB strings (CLAUDE.md rule 1) and no AQ6370 commands in the menu file."""
    for k in ALL_KEYS:
        assert not re.search(r"[:*?]", k.label), k.label


def test_eight_keys_plus_more(column):
    column.show_menu("CENTER")
    assert len(column.buttons) == 8
    assert column.more not in column.buttons
    assert column.more.text() == "MORE 1/2"
    assert column.title.text() == "CENTER"


def test_more_cycles_pages(column):
    column.show_menu("MARKER")
    column.more.click()
    assert column.more.text() == "MORE 2/3"
    assert column.buttons[0].text() == "LINE\nMARKER 1"
    column.more.click()
    column.more.click()
    assert column.more.text() == "MORE 1/3"


def test_single_page_menu_has_blank_more(column):
    column.show_menu("SWEEP")
    assert column.more.text() == "" and not column.more.isEnabled()


def test_toggle_shows_both_states_and_switches(column):
    column.show_menu("CENTER")
    key = press(column, "AUTO\nCENTER")
    assert key.key.states == ("OFF", "ON")
    assert key.value == "ON"
    key.click()
    assert key.value == "OFF"


def test_sub_level_and_return(column):
    column.show_menu("SETUP")
    press(column, "PLS LIGHT\nMEASURE")
    assert column.title.text() == "PLS LIGHT"
    assert column.menu_name == "SETUP"
    press(column, "RETURN")
    assert column.title.text() == "SETUP"


@pytest.mark.parametrize("trace", ["A", "B", "C"])
def test_trace_menu_per_active_trace(trace):
    assert trace_menu(trace).pages[0][0].label == f"WRITE\n{trace}"


def test_active_trace_key_changes_the_menu(column):
    column.show_menu("TRACE")
    press(column, "ACTIVE\nTRACE")
    assert column.buttons[0].text() == "WRITE\nB"


@pytest.mark.parametrize("menu,label", [
    ("SWEEP", "SEGMENT\nMEASURE"), ("SWEEP", "SEG POINT"), ("SPAN", "HORZN SCL"),
    ("ANALYSIS", "ANALYSIS2"), ("DISPLAY", "3D\nDISPLAY")])
def test_out_of_phase_soft_keys_are_greyed(column, menu, label):
    column.show_menu(menu)
    key = next(b for b in column.buttons if b.property("key_label") == label)
    assert not key.isEnabled()
    assert key.toolTip() == NOT_IN_VERSION


def test_ampersand_is_not_a_shortcut_marker(column):
    """"SET MARKER 1&2" must show as 1&2, not as "12" with an underlined 2."""
    seen = []
    column.soft_key_pressed.connect(lambda menu, label: seen.append((menu, label)))
    column.show_menu("MARKER")
    key = press(column, "SET\nMARKER 1&2")
    assert key.text() == "SET\nMARKER 1&&2"
    assert seen == [("MARKER", "SET MARKER 1&2")]
