"""commands.py must match docs/GPIB_COMMANDS.md (CLAUDE.md rules 1, 6, 7)."""

import re
from pathlib import Path

import pytest

from aq6317.instrument import commands as c

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "GPIB_COMMANDS.md").read_text(encoding="utf-8").split("## Soft-key menus")[0]


def documented() -> dict[str, str]:
    """code (without the * placeholders) -> table row of the command map."""
    rows: dict[str, str] = {}
    for line in DOC.splitlines():
        if not line.startswith("|"):
            continue
        for token in re.findall(r"`([^`]+)`", line):
            code = token if token.startswith("*") else re.sub(r"\*[*.E±]*$", "", token)
            rows.setdefault(code, line)
    return rows


ROWS = documented()


def codes_of(d) -> list[str]:
    if isinstance(d, str):
        return [d]
    if isinstance(d, c.Choice):
        return [d.query, *d.codes.values()]
    if isinstance(d, (c.Number, c.Toggle)) and getattr(d, "has_query", True):
        return [d.code, d.query]          # the query form must be in the document too
    return [d.code]


def test_every_code_is_in_the_document_and_not_verify():
    codes = [code for d in c.definitions() for code in codes_of(d)]
    assert len(codes) > 100
    missing: list[str] = []
    for code in codes:
        if code not in ROWS and re.sub(r"\?$", "", code) in ROWS and code.endswith("?"):
            base = ROWS[re.sub(r"\?$", "", code)]
            if "?" not in base and "query" not in base.lower():
                missing.append(code)
            continue
        if code not in ROWS and code in ("DSPB?", "DSPC?"):
            assert "`DSPA?` etc." in ROWS["DSPA"]         # the document writes "DSPA? etc."
            continue
        assert code in ROWS, f"{code} is not in GPIB_COMMANDS.md"
        assert "VERIFY" not in ROWS[code].split("|")[-2], code
    assert not missing, f"queries the document does not show: {missing}"


def test_ranges_match_the_document():
    for d in c.definitions():
        if not isinstance(d, c.Number) or d.code in ("SW", "FIG", "ACTV"):     # listed as a legend
            continue
        row = ROWS[d.code].replace("−", "-").replace("–", " to ")
        numbers = {float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", row)}
        for limit in (d.low, d.high, *d.extra):
            assert limit in numbers, f"{d.code}: {limit} is not in: {row}"


def test_no_command_strings_outside_commands_py():
    """Distinctive codes must not be typed anywhere else in the program."""
    pattern = re.compile(r"""["'](CTRWL|SPAN\d|REFL|LSCL|RESLN|SMPL[\d?]|LDAT|WDAT|SGL["']|RPT["']|STP["']|SRQ|HD0|\*IDN|SWEEP\?)""")
    allowed = {("display.py", "RPT"), ("display.py", "SGL"), ("display.py", "STP")}     # button captions
    allowed |= {("trace_csv.py", name) for name in ("REFL", "LSCL", "RESLN")}    # labels in the analyzer's TXT files
    for f in (ROOT / "aq6317").rglob("*.py"):
        if f.name == "commands.py":
            continue
        for m in pattern.finditer(f.read_text(encoding="utf-8")):
            assert (f.name, m.group(1).strip("\"'")) in allowed, (f.name, m.group(0))


@pytest.mark.parametrize("command,value,text", [
    (c.CENTER, 1550, "CTRWL1550.00"), (c.SPAN, 20, "SPAN20.0"), (c.SPAN, 0, "SPAN0.0"),
    (c.REF_LEVEL, -15, "REFL-15.0"), (c.REF_LEVEL, -0.01, "REFL0.0"), (c.LOG_SCALE, 5, "LSCL5.0"),
    (c.RESOLUTION, 0.1, "RESLN0.10"), (c.SAMPLING, 1001, "SMPL1001"), (c.SAMPLING, 0, "SMPL0"),
])
def test_set_strings(command, value, text):
    assert command.set(value) == text          # forms of the manual example, p. 9-62


@pytest.mark.parametrize("command,value", [
    (c.CENTER, 2000), (c.CENTER, 599.99), (c.SPAN, 0.3), (c.SPAN, 1200.1), (c.REF_LEVEL, 20.1),
    (c.RESOLUTION, 0.03), (c.SAMPLING, 10), (c.SAMPLING, 20002), (c.AVERAGE, 0),
    (c.CENTER, float("nan")), (c.CENTER, float("inf")), (c.CENTER, "abc"), (c.CENTER, None),
])
def test_out_of_range_is_rejected(command, value):
    with pytest.raises(c.RangeError):
        command.set(value)


def test_batches_stay_under_the_limit():
    codes = [c.CENTER.set(1550)] * 100
    out = c.batches(codes)
    assert len(out) > 1 and all(len(b) <= c.MAX_WRITE for b in out)
    assert ",".join(out).split(",") == codes


@pytest.mark.parametrize("watts,text", [
    (5e-6, "REFLU5.00"), (1e-3, "REFLM1.00"), (0.1, "REFLM100.0"), (2.5e-9, "REFLN2.50"),
    (1e-12, "REFLP1.00"), (12.34e-6, "REFLU12.3"), (456.7e-6, "REFLU457"), (0.0999e-3, "REFLU99.9"),
    (99.97e-6, "REFLM0.10"[:0] + "REFLU100"),
])
def test_linear_reference_level_code(watts, text):
    assert c.linear_level(watts).code == text


def test_linear_level_rounds_to_the_next_unit():
    level = c.linear_level(999.7e-6)          # rounds to 1000 uW = 1.00 mW
    assert (level.code, level.unit) == ("REFLM1.00", "mW")
    assert level.watts == pytest.approx(1e-3)


@pytest.mark.parametrize("watts", [0, -1e-6, 5e-13, 0.11, float("nan"), float("inf"), "x", None])
def test_linear_level_out_of_range(watts):
    with pytest.raises(c.RangeError):
        c.linear_level(watts)


def test_parse_linear_level():
    assert c.parse_linear_level("UW5.00") == pytest.approx(5e-6)
    assert c.parse_linear_level(" MW100\r\n") == pytest.approx(0.1)
    with pytest.raises(ValueError):
        c.parse_linear_level("-20.0")


def test_a_query_is_refused_where_the_manual_has_none():
    with pytest.raises(ValueError):
        c.MARKER.query


def test_the_label_code_has_the_documented_form():
    assert "LBL'text'" in ROWS and "VERIFY" not in ROWS["LBL'text'"]
    assert c.label_code("text") == "LBL'text'"
    assert c.LABEL_PATTERN.fullmatch(c.label_code("FBG lot 42")).group(1) == "FBG lot 42"
