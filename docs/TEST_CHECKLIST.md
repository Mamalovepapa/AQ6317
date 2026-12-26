# Test checklist

## Demo mode (Phase 1)
| # | Test | Pass when |
|---|---|---|
| 1 | Start app in demo | window opens < 5 s, status "DEMO" |
| 2 | SINGLE | one trace drawn, sweep state goes SWEEPING -> STOP |
| 3 | REPEAT then STOP | trace keeps updating, UI stays responsive, STOP stops it |
| 4 | CENTER 1550.00, SPAN 2.0 | axis labels and trace follow |
| 5 | Out-of-range input (CENTER 2000) | rejected in UI, nothing sent |
| 6 | REF level −10, 5 dB/div, LIN | scale changes correctly |
| 7 | RESLN 0.01–2.0 steps | only 1-2-5 values offered |
| 8 | AVG 10, SMPL 1001 | trace has 1001 points |
| 9 | PEAK SEARCH | marker on peak; readout = simulated peak |
| 10 | Next/left/right/bottom search | marker moves as expected |
| 11 | Line markers L1/L2 | lines drawn, values read back |
| 12 | Spectral width (threshold 3 dB) on FBG sim | ≈ 0.20 nm |
| 13 | TRACE B write, A fix, A-B into C | C = difference |
| 14 | DISPLAY split, label | shown |
| 15 | MEMORY save/recall | trace restored |
| 16 | Disabled keys | tooltip "Not in this version" |
| 17 | Save CSV / PNG / FBG report | open correctly (CSV in Excel, PNG in an image viewer, TXT in Notepad) |
| 17a | Load trace (a CSV, and a TXT file of the analyzer), not connected and connected | cyan FILE curve; offline the screen takes the file's range; nothing sent |
| 17b | FBG report Measure on the FBG spectrum | center ≈ 1550.000 nm, FWHM ≈ 0.206 nm (0.20 nm widened by RES 0.05) |
| 17c | FBG report on the FBG transmission spectrum, setup Transmission; Save PDF | center ≈ 1550.00 nm, FWHM ≈ 1.90 nm, loss ≈ 26.5 dB, reflectivity ≈ 99.8 %; one page with the graph |
| 17d | Click each white box on the screen; drag line markers 1 to 4 | the dialog of that value opens; one command per drag, sent on release; in LIN scale L3 / L4 do not move |
| 18 | 30-minute random use | no crash, no errors in log |
| 19 | `dist\AQ6317\AQ6317.exe` copied to a PC (or folder) without Python | starts in < 5 s in demo mode, no console window; Save CSV / PNG and the FBG report work; Help > About shows the version |
| 20 | `AQ6317.exe` in GPIB mode on a PC without a VISA driver | a clear message in the log, the program stays open |

Items 19–20 on 2026-12-22 with the Windows build: start from a new folder with no Python on PATH
4.4 s (first), 1.0–1.2 s (after), no console window; item 20 passed. The file functions of item 19
still need one click-through by hand in the .exe; on Windows Python they pass in `tests/test_files.py`
and in 30 minutes of random use (35,745 actions, slowest 0.47 s, no errors, 160 CSV files read back).

Item 12 and the analysis functions are covered by `tests/test_analysis.py`, item 13 and the other
trace functions by `tests/test_traces.py`, item 14 and the other display functions by
`tests/test_display.py`, item 15 by `tests/test_memory.py`, and items 17–17b by `tests/test_files.py`.
Items 2–8 are covered by automatic tests (`tests/test_keys.py`, `tests/test_worker.py`; item 8 with
501 points). Item 18: 30 minutes of random use on 2026-12-22 (38,539 actions, no exception).

## Real instrument (Phase 2)
Before the first connection, with everything switched off: check the fuse for the local voltage, connect
the GPIB cable to **GP-IB 1** (never plug or unplug it with the power on), then switch on and warm up.
See USER_GUIDE section 3.

| # | Test | Pass when |
|---|---|---|
| R1 | Find instrument in NI MAX / Connection Expert, then with Find in Connection settings | same board and address in both |
| R2 | Connect | model from *IDN? (or manual choice), REMOTE lamp on analyzer |
| R3 | Every Phase 1 key | analyzer screen changes the same way |
| R4 | Read-back | all settings on PC equal analyzer screen |
| R5 | SGL + sweep-end detection | no fixed delays; works at 1001 and 20001 points |
| R6 | LDATA/WDATA 20001 points | no timeout; count matches |
| R7 | Peak value vs analyzer marker | equal within display resolution |
| R8 | LOCAL | analyzer keys work again |
| R9 | Unplug the USB plug of the adapter at the PC during REPEAT (never the GPIB cable) | error shown, app survives, reconnect works |
| R10 | Commands that return CMDERR | listed and disabled for that model |
| R11 | REPEAT for 10 minutes, `LDATA` read during the sweep | trace updates, no errors, sweep not disturbed |
| R12 | SGL: log shows no "status byte did not report it" | status byte works with this adapter |
| R13 | `BASL` unit and `PLMOD?` in PEAK HOLD (VERIFY in GPIB_COMMANDS.md) | answers noted, the two keys enabled |
| R14 | `MKCL` then `MKR?`; `L3LN` unit; markers set on the analyzer (VERIFY in GPIB_COMMANDS.md) | answers noted |
| R15 | SPEC WD each method on a laser or FBG: `SW1`, `THRTH?`, serial poll, `ANA?`; then a flat trace (no width) | widths as on the analyzer screen; with no width the WARN bit is set; note what `ANA?` answers then |
| R16 | SPEC THR with NOTCH: `NCHTH3.0`, `SW4`, `ANA?` on a notch filter | notch width as on the screen (SW4 is the weakest mapping, see GPIB_COMMANDS.md) |
| R17 | ANALYSIS1 POWER on a laser of known power (power meter); DFB-LD and FP-LD on real lasers | POWER within ±0.5 dB of the meter; SMSR, mode offset and mode count as on the analyzer screen |
| R18 | AUTO ANALYSIS in SINGLE and in REPEAT; then a trace with nothing to analyze | result follows each sweep; note what `ANA?` answers after a failed auto analysis |
| R19 | TRACE: `MAXA`, `RAVA10`, `A-BC`, `CVFTC20`, `B=A`, each followed by `TRA?`/`TRB?`/`TRC?` | replies 2, 13, 2, 30, 1 (p. 9-23, 9-24); C = A − B as on the screen |
| R20 | `LDATC` after A-B and after NORMALIZE, in LOG and in LIN scale; CURVE FIT C on a laser line | note the format (dB? ratio in LIN?); does the curve fit use the limit below the peak, and does NORMALIZE wait for the next sweep? |
| R21 | LABEL from the PC (`LBL'FBG lot 42'`), then `LBL?`; then a label typed on the analyzer with symbols, then `LBL?` | label in the top line of the analyzer screen; note the reply format (quotes? padded to 50?) and which symbols the editor offers |
| R22 | `SPLIT`, `UHLD1`, `TRA?`, `UHLD0`, `TRA?`; `UHLD1`, then `RAVA10`, then `UHLD0`; `SPLIT` again while held, then `UHLD?`; `NORMD`, then `UHLD1` | note whether the trace mode comes back after the hold, whether a second `SPLIT` ends it, and what `UHLD1` does in NORMAL (WARN?) |
| R23 | `NMSK-50` with `MSKL0`, then with `MSKL1`; `LDATA` each time | is the data masked too, or only the screen? Masked points: no data (−210 dBm) or the mask level? "NOI MSK" shown at the bottom |
| R24 | `SAVEA5`, `RCLB5`, `TRB?`, `LDATB`; `RCLB` of an empty memory, then serial poll and `WARN?`; `A-BC`, `SAVEC6`, `WRTC`, `RCLC6`, `LDATC` | B = A and the `TRB?` reply (1 = FIX?); WARN set for the empty memory (warning 107?); recalled C in dB again? |
| R25 | `LMEM5` and `WMEM5` for a full memory and for an empty one | same format as `LDATA` / `WDATA`? What comes back for an empty memory (count 0, no reply, CMDERR)? Needed before the PC can read the analyzer's own memory list |
| R26 | FBG report Measure on a real grating (`THRK?`, `MODFT?`, `SWTHR3.00`, `ANA?`) | λc and Δλ match the analyzer's own SPEC WD THRESH 3 dB readout; on an older AQ6317, do `THRK?` / `MODFT?` answer? |
| R27 | `*IDN?` on the unit that arrives; Model set to the other one in Connection settings | the reply's model is used and a warning names both; with no reply the chosen model is used |
| R28 | `MSRL` (NEXT SRCH LEFT) with a peak on the left of the marker | marker moves left. The manual prints this code only once and it does not match `NSRR`; if CMDERR, ask before changing it |
| R29 | REPEAT with 20001 points and traces A, B, C shown; note the seconds per `LDATA` in the log; press STOP | STOP works after at most one trace (two data reads) |
| R30 | On the older AQ6317: connect and read the log | each code it does not know costs about 4 s once and is listed as not supported; note the list |
| R31 | LOCAL, change RES and a trace mode on the analyzer, then SGL from the PC | the PC shows the new settings after the sweep |
| R32 | Cause a warning (e.g. RES 0.01, SPAN 1200, SMPL 101, then SGL) | log shows "warning 1" with its text; same as on the analyzer screen |
| R34a | Click boxes and drag L1 / L2 while REPEAT runs | the analyzer screen shows the same values; the sweep goes on |
| R33 | FBG in transmission: Measure with setup Transmission, then with Markers; compare with a grating that O/E Land has already measured | both agree with the old report; no "uneven" warning on a flat light source |
| R34 | Setup Markers with a marker missing | a message that names the marker; note whether the analyzer gives no reply or a value |
