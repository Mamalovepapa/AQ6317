"""FBG test report (SPEC 3.4, the same fields as O/E Land's AQ631xOPT V2): saved as TXT.

Center wavelength and FWHM come from the analyzer's SPEC WD THRESH analysis at 3 dB with K 1.00
(lambda c is the middle of the width, manual p. 8-9). Reflectivity and loss are typed in by the user:
how the old program worked them out is not known. A value that is None was not measured or typed
in, and the file says so instead of writing 0.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

NOT_GIVEN = "-"


@dataclass
class FbgReport:
    center_nm: float | None = None
    fwhm_nm: float | None = None
    reflectivity_pct: float | None = None
    loss_db: float | None = None
    maker: str = ""
    grating_length_mm: float | None = None
    fiber_length_m: float | None = None
    tested_at: datetime = field(default_factory=lambda: datetime.now().replace(second=0, microsecond=0))
    model: str = ""
    trace: str = ""
    label: str = ""
    method: str = ""             # how center and FWHM were measured; "" = typed in

    def lines(self) -> list[tuple[str, str]]:
        """(name, value) in the order of the file."""
        return [
            ("Maker", self.maker or NOT_GIVEN),
            ("Grating length", _number(self.grating_length_mm, 1, "mm")),
            ("Fiber length", _number(self.fiber_length_m, 2, "m")),
            ("Center wavelength", _number(self.center_nm, 3, "nm")),
            ("Bandwidth (FWHM)", _number(self.fwhm_nm, 3, "nm")),
            ("Reflectivity", _number(self.reflectivity_pct, 2, "%")),
            ("Loss", _number(self.loss_db, 2, "dB")),
            ("Date / time", self.tested_at.strftime("%Y-%m-%d %H:%M")),
        ]

    def text(self) -> str:
        width = max(len(name) for name, _ in self.lines())
        out = ["FBG test report", ""]
        out += [f"{name:<{width}}  {value}" for name, value in self.lines()]
        out += ["", "Analyzer: " + (self.model or NOT_GIVEN)
                + (f", trace {self.trace}" if self.trace else "")
                + (f", label {self.label}" if self.label else "")]
        out.append("Center wavelength and FWHM: " + (f"{self.method} (center = middle of the width)"
                                                     if self.method else "typed in"))
        return "\r\n".join(out) + "\r\n"                 # Notepad on older Windows needs CR LF

    def write(self, path: str | Path) -> None:
        Path(path).write_bytes(self.text().encode("utf-8"))


def _number(value: float | None, decimals: int, unit: str) -> str:
    return NOT_GIVEN if value is None else f"{value:.{decimals}f} {unit}"
