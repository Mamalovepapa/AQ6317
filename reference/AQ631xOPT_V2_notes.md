# What O/E Land's old program AQ631xOPT V2 does (from Brian's Drive folder, 2026-12-10)

File: `AQ631xOPT V2.exe`, LabVIEW 8.2 (2008), company field "o-eland".
Contents were read from the compressed LabVIEW resources (strings only; the program was not run).

## GPIB strings found in the program
- Header control: `HD0`, `HD1`
- Trace data: `LDATA`, `LDATB`, `LDATC`, `WDATA`, `WDATB`, `WDATC`
- Queries: `REFL?`, `RESLN?`, `LSCL?`, `MKR1?`, `MKR2?`, `L1MK?`, `L2MK?`, `L3MK?`, `L4MK?`,
  `DSPA?`, `DSPB?`, `DSPC?`, `DATE?`, `TIME?`
- Helper VI name: `GBIPIO.vi` (GPIB I/O)

## User-facing features
- Reads traces A, B, C and markers from the analyzer.
- "products test reports": Maker, Grating Length (mm), Fiber Length (m),
  Center Wavelength, Bandwidth (FWHM), Reflectivity (%), Loss (dB).
- Saves the report as .TXT and the graph as BMP / PNG / JPEG.
- Help text: the GPIB address of the remote OSA is set on the analyzer under System -> My ADRS.

## Other files in the folder (not used)
- `AQ631xOPT.exe` — older copy of the same program.
- `6317_TraceWrite.exe`, `6370.exe` — newer LabVIEW builds, contents locked; run once on Windows if needed.
- `AQ6375Viewer.lnk` — shortcut only.
- NI-488.2 v2.5.2 and LabVIEW Runtime 8.2.1 installers — Windows XP era, incomplete. Use current drivers.
