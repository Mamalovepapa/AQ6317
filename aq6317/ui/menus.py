"""Soft-key menus of the front-panel keys, in the analyzer's order.

Source: AQ6317B manual chapter 5 (section 5.1) and docs/GPIB_COMMANDS.md
"Soft-key menus". This module holds LABELS ONLY. Command strings live in
aq6317/instrument/commands.py (CLAUDE.md rule 1); the wiring is PLAN steps 4-5.

A menu is a list of pages. A page has at most 8 keys; when a menu has more than
one page, slot 8 is the MORE n/m key, which the soft-key column adds itself, so
such pages hold at most 7 keys. `None` is an empty slot (blank key on the analyzer).
"""

from __future__ import annotations

from dataclasses import dataclass

SOFTKEY_SLOTS = 8
NOT_IN_VERSION = "Not in this version"


@dataclass(frozen=True)
class SoftKey:
    label: str
    phase1: bool = True       # False -> shown disabled with tooltip NOT_IN_VERSION
    toggle: bool = False      # latching key (shown reversed when on)


Page = list[SoftKey | None]

K = SoftKey  # short alias for the tables below


def _off(label: str) -> SoftKey:
    return SoftKey(label, phase1=False)


MENUS: dict[str, list[Page]] = {
    # 5.1.1
    "SWEEP": [[
        K("AUTO"), K("REPEAT"), K("SINGLE"), K("STOP"),
        K("SEGMENT\nMEASURE"), K("SEG POINT\n1001"),
        K("SWEEP\nMKR L1-L2", toggle=True), K("SWP INTVL\nMINIMUM"),
    ]],
    # 5.1.2 (wavelength display mode)
    "CENTER": [
        [K("CENTER\n1550.00nm"), K("START WL\n1545.00nm"), K("STOP WL\n1555.00nm"),
         K("PEAK→\nCENTER"), K("AUTO\nCENTER", toggle=True),
         K("CENTER 1\n1310.00nm"), K("CENTER 2\n1550.00nm")],
        [K("CENTER 3\n850.00nm"), K("CENTER 4\n980.00nm"),
         K("CENTER 5\n1152.27nm"), K("CENTER 6\n1523.07nm")],
    ],
    # 5.1.4 (wavelength display mode)
    "SPAN": [[
        K("SPAN\n10.0nm"), K("START WL\n1545.00nm"), K("STOP WL\n1555.00nm"),
        K("Δλ→\nSPAN"), K("0nm SWEEP\nTIME MIN"), _off("HORZN SCL\nnm THz"),
    ]],
    # 5.1.6
    "LEVEL": [
        [K("REF LEVEL\n-20.0dBm"), K("LOG SCALE\n5.0dB/D"), K("LIN SCALE"),
         K("BASE LVL\n0.0mW"), K("PEAK→\nREF LEVEL"), K("AUTO\nREF LEVEL", toggle=True),
         K("dBm\ndBm/nm", toggle=True)],
        [_off("SUB LOG"), _off("SUB LIN"), _off("SUB SCALE\ndB/km"), _off("SUB SCALE\n%/D"),
         _off("OFST LVL"), _off("LENGTH"), _off("AUTO\nSUB SCALE")],
    ],
    # 5.1.7
    "SETUP": [
        [K("RESOLN\n0.05nm"), K("SENS NORM\nRANG HOLD"), K("AVERAGE\nTIMES 1"),
         K("SAMPLING\nAUTO", toggle=True), K("SAMPLING\nPT 1001"),
         K("CW LIGHT\nMEASURE"), K("PLS LIGHT\nMEASURE")],
        [K("RESOLN\nCORRECT", toggle=True), _off("TLS SYNC\nSWEEP"),
         K("MEAS WL\nAIR VAC", toggle=True)],
    ],
    # 5.1.8
    "MARKER": [
        [K("MARKER"), K("MARKER→\nCENTER"), K("MARKER→\nREF LEVEL"), K("SET\nMARKER 1&2"),
         K("SET MKR"), K("CLR MKR"), K("ALL MKR\nCLEAR")],
        [K("LINE\nMARKER 1"), K("LINE\nMARKER 2"), K("LINE\nMARKER 3"), K("LINE\nMARKER 4"),
         K("MKR L1-L2\n→SPAN"), K("SEARCH\nL1-L2", toggle=True), K("LINE MKR\nCLEAR")],
        [K("MULTI-MKR\nDISPLAY", toggle=True), K("OFFSET\nSPACING", toggle=True),
         K("LVL DIGIT 2"), _off("MKR LIST\nPRINT"), K("MKR AUTO\nUPDATE", toggle=True),
         _off("MKR UNIT\nnm THz")],
    ],
    # 5.1.9
    "PEAK SEARCH": [
        [K("PEAK\nSEARCH"), K("BOTTOM\nSEARCH"), K("NEXT\nSEARCH"), K("NEXT SRCH\nRIGHT"),
         K("NEXT SRCH\nLEFT"), K("SET\nMARKER 1&2"), K("SET MKR")],
        [K("CLR MKR"), K("ALL MKR\nCLEAR"), K("AUTO\nSEARCH", toggle=True),
         None, None, None, K("MODE DIFF\n3.00dB")],
    ],
    # 5.1.10
    "ANALYSIS": [[
        K("SPEC WD\nENVELOPE"), K("ANALYSIS1\nSMSR"), _off("ANALYSIS2\nEDFA NF"),
        K("SPEC THR\n3.0dB"), K("PARAMETER\n(ENV)"), K("AUTO\nANALYSIS", toggle=True),
        K("ALL MKR\nCLEAR"), _off("SWITCH\nDISPLAY"),
    ]],
    # 5.1.12
    "DISPLAY": [[
        K("NORMAL\nDISPLAY"), K("SPLIT\nDISPLAY"), _off("3D\nDISPLAY"), K("LABEL"),
        K("NOISE MSK\nOFF"), K("MASK LINE\nVERT HRZN", toggle=True), K("GRAPH\nCLEAR"), None,
    ]],
    # 5.1.13
    "MEMORY": [[
        K("SAVE"), K("RECALL"), K("MEMORY\nLIST"), None, None, None, None, None,
    ]],
}


def trace_menu(active: str = "A") -> list[Page]:
    """[TRACE] menu (5.1.11). Page 1 depends on the active trace A, B or C."""
    if active == "A":
        page1: Page = [K("WRITE\nA"), K("FIX\nA"), K("MAX HOLD\nA"), K("ROLL AVG\nA 100"),
                       K("DISPLAY A\nBLANK A", toggle=True)]
    elif active == "B":
        page1 = [K("WRITE\nB"), K("FIX\nB"), K("MIN HOLD\nB"), K("ROLL AVG\nB 100"),
                 K("DISPLAY B\nBLANK B", toggle=True)]
    elif active == "C":
        page1 = [K("WRITE\nC"), K("FIX\nC"), K("CALCULATE\nC"), K("EFFECT\nC"),
                 K("DISPLAY C\nBLANK C", toggle=True)]
    else:
        raise ValueError(f"active trace must be A, B or C, not {active!r}")
    page1 += [K("ACTIVE\nTRACE ABC"), K("TRACE\nLIST")]
    page2: Page = [K("TRACE\nA→B"), K("TRACE\nA→C"), K("TRACE\nB→A"),
                   K("TRACE\nB→C"), K("TRACE\nC→A"), K("TRACE\nC→B")]
    return [page1, page2]


MENUS["TRACE"] = trace_menu("A")

# Front-panel key groups of SPEC 3.2 that open a soft-key menu.
# (LOCAL is a direct key without a menu.)
MENU_KEYS = ("SWEEP", "CENTER", "SPAN", "LEVEL", "SETUP", "MARKER",
             "PEAK SEARCH", "ANALYSIS", "TRACE", "DISPLAY", "MEMORY")
