"""What each soft key does. The labels live in menus.py, the command strings in commands.py;
this table only joins them (CLAUDE.md rule 1: no command string is typed here).

Key = (menu name, soft-key label as written in menus.py). Keys that are not in the table are
not wired yet: the window logs "not wired yet".
"""

from __future__ import annotations

from dataclasses import dataclass

from aq6317.instrument import commands as c


@dataclass(frozen=True)
class Entry:
    """Ask for a number, then set it. Numbers with `steps` (resolution) are chosen from a list."""
    command: c.Number
    title: str
    value_id: str | None = None          # state id of the current value, for the dialog
    linear_when_lin: bool = False        # REF LEVEL: unit pop-up in linear scale


@dataclass(frozen=True)
class Pick:
    """Choose one of several states (sensitivity)."""
    command: c.Choice
    title: str
    value_id: str


@dataclass(frozen=True)
class Flip:
    """Switch a toggle to its other state. The key follows what the analyzer reports."""
    command: c.Toggle
    option: str


@dataclass(frozen=True)
class Run:
    """Send a code that has no value (PEAK to CENTER)."""
    code: str


@dataclass(frozen=True)
class Set:
    """Send a fixed value (CENTER 1 preset, SAMPLING AUTO)."""
    command: c.Number
    value: float


@dataclass(frozen=True)
class Select:
    """Choose a fixed state of a choice (CW / PLS)."""
    command: c.Choice
    name: str


@dataclass(frozen=True)
class Pulse:
    """LPF / EXT TRG inside pulse light measurement."""
    name: str


@dataclass(frozen=True)
class Do:
    """Call a driver method that takes no value (SET MARKER 1&2)."""
    method: str


@dataclass(frozen=True)
class Ask:
    """Ask for a number, then call a driver method with `args` and the number (markers)."""
    method: str
    command: c.Number
    title: str
    value_id: str
    args: tuple[int, ...] = ()
    log_only: bool = False               # only in LOG scale


@dataclass(frozen=True)
class Digits:
    """LVL DIGIT: 1, 2 or 3 decimals."""


@dataclass(frozen=True)
class Method:
    """SPEC WD: choose the width method; the analyzer measures at once."""


@dataclass(frozen=True)
class Threshold:
    """SPEC THR: the threshold of the selected width method; the analyzer measures at once."""


@dataclass(frozen=True)
class Analysis1:
    """ANALYSIS1: choose POWER, FP-LD, DFB-LD or LED; the analyzer analyzes at once."""


@dataclass(frozen=True)
class TraceMode:
    """WRITE, FIX, HOLD of one trace, CALCULATE C, NORMALIZE C."""
    trace: str
    code: str


@dataclass(frozen=True)
class TraceNumber:
    """ROLL AVG A / B, CURVE FIT C, CURVE FIT PK C: ask for the number, then set the mode."""
    trace: str
    command: c.Number
    title: str
    value_id: str


@dataclass(frozen=True)
class TraceShown:
    """DISPLAY / BLANK of one trace."""
    trace: str


@dataclass(frozen=True)
class NextTrace:
    """ACTIVE TRACE: A → B → C → A."""


@dataclass(frozen=True)
class CopyTrace:
    source: str
    target: str


@dataclass(frozen=True)
class Label:
    """LABEL: the PC edits the text in a pop-up and sends it once (the analyzer's editor keys
    move a cursor on its own screen and have no GPIB codes)."""


@dataclass(frozen=True)
class Memory:
    """SAVE x→MEM / RECALL MEM→x: ask for the memory number (0 ... 31), then save or recall."""
    method: str
    trace: str
    command: c.Number
    title: str


@dataclass(frozen=True)
class MemoryList:
    """Show the PC's memory list (the analyzer's list window has no GPIB code). close: ENTER / CANCEL."""
    close: bool = False


@dataclass(frozen=True)
class ListKind:
    """LBL LIST CONDTN: label list or condition list. A PC setting: nothing is sent."""


@dataclass(frozen=True)
class TraceList:
    """TRACE LIST: the analyzer's own window has no GPIB code, so the PC shows its own list."""


Action = (Entry | Pick | Flip | Run | Set | Select | Pulse | Do | Ask | Digits | Method | Threshold | Analysis1
          | TraceMode | TraceNumber | TraceShown | NextTrace | CopyTrace | Label | TraceList | Memory
          | MemoryList | ListKind)

# CENTER 1-6 presets: the values shown on the keys in menus.py
CENTER_PRESETS = {"CENTER 1\n1310.00nm": 1310.00, "CENTER 2\n1550.00nm": 1550.00,
                  "CENTER 3\n850.00nm": 850.00, "CENTER 4\n980.00nm": 980.00,
                  "CENTER 5\n1152.27nm": 1152.27, "CENTER 6\n1523.07nm": 1523.07}

ACTIONS: dict[tuple[str, str], Action] = {
    # [CENTER]
    ("CENTER", "CENTER"): Entry(c.CENTER, "Center wavelength", "center"),
    ("CENTER", "START WL"): Entry(c.START, "Start wavelength", "start"),
    ("CENTER", "STOP WL"): Entry(c.STOP, "Stop wavelength", "stop"),
    ("CENTER", "PEAK\n→CENTER"): Run(c.PEAK_TO_CENTER),
    ("CENTER", "AUTO\nCENTER"): Flip(c.AUTO_CENTER, "auto_center"),
    **{("CENTER", label): Set(c.CENTER, nm) for label, nm in CENTER_PRESETS.items()},
    # [SPAN]
    ("SPAN", "SPAN"): Entry(c.SPAN, "Span", "span"),
    ("SPAN", "START WL"): Entry(c.START, "Start wavelength", "start"),
    ("SPAN", "STOP WL"): Entry(c.STOP, "Stop wavelength", "stop"),
    ("SPAN", "Δλ→SPAN"): Run(c.WIDTH_TO_SPAN),
    ("SPAN", "0nm SWEEP\nTIME"): Entry(c.ZERO_SPAN_TIME, "Sweep time at 0 nm span"),
    # [LEVEL]
    ("LEVEL", "REF LEVEL"): Entry(c.REF_LEVEL, "Reference level", "ref_level", linear_when_lin=True),
    ("LEVEL", "LOG SCALE"): Entry(c.LOG_SCALE, "Log scale", "log_scale"),
    ("LEVEL", "LIN SCALE"): Run(c.LINEAR_SCALE),
    ("LEVEL", "PEAK\n→REF LEVEL"): Run(c.PEAK_TO_REF),
    ("LEVEL", "AUTO\nREF LEVEL"): Flip(c.AUTO_REF, "auto_ref"),
    ("LEVEL", "dBm\ndBm/nm"): Flip(c.LEVEL_UNIT, "level_unit"),
    # [SETUP]
    ("SETUP", "RESOLN"): Entry(c.RESOLUTION, "Resolution", "resolution"),
    ("SETUP", "SENS"): Pick(c.SENSITIVITY, "Sensitivity", "sensitivity"),
    ("SETUP", "AVERAGE\nTIMES"): Entry(c.AVERAGE, "Average times", "average"),
    ("SETUP", "SAMPLING\nAUTO"): Set(c.SAMPLING, 0),
    ("SETUP", "SAMPLING\nPT"): Entry(c.SAMPLING, "Sampling points", "sampling"),
    ("SETUP", "CW LIGHT\nMEASURE"): Select(c.LIGHT_MODE, "CW"),
    ("SETUP", "PLS LIGHT\nMEASURE"): Select(c.LIGHT_MODE, "PLS"),
    ("SETUP", "RESOLN\nCORRECT"): Flip(c.RESOLUTION_CORRECTION, "resolution_correct"),
    ("SETUP", "MEAS WL"): Flip(c.WAVELENGTH_BASIS, "meas_wl"),
    ("PLS LIGHT", "LPF MODE"): Pulse("LPF"),
    ("PLS LIGHT", "EXT TRG\nMODE"): Pulse("EXT TRG"),
    # [SWEEP]
    ("SWEEP", "SWEEP\nMKR L1-L2"): Flip(c.SWEEP_BETWEEN_MARKERS, "sweep_mkr"),
    ("SWEEP", "SWP INTVL"): Entry(c.SWEEP_INTERVAL, "Repeat sweep interval"),
    # [MARKER]
    ("MARKER", "MARKER"): Ask("set_marker", c.MARKER, "Moving marker", "marker"),
    ("MARKER", "MARKER\n→CENTER"): Run(c.MARKER_TO_CENTER),
    ("MARKER", "MARKER\n→REF LEVEL"): Run(c.MARKER_TO_REF),
    ("MARKER", "LINE\nMARKER 1"): Ask("set_line_marker", c.LINE_MARKER_1, "Line marker 1", "line_L1", (1,)),
    ("MARKER", "LINE\nMARKER 2"): Ask("set_line_marker", c.LINE_MARKER_2, "Line marker 2", "line_L2", (2,)),
    ("MARKER", "LINE\nMARKER 3"): Ask("set_line_marker", c.LINE_MARKER_3, "Line marker 3", "line_L3", (3,), True),
    ("MARKER", "LINE\nMARKER 4"): Ask("set_line_marker", c.LINE_MARKER_4, "Line marker 4", "line_L4", (4,), True),
    ("MARKER", "MKR L1-L2\n→SPAN"): Run(c.LINE_MARKERS_TO_SPAN),
    ("MARKER", "SEARCH\nL1-L2"): Flip(c.SEARCH_BETWEEN_MARKERS, "search_l1l2"),
    ("MARKER", "LINE MKR\nCLEAR"): Do("clear_line_markers"),
    ("MARKER", "MULTI-MKR\nDISPLAY"): Flip(c.MULTI_MARKER, "multi_marker"),
    ("MARKER", "OFFSET\nSPACING"): Flip(c.MARKER_DIFFERENCE, "marker_diff"),
    ("MARKER", "LVL DIGIT"): Digits(),
    ("MARKER", "MKR AUTO\nUPDATE"): Flip(c.MARKER_AUTO_UPDATE, "marker_update"),
    # [PEAK SEARCH]
    ("PEAK SEARCH", "PEAK\nSEARCH"): Run(c.PEAK_SEARCH),
    ("PEAK SEARCH", "BOTTOM\nSEARCH"): Run(c.BOTTOM_SEARCH),
    ("PEAK SEARCH", "NEXT\nSEARCH"): Run(c.NEXT_SEARCH),
    ("PEAK SEARCH", "NEXT SRCH\nRIGHT"): Run(c.NEXT_RIGHT),
    ("PEAK SEARCH", "NEXT SRCH\nLEFT"): Run(c.NEXT_LEFT),
    ("PEAK SEARCH", "AUTO\nSEARCH"): Flip(c.AUTO_SEARCH, "auto_search"),
    ("PEAK SEARCH", "MODE DIFF"): Entry(c.MODE_DIFFERENCE, "Mode difference", "mode_diff"),
    # [ANALYSIS] spectral width, and the PARAMETER menu of each method
    ("ANALYSIS", "SPEC WD"): Method(),
    ("ANALYSIS", "SPEC THR"): Threshold(),
    ("ANALYSIS", "ANALYSIS1"): Analysis1(),
    ("ANALYSIS", "AUTO\nANALYSIS"): Flip(c.AUTO_ANALYSIS, "auto_analysis"),
    ("POWER", "PWR OFSET"): Entry(c.POWER_OFFSET, "Power offset", "pwr_offset"),
    ("ENVELOPE", "ENV TH1"): Entry(c.ENVELOPE_TH1, "Envelope threshold TH1", "env_th1"),
    ("ENVELOPE", "ENV TH2"): Entry(c.ENVELOPE_TH2, "Envelope limit TH2", "env_th2"),
    ("ENVELOPE", "ENV K"): Entry(c.ENVELOPE_K, "Envelope magnification K", "env_k"),
    ("THRESH", "THRESH TH"): Entry(c.THRESHOLD_TH, "Threshold TH", "thr_th"),
    ("THRESH", "THRESH K"): Entry(c.THRESHOLD_K, "Threshold magnification K", "thr_k"),
    ("THRESH", "MODE FIT"): Flip(c.MODE_FIT, "mode_fit"),
    ("RMS", "RMS TH"): Entry(c.RMS_TH, "RMS threshold TH", "rms_th"),
    ("RMS", "RMS K"): Entry(c.RMS_K, "RMS magnification K", "rms_k"),
    ("PEAK RMS", "PK RMS TH"): Entry(c.PEAK_RMS_TH, "Peak RMS threshold TH", "prm_th"),
    ("PEAK RMS", "PK RMS K"): Entry(c.PEAK_RMS_K, "Peak RMS magnification K", "prm_k"),
    ("NOTCH", "NOTCH TH"): Entry(c.NOTCH_TH, "Notch threshold TH", "notch_th"),
    ("NOTCH", "PEAK\nBOTTOM"): Flip(c.NOTCH_SIDE, "notch_side"),
    # [TRACE]: page 1 depends on the active trace (menus.trace_menu)
    **{("TRACE", f"WRITE\n{t}"): TraceMode(t, c.TRACE_WRITE[t]) for t in c.TRACES},
    **{("TRACE", f"FIX\n{t}"): TraceMode(t, c.TRACE_FIX[t]) for t in c.TRACES},
    ("TRACE", "MAX HOLD\nA"): TraceMode("A", c.TRACE_HOLD["A"]),
    ("TRACE", "MIN HOLD\nB"): TraceMode("B", c.TRACE_HOLD["B"]),
    **{("TRACE", f"ROLL AVG\n{t}"): TraceNumber(t, c.ROLLING_AVERAGE[t], f"Rolling average {t} (times)",
                                                 f"roll_avg_{t.lower()}") for t in c.ROLLING_AVERAGE},
    **{("TRACE", f"DISPLAY {t}\nBLANK {t}"): TraceShown(t) for t in c.TRACES},
    ("TRACE", "ACTIVE\nTRACE"): NextTrace(),
    ("TRACE", "TRACE LIST"): TraceList(),
    **{("TRACE", f"TRACE\n{src}→{dst}"): CopyTrace(src, dst) for src, dst in c.COPY_TRACE},
    **{("CALCULATE C", label): TraceMode("C", c.CALCULATE_C[name]) for label, name in (
        ("A-B→C", "A-B"), ("B-A→C", "B-A"), ("A-B(LIN)\n→C", "A-B(LIN)"), ("B-A(LIN)\n→C", "B-A(LIN)"),
        ("A+B(LIN)\n→C", "A+B(LIN)"))},
    ("EFFECT C", "NORMALIZE\nC"): TraceMode("C", c.NORMALIZE_C),
    ("EFFECT C", "CURVE FIT\nC"): TraceNumber("C", c.CURVE_FIT_C, "Curve fit C: limit", "curve_fit_c"),
    ("EFFECT C", "CURVE FIT\nPK C"): TraceNumber("C", c.CURVE_FIT_PEAK_C, "Curve fit peak C: limit",
                                                  "curve_fit_pk_c"),
    # [DISPLAY]
    ("DISPLAY", "NORMAL\nDISPLAY"): Select(c.DISPLAY_MODE, "NORMAL"),
    ("DISPLAY", "SPLIT\nDISPLAY"): Select(c.DISPLAY_MODE, "SPLIT"),         # then the SPLIT menu opens
    ("DISPLAY", "LABEL"): Label(),
    ("DISPLAY", "NOISE MSK"): Entry(c.NOISE_MASK, "Noise mask", "noise_mask"),
    ("DISPLAY", "MASK LINE"): Flip(c.MASK_LINE, "mask_line"),
    ("DISPLAY", "GRAPH\nCLEAR"): Do("clear_graph"),
    **{("SPLIT", f"TRACE {t}"): Flip(c.SPLIT_POSITION[t], f"split_{t.lower()}") for t in c.TRACES},
    ("SPLIT", "UPPER\nHOLD"): Flip(c.UPPER_HOLD, "upper_hold"),
    ("SPLIT", "LOWER\nHOLD"): Flip(c.LOWER_HOLD, "lower_hold"),
    # [MEMORY]
    ("MEMORY", "SAVE"): MemoryList(), ("MEMORY", "RECALL"): MemoryList(), ("MEMORY", "MEMORY\nLIST"): MemoryList(),
    **{("SAVE", f"SAVE\n{t}→MEM"): Memory("save_trace", t, c.SAVE_TRACE[t], f"Save trace {t} to memory")
       for t in c.TRACES},
    **{("RECALL", f"RECALL\nMEM→{t}"): Memory("recall_trace", t, c.RECALL_TRACE[t], f"Recall memory to trace {t}")
       for t in c.TRACES},
    **{(menu, "LBL LIST\nCONDTN"): ListKind() for menu in ("SAVE", "RECALL", "MEMORY LIST")},
    **{(menu, key): MemoryList(close=True) for menu in ("SAVE", "RECALL") for key in ("ENTER", "CANCEL")},
    # The same marker keys are in two or three menus.
    **{(menu, label): action for menu in ("MARKER", "PEAK SEARCH") for label, action in {
        "SET\nMARKER 1&2": Do("set_marker_1_2"),
        "SET MKR": Ask("set_fixed_marker", c.SET_FIXED_MARKER, "Set fixed marker", "free_marker"),
        "CLR MKR": Ask("clear_fixed_marker", c.CLEAR_FIXED_MARKER, "Clear fixed marker", "first_marker"),
    }.items()},
    **{(menu, "ALL MKR\nCLEAR"): Do("clear_markers") for menu in ("MARKER", "PEAK SEARCH", "ANALYSIS")},
}


# The white value boxes on the screen (ui/graph_pane.py): a click does the same as this soft key.
# nm/D is the span divided by 10, so its box opens SPAN.
VALUE_BOXES = {"REF": ("LEVEL", "REF LEVEL"), "dB/D": ("LEVEL", "LOG SCALE"), "RES": ("SETUP", "RESOLN"),
               "SENS": ("SETUP", "SENS"), "AVG": ("SETUP", "AVERAGE\nTIMES"),
               "SMPL": ("SETUP", "SAMPLING\nPT"), "start": ("CENTER", "START WL"),
               "center": ("CENTER", "CENTER"), "stop": ("CENTER", "STOP WL"), "div": ("SPAN", "SPAN")}


def action_for(menu: str, label: str) -> Action | None:
    return ACTIONS.get((menu, label))


# The same keys with the line break written as a space (the text of soft_key_pressed).
WIRED = {(menu, label.replace("\n", " ")) for menu, label in ACTIONS}
