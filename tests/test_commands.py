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
    return [d.code]


def test_every_code_is_in_the_document_and_not_verify():
    codes = [code for d in c.definitions() for code in codes_of(d)]
    assert len(codes) > 100
    for code in codes:
        if code not in ROWS and code in ("DSPB?", "DSPC?"):
            assert "`DSPA?` etc." in ROWS["DSPA"]         # the document writes "DSPA? etc."
            continue
        assert code in ROWS, f"{code} is not in GPIB_COMMANDS.md"
        assert "VERIFY" not in ROWS[code].split("|")[-2], code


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
