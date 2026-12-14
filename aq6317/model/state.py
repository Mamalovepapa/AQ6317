"""Current settings mirror (center, span, ref level ...).

Step 2: defaults only, used to draw the screen labels and the grid.
From step 3 the driver updates these values from the analyzer's `?` replies.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class InstrumentState:
    center_nm: float = 1550.00
    span_nm: float = 10.0
    ref_level_dbm: float = -20.0
    scale_db_div: float = 5.0          # LOG scale; linear scale is not drawn in step 2
    resolution_nm: float = 0.05
    sensitivity: str = "NORM HOLD"
    average: int = 1
    sampling_points: int = 1001
    sweep_state: str = "STOP"

    @property
    def start_nm(self) -> float:
        return self.center_nm - self.span_nm / 2

    @property
    def stop_nm(self) -> float:
        return self.center_nm + self.span_nm / 2

    @property
    def bottom_dbm(self) -> float:
        return self.ref_level_dbm - 10 * self.scale_db_div
