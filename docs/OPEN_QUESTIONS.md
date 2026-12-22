# Open questions (asked in the work plan; Brian has not answered yet)

| # | Question | Default used until answered |
|---|---|---|
| 1 | Which GPIB-USB adapter will be sent? | Support any VISA adapter; test notes assume NI GPIB-USB-HS |
| 2 | Which model is coming: AQ6317 or AQ6317B? | Build for AQ6317B; detect with *IDN?; manual model choice |
| 3 | FBG test report: same fields as AQ631xOPT V2? | Same fields (SPEC 3.4) |
| 4 | Are FLOPPY / PROGRAM / ADVANCE / printer functions needed? | Not in Phase 1, keys shown disabled |
| 5 | Light or dark window theme? | Light (Rev B), dark instrument screen |
| 6 | FBG report: how did AQ631xOPT V2 get reflectivity (%) and loss (dB)? Are the gratings measured in reflection or in transmission? | Typed in by the user; center and FWHM from THRESH 3 dB on a reflection peak |

Decided:
- REF level position: match the analyzer, 2 divisions below the top in LOG scale — Maria 2026-12-16.
- Python + PyVISA + PySide6 (not Yokogawa LabVIEW library) — plan approved 2026-12-11.
- Claude Code (Claude Pro, one month, reimbursed) — approved 2026-12-11.
- AQ6317 program before the OptoSigma stage program — Brian 2026-12-10.
