# AQ6317 Control: user guide

Version 0.1 (demo version). The program shows the screen and keys of an AQ6317 / AQ6317B optical
spectrum analyzer on a PC and controls the analyzer over GPIB. Without an analyzer it runs in demo
mode with a built-in simulator.

## 1. Install
- Windows 10 or 11, 64-bit. No Python or other software is needed for demo mode.
- Copy the `AQ6317` folder to the PC (for example to `C:\Programs\AQ6317`) and start `AQ6317.exe`.
  Keep the files in the folder together. To make a desktop shortcut, right-click `AQ6317.exe` >
  Send to > Desktop.
- The program remembers the connection settings and the window size.

## 2. Demo mode
The first start is in demo mode, and the program connects to the simulator at once. To pick another
test spectrum (FBG, DFB laser, Broadband, Notch filter, FP laser): Disconnect, then
Setting > Connection settings > Demo spectrum, then Connect.

## 3. Connect the analyzer (GPIB)
1. Install a VISA driver for your GPIB-USB adapter: NI-VISA with NI-488.2 for a National Instruments
   adapter, or Keysight IO Libraries Suite for a Keysight adapter.
2. Connect the adapter and the GPIB cable. Check that the adapter's own tool finds the analyzer
   (NI MAX or Keysight Connection Expert).
3. On the analyzer, look up its address: SYSTEM > MY ADRS (0 to 30).
4. In the program: Setting > Connection settings. Choose Mode GPIB, enter the GPIB address, and
   keep Model on "Auto (*IDN?)". Use a timeout of at least 10 s. Then press Connect in the menu bar.
5. While connected, the analyzer's own keys are locked (REMOTE), except its LOCAL key. LOCAL (on the
   analyzer or in the program) gives them back; any command from the PC takes control again.
   Disconnect also gives them back.

Some older units do not answer the identity query (`*IDN?`). The log then says "No answer to
*IDN?". Choose AQ6317 or AQ6317B under Model and connect again.

## 4. Using the screen
- Function keys (CENTER, SPAN, LEVEL ... MEMORY) are under the screen; their soft keys are on the
  right. MORE shows the next page of soft keys. Right-click on the screen for a menu of the
  function keys.
- RPT, SGL and STP under the screen start a repeated sweep, start a single sweep, and stop.
- A key that needs a value opens a small window. Values outside the analyzer's range are refused
  there, before anything is sent.
- View > Show front panel shows the analyzer's front-panel keys. Its keypad and knob do not set
  values in this version: press a soft key (for example CENTER) and type the value in the small
  window. View > Show log shows every command and reply; errors are in red.

## 5. Saving files
Files go to `Documents\AQ6317` the first time; after that, to the last folder used.

- File > Save CSV: one trace (A, B or C) as wavelength and level columns, with the settings at the
  top. It opens in Excel.
- File > Save PNG: a picture of the analyzer screen.
- File > Load CSV: shows a saved trace on the screen as a cyan "FILE" curve, for comparison. Nothing
  is sent to the analyzer. File > Clear loaded CSV removes it.
- FBG Report tab:
    1. Show the grating on the analyzer's active trace (trace A by default).
    2. Press Measure. The analyzer measures the width 3 dB below the peak (SPEC WD THRESH 3.00 dB,
       K 1.00). The center wavelength is the middle of that width, and the width is the FWHM.
       These settings stay on the analyzer afterwards.
    3. Type in reflectivity, loss, maker, grating length and fiber length. A field showing "-"
       has no value and is written as "-" in the report.
    4. Save TXT (opens in Notepad) and Save PNG (the screen with the measurement).

## 6. Not in this version
- FLOPPY, PROGRAM, ADVANCE and printing are greyed.
- BASE LVL, PEAK HOLD MODE and SMSR stay greyed until they have been checked on a real analyzer.
- The memory list shows only the memories saved from this PC since it connected.

## 7. If something goes wrong
| Message | What to do |
|---|---|
| Timeout, no answer | Check the GPIB address on the analyzer (SYSTEM > MY ADRS), the cable, and that the VISA driver sees the adapter. Then Connect again. |
| "This address is not an AQ6317" | Another instrument has that address. Check the address. |
| A message in red | Read the log (View > Show log). Errors never close the program. |
| "Could not load ...: not a trace file" | Load CSV reads only files saved by this program with File > Save CSV. |
