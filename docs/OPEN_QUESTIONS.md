# Open questions (asked in the work plan; Brian has not answered yet)

| # | Question | Default used until answered |
|---|---|---|
| 1 | Which GPIB-USB adapter will be sent? | Support any VISA adapter; test notes assume NI GPIB-USB-HS |
| 2 | Which model is coming: AQ6317 or AQ6317B? | Build for AQ6317B; detect with *IDN?; manual model choice |
| 3 | FBG report page: should the program make the full page (with O/E Land's logo), or only values and graph for their own template? | Full one-page PDF with the fields of the sample report, company name as text, no logo |
| 4 | Are FLOPPY / PROGRAM / ADVANCE / printer functions needed? | Not in Phase 1, keys shown disabled |
| 5 | Light or dark window theme? | Light (Rev B), dark instrument screen |
| 6 | Loss: is the "highest transmission point" the highest level on the whole screen, or the level beside the dip? | Highest level on the whole trace |
| 7 | Bandwidth of a weak grating (for example 50 %): 3 dB below the top, or half of the maximum reflectivity? The same for strong gratings only | 3 dB below the top (NOTCH) |
| 8 | Sample trace 2 is a peak, not a dip. Is reflection used for the side lobe suppression? | Side lobe suppression is typed in |

Decided:
- FBG gratings: loss and reflectivity measured in transmission; loss = highest transmission minus bottom of the notch;
  center = middle of the 3 dB width; sample report and two trace files received — Maria 2026-12-22.
- REF level position: match the analyzer, 2 divisions below the top in LOG scale — Maria 2026-12-16.
- Python + PyVISA + PySide6 (not Yokogawa LabVIEW library) — plan approved 2026-12-11.
- Claude Code (Claude Pro, one month, reimbursed) — approved 2026-12-11.
- AQ6317 program before the OptoSigma stage program — Brian 2026-12-10.
