# Specification — AQ6317 / AQ6317B PC Control Program

Status: approved by Brian Long on 2026-12-11 ("The work plan is ok, you can finish
the program soon and send us the program to test, then make some improvements.")

## 1. Source requirements (Brian Long, email 2026-12-08)
- "you can use Python to make program."
- "we want to display all optical spectrum analyzer front panel with all buttons
  and functions including display screen in the computer screen."
- China will send an analyzer by sea; Brian can send a GPIB-to-USB converter.
- "this optical spectrum analyzer program has no need to work with our tunable
  laser for now."
- Use the Yokogawa library if possible. -> Decision: not used. Yokogawa's AQ6317
  driver is for LabVIEW; we use the analyzer's own GPIB commands from Python
  (same commands O/E Land's old program AQ631xOPT V2 uses).
- 2026-12-10: "You can make optical spectrum analyzer program first." (top priority)

## 2. Users and environment
- O/E Land / Pacific Fiber Optics lab staff, Windows 10/11 PC.
- Analyzer: AQ6317 or AQ6317B (model being shipped not yet confirmed).
- Link: GPIB-USB adapter (NI GPIB-USB-HS or Keysight 82357B recommended).
- Driver on the PC: NI-488.2 + NI-VISA (NI adapter) or Keysight IO Libraries
  (Keysight adapter). PyVISA works with both.

## 3. Main window
Look and layout follow Yokogawa's AQ6370D Viewer PC program (client request after the step 2
review); content and functions are those of the AQ6317B. Details: `UI_STYLE.md`.
- Menu bar, screen on the left, 8 soft keys + MORE on the right, function-key row under the
  screen (also on right-click), status bar at the bottom.
- Default size about half the computer screen; resizable from 640 x 520 to full screen.
- The full front panel is optional: View > Show front panel (off by default).

### 3.1 Display screen
- Traces A, B, C (colours per UI_STYLE), 10 x 8 grid (LOG scale).
- Axis: wavelength (nm) bottom; level (dBm, dB/div) left.
- On-screen labels like the analyzer: REF level, dB/div, center, span,
  resolution, sensitivity, average, sampling points, trace status (A/B/C), date and time.
  Sweep state is shown by the RPT / SGL / STP buttons.
- Markers: moving marker, fixed markers 1/2, line markers L1–L4, marker readout.
- Live update in REPEAT mode. Mouse hover shows wavelength/level.

### 3.2 Front panel key groups (Phase 1)
Each key opens its soft-key menu; each soft key sends the command(s) listed in
GPIB_COMMANDS.md. Exact soft-key labels/order are checked against the AQ6317B
manual chapter 5 in PLAN step 1.

| Key group | Phase 1 functions |
|---|---|
| SWEEP | AUTO, REPEAT, SINGLE, STOP; sweep between L1-L2; repeat interval |
| CENTER | center wavelength, start, stop, peak->center, auto center |
| SPAN | span, span from spectral width |
| LEVEL | reference level, dB/div or LIN, peak->ref, auto ref, level unit |
| SETUP | resolution, sensitivity (NORM HOLD/AUTO, MID, HIGH1–3), average, sampling points, CW/pulse mode |
| MARKER | moving marker, fixed markers, line markers L1–L4, clear |
| PEAK SEARCH | peak, bottom, next, right, left, auto search |
| ANALYSIS | spectral width (envelope, threshold, RMS, peak-RMS, notch), SMSR, power, DFB-LD / FP-LD / LED analysis |
| TRACE | write / fix / display / blank for A, B, C; active trace; max/min hold; subtract/add into C |
| DISPLAY | normal / split, label, clear |
| MEMORY | save trace to memory 0–31, recall |
| LOCAL | return control to the analyzer's own keys |

### 3.3 Not in Phase 1 (show disabled with tooltip "Not in this version")
Segment measure (SEGMENT MEASURE, SEG POINT), FLOPPY (replaced by PC file save/load), PROGRAM, ADVANCE (long-term test,
power meter), COPY/FEED printer, 3-D display, WDM and EDFA-NF analysis,
calibration (SYSTEM WCAL/LCAL/OPALIGN). Can be added later if Brian asks.

### 3.4 PC-side functions (new)
- Save trace A/B/C as CSV (wavelength, level); save screen as PNG.
- Load a saved CSV, or a text file saved by the analyzer itself, into the display (view only).
- FBG test report tab (from AQ631xOPT V2): center wavelength, FWHM bandwidth,
  reflectivity (%), loss (dB), maker, grating length (mm), fiber length (m),
  date/time; save as TXT (+ PNG of the trace).
  From the sample report (2026-12-22): transmission / reflection / markers setup, loss and reflectivity
  measured in transmission, product data, requirements, one-page PDF.
- Connection (Setting menu, Connect / Disconnect in the menu bar): Demo / GPIB, GPIB address (set on analyzer: SYSTEM > MY ADRS),
  model (auto from *IDN? if answered, else user choice), timeout, Connect / Disconnect.
- Log panel: every command sent and reply (toggle), errors in red.

## 4. Acceptance criteria — Phase 1 (demo mode)
1. App starts in < 5 s, no Python install needed (packaged .exe).
2. In demo mode every Phase 1 key/soft key changes the simulated state and the
   display updates correctly.
3. SINGLE sweep in demo draws a trace; REPEAT keeps updating without freezing the UI.
4. Peak search puts the marker on the simulated peak and the readout is correct.
5. CSV / PNG / FBG report files open correctly in Excel / image viewer / Notepad.
6. No unhandled exception in 30 minutes of random use (log shows none).
7. All unit tests pass.

## 5. Acceptance criteria — Phase 2 (real analyzer)
1. Connect by GPIB address; model detected or selected.
2. Every Phase 1 function checked on the real unit (TEST_CHECKLIST.md).
3. 20001-point trace read completes without timeout.
4. LOCAL returns the front panel; reconnect works.
5. Results match the analyzer's own screen (center, peak level within display resolution).

## 6. Deliverables
Windows .exe (PyInstaller folder), Python source, 1–2 page user guide (PDF).

## 7. Timeline (3 h per working day, AI-assisted)
Demo version Jan 11, 2027; final about 5 working days after analyzer + adapter arrive.
See PLAN.md.
