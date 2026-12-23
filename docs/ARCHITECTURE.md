# Architecture

## Data flow
```
UI (PySide6 widgets)
   |  user action -> InstrumentWorker method, e.g. sweep("SINGLE"), call("set_center", 1550.0)
   v
Worker (worker.py, QThread)            queue, one job at a time, never on the UI thread
   |
   v
Controller (driver.py, AQ6317 class)   validates range, builds command from commands.py, reads back
   |  write / query / read_stb
   v
Transport interface (transport.py)
   |-- VisaTransport  -> PyVISA -> NI-VISA/Keysight VISA -> GPIB-USB -> analyzer
   |-- SimTransport   -> simulator.py (fake AQ6317B)
   v
Signals back to UI: connected(model), disconnected(), state_changed(dict),
                    trace_ready(trace_id, wl[], lvl[]), sweep_state(str), warning(str),
                    error(str), log(str)
```
Connect worker signals to QObject methods, not lambdas, so Qt delivers them in the UI thread.

## Soft keys
1. `ui/menus.py`: labels only. `ui/key_actions.py`: what each key does. A key missing from that
   table logs "not wired yet".
2. Keys with a value open a pop-up (`ui/value_entry.py`). It uses the same range checks as the
   driver (`commands.py`); OK stays disabled for a wrong value. START / STOP must also fit each other.
3. The worker runs the command, then reads the settings back. The screen and the keys show the
   read-back, never the typed value. During REPEAT only center, span and level are refreshed.

Linear scale: 10 divisions, REF level on top, zero at the bottom (`level_axis()` in `model/state.py`).

## Markers
The driver remembers which markers the PC has set and asks only for those, because the manual does
not say what the analyzer answers for a marker that is off. `InstrumentState.markers`: "" = moving
marker, "01" to "200" = fixed. A marker that is missing in a new state has been cleared.
Peak, bottom and auto search run in the analyzer (`PKSR`, `BTSR`, `ATSR`), not on the PC; the driver
then reads the marker back. The PEAK SEARCH function key also runs the search, like on the analyzer.

## Analysis
Spectral width runs in the analyzer: `SW0`..`SW4` choose the method and measure, `SWENV`/`SWTHR`/
`SWRMS`/`SWPRM` set SPEC THR and measure. NOTCH has no such code, so SPEC THR sends `NCHTH`, then `SW4`.
After the measuring code the driver asks the method's threshold first (the analyzer works in order,
so the measurement is then done), then serial-polls: WARN or CMDERR means no result, and `ANA?` is
not asked. A sweep end seen in that poll is kept for the sweep watcher. The driver asks `ANA?` only
right after it ran an analysis (the manual does not say what it answers otherwise) and keeps the
result (`AnalysisResult`) until a marker command, ALL MKR CLEAR or a new connection. While there is a
result, the data area shows it instead of the markers, and two dotted lines mark λc ± Δλ/2.
`read_state` reads `SW?` and only the settings of that method's PARAMETER menu.
The simulator follows the algorithms of manual 5.4 (p. 5-179 ... 5-184) on the visible trace.

ANALYSIS1 (POWER, FP-LD, DFB-LD, LED) works the same way (`PWR`, `FPAN`, `DFBAN`, `LEDAN`, then
`SWEEP?`, poll, `ANA?`); SMSR is not offered (VERIFY). The analyzer has no query for which analysis
is selected, so the driver remembers the last one it ran. Before the code it polls once, so an old
CMDERR is reported as such and not blamed on the analysis. AUTO ANALYSIS (`ATANA`) can be switched on
only after an analysis ran from the PC; the analyzer then repeats it after each sweep and the driver
reads `ANA?` again after a sweep end. In REPEAT and AUTO the next sweep clears DT RDY at once, so the
driver assumes a sweep end on each live refresh, for AUTO ANALYSIS and for the AUTO SEARCH marker
(read quietly the first time: it may not exist yet). A failed AUTO ANALYSIS is reported once and not
asked again until the next sweep end. AUTO ANALYSIS and AUTO SEARCH switch each other off (p. 5-48).

## Traces
Each TRACE key sends one code; the driver then reads `TRA?` / `TRB?` / `TRC?` and warns if the mode
did not change (the analyzer ignores wrong codes silently). ROLL AVG and CURVE FIT have no query of
their own: their number comes back in the TRx? reply (3 + n, 10 + n, 110 + n) and is shown on the key.
After a TRACE key the worker reads the displayed traces again when no sweep runs (`TRACE_METHODS`).
Trace C holds dB, not dBm, after A-B, B-A and NORMALIZE; the driver remembers that through a later FIX
(TRC? then only says FIX) and the screen draws C against a sub-scale on the right, scaled by the PC
(`display.sub_scale`: 0.1 ... 10 dB/D, kept while the data fits). TRACE LIST has no GPIB code: the PC
lists what it knows (`ui/trace_list.py`): mode, display, data range and points, and the settings in use
when the data of that trace last changed.
The simulator keeps the TRx? number per trace. MAX / MIN HOLD and ROLL AVG combine each sweep with the
old data (ROLL AVG on the dB values, p. 5-75); CALCULATE C is worked out from A and B whenever C is
read, so it follows a sweep in progress; NORMALIZE and CURVE FIT act at once and after each sweep;
CURVE FIT is a least-squares quadratic of dB over optical frequency (p. 5-164). FIX of all three
traces stops the sweep and sets WARN (p. 5-74).

## Display
The screen has two graph panes (`ui/graph_pane.py`). The lower one is shown only in SPLIT display.
Each pane has its own level labels, settings bar, wavelength line and sub-scale. It draws the traces
assigned to its side (`ULTRx?`); in NORMAL display all traces are in the upper pane. Markers are
drawn in the pane of the active trace. A held pane (UPPER / LOWER HOLD) ignores new settings and data.
When the hold ends, it takes the newest settings and the data received in the meantime. The label
(`LBL?`) replaces the title in the top line. NOISE MSK is applied when drawing
(`graph_pane.noise_masked`): VERT draws points below the mask as no data, HRZN draws them at the mask
level, and the "NOI MSK" flag shows at the bottom. GRAPH CLEAR is in `TRACE_METHODS`, so the traces are
read again. `read_state` asks for the split sides and holds only in SPLIT display.

## Memory
SAVE x→MEM and RECALL MEM→x ask for the memory number (0 ... 31) in a pop-up. The analyzer selects
the trace key and takes the number from its keypad; the PC sends one `SAVEx**` / `RCLx**`. Both have
no query, so the driver reads the status byte at once: WARN after a recall means the memory was empty
(error 107). The driver returns True when it worked, and the worker then sends `memory_done`. The
window uses that to keep its own lists (`ui/memory_list.py`), because the analyzer's memory list window
has no GPIB code. `MemoryBook` holds the memories saved from this program since it connected: ATTR
(Table 5-1, from the trace mode when the data was made), label, trace, time, and the conditions of
the data from the TRACE LIST. A recall gives the TRACE LIST row of that trace the saved conditions,
marked "(MEMnn)". SAVE, RECALL and MEMORY LIST open the list; ENTER and CANCEL close it; LBL LIST
CONDTN switches between the label list and the condition list. `recall_trace` is in `TRACE_METHODS`,
so the trace is read again. Reconnecting empties the list: in demo mode the simulator starts with
empty memories.

## Screen edges
`read_state` reads `STAWL?` and `STPWL?` and works out center and span from them: `SPAN?` has one
decimal only, so center ± span/2 could be 0.05 nm off.

## Sweeps
- SINGLE: poll the status byte every 0.2 s until DT RDY, then read the traces. Every 2 s
  `SWEEP?` is asked as a backup. There is no time limit: many averages can take long.
- REPEAT / AUTO: the next sweep clears DT RDY at once (manual p. 9-60), so the trace is also
  read every 1 s. The picture can then be partly old and partly new, like on the analyzer.
- STOP goes first: in REPEAT / AUTO the worker looks for a waiting job before each trace, and a FIX
  trace is read once, not every second. One trace of 20001 points is about 360 KB (levels and wavelengths).
  After STOP all shown traces are read once more, so the PC has what the analyzer shows.
- Every sweep start leads to one full read of the settings (SINGLE: at the end; REPEAT / AUTO: at the
  first refresh), because somebody may have used the analyzer's own keys after LOCAL.
- LOCAL stops the polling; the next command takes the analyzer back to REMOTE.
- Connection lost: any VISA error except a timeout, or 3 timeouts in a row.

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
- VisaTransport resource: `GPIB<board>::<address>::INSTR`, termination CR LF. `find()` lists the
  instruments on all GPIB adapters; it runs in the worker like all other I/O (signal `instruments_found`).
- After a timeout the reply may still come. VisaTransport reads it away before the next query, so an
  old reply is never taken for the new one. A device clear is not allowed (it resets the analyzer).
- SimTransport keeps a state dict and produces traces; it applies the same
  reply format (count first, comma-separated) and sets status bit 0 when its
  simulated sweep finishes (sweep time ~1–2 s, so REPEAT looks real).

## Simulator spectra (selectable in demo)
1. FBG reflection: center 1550.00 nm, FWHM 0.20 nm, peak −20 dBm, noise floor −65 dBm.
2. DFB laser: 1550.12 nm, −5 dBm, side modes −40 dB (SMSR 35 dB).
3. Broadband (LED/ASE) source.
4. Notch filter: the broadband source through a 0.40 nm wide, 20 dB deep notch at 1550.00 nm
   (for SPEC WD NOTCH).
5. FBG transmission: lamp light at -30 dBm through a grating 1.9 nm wide and 27 dB deep.
6. FP laser: 13 modes, 0.8 nm apart, under a 4 nm wide envelope, top mode −10 dBm at 1550.00 nm
   (for ANALYSIS1 FP-LD).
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
- `%USERPROFILE%\Documents\AQ6317\` at first, then the last folder used: CSV traces, PNG screens,
  FBG reports. The log stays in the Log panel (View > Show log); Phase 1 writes no log file.
- Settings (last address, demo/GPIB, model, window size, last folder): QSettings.
- File dialogs are in `ui/files.py` only (tests replace them).

### Trace CSV (`report/trace_csv.py`)
One trace per file, two columns so Excel shows it as a table:
```
AQ6317 trace,A
Model,AQ6317B
Saved,2026-12-22 18:15:44
...                      (data time, label, trace mode, memory, start / stop, RES, SENS, AVG,
Ref level (dBm),-10.0     ref level, scale: what the PC knows about this data)
Scale (dB/D),10.0
Points,1001

Wavelength (nm),Level (dBm)
1545.000,-65.300
```
Levels are written as the analyzer sent them (dB for trace C after A-B, B-A, NORMALIZE;
−210 = no data). Reading checks that the number of rows equals `Points` and refuses the file
otherwise (rule 5). Load trace also reads the analyzer's own text files (p. 7-21). It is view only: nothing is sent to the analyzer.

### FBG report (`report/fbg_report.py`, `ui/report_tab.py`)
`driver.measure_fbg(setup)`:
- transmission: NCHTH 3.0 and NCHMOD 0 if they differ, then `SW4` and `ANA?`. Loss from the trace: highest level
  minus the lowest inside the width; R = 1 - 10^(-loss/10) (26.96 dB gives the 99.80 % of O/E Land's sample).
  NOTCH takes the outermost points 3 dB below the higher side (p. 5-183), so an uneven light level can give a
  width that is too wide: the driver warns when a side is more than 1 dB lower. A trace that is not a dip is refused.
- reflection: THRK 1.00 and MODFT 0 if they differ, then `SWTHR3.00` (THRESH at 3 dB, center = middle).
- markers: `MKR?1`, `MKR?2`, `L1MK?`, `L2MK?`, like the old program (width L2 - L1, loss marker 2 - marker 1).
`report/fbg_pdf.py` draws the report page. In demo mode the spectrum chooses the setup.

## Packaging
PyInstaller spec with PySide6 + pyqtgraph; exclude unused Qt modules to keep size down.
`aq6317.spec` builds one folder from `run_aq6317.py`, which imports `aq6317.app` as a package module
so `style.qss` and the icons are found next to its files. The spec copies them and PyVISA's
modules (its VISA wrapper is loaded by name). The .exe has no console: `app.ErrorRelay` puts any
unexpected Python error in the Log panel in red.
The PC still needs the VISA driver installed for GPIB mode; demo mode needs nothing.
