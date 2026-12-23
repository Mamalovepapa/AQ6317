"""FBG test report: the values, and the TXT file (the PDF page is in fbg_pdf.py).

The fields are those of O/E Land's AQ631xOPT V2 and of the sample report they sent on 2026-12-22.
driver.measure_fbg() gives center, FWHM, loss and reflectivity; the rest is typed in. A value that is
None was not measured or typed in, and the report says "-" instead of 0.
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
    method: str = ""             # how the values were measured; "" = typed in
    company: str = ""
    product: str = ""            # the grating's model number, not the analyzer's
    name: str = ""
    serial: str = ""
    package: str = ""
    temperature_c: str = ""
    fiber: str = ""
    accepted_by: str = ""
    sidelobe_db: float | None = None
    center_req: str = ""         # requirements as text: "1150.0 ± 0.5"
    fwhm_req: str = ""
    reflectivity_req: str = ""
    sidelobe_req: str = ""

    def lines(self) -> list[tuple[str, str]]:
        """(name, value) in the order of the file."""
        return [
            ("Model", self.product or NOT_GIVEN),
            ("Name", self.name or NOT_GIVEN),
            ("S/N", self.serial or NOT_GIVEN),
            ("Package", self.package or NOT_GIVEN),
            ("Temperature", f"{self.temperature_c} °C" if self.temperature_c else NOT_GIVEN),
            ("Fiber", self.fiber or NOT_GIVEN),
            ("Maker", self.maker or NOT_GIVEN),
            ("Grating length", _number(self.grating_length_mm, 1, "mm")),
            ("Fiber length", _number(self.fiber_length_m, 2, "m")),
            ("Center wavelength", _number(self.center_nm, 3, "nm") + _required(self.center_req)),
            ("Bandwidth (FWHM)", _number(self.fwhm_nm, 3, "nm") + _required(self.fwhm_req)),
            ("Reflectivity", _number(self.reflectivity_pct, 2, "%") + _required(self.reflectivity_req)),
            ("Side lobe suppr.", _number(self.sidelobe_db, 2, "dB") + _required(self.sidelobe_req)),
            ("Loss", _number(self.loss_db, 2, "dB")),
            ("Date / time", self.tested_at.strftime("%Y-%m-%d %H:%M")),
            ("Accepted by", self.accepted_by or NOT_GIVEN),
        ]

    def table(self) -> list[tuple[str, str, str, str]]:
        """(parameter, requirement, measurement, unit) for the PDF page."""
        rows = [("Center wavelength", self.center_req, self.center_nm, 3, "nm"),
                ("Bandwidth (FWHM)", self.fwhm_req, self.fwhm_nm, 3, "nm"),
                ("Reflectivity", self.reflectivity_req, self.reflectivity_pct, 2, "%"),
                ("Side lobe suppression", self.sidelobe_req, self.sidelobe_db, 2, "dB"),
                ("Transmission loss", "", self.loss_db, 2, "dB")]
        return [(name, req or "N.A.", "N.A." if value is None else f"{value:.{digits}f}", unit)
                for name, req, value, digits, unit in rows]

    def other(self) -> str:
        parts = [("Fiber", self.fiber), ("Length", _number(self.fiber_length_m, 2, "m")),
                 ("Grating length", _number(self.grating_length_mm, 1, "mm")), ("Maker", self.maker)]
        return "; ".join(f"{name}: {value}" for name, value in parts if value and value != NOT_GIVEN)

    def notes(self) -> list[str]:
        return ["Analyzer: " + (self.model or NOT_GIVEN)
                + (f", trace {self.trace}" if self.trace else "")
                + (f", label {self.label}" if self.label else ""),
                "Measured with: " + (f"{self.method} (center = middle of the width)" if self.method else "typed in")]

    def text(self) -> str:
        width = max(len(name) for name, _ in self.lines())
        out = ["FBG test report" + (f" - {self.company}" if self.company else ""), ""]
        out += [f"{name:<{width}}  {value}" for name, value in self.lines()]
        out += ["", *self.notes()]
        return "\r\n".join(out) + "\r\n"                 # Notepad on older Windows needs CR LF

    def write(self, path: str | Path) -> None:
        Path(path).write_bytes(self.text().encode("utf-8"))


def _required(text: str) -> str:
    return f"  (required: {text})" if text else ""


def _number(value: float | None, decimals: int, unit: str) -> str:
    return NOT_GIVEN if value is None else f"{value:.{decimals}f} {unit}"
