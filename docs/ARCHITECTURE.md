# Architecture

## Data flow
```
UI (PySide6 widgets)
   |  user action -> Controller method (e.g. set_center(1550.0))
   v
Controller (driver.py, AQ6317 class)   validates range, builds command from commands.py
   |  enqueue job
   v
Worker (worker.py, QThread)            one job at a time, never on the UI thread
   |  write / query / read_stb
   v
Transport interface (transport.py)
   |-- VisaTransport  -> PyVISA -> NI-VISA/Keysight VISA -> GPIB-USB -> analyzer
   |-- SimTransport   -> simulator.py (fake AQ6317B)
   v
Signals back to UI: state_changed(dict), trace_ready(trace_id, wl[], lvl[]),
                    sweep_state(str), error(str), log(str)
```

## Transport interface
```python
class Transport(Protocol):
    def open(self, address: int, timeout_ms: int) -> None: ...
    def close(self) -> None: ...
    def write(self, cmd: str) -> None: ...
    def query(self, cmd: str, timeout_ms: int | None = None) -> str: ...
    def read_stb(self) -> int: ...          # serial poll status byte
    def go_to_local(self) -> None: ...
```
- VisaTransport resource: `GPIB0::<address>::INSTR`, termination CR LF.
- SimTransport keeps a state dict and produces traces; it applies the same
  reply format (count first, comma-separated) and sets status bit 0 when its
  simulated sweep finishes (sweep time ~1–2 s, so REPEAT looks real).

## Simulator spectra (selectable in demo)
1. FBG reflection: center 1550.00 nm, FWHM 0.20 nm, peak −20 dBm, noise floor −65 dBm.
2. DFB laser: 1550.12 nm, −5 dBm, side modes −40 dB (SMSR 35 dB).
3. Broadband (LED/ASE) source.
Add small random noise each sweep. Respect center/span/resolution/sampling points.

## State
`model/state.py` holds the last known settings. After every set command the
driver sends the matching `?` query and updates state from the reply
(the analyzer ignores wrong codes silently, so read-back is the only check).

## Errors
- VISA timeout -> show in status bar + log, keep app running, offer reconnect.
- CMDERR bit or invalid reply -> log the command and reply, mark field red.
- Never swallow exceptions silently.

## Files the app writes
- `%USERPROFILE%\Documents\AQ6317\` : CSV traces, PNG screens, FBG reports, app log.
- Settings (last address, demo/GPIB, window size): QSettings.

## Packaging
PyInstaller spec with PySide6 + pyqtgraph; exclude unused Qt modules to keep size down.
The PC still needs the VISA driver installed for GPIB mode; demo mode needs nothing.
