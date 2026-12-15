# AQ6317 / AQ6317B PC Control Program — project rules for Claude Code

Read this file first in every session. Details are in `docs/`.

## What we are building
A Windows desktop program in Python that shows the full front panel and display
screen of a Yokogawa (Ando) AQ6317 / AQ6317B optical spectrum analyzer on a PC,
and controls the analyzer over GPIB. Requested by Brian Long (O/E Land / Pacific
Fiber Optics). Full requirements: `docs/SPEC.md`.

The analyzer is NOT available yet (shipping by sea from China). Phase 1 must
work completely in **demo mode** with a built-in simulator.

## Fixed decisions (do not change without asking the user)
- Python 3.12, 64-bit, Windows 10/11.
- GUI: PySide6 (Qt). Live trace plot: pyqtgraph. Instrument I/O: PyVISA.
- Packaging: PyInstaller, one-folder build first; one-file later if it works.
- No LabVIEW, no Yokogawa LabVIEW driver, no web UI.
- Not connected to the tunable laser.
- Style: `docs/UI_STYLE.md` (look and layout of Yokogawa's AQ6370D Viewer, AQ6317B content;
  never copy Yokogawa images, icons, logos or text, never use AQ6370 commands).

## Hard rules (these prevent the mistakes we already know about)
1. **Never invent a GPIB command.** Every command string must come from
   `docs/GPIB_COMMANDS.md`, and all command strings live in ONE module
   (`aq6317/instrument/commands.py`). If a needed command is missing or marked
   "VERIFY", stop and ask the user instead of guessing.
2. **The UI never talks to VISA directly.** UI -> `Controller` -> `Transport`.
   Two transports with the same interface: `VisaTransport` (real GPIB) and
   `SimTransport` (simulator). Switching Demo/GPIB is one setting.
3. **All GPIB I/O runs on a worker thread** (QThread + queue). The UI must never
   freeze during a sweep or a 20001-point data read.
4. **Sweep end:** after `SGL`, wait for sweep completion before reading data
   (see "Sweep completion" in `docs/GPIB_COMMANDS.md`). Commands sent during a
   sweep can run before it finishes.
5. **Data format:** send `HD0` (no header) on connect. `LDATA`/`WDATA` replies
   start with the point COUNT, then the values. Drop the first field. Check
   count == number of values; if not, raise an error, never pad or truncate silently.
6. **Instrument input buffer is 512 bytes.** Never chain commands into a single
   write longer than ~400 bytes.
7. **Respect parameter ranges** from `docs/GPIB_COMMANDS.md`; validate in the
   UI before sending.
8. **Floppy, printer, long-term (ADVANCE) and PROGRAM functions** of the real
   analyzer are out of scope for Phase 1 (see SPEC). Do not build them unless asked.
9. Keep the simulator honest: it must answer only commands that exist in
   `GPIB_COMMANDS.md`, with the same reply format as the manual.
10. Small steps. After each step in `docs/PLAN.md`, run the tests and the app,
    then commit to git with a clear message.

## Project layout (target)
```
aq6317/
  app.py                 # entry point
  ui/                    # main_window.py, front_panel.py, display.py,
                         # softkeys.py, report_tab.py, connection_dialog.py, style.qss
  instrument/
    commands.py          # ALL command strings + ranges (single source)
    transport.py         # Transport interface, VisaTransport, SimTransport
    simulator.py         # fake AQ6317B state machine + FBG/laser test spectra
    driver.py            # AQ6317 class: set_center(), single_sweep(), read_trace()...
    worker.py            # QThread worker, command queue, signals
  model/state.py         # current settings mirror (center, span, ref level...)
  report/fbg_report.py   # FBG test report (fields from AQ631xOPT V2)
tests/                   # pytest: parser, simulator, driver with SimTransport
docs/                    # this kit
```

## How to run
- `python -m aq6317.app --demo`  (demo mode, no hardware)
- `python -m pytest`
- Build: `pyinstaller aq6317.spec`

## Reference
- `docs/SPEC.md`            requirements and acceptance criteria
- `docs/GPIB_COMMANDS.md`   verified command list, data formats, sweep completion
- `docs/ARCHITECTURE.md`    modules, threading, data flow
- `docs/UI_STYLE.md`        colours, fonts, layout
- `docs/PLAN.md`            step-by-step build plan with prompts
- `docs/TEST_CHECKLIST.md`  demo-mode and real-instrument tests
- `docs/OPEN_QUESTIONS.md`  items still waiting for Brian; current defaults
- `reference/`              what the old O/E Land program (AQ631xOPT V2) used
