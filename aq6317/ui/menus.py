"""Soft-key menus of the front-panel keys, in the AQ6317B's own order.

Source: AQ6317B manual chapter 5 (section 5.1) and docs/GPIB_COMMANDS.md
"Soft-key menus". LABELS ONLY: command strings live in
aq6317/instrument/commands.py (CLAUDE.md rule 1).

Tree: Menu -> pages -> up to 8 keys -> optional sub-level (another Menu).
The MORE key is separate (9th key), so it is not part of a page. `None` is a blank key.
`value` and `active` hold ids that InstrumentState.value_text() turns into text.
"""

from __future__ import annotations

from dataclasses import dataclass

SOFTKEY_SLOTS = 8
NOT_IN_VERSION = "Not in this version"


@dataclass(frozen=True)
class SoftKey:
    label: str
    value: str | None = None                 # id of the value shown on the key
    states: tuple[str, ...] = ()             # toggle key: all states; `value` is the one that is on
    active: tuple[str, str] | None = None    # latched key: (id, value) that makes it "pressed"
    entry: bool = False                      # takes a number (drawn with a pointed left edge)
    sub: Menu | None = None                  # opens a sub-level
    back: bool = False                       # returns from a sub-level
    phase1: bool = True                      # False -> greyed, tooltip NOT_IN_VERSION


Page = list[SoftKey | None]


@dataclass(frozen=True)
class Menu:
    name: str
    pages: list[Page]


K = SoftKey  # short alias for the tables below
ON_OFF = ("OFF", "ON")
RETURN = K("RETURN", back=True)


def _off(label: str, **kw) -> SoftKey:
    return SoftKey(label, phase1=False, **kw)


def _entry(label: str, value: str | None = None, **kw) -> SoftKey:
    return SoftKey(label, value=value, entry=True, **kw)


def _toggle(label: str, value: str, states: tuple[str, ...] = ON_OFF, **kw) -> SoftKey:
    return SoftKey(label, value=value, states=states, **kw)


# SET MKR / CLR MKR: the SET / CLEAR / CANCEL sub-level of the analyzer is the number pop-up here.
# ---------------------------------------------------------------- sub-levels
PULSE_MENU = Menu("PLS LIGHT", [[
    K("LPF MODE", active=("pulse_mode", "LPF")),
    _off("PEAK HOLD\nMODE", value="peak_hold", entry=True, active=("pulse_mode", "PEAK HOLD")),
    K("EXT TRG\nMODE", active=("pulse_mode", "EXT TRG")), RETURN]])

PARAMETER_MENUS: dict[str, Menu] = {
    "ENVELOPE": Menu("ENVELOPE", [[_entry("ENV TH1", "env_th1"), _entry("ENV TH2", "env_th2"),
                                   _entry("ENV K", "env_k"), RETURN]]),
    "THRESH": Menu("THRESH", [[_entry("THRESH TH", "thr_th"), _entry("THRESH K", "thr_k"),
                               _toggle("MODE FIT", "mode_fit"), RETURN]]),
    "RMS": Menu("RMS", [[_entry("RMS TH", "rms_th"), _entry("RMS K", "rms_k"), RETURN]]),
    "PEAK RMS": Menu("PEAK RMS", [[_entry("PK RMS TH", "prm_th"), _entry("PK RMS K", "prm_k"), RETURN]]),
    "NOTCH": Menu("NOTCH", [[_entry("NOTCH TH", "notch_th"),
                             _toggle("PEAK\nBOTTOM", "notch_side", ("PEAK", "BOTTOM")), RETURN]]),
    "SMSR": Menu("SMSR", [[_toggle("SMSR MODE", "smsr_mode", ("1", "2")),
                           _entry("SMSR MASK"), RETURN]]),
    "POWER": Menu("POWER", [[_entry("PWR OFSET", "pwr_offset"), RETURN]]),
}

# Latched by the TRC? reply (commands.trace_mode_name).
CALCULATE_MENU = Menu("CALCULATE C", [[
    K("A-B→C", active=("trace_mode_c", "A-B")), K("B-A→C", active=("trace_mode_c", "B-A")),
    K("A-B(LIN)\n→C", active=("trace_mode_c", "A-B(LIN)")), K("B-A(LIN)\n→C", active=("trace_mode_c", "B-A(LIN)")),
    K("A+B(LIN)\n→C", active=("trace_mode_c", "A+B(LIN)")), RETURN]])
EFFECT_MENU = Menu("EFFECT C", [[
    K("NORMALIZE\nC", active=("trace_mode_c", "NORM")),
    _entry("CURVE FIT\nC", "curve_fit_c", active=("trace_mode_c", "CRV FIT")),
    _entry("CURVE FIT\nPK C", "curve_fit_pk_c", active=("trace_mode_c", "CRV PK")), RETURN]])

SPLIT_MENU = Menu("SPLIT", [[
    _toggle("TRACE A", "split_a", ("UP", "LOW")), _toggle("TRACE B", "split_b", ("UP", "LOW")),
    _toggle("TRACE C", "split_c", ("UP", "LOW")), _toggle("UPPER\nHOLD", "upper_hold"),
    _toggle("LOWER\nHOLD", "lower_hold"), RETURN]])

_LIST_KEY = _toggle("LBL LIST\nCONDTN", "memory_list", ("LBL", "CONDTN"))
# The PC asks for the memory number in a pop-up; ENTER and CANCEL only go back (and close the list).
SAVE_MENU = Menu("SAVE", [[
    _entry("SAVE\nA→MEM"), _entry("SAVE\nB→MEM"), _entry("SAVE\nC→MEM"), _LIST_KEY,
    K("ENTER", back=True), K("CANCEL", back=True), RETURN]])
RECALL_MENU = Menu("RECALL", [[
    _entry("RECALL\nMEM→A"), _entry("RECALL\nMEM→B"), _entry("RECALL\nMEM→C"), _LIST_KEY,
    K("ENTER", back=True), K("CANCEL", back=True), RETURN]])
MEMORY_LIST_MENU = Menu("MEMORY LIST", [[_LIST_KEY, RETURN]])


# ------------------------------------------------- menus that depend on the state
def trace_menu(active: str = "A") -> Menu:
    """[TRACE] (5.1.11). Page 1 depends on the active trace A, B or C."""
    if active not in ("A", "B", "C"):
        raise ValueError(f"active trace must be A, B or C, not {active!r}")
    t, mode = active, f"trace_mode_{active.lower()}"
    page1: Page = [K(f"WRITE\n{t}", active=(mode, "WRITE")), K(f"FIX\n{t}", active=(mode, "FIX"))]
    if t == "C":
        page1 += [K("CALCULATE\nC", sub=CALCULATE_MENU), K("EFFECT\nC", sub=EFFECT_MENU)]
    else:
        hold = "MAX HOLD" if t == "A" else "MIN HOLD"
        page1 += [K(f"{hold}\n{t}", active=(mode, hold)),
                  _entry(f"ROLL AVG\n{t}", f"roll_avg_{t.lower()}", active=(mode, "ROLL AVG"))]
    page1 += [
        _toggle(f"DISPLAY {t}\nBLANK {t}", f"trace_shown_{t.lower()}", (f"DISPLAY {t}", f"BLANK {t}")),
        _toggle("ACTIVE\nTRACE", "active_trace", ("A", "B", "C")),
        K("TRACE LIST"),
    ]
    page2: Page = [K("TRACE\nA→B"), K("TRACE\nA→C"), K("TRACE\nB→A"),
                   K("TRACE\nB→C"), K("TRACE\nC→A"), K("TRACE\nC→B")]
    return Menu("TRACE", [page1, page2])


def analysis_menu(method: str = "ENVELOPE") -> Menu:
    """[ANALYSIS] (5.1.10). PARAMETER opens the menu of the selected width method or ANALYSIS1 kind.
    FP-LD, DFB-LD and LED have a parameter window instead (not in Phase 1): PARAMETER is greyed."""
    kind = "analysis_kind"
    parameter = (K("PARAMETER", sub=PARAMETER_MENUS[method]) if method in PARAMETER_MENUS
                 else _off("PARAMETER"))
    return Menu("ANALYSIS", [[
        _entry("SPEC WD", "spec_width_method", active=(kind, "SPEC WD")),
        _entry("ANALYSIS1", "analysis1", active=(kind, "ANALYSIS1")),
        _off("ANALYSIS2", value="analysis2"),
        _entry("SPEC THR", "spec_threshold"),
        parameter,
        _toggle("AUTO\nANALYSIS", "auto_analysis"),
        K("ALL MKR\nCLEAR"), _off("SWITCH\nDISPLAY"),
    ]])


# ------------------------------------------------------------------ main menus
MENUS: dict[str, Menu] = {m.name: m for m in (
    # 5.1.1. SEGMENT MEASURE and SEG POINT are not in SPEC Phase 1.
    Menu("SWEEP", [[
        K("AUTO", active=("sweep_state", "AUTO")), K("REPEAT", active=("sweep_state", "REPEAT")),
        K("SINGLE", active=("sweep_state", "SINGLE")), K("STOP", active=("sweep_state", "STOP")),
        _off("SEGMENT\nMEASURE"), _off("SEG POINT", value="segment_point", entry=True),
        _toggle("SWEEP\nMKR L1-L2", "sweep_mkr"), _entry("SWP INTVL", "sweep_interval"),
    ]]),
    # 5.1.2 (wavelength display mode)
    Menu("CENTER", [
        [_entry("CENTER", "center"), _entry("START WL", "start"), _entry("STOP WL", "stop"),
         _entry("PEAK\n→CENTER"), _toggle("AUTO\nCENTER", "auto_center"),
         _entry("CENTER 1\n1310.00nm"), _entry("CENTER 2\n1550.00nm")],
        [_entry("CENTER 3\n850.00nm"), _entry("CENTER 4\n980.00nm"),
         _entry("CENTER 5\n1152.27nm"), _entry("CENTER 6\n1523.07nm")],
    ]),
    # 5.1.4 (wavelength display mode)
    Menu("SPAN", [[
        _entry("SPAN", "span"), _entry("START WL", "start"), _entry("STOP WL", "stop"),
        _entry("Δλ→SPAN"), _entry("0nm SWEEP\nTIME", "zero_span_time"),
        _off("HORZN SCL", value="x_unit", states=("nm", "THz")),
    ]]),
    # 5.1.6
    Menu("LEVEL", [
        [_entry("REF LEVEL", "ref_level"),
         _entry("LOG SCALE", "log_scale", active=("level_scale", "LOG")),
         K("LIN SCALE", active=("level_scale", "LIN")), _off("BASE LVL", value="base_level"),
         _entry("PEAK\n→REF LEVEL"), _toggle("AUTO\nREF LEVEL", "auto_ref"),
         _toggle("dBm\ndBm/nm", "level_unit", ("dBm", "dBm/nm"))],
        [_off("SUB LOG"), _off("SUB LIN"), _off("SUB SCALE\ndB/km"), _off("SUB SCALE\n%/D"),
         _off("OFST LVL"), _off("LENGTH"), _off("AUTO\nSUB SCALE")],
    ]),
    # 5.1.7
    Menu("SETUP", [
        [_entry("RESOLN", "resolution"), _entry("SENS", "sensitivity"),
         _entry("AVERAGE\nTIMES", "average"),
         K("SAMPLING\nAUTO", active=("sampling_mode", "AUTO")),
         _entry("SAMPLING\nPT", "sampling", active=("sampling_mode", "MANU")),
         K("CW LIGHT\nMEASURE", active=("light_mode", "CW")),
         K("PLS LIGHT\nMEASURE", active=("light_mode", "PLS"), sub=PULSE_MENU)],
        [_toggle("RESOLN\nCORRECT", "resolution_correct"),
         _off("TLS SYNC\nSWEEP", value="tls_sync", states=ON_OFF),
         _toggle("MEAS WL", "meas_wl", ("AIR", "VAC"))],
    ]),
    # 5.1.8
    Menu("MARKER", [
        [_entry("MARKER"), _entry("MARKER\n→CENTER"), _entry("MARKER\n→REF LEVEL"),
         K("SET\nMARKER 1&2"), _entry("SET MKR"), _entry("CLR MKR"), K("ALL MKR\nCLEAR")],
        [_entry("LINE\nMARKER 1"), _entry("LINE\nMARKER 2"), _entry("LINE\nMARKER 3"),
         _entry("LINE\nMARKER 4"), _entry("MKR L1-L2\n→SPAN"),
         _toggle("SEARCH\nL1-L2", "search_l1l2"), K("LINE MKR\nCLEAR")],
        [_toggle("MULTI-MKR\nDISPLAY", "multi_marker"),
         _toggle("OFFSET\nSPACING", "marker_diff", ("OFFSET", "SPACING")),
         _entry("LVL DIGIT", "level_digit"), _off("MKR LIST\nPRINT"),
         _toggle("MKR AUTO\nUPDATE", "marker_update"),
         _off("MKR UNIT", value="marker_unit", states=("nm", "THz"))],
    ]),
    # 5.1.9
    Menu("PEAK SEARCH", [
        [_entry("PEAK\nSEARCH", active=("search_kind", "PEAK")),
         _entry("BOTTOM\nSEARCH", active=("search_kind", "BOTTOM")), _entry("NEXT\nSEARCH"),
         _entry("NEXT SRCH\nRIGHT"), _entry("NEXT SRCH\nLEFT"), K("SET\nMARKER 1&2"),
         _entry("SET MKR")],
        [_entry("CLR MKR"), K("ALL MKR\nCLEAR"),
         _toggle("AUTO\nSEARCH", "auto_search"), None, None, None,
         _entry("MODE DIFF", "mode_diff")],
    ]),
    analysis_menu(),
    trace_menu(),
    # 5.1.12
    Menu("DISPLAY", [[
        K("NORMAL\nDISPLAY", active=("display_mode", "NORMAL")),
        K("SPLIT\nDISPLAY", active=("display_mode", "SPLIT"), sub=SPLIT_MENU),
        _off("3D\nDISPLAY"), K("LABEL"), _entry("NOISE MSK", "noise_mask"),
        _toggle("MASK LINE", "mask_line", ("VERT", "HRZN")), K("GRAPH\nCLEAR"),
    ]]),
    # 5.1.13
    Menu("MEMORY", [[K("SAVE", sub=SAVE_MENU), K("RECALL", sub=RECALL_MENU),
                     K("MEMORY\nLIST", sub=MEMORY_LIST_MENU)]]),
)}

# Front-panel key groups of SPEC 3.2 that open a soft-key menu.
# (LOCAL is a direct key without a menu.)
MENU_KEYS = ("CENTER", "SPAN", "LEVEL", "SETUP", "SWEEP", "TRACE", "DISPLAY",
             "MARKER", "PEAK SEARCH", "ANALYSIS", "MEMORY")


def walk(menu: Menu):
    """Yield a menu and all its sub-levels."""
    yield menu
    for page in menu.pages:
        for key in page:
            if key is not None and key.sub is not None:
                yield from walk(key.sub)
