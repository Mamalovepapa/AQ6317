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
test spectrum (FBG, FBG transmission, DFB laser, Broadband, Notch filter, FP laser): Disconnect, then
Setting > Connection settings > Demo spectrum, then Connect.

## 3. Connect the analyzer (GPIB)
### Before you connect
- **Switch everything off first.** Turn off the analyzer and the PC before you plug in or unplug the
  GPIB cable. Doing it with the power on can damage the analyzer.
- **Use the GP-IB 1 port** on the back of the analyzer. The GP-IB 2 port is for other equipment; a PC
  on that port cannot control the analyzer.
- **Mains voltage and fuse.** The analyzer takes 100 to 120 V or 200 to 240 V. It needs a 3.15 A fuse:
  fast-acting for 100 to 120 V, time-lag for 200 to 240 V. A unit from another country may have the
  wrong fuse or power cord, so check before the first switch-on. The plug must have an earth contact.
- **Light level.** The input measures up to +20 dBm. Do not connect more than that. The optical
  connector is FC. Clean the fiber end first: dust gives wrong wavelengths and levels.
- **Accurate values** need a 2-hour warm-up, then OPTICAL ALIGNMENT and WL CAL. Both are under SYSTEM
  on the analyzer, not in this program. Do them after shipping and before a report that counts.

### Connect
1. Install the newest **64-bit** VISA driver for your GPIB-USB adapter: NI-488.2 with NI-VISA for a
   National Instruments adapter, or Keysight IO Libraries Suite for a Keysight adapter. Then restart
   the PC. NI-VISA older than 4.4 does not work: NI MAX lists it, but it serves 32-bit programs only.
   If the PC also runs old LabVIEW or GPIB programs, check first that they work with the new driver.
2. Connect the adapter and the GPIB cable. Check that the adapter's own tool finds the analyzer
   (NI MAX or Keysight Connection Expert).
3. On the analyzer, look up its address: SYSTEM > MY ADRS (0 to 30).
4. In the program: Setting > Connection settings. Choose Mode GPIB and press Find: the
   program looks on all GPIB adapters of the PC and fills in the board and address. If several
   instruments are found, check the address against step 3. You can also enter both by hand; the board
   is GPIB0 unless the PC has more than one adapter ("GP-IB 1" on the analyzer is only the name of its
   port, not the board). Keep Model on "Auto (*IDN?)". Use a timeout of at least 10 s. Then press Connect in the menu bar.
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
- Click a white box on the screen to change its value: reference level, dB/D, RES, SENS, AVG, SMPL,
  start, center, nm/D (opens Span) and stop. In LIN scale the dB/D box does not open.
- Line markers can be dragged with the mouse. Set one first (MARKER > MORE > LINE MARKER 1 to 4), then
  drag its dashed line. The value goes to the analyzer when you release the button. Line markers 3 and
  4 can be moved in LOG scale only.
- View > Show front panel shows the analyzer's front-panel keys. Its keypad and knob do not set
  values in this version: press a soft key (for example CENTER) and type the value in the small
  window. View > Show log shows every command and reply; errors are in red.

## 5. Saving files
Files go to `Documents\AQ6317` the first time; after that, to the last folder used.

- File > Save CSV: one trace (A, B or C) as wavelength and level columns, with the settings at the
  top. It opens in Excel.
- File > Save PNG: a picture of the analyzer screen.
- File > Load trace: shows a saved CSV, or a TXT trace file saved by the analyzer itself, as a cyan
  "FILE" curve. Nothing is sent to the analyzer. File > Clear loaded CSV removes it.
- FBG Report tab:
    1. Show the grating on the analyzer's active trace (trace A by default) and choose the Setup:
        - Transmission (dip): width 3 dB below the highest level, center in the middle, loss = highest
          level minus the bottom of the dip, reflectivity worked out from the loss.
        - Reflection (peak): width and center. Type in reflectivity and loss.
        - Markers: put marker 1 at the bottom of the dip, marker 2 on the highest level, and line markers
          L1 and L2 on the 3 dB points. Use this when the light level is not flat beside the dip.
    2. Press Measure and read the log: it warns when a value may be wrong. The settings stay on the
       analyzer afterwards. Every value can be corrected by hand.
    3. Fill in the product data and the requirements. An empty field is written as "-" or "N.A.".
    4. Save PDF (the report page with the graph), Save TXT (Notepad) or Save PNG (the screen).

## 6. Not in this version
- FLOPPY, PROGRAM, ADVANCE and printing are greyed.
- BASE LVL, PEAK HOLD MODE and SMSR stay greyed until they have been checked on a real analyzer.
- The memory list shows only the memories saved from this PC since it connected.

## 7. If something goes wrong
| Message | What to do |
|---|---|
| Timeout, no answer | Check the GPIB address on the analyzer (SYSTEM > MY ADRS), that the cable is on the GP-IB 1 port, and that the VISA driver sees the adapter. Then Connect again. |
| "The VISA driver on this PC works with 32-bit programs only" or "No 64-bit VISA driver found" | Install the newest 64-bit driver (section 3, step 1) and restart the PC. |
| "This address is not an AQ6317" | Another instrument has that address. Check the address. |
| "The analyzer shows warning ..." | The text after the number says what it means. HARDWARE FAULT (200 to 204) means that the analyzer itself has a problem: stop measuring. At 200 (fan stopped) switch it off. |
| A message in red | Read the log (View > Show log). Errors never close the program. |
| "Could not load ...: not a trace file" | Load trace reads CSV files of this program and trace TXT files saved by the analyzer (wavelength axis, not THz). |
