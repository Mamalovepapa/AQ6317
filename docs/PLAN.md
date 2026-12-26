# Build plan (Phase 1 demo by 2027-01-11, 3 h per working day)

Holidays skipped: Dec 24, 25, 30, 31, Jan 1. Weekends skipped.

## Status (updated 2026-12-22)
| Step | Status | Rough share of Phase 1 |
|---|---|---|
| 0 Set up | done (Windows Python 3.12.10 installed 2026-12-22) | 5% |
| 1 Command map check | done | 5% |
| 2 / 2b Layout and AQ6370D-style restyle | done; interface approved by Maria on 2026-12-16 | 15% |
| 2c Front panel restyle (optional) | done | 1% |
| 3 Transport, simulator, driver, worker thread | done in demo mode; real GPIB not tested yet | 25% |
| 4 Wire SWEEP / CENTER / SPAN / LEVEL / SETUP, value-entry pop-up | done in demo mode; BASE LVL and PEAK HOLD MODE greyed (VERIFY) | 15% |
| 5 Markers, peak search, analysis, trace, display, memory | done in demo mode (all 6 parts); pull request into main still to do | 15% |
| 6 PC functions: Save CSV / PNG, Load CSV, FBG report, model setting | done in demo mode; FBG report changed to O/E Land's answers of 2026-12-22 | 10% |
| 7 Package (.exe) and test | .exe built on Windows and checked; user guide PDF and release zip made; one manual click-through of the file functions left | 9% |
About 99% of Phase 1 is done (estimate by planned hours); left: one click-through of the file functions in the .exe. Every Phase 1 soft key works in demo mode.
Keys still greyed until the real analyzer answers (VERIFY): BASE LVL, PEAK HOLD MODE, SMSR.

Open items:
- Ask Brian for the AQ6317B datasheet, to check parameter ranges and make the simulator realistic.
- Ask Brian what the old AQ631xOPT V2 program or the analyzer screen could not do (decides priorities).
- FBG report fields: SPEC 3.4 is used until Brian answers (OPEN_QUESTIONS 3).
- FBG reflectivity and loss: typed in until Brian says how the old program worked them out, and
  whether his gratings are measured in reflection or in transmission (OPEN_QUESTIONS 6).

Each step: give Claude Code the prompt, review the change, run the checks, commit.
If a step runs late, tell Brian early; do not skip the checks.

## Step 0 — Set up (Dec 14, ~1 h)
On your PC (Windows 10):
1. Install Python 3.12 (64-bit) from python.org, tick "Add to PATH".
2. Install Git for Windows (recommended for Claude Code on Windows).
3. Install Claude Code (PowerShell): `irm https://claude.ai/install.ps1 | iex`,
   open a new terminal, check `claude --version`.
4. Make a folder, e.g. `C:\Projects\aq6317`, copy this kit into it, then:
   `cd C:\Projects\aq6317` -> `git init` -> `claude` (log in with the Claude Pro account).
Prompt:
> Read CLAUDE.md and every file in docs/. Summarise in 10 lines what we are building,
> the hard rules, and anything that is unclear or contradictory. Do not write code yet.
Check: the summary matches SPEC.md. Fix the docs if Claude misunderstood something.

## Step 1 — Command map check (Dec 14, ~2 h)
Download the AQ6317B manual PDF (link in GPIB_COMMANDS.md) into `reference/`.
Prompt:
> Using reference/AQ6317B manual chapter 9 (Table 9-2, Table 9-4, section 9.2.7) and
> chapter 5 (front-panel soft keys), check every row in docs/GPIB_COMMANDS.md.
> Resolve every VERIFY item, correct any wrong range or spelling, and add a table
> "Soft-key menus" listing, for each front-panel key in SPEC 3.2, its soft keys and
> the command each sends. Mark anything you cannot confirm. Do not write app code.
Check: no VERIFY left that Phase 1 needs; commit "docs: verified command map".

## Step 2 — Skeleton + layout (Dec 15–17)
Prompt:
> Create the project skeleton from CLAUDE.md (pyproject or requirements.txt with
> PySide6, pyqtgraph, pyvisa, numpy, pytest, pyinstaller). Build the main window layout
> only (no instrument logic yet) following docs/UI_STYLE.md and SPEC 3.1–3.4:
> display area with grid and dummy trace, soft-key column, all key groups,
> toolbar, status bar. Add a script to save a screenshot of the window.
Check: run `python -m aq6317.app --demo`, save screenshot, **send it to Brian/team
for approval** (main approval point). Commit.

## Step 2b — Restyle after client review (Dec 15) — DONE
Client feedback on step 2: follow the style of Yokogawa's AQ6370D Viewer, and start at about
half the computer screen. Done: new screen layout, menu bar, 8 soft keys + MORE with sub-levels,
function-key row and right-click menu, RPT/SGL/STP, optional front panel, status bar.
Layout and colours: UI_STYLE.md. Screenshots: `docs/screenshots/step2b_*.png`.
Left for later steps (greyed now): Connect / Disconnect (step 3), Save CSV / Save PNG (step 6).
Check: send the screenshots to Brian/team for approval.

## Step 2c — Front panel restyle (optional, small) — DONE (2026-12-22)
The full front panel (View > Show front panel) still has the old light style from step 2.
Restyle it in the blue key style of the analyzer page. Keep it, because the DATA ENTRY block
(keypad, ENTER, step keys, knob) mirrors the analyzer. Values are typed in the pop-up of step 4; the keypad is not wired.
Its FUNCTION and SWEEP cards duplicate the key row and RPT/SGL/STP; remove them later only if
Brian asks. Retake `step2b_frontpanel.png` and the Word update file afterwards.
Done (branch `feat/step2c-front-panel`): blue frame, keys, knob and black value box with yellow
text, from `#frontPanel` rules in `style.qss` (the knob takes its colours by palette). Same size
and layout; the dock is still 300 px wide. Keypad presses now log how to type a value instead of
the old "not wired yet (PLAN step 5)". `step2b_frontpanel.png` retaken. Tests check the key
colours on screen. The Word update file waits for the next client update.

## Step 3 — Transport, simulator, driver (Dec 18–22) — DONE in demo mode (Dec 15)
Prompt:
> Implement instrument/commands.py (from docs/GPIB_COMMANDS.md only), transport.py
> (VisaTransport + SimTransport), simulator.py (spectra in ARCHITECTURE.md, status
> byte bit 0 at sweep end, reply format count-first), driver.py and worker.py
> (QThread, queue, signals). Write pytest tests: LDATA parser (count check),
> simulator replies, single sweep wait via read_stb, range validation.
Check: `python -m pytest` all green. Commit.

## Step 4 — Connect UI to driver (Dec 23, Dec 28–29) — DONE in demo mode (Dec 15)
Prompt:
> Wire SWEEP, CENTER, SPAN, LEVEL, SETUP keys and their soft keys to the driver.
> Display updates from trace_ready; status bar shows sweep state. Read back every
> setting with its ? query and show it on the screen labels.
> Add a small value-entry pop-up for soft keys that take a number (the keypad is in the
> front panel, which is hidden by default since step 2b).
Check: TEST_CHECKLIST demo items 1–8. Commit.
BASE LVL and PEAK HOLD MODE are greyed
until the real analyzer answers two questions (VERIFY in GPIB_COMMANDS.md).
Screenshots: `docs/screenshots/step4_*.png`.

## Step 5 — Markers, peak search, analysis, trace, display, memory (Jan 4–6)
Parts, one commit or more each: 1 markers, 2 peak search, 3 analysis, 4 trace, 5 display, 6 memory (all done).
Part 3 is split: 3a spectral width (SPEC WD, SPEC THR, PARAMETER; done), 3b ANALYSIS1 and AUTO ANALYSIS
(done; SMSR stays greyed, VERIFY). The review before 3b fixed: AUTO SEARCH marker in REPEAT, marker keys
after a width result, threshold decimals, CMDERR wording, screen edges read with two decimals.
The check after 3b fixed: an old result left over the AUTO SEARCH marker in REPEAT, POWER using the
effective resolution (1.064 x RES), and a second CMDERR message after a query with no reply.
Part 1 also finished SWEEP MKR L1-L2. LINE MARKER 3 and 4 work in LOG scale only (VERIFY).
Part 4 trace (done): WRITE, FIX, MAX / MIN HOLD, ROLL AVG, DISPLAY / BLANK, ACTIVE TRACE, CALCULATE C,
EFFECT C (NORMALIZE, CURVE FIT, CURVE FIT PK), copies, and the PC's own TRACE LIST. Trace C in dB
(A-B, B-A, NORMALIZE) is drawn against a sub-scale on the right that the PC scales itself (SUB LOG
settings are not in Phase 1). Menu keys (sub-menus, RETURN) no longer log "not wired yet".
Screenshots: `docs/screenshots/step5_trace_calc.png`, `step5_trace_curvefit.png`.
Part 5 display (done): NORMAL / SPLIT with one graph pane per side, TRACE A / B / C UP LOW,
UPPER / LOWER HOLD, LABEL (a PC pop-up in place of the analyzer's editor keys), NOISE MSK, MASK LINE
and GRAPH CLEAR. ROLL AVG starts at 5 (Table 5-3). The PEAK→CENTER key test now waits for the data
of its own sweep. Before, it could send the key while the sweep was still running.
Screenshots: `docs/screenshots/step5_display_split.png`, `step5_display_mask.png`.
Part 6 memory (done): SAVE A / B / C → MEM and RECALL MEM → A / B / C (0–31, number in a pop-up),
a warning when a recalled memory is empty, and the PC's own MEMORY LIST (label list or condition list)
of what it saved since it connected. Every Phase 1 soft key is now wired.
Screenshot: `docs/screenshots/step5_memory.png`.
Prompt:
> Wire MARKER, PEAK SEARCH, ANALYSIS, TRACE, DISPLAY, MEMORY, LOCAL per the
> soft-key table. Show marker readout and analysis results under the display.
> Disable out-of-scope keys with tooltip "Not in this version".
Check: TEST_CHECKLIST demo items 9–16. Commit.

## Step 6 — PC functions and FBG report (Jan 7)
Prompt:
> Add Save CSV, Save PNG, Load CSV (view only), the FBG test report tab (fields in
> SPEC 3.4, values from peak search + spectral width + user fields), command log panel,
> and the connection dialog (Demo/GPIB, address, model, timeout).
Check: files open in Excel / Notepad / image viewer. Commit.
Done in demo mode (branch `feat/step6-pc-functions`):
- File > Save CSV (one trace, as the analyzer sent it, with a settings block), Save PNG (the
  screen), Load CSV (view only: a cyan FILE curve; when not connected the screen takes the file's
  range and conditions), Clear loaded CSV. Files go to Documents\AQ6317 at first.
- FBG report tab: Measure = SPEC WD THRESH 3.00 dB, K 1.00, MODE FIT OFF on the active trace
  (center = the middle of the FWHM, p. 8-9). Reflectivity and loss are typed in. Save TXT, Save PNG.
  A value changed by hand after Measure is reported as "typed in".
- Connection settings: Model (Auto from *IDN?, AQ6317B, AQ6317), used when *IDN? gets no answer.
- The command log panel was already there (View > Show log).
Checks: `tests/test_files.py`; screenshot `docs/screenshots/step6_fbg_report.png`.

## Step 7 — Package and test (Jan 8–11)
Prompt:
> Create aq6317.spec for PyInstaller (one-folder), build, and fix anything that fails
> in the built .exe. Write docs/USER_GUIDE.md (install VISA driver, set GPIB address,
> demo mode, saving files). Then review the whole code for the hard rules in CLAUDE.md.
Check: run the .exe on a clean folder; 30-minute random-use test; zip and send to Brian.
Done so far (branch `feat/step7-package`):
- `aq6317.spec` (one folder, no console window, no UPX) and `run_aq6317.py` (start script).
  A trial build on Linux (WSL) starts and runs demo mode; it found that pyqtgraph needs `pydoc`
  (now kept in the build). The Windows build itself needs Python 3.12 on Windows (README "Build the .exe").
- Unexpected Python errors are shown in red in the Log panel (`app.ErrorRelay`); the .exe has no console.
- `docs/USER_GUIDE.md`.
- Rule review: no command strings outside `commands.py` (the simulator's analysis settings now use
  its names too), the UI never calls the driver, every write is checked against 400 bytes.
Part 2 (Windows, 2026-12-22): Python 3.12.10 installed, `.venv` made, all tests pass on Windows (one
layout test failed first: Qt's offscreen mode on Windows sees no fonts; the app now loads them from
%WINDIR%\Fonts there). `pyinstaller aq6317.spec` builds `dist\AQ6317` (156 MB; zipped 65 MB).
The .exe, copied to a new folder and run with no Python on PATH, opens in 4.4 s the first time and
1.0–1.2 s after that, with no console window (TEST_CHECKLIST 19); from the release zip, 3.8 s. In GPIB
mode without a VISA driver, Connect shows "No VISA driver found ..." and the program stays open
(item 20, driven with Windows UI Automation). 30 minutes of random use on Windows Python, file
functions and FBG report included: 35,745 actions, slowest 0.47 s, no errors, every save done
(263 of 263), 160 saved CSV files read back. User guide PDF: 2 pages. Release zip:
`Downloads\AQ6317_Release_v0.1.0\` (not in git).
Still to do: click through Save CSV / Save PNG / Load CSV / FBG report once in the .exe by hand (the
Windows file dialog cannot be driven by UI Automation); send the zip to Brian when asked.

## Hardware check — program against the AQ6317B manual (2026-12-22)
All 224 codes and queries, ranges, reply formats, the status byte and the connect sequence were compared
with chapter 9: no wrong code. Fixed (branch `fix/hardware-alignment`):
- A reply that comes after a timeout can no longer be read as the answer to the next query.
- Codes an older AQ6317 lacks: about 4 s instead of the full timeout each, and one missed reply no longer
  disables a function.
- GPIB board number and Find in Connection settings (before: always GPIB0).
- Warnings are explained in words, hardware faults included.
- STOP waits for one trace at most, then the PC reads the final traces; FIX traces are not read again in REPEAT.
- Settings changed on the analyzer's own keys show on the PC after the next sweep.
- User guide: GP-IB 1 port, power off before connecting, fuse, input level, warm-up and alignment.
Checks: `tests/test_hardware.py`; new items R28 to R32 in TEST_CHECKLIST.
391 tests pass on WSL and Windows; 60 s of random use through the VISA code with a fake instrument that
answers late 26 times: every value correct. The .exe and the release zip were rebuilt with these changes.

## FBG report as O/E Land measures (2026-12-23, branch `feat/fbg-transmission`)
From Maria's answers, a sample report and two trace files of an AQ6317B: transmission setup (loss, reflectivity,
width, center), markers setup like the old program, product data and requirements, one-page PDF, and Load trace for
the analyzer's own TXT files (both files load, 501 points each). Checks: `tests/test_fbg_transmission.py`.
Defaults until answered: OPEN_QUESTIONS 3 and 6 to 8.

## Client requests after the demo (2026-12-25, branch `feat/click-and-drag`)
Maria tested the demo and asked for two things; both use the existing commands and dialogs:
- Click a white value box to change it (`key_actions.VALUE_BOXES`: each box = one soft key).
- Drag line markers with the mouse; one command, sent when the button is released.
O/E Land's PC has NI-VISA 4.2, which has no 64-bit support (it came with 4.4), so Connect found no
driver. The message and the user guide now say which driver is needed. Version 0.2.0.

## Phase 2 — Real analyzer (about 5 working days after it arrives)
Install VISA driver + adapter, find the address with NI MAX / Keysight Connection Expert,
run TEST_CHECKLIST "Real instrument" section, fix differences, release final version.

## Tips for working with Claude Code
- One step per session; start each with "Read CLAUDE.md and docs/PLAN.md step N."
- Ask it to show the plan before big changes; review diffs before accepting.
- If it proposes a GPIB command not in GPIB_COMMANDS.md, reject it and check the manual.
- Commit after every working change so you can roll back.
