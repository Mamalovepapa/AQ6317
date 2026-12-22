# AQ6317B GPIB command reference (Phase 1 subset)

Source: AQ6317B Instruction Manual (Ando), Chapter 9 "GP-IB function",
Table 9-2 program codes, Table 9-4 output formats, 9.2.7 service request;
Chapter 5 for the soft-key menus.
Local copy: `reference/AQ6317B_manual.pdf` (464 pages), downloaded from
https://assetrelay.com/shop/media/Ando_AQ6317B_Umanual.pdf
(Other copies: manualslib.com/manual/1233609, docplayer.net/43946275.)

**Checked against the manual on 2026-12-14 (PLAN step 1).** The "Page" column gives the
manual page (printed page number, e.g. 9-5 = Table 9-2 page 1/36). PDF page = printed
9-x page + 379 for chapter 9, and 5-x page + 49 for chapter 5. In parameter forms, `*` marks one digit position as printed in the manual.

Status column:
- **USED** = also used by O/E Land's old program AQ631xOPT V2 (proven on this analyzer).
- **MANUAL** = listed in the AQ6317B manual and checked; not yet tested on hardware.
- **VERIFY** = the manual does not answer the question; the reason is given. Do not use
  until tested on hardware or answered by the user.

This file is the single source of truth for command strings (CLAUDE.md rule 1).

## General rules (manual 9.2.5, p. 9-4; 9.2.8, p. 9-61)
- Syntax: mnemonic immediately followed by the value, e.g. `CTRWL1550.00`
  (manual example p. 9-62: `CTRWL1550.00,SPAN20.0,REFL-15.0,LSCL5.0`).
- Several codes may be joined with commas. The receive buffer is **512 bytes**
  (counting all characters except blanks, control codes included); codes beyond it are ignored.
- Accepted delimiters: CR LF and EOI. Blanks are ignored. Wrong codes are ignored
  silently (so always read back with the `?` query after setting).
- Codes for functions that are disabled in the current manual-operation state are also
  ignored, and the analyzer shows WARNING (p. 9-61 (1)).
- Codes sent after a sweep/print code run at once, before the sweep ends (p. 9-61 (2)):
  use the service request to wait (see "Sweep completion").
- Most setting codes have a query form `CODE?` returning the current value.
- `*IDN?`, `*RST` and `INIT` are listed under "Others" (p. 9-38). Use `*IDN?` for model
  detection; handle a timeout on older units.
- SD, BD, data-output request and SRQ settings return to their defaults at power-off
  (p. 9-61 (4)), so send the connect sequence after every power cycle.
- **DCL / SDC** (device clear; PyVISA `inst.clear()`) initialises the analyzer "in the same
  way as POWER ON resetting" (p. 9-60, 3). Do not send it in normal operation. If it is
  ever sent, send the connect sequence again.
- **GET** (group execute trigger) starts a single sweep (p. 9-60, 4). Do not send it.

## Output formatting (set on connect)
| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `HD0` / `HD1` | – | talker header off / on (default off). Send `HD0`. Query `HD?` → 1/0 | 9-38 | USED |
| `SD0` / `SD1` | – | string (data) delimiter `,` / CR LF (default `,`). Use `SD0`. Query `SD?` | 9-37, 9-41 | MANUAL |
| `BD0` / `BD1` | – | block delimiter CR LF+EOI / LF+EOI (default CR LF+EOI). Use `BD0`. Query `BD?` | 9-37, 9-41 | MANUAL |
| `LDTDIG2` / `LDTDIG3` | 2 or 3 | decimals in LOG level data output (2 at power-on). Query `LDTDIG?` → 2/3 | 9-39 | MANUAL |

Connect sequence: `HD0,SD0,BD0` then `SRQ1`, then one serial poll (see below).

## Sweep ([SWEEP], Table 9-2 1/36)
| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `AUTO` | – | auto sweep (auto setup, then repeat) | 9-5 | MANUAL |
| `RPT` | – | repeat sweep | 9-5 | MANUAL |
| `SGL` | – | single sweep | 9-5 | MANUAL |
| `STP` | – | stop sweep | 9-5 | MANUAL |
| `SMEAS` | – | segment measure (measure SEGP points from the stop position) | 9-5 | MANUAL |
| `SEGP****` | 1–20001 | sampling count for SEGMENT MEASURE. Query `SEGP?` | 9-5 | MANUAL |
| `SWPM*` | 1 / 0 | sweep between line markers L1–L2 on/off. Query `SWPM?` | 9-5 | MANUAL |
| `SWPI*****` | 0–99999 s (0 = MINIMUM) | repeat sweep interval. Query `SWPI?` | 9-5 | MANUAL |
| `SWEEP?` | – | sweep status: 0 STOP, 1 SINGLE, 2 REPEAT, 3 AUTO, 4 SEGMENT MEASURE, 11 WL CAL, 12 OPTICAL ALIGNMENT | 9-5 | MANUAL |

## Sweep completion (manual 9.2.7, p. 9-59 to 9-61) — use this, not fixed delays
Status byte bit 0 "DT RDY" is set when a sweep ends. Method:
1. `SRQ1` (enable service request; it is off at power-on). Then do one serial poll
   to clear any old status (manual p. 9-61 (3) and the example on p. 9-62: `SRQ1` then `POLL`).
2. Send `SGL`.
3. Poll the status byte (`inst.read_stb()` = serial poll) every ~200 ms until bit 0 is set
   (manual example waits for STB == 65 = RQS + DT RDY). Timeout after (expected sweep time × 3 + 10 s).
4. Serial poll, DCL, SDC and a new measurement start clear the status byte.
Fallback if SRQ is unreliable with the adapter: poll `SWEEP?` until it returns `0` (STOP).
Note that `SWEEP?` returns 0 for both "finished" and "never started".

**REPEAT / AUTO:** the status byte is also cleared "at a start of measurement" (p. 9-60), so in
repeat sweep DT RDY disappears when the next sweep starts and polling can miss it. The program
therefore also reads the trace on a timer. The manual does not say whether `LDATA` during a
sweep is allowed; check it on hardware (TEST_CHECKLIST R11).

| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `SRQ1` / `SRQ0` | – | SRQ enable / disable (default off). Query `SRQ?` → 1/0 | 9-37, 9-59 | MANUAL |
| `SRMSK***` | 0–255 | bits set to 1 are masked (e.g. `SRMSK5` masks bits 0 and 2). Query `SRMSK?` | 9-37, 9-60 | MANUAL |
| `WARN?` | – | last warning number. Reply `WARN ***` (header form). Meanings: Table 5-4, p. 5-209 to 5-211 (`WARNINGS` in commands.py); 200 to 204 are hardware faults | 9-40, 9-58 | MANUAL |

Status byte (Table 9-6, p. 9-60): bit 0 DT RDY (sweep completed), bit 1 DONE (FD copy
program end / optical output setup done), bit 2 WARN (`WARN?` gives the number), bit 3 CMDERR
(command data error), bit 4 = 0, bit 5 BUFOVR (input > 512 bytes), bit 6 RQS, bit 7 = 0.
If the mask includes bit 6, RQS is never set.

A query the analyzer cannot answer (a marker that is not set, `ANA?` with no result) gets no
reply, and the simulator also sets CMDERR. The program reports that once, as "no reply", and
drops that CMDERR bit (the other bits stay). VERIFY on the analyzer whether it sets CMDERR there.

## Center / span ([CENTER], [SPAN], Table 9-2 2/36)
| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `CTRWL****.**` | 600.00–1750.00 nm (0.01) | center wavelength. Query `CTRWL?` | 9-6 | MANUAL (form confirmed) |
| `STAWL****.**` | 0.00–1750.00 nm (0.01) | start wavelength. Query `STAWL?`. Range as printed in both Table 9-2 and 5-13 | 9-6 | MANUAL |
| `STPWL****.**` | 600.00–2350.00 nm (0.01) | stop wavelength. Query `STPWL?` | 9-6 | MANUAL |
| `CTR=P` | – | peak → center | 9-6 | MANUAL |
| `ATCTR*` | 1 / 0 | auto center each sweep. Query `ATCTR?` | 9-6 | MANUAL |
| `SPAN****.*` | 0, 0.5–1200.0 nm (0.1) | span. Query `SPAN?` | 9-6 | MANUAL |
| `SPN=W` | – | span from spectral width (Δλ → SPAN) | 9-6 | MANUAL |
| `ZSWPT**` | 0–50 s (0 = MINIMUM) | sweep time at 0 nm span. Query `ZSWPT?` | 9-6 | MANUAL |
| `CTRF***.***` | 171.500–499.500 THz | center frequency (not in Phase 1 UI). Query `CTRF?` | 9-6 | MANUAL |
| `STAF***.***` | 1.000–499.500 THz | start frequency (not in Phase 1 UI). Query `STAF?` | 9-6 | MANUAL |
| `STPF***.***` | 171.500–674.500 THz | stop frequency (not in Phase 1 UI). Query `STPF?` | 9-6 | MANUAL |
| `SPANF***.***` | 0, 0.100–350.000 THz | span in THz (not in Phase 1 UI). Query `SPANF?` | 9-6 | MANUAL |
| `XUNT*` | 0 wavelength, 1 frequency | X-axis unit (HORZN SCL nm/THz; not in Phase 1 UI). Query `XUNT?` | 9-10 | MANUAL |

## Level ([LEVEL], Table 9-2 3/36–4/36)
| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `REFL***.*` | −90.0 to 20.0 dBm (0.1) | reference level (LOG scale) | 9-7 | USED (query `REFL?`) |
| `REFLP*.**` `REFLN*.**` `REFLU*.**` | 1.00–999 (1.00–9.99 step 0.01, 10.0–99.9 step 0.1, 100–999 step 1) | linear reference in pW / nW / µW | 9-7 | MANUAL |
| `REFLM*.**` | 1.00–100 (1.00–9.99 step 0.01, 10.0–100 step 0.1) | linear reference in mW | 9-7 | MANUAL |
| `REFL?` (linear) | – | in linear scale the reply carries the unit: `PW`/`NW`/`UW`/`MW` + 1.00–999 | 9-7 | MANUAL |
| `LSCL**.*` | 0.1–10.0 dB/div (0.1) | LOG scale | 9-7 | USED (query `LSCL?`) |
| `LSCLLIN` | – | linear scale (parameter "LIN" as printed). `LSCL?` returns `0` in linear | 9-7 | MANUAL |
| `BASL***.*` | 0 to REF LEVEL × 0.9 | base level in linear scale. Query `BASL?`. **Unit not clear** — see VERIFY below | 9-7 | VERIFY |
| `REF=P` | – | peak → reference | 9-7 | MANUAL |
| `ATREF*` | 1 / 0 | auto reference. Query `ATREF?` | 9-7 | MANUAL |
| `LSUNT*` | 0 dBm (W), 1 dBm/nm (W/nm) | level unit. Query `LSUNT?` | 9-8 | MANUAL |

Sub-scale codes on LEVEL page 2/2 (`SLOG`, `SLIN`, `SKM`, `SPS`, `LOFST`, `LOFSKM`, `SMIN`,
`SMINP`, `LNGT`, `ATSCL`, p. 9-8) are not in SPEC 3.2 and not in Phase 1.

## Setup ([SETUP], Table 9-2 5/36–6/36)
| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `RESLN*.**` | 0.01–2.0 nm (1-2-5 steps) | resolution | 9-9 | USED (query `RESLN?`) |
| `RESLNF***` | 2, 4, 10, 20, 40, 100, 200, 400 GHz | resolution in GHz (not in Phase 1 UI). Query `RESLNF?` | 9-9 | MANUAL |
| `SNHD` `SNAT` `SMID` `SHI1` `SHI2` `SHI3` | – | sensitivity: normal range hold, normal range auto, mid, high 1–3 | 9-9 | MANUAL |
| `SENS?` | – | 1 HIGH1, 2 HIGH2, 3 HIGH3, 4 NORM HOLD, 5 NORM AUTO, 6 MID | 9-9 | MANUAL |
| `AVG****` | 1–1000 | averaging. Query `AVG?` | 9-9 | MANUAL |
| `SMPL****` | 11–20001, 0 = auto | sampling points. Query `SMPL?` | 9-9 | MANUAL |
| `CLMES` / `PLMES` | – | CW / pulse light measurement. Query `CWPLS?` → 1 CW, 0 pulse | 9-10 | MANUAL |
| `LPF` / `EXTRG` | — | pulse mode: low-pass filter / external trigger. Query `PLMOD?` → 0 LPF, 1 EXT TRG | 9-10 | MANUAL |
| `PKHLD****` | 1–9999 ms | pulse mode: peak hold (hold time). `PLMOD?` → "2+hold time", **not clear** — see VERIFY below | 9-10 | VERIFY |
| `RESCOR*` | 1 / 0 | resolution correction. Query `RESCOR?` | 9-10 | MANUAL |
| `MESWL*` | 0 air, 1 vacuum | wavelength basis. Query `MESWL?` | 9-10 | MANUAL |
| `TLSSYNC*` | 1 / 0 | tunable-laser synchronous sweep — **not used** (no tunable laser link, SPEC 1) | 9-10 | MANUAL |

## Marker ([MARKER], Table 9-2 7/36–8/36)
| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `WMKR****.***` | 0.000–2350.000 nm | moving marker to wavelength | 9-11 | MANUAL |
| `MKR?` | – | moving marker value (see "Marker replies") | 9-11, 9-39 | USED |
| `CTR=M` / `REF=M` | – | marker → center / marker → reference | 9-11 | MANUAL |
| `MKR1` / `MKR2` | – | moving marker → fixed marker 1 / 2 | 9-11 | MANUAL |
| `MKR1?` `MKR2?` | – | fixed marker values | 9-11, 9-39 | USED |
| `MKR***` | 1–200 | moving marker → fixed marker n. Query `MKR?***` | 9-11 | MANUAL |
| `MCLR***` | 1–200 | clear fixed marker n | 9-11 | MANUAL |
| `MKCL` | – | clear moving marker, fixed markers and marker values | 9-11 | MANUAL |
| `L1MK****.***` `L2MK****.***` | 0.000–2350.000 nm | wavelength line markers 1/2 | 9-11 | MANUAL (queries `L1MK?` `L2MK?` USED) |
| `L3DBM****.**` `L4DBM****.**` | −150.00 to 40.00 dBm | level line markers 3/4 in LOG scale | 9-12 | MANUAL (queries `L3MK?` `L4MK?` USED) |
| `L3LN*.***E±**` `L4LN*.***E±**` | 0 to 1.360E+02 | level line markers 3/4 in LIN scale. Not used: see VERIFY below | 9-12 | VERIFY |
| `SP=LM` | – | L1–L2 → sweep span | 9-12 | MANUAL |
| `SRLMK*` | 1 / 0 | peak search / analysis between L1 and L2. Query `SRLMK?` | 9-12 | MANUAL |
| `LMKCL` | – | clear line markers | 9-12 | MANUAL |
| `MLTMKR*` | 0 off, 1 on | multi-marker display. Query `MLTMKR?` | 9-12 | MANUAL |
| `MKROS*` | 0 offset, 1 spacing | marker difference display. Query `MKROS?` | 9-12 | MANUAL |
| `FIG*` | 0 = 1 digit, 1 = 2 digits, 2 = 3 digits | marker level decimals (LVL DIGIT). Query `FIG?` | 9-12 | MANUAL |
| `MKRUP*` | 0 / 1 | marker auto update. Query `MKRUP?` | 9-12 | MANUAL |
| `MKUNT*` | 0 nm, 1 THz | marker unit. Query `MKUNT?` | 9-12 | MANUAL |

**VERIFY — markers that are not set:** the manual does not say what `MKR?`, `MKR?n` and `L1MK?`…`L4MK?`
answer when that marker is off. The program asks only for markers it has set itself, so markers
placed on the analyzer before connecting are not shown. Test: `MKCL`, then `MKR?`.

**VERIFY — `L3LN` / `L4LN` unit:** "0 to 1.360E±02" has no unit. LINE MARKER 3 and 4 can be set in
LOG scale only until this is tested.

`L3DB`/`L4DB` (SUBLOG), `FMKR`, `L1FMK`, `L2FMK` (THz) and `MKRPRT` (printer) are not in Phase 1.

## Peak search ([PEAK SEARCH], Table 9-2 9/36)
| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `PKSR` / `BTSR` | – | peak / bottom search. Query `PKSR?` → 1 PEAK, 0 BOTTOM | 9-13 | MANUAL |
| `NSR` | – | next search | 9-13 | MANUAL |
| `NSRR` | – | next search right | 9-13 | MANUAL |
| `MSRL` | – | next search left. Spelling **confirmed as printed** in Table 9-2 (9-13). It does not follow the `NSR`/`NSRR` pattern, so test it first on hardware (CMDERR bit 3 / no marker move = wrong) | 9-13 | MANUAL |
| `ATSR*` | 1 / 0 | auto search. Query `ATSR?` | 9-13 | MANUAL |
| `MODIF**.**` | 0.01–50.00 dB | mode difference (MODE DIFF). Query `MODIF?` | 9-13 | MANUAL |

`NSRR`/`MSRL`: p. 9-13 says the *largest* peak on that side, p. 5-40 only "the peak on the right". The
simulator follows p. 9-13. Test on hardware with three or more peaks (it could be the nearest one).

## Analysis ([ANALYSIS], Table 9-2 10/36–17/36)
| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `SW*` | 0 ENV, 1 THRESH, 2 RMS, 3 PEAK RMS, 4 NOTCH | select + measure spectral width. Query `SW?`. **`SW4` is the only code for notch width** | 9-14 | MANUAL |
| `SWENV**.**` `SWTHR**.**` `SWRMS**.**` `SWPRM**.**` | 0.01–50.00 dB | measure spectral width by envelope / threshold / RMS / peak-RMS with this threshold (= SPEC THR key) | 9-14, 9-15 | MANUAL |
| `ENVT1**.**` `ENVT2**.**` | 0.01–50.00 dB | envelope threshold 1 / 2. Query `ENVT1?` `ENVT2?` | 9-14 | MANUAL |
| `ENVK**.**` | 1.00–10.00 | envelope K. Query `ENVK?` | 9-14 | MANUAL |
| `THRTH**.**` | 0.01–50.00 dB | threshold TH. Query `THRTH?` | 9-14 | MANUAL |
| `THRK**.**` | 1.00–10.00 | threshold K. Query `THRK?` | 9-14 | MANUAL |
| `MODFT*` | 1 mode peak, 0 threshold point | MODE FIT (the table prints "2" in the set text and "0" in the query; use 0/1 and read back) | 9-14 | MANUAL |
| `RMSTH**.*` | 0.01–50.00 dB | RMS truncation. Query `RMSTH?` | 9-15 | MANUAL |
| `RMSK**.**` | 1.00–10.00 | RMS K. Query `RMSK?` | 9-15 | MANUAL |
| `PRMTH**.*` | 0.01–50.00 dB | peak-RMS truncation. Query `PRMTH?` | 9-15 | MANUAL |
| `PRMK**.**` | 1.00–10.00 | peak-RMS K. Query `PRMK?` | 9-15 | MANUAL |
| `NCHTH**.*` | 0.01–50.00 dB | notch threshold. Query `NCHTH?` | 9-15 | MANUAL |
| `NCHMOD*` | 0 PEAK, 1 BOTTOM | notch direction. Query `NCHMOD?` | 9-15 | MANUAL |
| `SMSR*` | 1 / 2 | SMSR mode ("sets the reference"). Query `SMSR?`. **Whether it also runs the analysis is not stated** — see VERIFY below | 9-16 | VERIFY |
| `SSMSK**.**` | 0–99.99 nm | SMSR1 mask. Query `SSMSK?` | 9-16 | MANUAL |
| `PWR` | – | power between markers | 9-16 | MANUAL |
| `POFS**.**` | −10.00 to 10.00 dB | power offset. Query `POFS?` | 9-16 | MANUAL |
| `FPAN` `DFBAN` `LEDAN` | – | FP-LD / DFB-LD / LED analysis | 9-16 | MANUAL |
| `ATANA*` | 1 / 0 | auto analysis. Query `ATANA?` | 9-21 | MANUAL |
| `ANA?` | – | analysis result (see "ANA? replies") | 9-39, 9-45…9-53 | MANUAL |

`FPLD`, `DFBLD`, `LED` parameter-window codes (p. 9-22), `PMD`, `EDNF`, `WDMAN`, `WNFAN`,
`FILPKAN`, `FILBTMAN` and their parameters are not in Phase 1.

**VERIFY — BASL unit:** the code has no unit, and the manual says only the unit of the REF
level is valid. It does not say whether the number is in that unit (BASL5.0 = 5 µW when REF is
in µW). The BASE LVL key is greyed until this is tested: set REF to 10 µW, send `BASL5.0`, read the screen.

**VERIFY — PKHLD reply:** `PLMOD?` is printed as "2+hold time". Not clear if 100 ms gives `102`
or `2100`. The PEAK HOLD MODE key is greyed until tested: send `PLS`, `PKHLD100`, `PLMOD?`.

**Spectral width notes (step 5, part 3a):** the manual does not say what `ANA?` answers before any
analysis or after a failed one, so the program asks it only right after a measurement that did not
set WARN or CMDERR. The number-of-modes field is shown only for ENVELOPE, THRESH and PK RMS, as in
the manual; what the analyzer sends there for RMS is not known (the simulator sends 0). `RMSTH`,
`PRMTH`, `NCHTH` are read back with one decimal (`**.*`), so SPEC THR for these methods is rounded
to 0.1 dB, although p. 5-48 says 0.01 dB steps. Check on hardware (TEST_CHECKLIST R15, R16).

**Trace notes (step 5, part 4):** `TRC?` gives the mode only. After A-B, B-A and NORMALIZE the
data of C is in dB; in LIN scale `LDATC` is taken to be a ratio (VERIFY, R20). The curve fit limit
(`CVFTC**`, `CVPKC**`) is read as "dB below the highest point" (p. 5-164 says "spectrum limit value";
VERIFY). The manual says the NORMALIZE result is shown when the sweep has ended; the simulator also
applies it at once to the data C has (VERIFY). The sub-scale codes stay out of Phase 1, so the PC scales
the sub-scale itself.

**ANALYSIS1 notes (step 5, part 3b):** FP-LD, DFB-LD and LED use the settings of their parameter
windows (`FPLD`, `DFBLD`, `LED` codes, p. 9-22), which the PC does not change in Phase 1; the
simulator uses the defaults printed on p. 5-59. POWER with SEARCH L1-L2 also sets line marker 3 on
the analyzer (p. 5-44); the program does not show that line. Ri in the power formula is the "effective
resolution" stored in the analyzer; the simulator uses 1.064 x the resolution (the width of a flat
filter that passes as much power as its Gaussian one), so a −5 dBm laser reads −5.00 dBm. What `ANA?` answers after an AUTO
ANALYSIS that found nothing is not known (TEST_CHECKLIST R18).

**VERIFY — SMSR execution:** Table 9-2 (9-16) gives no execute code on the "(SMSR)" row
(only the talker column says "None"), and `SMSR*` is described as "sets the reference".
The manual does not say whether `SMSR1` also performs the measurement. Test on hardware:
send `SMSR1`, then `ANA?`, and check that the reply starts with `SMSR`. If it does not,
ask the user. (`DFBAN` also returns an SMSR value in its `ANA?` reply.)

## Trace ([TRACE], Table 9-2 19/36–21/36)
| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `WRTA` `WRTB` `WRTC` | – | write mode | 9-23, 9-24 | MANUAL |
| `FIXA` `FIXB` `FIXC` | – | fix | 9-23, 9-24 | MANUAL |
| `MAXA` / `MINB` | – | max hold A / min hold B | 9-23 | MANUAL |
| `RAVA***` `RAVB***` | 2–100 | rolling average A / B | 9-23 | MANUAL |
| `TRA?` `TRB?` | – | 0 WRITE, 1 FIX, 2 MAX/MIN HOLD, 3+n ROLL AVG | 9-23 | MANUAL |
| `TRC?` | – | 0 WRITE, 1 FIX, 2 A-B, 3 B-A, 4 A-B(LIN), 5 B-A(LIN), 6 A+B(LIN), 7 NORMALIZE, 10+n CURVE FIT, 110+n CURVE FIT PK | 9-24 | MANUAL |
| `DSPA` `DSPB` `DSPC` / `BLKA` `BLKB` `BLKC` | – | display / blank. Query `DSPA?` etc. → 1 DISP, 0 BLANK | 9-23…9-25 | MANUAL (`DSPA?`.. USED) |
| `ACTV*` | 0 A, 1 B, 2 C | active trace. Query `ACTV?` | 9-23 | MANUAL |
| `A-BC` `B-AC` | – | A−B → C, B−A → C (LOG) | 9-24 | MANUAL |
| `A-BCL` `B-ACL` `A+BCL` | – | A−B, B−A, A+B → C (linear) | 9-24 | MANUAL |
| `NORMC` | – | normalize C | 9-25 | MANUAL |
| `CVFTC**` `CVPKC**` | 0–99 dB | curve fit C / curve fit peak C | 9-25 | MANUAL |
| `B=A` `C=A` `A=B` `C=B` `A=C` `B=C` | – | copy trace (target=source), e.g. `B=A` copies A to B | 9-25 | MANUAL |

## Display ([DISPLAY], Table 9-2 22/36–23/36)
| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `NORMD` / `SPLIT` | – | normal / split display. Query `DISP?` → 0 normal, 1 split, 2 3D | 9-26 | MANUAL |
| `ULTRA*` `ULTRB*` `ULTRC*` | 1 up, 0 low | trace position in split display. Query `ULTRA?` etc. | 9-26 | MANUAL |
| `UHLD*` / `LHLD*` | 1 / 0 | upper / lower hold. Query `UHLD?` `LHLD?` | 9-26 | MANUAL |
| `LBL'text'` | ≤ 50 characters | label. Query `LBL?` | 9-27 | MANUAL |
| `LBLCL` | – | clear label | 9-27 | MANUAL |
| `NMSK****` | 0 to −100 dBm, −999 = OFF | noise mask. Query `NMSK?` | 9-27 | MANUAL |
| `MSKL*` | 0 vertical, 1 horizontal | mask line method. Query `MSKL?` | 9-27 | MANUAL |
| `CLR` | – | graph clear (traces A, B, C) | 9-27 | MANUAL |

`3D`, `ANGL`, `3DRCL`, `ZSCL`, `MEM` (3-D display) are not in Phase 1 (SPEC 3.3).

**Display notes (step 5, part 5):** The label editor keys move a cursor on the analyzer's own screen
and have no codes: the PC edits the text in a pop-up and sends one `LBL'text'`; an empty text sends
`LBLCL`. The PC allows printable ASCII only, up to 50 characters, without `'` and comma (they would end
the text or the command). The manual calls the `LBL?` reply "character string on display" and gives
no format: the driver takes off quotes and trailing spaces (VERIFY, TEST_CHECKLIST R21).
UPPER / LOWER HOLD make the traces of that side FIX (p. 5-89). The manual does not say whether they get
their old mode back when the hold ends; the simulator gives it back (VERIFY, R22). It is also not known
whether `UHLD1` works in NORMAL display, or whether `SPLIT` sent again while split ends the holds. The
PC sends neither: the hold keys are in the split menu, and SPLIT DISPLAY pressed while split only opens
that menu. A new trace side ends the holds with WARNING (p. 5-89). The driver reads the status byte right
after `ULTRx`, `UHLD`, `LHLD`, `NORMD` and `SPLIT`, so the warning shows at once, not at the next sweep.
NOISE MSK is a screen function (p. 5-88). Whether `LDATA` is masked too is not known (VERIFY, R23). The
PC masks the drawing itself, which gives the same picture either way.

## Memory ([MEMORY], Table 9-2 24/36)
| Code | Parameter | Meaning | Page | Status |
|---|---|---|---|---|
| `SAVEA**` `SAVEB**` `SAVEC**` | 0–31 | save trace to memory | 9-28 | MANUAL |
| `RCLA**` `RCLB**` `RCLC**` | 0–31 | recall memory to trace A / B / C (`RCLC` confirmed) | 9-28 | MANUAL |

**Memory notes (step 5, part 6):** There is no query for the memories, so the driver checks the
status byte right after `SAVEx` / `RCLx`. Recalling a memory that holds no waveform gives WARNING
(error 107 "Unsuitable memory number" in the warning list); the PC then says so and leaves the trace as it
is. The manual does not say which mode a recalled trace gets. The simulator makes it FIX, and the
PC shows what `TRx?` reports (VERIFY, TEST_CHECKLIST R24). A recalled A or B is used again by
CALCULATE C (p. 5-82). Whether recalled trace C data is dB or dBm is known only for memories the PC
saved itself; other memories are taken as dBm (VERIFY, R24). The memory list window, LBL LIST CONDTN
and the memory list keys have no codes: the PC lists the memories it saved since it connected
(`ui/memory_list.py`). `LMEM` / `WMEM` could read a memory's data, but what they answer for an empty
memory is not known, so Phase 1 does not use them (R25).

## Data output (talker, Table 9-2 34/36–35/36, Table 9-4)
| Code | Meaning | Page | Status |
|---|---|---|---|
| `LDATA` `LDATB` `LDATC` | level data of trace A/B/C | 9-38, 9-42 | USED |
| `WDATA` `WDATB` `WDATC` | wavelength data | 9-38, 9-39, 9-43 | USED |
| `LDATAR*****-R*****` (same for B, C, `WDATx`) | optional point range, 1–20001; all points (R1–R20001) when omitted. Blanks are ignored, so `LDATA R1-R1001` is the same | 9-38, 9-42 | MANUAL |
| `LMEM$$` / `WMEM$$` (+ optional `R*****-R*****`) | level / wavelength data of memory $$ = 0–31 | 9-38, 9-39 | MANUAL |
| `DTNUM A` `DTNUM B` `DTNUM C` `DTNUM **` | number of points (reply 11–20001) — see VERIFY below | 9-39 | VERIFY |
| `DATE?` `TIME?` | analyzer date (YR, MO, DY) / time (HH:MM) | 9-36 | USED |
| `ARES?` | actual resolution at the current center wavelength | 9-40 | MANUAL |
| `*IDN?` | `ANDO,AQ6317B,<serial 8 digits>,<software version 16 chars>` | 9-38, 9-58 | MANUAL |

**VERIFY — DTNUM:** Table 9-2 (9-39) lists `DTNUM A`, `DTNUM B`, `DTNUM C`, `DTNUM **`
in the *control* column with a reply range 11–20001 but no talker command, no
explanation and no `?` form, and Table 9-4 has no DTNUM entry. The exact query string
(with or without the space, with or without `?`) and what `**` means cannot be
determined. **Not needed in Phase 1:** the point count is the first field of every
`LDATx`/`WDATx` reply, and `SMPL?` gives the sampling setting.

### Trace data replies (Table 9-4 1/17–2/17, p. 9-42, 9-43)
With `HD0`, `SD0`, `BD0`:
`<space><count>,<v1>,<v2>,...,<vN>` + CR LF/EOI.
- **First field is the point count** (1–20001). Strip leading blanks before parsing.
- LOG levels: `±***.**` (dBm, or dB if relative), range 210.00 to −210.00; 3 decimals after `LDTDIG3`.
- LIN levels: `*.***E±**` (W), 1.000E+21 to 1.000E−21.
- Wavelengths: `****.***` nm.
- Headers when `HD1`: `DBM` (absolute log), `DB ` (relative log), `LNW` / `LN ` (linear), `NM  ` (wavelength).
- 20001 points ≈ 180 KB: use a large read buffer and a timeout of at least 10 s for data reads.

### Marker replies (Table 9-4 3/17, p. 9-44)
Shown with the header (`HD1`); with `HD0` the header is left out.
- `MKR?` / `MKR1?` / `MKR2?` (wavelength display, LOG): `WMKR  ****.***,±***.**` →
  wavelength nm, level dBm (or dB). LIN scale: the level is `*.***E±**`.
  Frequency display: `FMKR  ***.****,...` (THz).
- `L1MK?` / `L2MK?`: `LMKR1  ****.***` (nm) or `LFMK1  ***.****` (THz).
- `L3MK?` / `L4MK?`: LOG `LMKR3 ±***.**` (dBm or dB), LIN `LFMK3  *.***E±**`.

### ANA? replies (Table 9-4 4/17–13/17, p. 9-45…9-54)
The reply depends on the last analysis run. Wavelength display shown; with THz display
the wavelength fields are `***.****` THz. Header present only with `HD1`.
| Analysis | Header | Fields in order |
|---|---|---|
| Spectral width ENV / THRESH / RMS / PK RMS | `SEEN` / `SWTH` / `SWRM` / `SWPR` | mean wavelength (nm), spectral width (nm), number of modes |
| Notch | `SWNC` | center wavelength (nm), notch width (nm) |
| SMSR | `SMSR` | peak WL (nm), peak level (dBm), 2nd peak WL (nm), 2nd peak level (dBm), WL difference (nm), level difference = SMSR (dB) |
| Power | `PDBM` (log) / `PLNW` (lin) | power (dBm) / power (W) |
| FP-LD | `FPLD` | spectral width (nm), peak WL (nm), peak level (dBm), mean WL (nm), total power (dBm), number of modes |
| DFB-LD | `DFB` | spectral width (nm), peak WL (nm), peak level (dBm), mode offset (nm), SMSR (dB) |
| LED | `LED` | spectral width (nm), peak WL (nm), peak level (dBm), mean WL (nm), total power (dBm) (p. 9-54) |

## Remote / local (manual 9.2.4, p. 9-4)
- The analyzer goes to REMOTE when the PC asserts REN and addresses it. All panel
  keys except <LOCAL> are disabled and the REMOTE lamp lights.
- It returns to local by its <LOCAL> key, a GTL message, or REN going false.
- Do NOT send LLO (local lockout): it blocks the analyzer's <LOCAL> key; only REN false clears it.
- LOCAL from the PC: send GTL (pyvisa `inst.control_ren(...)` with the
  address-GTL option) — check the exact constant name in the installed PyVISA version.
  GTL is a GPIB interface message, not a program code; there is no LOCAL code in Table 9-2.
- GPIB address 0–30, set on the analyzer: [SYSTEM] > <MY ADRS> (9.2.3, p. 9-4). Default 1.
- Two ports: only GP-IB 1 controls the analyzer; GP-IB 2 is for a tunable laser (p. 9-2).
- Switch both sides off before connecting or disconnecting the cable (p. 9-3).
- Characters beyond the 512-byte receive buffer are ignored (blanks not counted).

## AQ6317 vs AQ6317B
This list is from the AQ6317B manual. The older AQ6317 may lack some codes
(e.g. frequency-resolution, some analysis). If `*IDN?` times out or a code returns
CMDERR, mark that function unsupported for that model — do not guess alternatives.
The driver does this for its optional queries: 3 s timeout, then the CMDERR bit decides. Without CMDERR it
checks that `CTRWL?` still answers and asks once more, so one missed reply never disables a function.

## Soft-key menus (manual chapter 5, section 5.1)
For each key group in SPEC 3.2: the soft keys in the analyzer's order (from the menu
figures), and the code each sends. "MORE n/m" pages through the menu; "—" = no GPIB code
(PC-side navigation or display only). Keys marked *(not Phase 1)* are shown disabled.

### [SWEEP] (5.1.1, p. 5-3…5-5)
| # | Soft key | Code |
|---|---|---|
| 1 | AUTO | `AUTO` |
| 2 | REPEAT | `RPT` |
| 3 | SINGLE | `SGL` |
| 4 | STOP | `STP` |
| 5 | SEGMENT MEASURE | `SMEAS` |
| 6 | SEG POINT **** | `SEGP****` (1–20001) |
| 7 | SWEEP MKR L1-L2 (toggle) | `SWPM1` / `SWPM0` |
| 8 | SWP INTVL ***** sec | `SWPI*****` (0 = MINIMUM, 1–99999) |

### [CENTER] (5.1.2, p. 5-6…5-9; wavelength mode)
| # | Soft key | Code |
|---|---|---|
| 1/2-1 | CENTER ****.** nm | `CTRWL****.**` |
| 1/2-2 | START WL ****.** nm | `STAWL****.**` |
| 1/2-3 | STOP WL ****.** nm | `STPWL****.**` |
| 1/2-4 | PEAK→CENTER | `CTR=P` |
| 1/2-5 | AUTO CENTER (toggle) | `ATCTR1` / `ATCTR0` |
| 1/2-6 | CENTER 1 (1310.00 nm) | — preset; PC sends `CTRWL1310.00` |
| 1/2-7 | CENTER 2 (1550.00 nm) | — preset; PC sends `CTRWL1550.00` |
| 1/2-8 | MORE 1/2 | — |
| 2/2-1…4 | CENTER 3 (850.00), CENTER 4 (980.00), CENTER 5 (1152.27), CENTER 6 (1523.07) | — preset; PC sends `CTRWL` + value (5-7 notes CENTER 5/6 may be 1152.59 / 1523.49) |
| 2/2-8 | MORE 2/2 | — |

(Frequency mode, 5.1.3: the same keys with `CTRF`, `STAF`, `STPF` — not Phase 1.)

### [SPAN] (5.1.4, p. 5-13…5-15; wavelength mode)
| # | Soft key | Code |
|---|---|---|
| 1 | SPAN ****.* nm | `SPAN****.*` |
| 2 | START WL ****.** nm | `STAWL****.**` |
| 3 | STOP WL ****.** nm | `STPWL****.**` |
| 4 | Δλ→SPAN | `SPN=W` |
| 5 | 0 nm SWEEP TIME **s | `ZSWPT**` |
| 6 | HORZN SCL nm THz *(not Phase 1)* | `XUNT0` / `XUNT1` |

### [LEVEL] (5.1.6, p. 5-19…5-25)
| # | Soft key | Code |
|---|---|---|
| 1/2-1 | REF LEVEL | `REFL***.*` (LOG) or `REFLP/N/U/M*.**` (LIN) |
| 1/2-2 | LOG SCALE **.* dB/D | `LSCL**.*` |
| 1/2-3 | LIN SCALE | `LSCLLIN` |
| 1/2-4 | BASE LVL **.* mW | `BASL***.*` |
| 1/2-5 | PEAK→REF LEVEL | `REF=P` |
| 1/2-6 | AUTO REF LEVEL (toggle) | `ATREF1` / `ATREF0` |
| 1/2-7 | dBm dBm/nm (toggle) | `LSUNT0` / `LSUNT1` |
| 1/2-8 | MORE 1/2 | — |
| 2/2-1…7 | SUB LOG, SUB LIN, SUB SCALE dB/km, SUB SCALE %/D, OFST LVL, LENGTH, AUTO SUB SCALE *(not Phase 1)* | `SLOG`, `SLIN`, `SKM`, `SPS`, `LOFST`/`LOFSKM`, `LNGT`, `ATSCL` |
| 2/2-8 | MORE 2/2 | — |
| unit menu | pW / nW / µW / mW (appears when REF LEVEL is typed in LIN scale) | selects `REFLP` / `REFLN` / `REFLU` / `REFLM` |

### [SETUP] (5.1.7, p. 5-26…5-30)
| # | Soft key | Code |
|---|---|---|
| 1/2-1 | RESOLN *.** nm | `RESLN*.**` |
| 1/2-2 | SENS (NORM RANG HOLD / NORM RANG AUTO / MID / HIGH1 / HIGH2 / HIGH3) | `SNHD` / `SNAT` / `SMID` / `SHI1` / `SHI2` / `SHI3` |
| 1/2-3 | AVERAGE TIMES **** | `AVG****` |
| 1/2-4 | SAMPLING AUTO | `SMPL0` |
| 1/2-5 | SAMPLING PT **** | `SMPL****` (11–20001) |
| 1/2-6 | CW LIGHT MEASURE | `CLMES` |
| 1/2-7 | PLS LIGHT MEASURE (opens pulse sub-menu) | `PLMES` |
| 1/2-8 | MORE 1/2 | — |
| 2/2-1 | RESOLN CORRECT (toggle) | `RESCOR1` / `RESCOR0` |
| 2/2-2 | TLS SYNC SWEEP *(not used: no tunable laser)* | `TLSSYNC1` / `TLSSYNC0` |
| 2/2-3 | MEAS WL AIR VAC (toggle) | `MESWL0` / `MESWL1` |
| 2/2-8 | MORE 2/2 | — |
| pulse menu | LPF MODE / PEAK HOLD **** ms / EXT TRG MODE / RETURN | `LPF` / `PKHLD****` / `EXTRG` / — |

### [MARKER] (5.1.8, p. 5-31…5-37)
| # | Soft key | Code |
|---|---|---|
| 1/3-1 | MARKER (moving marker; value typed/knob) | `WMKR****.***` |
| 1/3-2 | MARKER→CENTER | `CTR=M` |
| 1/3-3 | MARKER→REF LEVEL | `REF=M` |
| 1/3-4 | SET MARKER 1&2 | `MKR1` / `MKR2` |
| 1/3-5 | SET MKR (number dialog: SET / CLEAR / CANCEL) | `MKR***` (1–200) |
| 1/3-6 | CLR MKR (number dialog) | `MCLR***` (1–200) |
| 1/3-7 | ALL MKR CLEAR | `MKCL` |
| 1/3-8 | MORE 1/3 | — |
| 2/3-1 | LINE MARKER 1 | `L1MK****.***` |
| 2/3-2 | LINE MARKER 2 | `L2MK****.***` |
| 2/3-3 | LINE MARKER 3 | `L3DBM****.**` (LOG) / `L3LN*.***E±**` (LIN) |
| 2/3-4 | LINE MARKER 4 | `L4DBM****.**` (LOG) / `L4LN*.***E±**` (LIN) |
| 2/3-5 | MKR L1-L2→SPAN | `SP=LM` |
| 2/3-6 | SEARCH L1-L2 (toggle) | `SRLMK1` / `SRLMK0` |
| 2/3-7 | LINE MKR CLEAR | `LMKCL` |
| 2/3-8 | MORE 2/3 | — |
| 3/3-1 | MULTI-MKR DISPLAY (toggle) | `MLTMKR1` / `MLTMKR0` |
| 3/3-2 | OFFSET SPACING (toggle) | `MKROS0` / `MKROS1` |
| 3/3-3 | LVL DIGIT * | `FIG0` / `FIG1` / `FIG2` |
| 3/3-4 | MKR LIST PRINT *(not Phase 1: printer)* | `MKRPRT` |
| 3/3-5 | MKR AUTO UPDATE (toggle) | `MKRUP1` / `MKRUP0` |
| 3/3-6 | MKR UNIT nm THz *(not Phase 1)* | `MKUNT0` / `MKUNT1` |
| 3/3-8 | MORE 3/3 | — |

### [PEAK SEARCH] (5.1.9, p. 5-38…5-41)
| # | Soft key | Code |
|---|---|---|
| 1/2-1 | PEAK SEARCH | `PKSR` |
| 1/2-2 | BOTTOM SEARCH | `BTSR` |
| 1/2-3 | NEXT SEARCH | `NSR` |
| 1/2-4 | NEXT SRCH RIGHT | `NSRR` |
| 1/2-5 | NEXT SRCH LEFT | `MSRL` (as printed; test first) |
| 1/2-6 | SET MARKER 1&2 | `MKR1` / `MKR2` |
| 1/2-7 | SET MKR (number dialog) | `MKR***` |
| 1/2-8 | MORE 1/2 | — |
| 2/2-1 | CLR MKR (number dialog) | `MCLR***` |
| 2/2-2 | ALL MKR CLEAR | `MKCL` |
| 2/2-3 | AUTO SEARCH (toggle) | `ATSR1` / `ATSR0` |
| 2/2-7 | MODE DIFF **.** dB | `MODIF**.**` |
| 2/2-8 | MORE 2/2 | — |

### [ANALYSIS] (5.1.10, p. 5-42…5-72)
| # | Soft key | Code |
|---|---|---|
| 1 | SPEC WD ****** (ENVELOPE / THRESH / RMS / PEAK RMS / NOTCH, chosen by knob) | `SW0`…`SW4`, or `SWENV**.**` / `SWTHR**.**` / `SWRMS**.**` / `SWPRM**.**` with the threshold |
| 2 | ANALYSIS1 ****** (SMSR / POWER / FP-LD / DFB-LD / LED / PMD) | `SMSR1`/`SMSR2` (VERIFY) / `PWR` / `FPAN` / `DFBAN` / `LEDAN` / `PMD` *(PMD not Phase 1)* |
| 3 | ANALYSIS2 ****** (EDFA NF / WDM / WDM-NF / FIL-PK / FIL-BTM) *(not Phase 1)* | `EDNF` / `WDMAN` / `WNFAN` / `FILPKAN` / `FILBTMAN` |
| 4 | SPEC THR **.* dB | — no own code: the threshold of the selected method, i.e. `SWENV**.**`, `SWTHR**.**`, `SWRMS**.**`, `SWPRM**.**`, or `NCHTH**.*` for notch |
| 5 | PARAMETER (*****) — opens the parameter menu of the selected method | — (see below) |
| 6 | AUTO ANALYSIS (toggle) | `ATANA1` / `ATANA0` |
| 7 | ALL MKR CLEAR | `MKCL` |
| 8 | SWITCH DISPLAY *(WDM only, not Phase 1)* | — no code |

Parameter menus (each ends with RETURN, which is navigation only):
| Method | Soft keys → codes |
|---|---|
| ENVELOPE | ENV TH1 → `ENVT1**.**`, ENV TH2 → `ENVT2**.**`, ENV K → `ENVK**.**` |
| THRESH | THRESH TH → `THRTH**.**`, THRESH K → `THRK**.**`, MODE FIT → `MODFT*` |
| RMS | RMS TH → `RMSTH**.*`, RMS K → `RMSK**.**` |
| PEAK RMS | PK RMS TH → `PRMTH**.*`, PK RMS K → `PRMK**.**` |
| NOTCH | NOTCH TH → `NCHTH**.*`, PEAK/BOTTOM → `NCHMOD0` / `NCHMOD1` |
| SMSR | SMSR MODE → `SMSR1` / `SMSR2`, SMSR MASK → `SSMSK**.**` |
| POWER | PWR OFSET → `POFS**.**` |
| FP-LD / DFB-LD / LED | PARAMETER window → `FPLD`/`DFBLD`/`LED` parameter codes (p. 9-22) *(not Phase 1)* |

### [TRACE] (5.1.11, p. 5-73…5-84) — the menu depends on the active trace
| # | Soft key | Code |
|---|---|---|
| A-1 | WRITE A | `WRTA` |
| A-2 | FIX A | `FIXA` |
| A-3 | MAX HOLD A | `MAXA` |
| A-4 | ROLL AVG A *** | `RAVA***` (2–100) |
| A-5 | DISPLAY A / BLANK A (toggle) | `DSPA` / `BLKA` |
| A-6 | ACTIVE TRACE ABC | `ACTV0` / `ACTV1` / `ACTV2` |
| A-7 | TRACE LIST | — no code (on-screen list) |
| A-8 | MORE 1/2 | — |
| B-1…8 | WRITE B, FIX B, MIN HOLD B, ROLL AVG B ***, DISPLAY B/BLANK B, ACTIVE TRACE, TRACE LIST, MORE | `WRTB`, `FIXB`, `MINB`, `RAVB***`, `DSPB`/`BLKB`, `ACTV*`, —, — |
| C-1…8 | WRITE C, FIX C, CALCULATE C, EFFECT C, DISPLAY C/BLANK C, ACTIVE TRACE, TRACE LIST, MORE | `WRTC`, `FIXC`, (sub-menu), (sub-menu), `DSPC`/`BLKC`, `ACTV*`, —, — |
| CALCULATE C | A−B→C, B−A→C, A−B(LIN)→C, B−A(LIN)→C, A+B(LIN)→C | `A-BC`, `B-AC`, `A-BCL`, `B-ACL`, `A+BCL` |
| EFFECT C | NORMALIZE C, CURVE FIT C **dB, CURVE FIT PK C **dB | `NORMC`, `CVFTC**`, `CVPKC**` (0–99) |
| 2/2 | TRACE A→B, A→C, B→A, B→C, C→A, C→B, RETURN | `B=A`, `C=A`, `A=B`, `C=B`, `A=C`, `B=C`, — |

### [DISPLAY] (5.1.12, p. 5-85…5-93)
| # | Soft key | Code |
|---|---|---|
| 1 | NORMAL DISPLAY | `NORMD` |
| 2 | SPLIT DISPLAY (opens split menu) | `SPLIT` |
| 3 | 3D DISPLAY *(not Phase 1)* | `3D` |
| 4 | LABEL (opens label editor) | `LBL'text'` |
| 5 | NOISE MSK **** dBm | `NMSK****` (0 to −100, −999 = OFF) |
| 6 | MASK LINE VERT HRZN (toggle) | `MSKL0` / `MSKL1` |
| 7 | GRAPH CLEAR | `CLR` |
| split menu | TRACE A UP LOW, TRACE B UP LOW, TRACE C UP LOW, UPPER HOLD, LOWER HOLD, RETURN | `ULTRA*`, `ULTRB*`, `ULTRC*`, `UHLD*`, `LHLD*`, — |
| label editor | →, ←, INSERT, DELETE, ALL CLEAR, ENTER, DONE, CANCEL | editing keys: — (the PC edits the text and sends one `LBL'text'`); ALL CLEAR → `LBLCL` |

### [MEMORY] (5.1.13, p. 5-94…5-99)
| # | Soft key | Code |
|---|---|---|
| 1 | SAVE (opens save menu) | — |
| 2 | RECALL (opens recall menu) | — |
| 3 | MEMORY LIST (opens the list menu) | — no code (on-screen list) |
| save menu | SAVE A→MEM, SAVE B→MEM, SAVE C→MEM, LBL LIST CONDTN, ENTER, CANCEL, RETURN | `SAVEA**`, `SAVEB**`, `SAVEC**` (0–31), — (list view), —, —, — |
| recall menu | RECALL MEM→A, RECALL MEM→B, RECALL MEM→C, LBL LIST CONDTN, ENTER, CANCEL, RETURN (p. 5-98) | `RCLA**`, `RCLB**`, `RCLC**` (0–31), — (list view), —, —, — |
| list menu | LBL LIST CONDTN, RETURN (p. 5-99) | — (list view), — |

### [LOCAL] (9.2.4, p. 9-4)
| Key | Code |
|---|---|
| LOCAL | — no program code; GPIB GTL interface message (see "Remote / local") |

## Front-panel functions in SPEC 3.2 with no GPIB program code
1. **CENTER 1–6 preset keys** ([CENTER]): no code. The PC sends `CTRWL` with the preset value.
2. **SPEC THR** ([ANALYSIS]): no code of its own. Use the threshold argument of
   `SWENV`/`SWTHR`/`SWRMS`/`SWPRM`, or `NCHTH` for notch.
3. **Notch width** ([ANALYSIS]): Table 9-2 prints "None" on the notch *measure* row. The
   only code is `SW4` ("measures the spectrum width … NOTCH *: 4"), and `ANA?` has a notch
   format (`SWNC`). So it is covered by `SW4`, but this is the weakest mapping in the list;
   check it on hardware.
4. **SMSR execution** ([ANALYSIS]): no separate execute code; `SMSR1`/`SMSR2` may or may not
   run it (VERIFY above).
5. **TRACE LIST**, **MEMORY LIST**, **LBL LIST CONDTN**, **SWITCH DISPLAY**: on-screen
   lists of the analyzer, no code. The PC shows its own lists.
6. **Label editing keys** (→ ← INSERT DELETE ENTER DONE CANCEL): no codes; the PC edits
   the text and sends `LBL'text'` once.
7. **Fixed-marker number dialog** (SET / CLEAR / CANCEL in MARKER and PEAK SEARCH),
   **MORE**, **RETURN**, **ENTER/CANCEL** in MEMORY: navigation only.
8. **LOCAL**: not a program code; it is the GPIB GTL message.
9. **SWEEP "sampling count"** in SPEC 3.2: on the analyzer's [SWEEP] menu this is
   **SEG POINT** (`SEGP`, used only by SEGMENT MEASURE). The measurement sampling points
   (`SMPL`) are on the [SETUP] menu. SPEC lists both, so both are mapped above.
