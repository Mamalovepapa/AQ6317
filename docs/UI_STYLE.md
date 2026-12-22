# UI style

Style reference since step 2b (client request, Dec 2026): the look and layout of Yokogawa's
**AQ6370D Viewer** PC program. We copy the layout only:
- The analyzer is still the AQ6317B. No AQ6370 commands, menus or functions.
- No Yokogawa images, icons, logos or help text. Everything is drawn with Qt.
- The reference screenshots stay on the PC (`reference/aq6370_ui_reference/`, git-ignored).

Menus, dialogs and the FBG Report tab keep the light theme of the O/E Land tunable laser UI
(Rev B). The optional front panel uses the analyzer page colours (since step 2c).

## Colours: light theme
| Token | Hex | Use |
|---|---|---|
| background | #F2F5F9 | window background |
| panel | #FFFFFF | key panels, cards |
| accent | #1F6FD1 | selected key, focus, primary buttons |
| ok | #1E9E5A | connected, sweep done |
| warn | #F2A93B | sweeping, warnings |
| error | #D23A3A | errors, emergency/stop |
| text | #1B2430 | main text |
| text-muted | #5B6775 | labels |

## Colours: analyzer page
| Token | Hex | Use |
|---|---|---|
| frame | #33386B | blue frame around screen, soft keys and function keys; front panel background |
| key | #5C62C4 | soft keys, function keys, RPT/SGL/STP, front panel keys and knob |
| key-active | #0B0D38 | latched key (STOP when stopped, selected function key) |
| state-on | #FF9A1F | highlighted state of a toggle key ("OFF ON") |
| value | #FFE94A | values on keys and on the screen |

## Display screen
- Black (#000000), white 1 px borders, grid #5A5A5A dashed.
- Trace A #FFFF00 (yellow), trace B #FF4FD8 (magenta), trace C #00E676 (green).
  The active trace is highlighted in the trace status box.
- Settings and axis values: black text in white boxes.
- Markers white; line markers dashed #B9BEE8.
- A trace loaded from a CSV file: #4FC3F7 (cyan), "FILE: name" at the top right of the upper graph.
- Text: Consolas, 9-20 px, scales with the window.

## Fonts
Segoe UI 10 pt for UI, 9 pt for labels; Consolas for the screen, keys and log.

## Layout
- Window: starts at about half the screen (not below 800 x 670 if the screen allows),
  minimum 640 x 520, resizable to full screen. Last size and position are remembered.
- Menu bar: File | Connect | Disconnect | Setting | View | Help. Unfinished items are greyed.
- Tabs: Analyzer, FBG Report.
- Screen, top to bottom: title + date/time; marker data (left) and trace status A/B/C (right);
  `<MEAS CONDITION>` START STOP CENTER SPAN; settings bar dB/D RES SENS AVG SMPL;
  graph 10 x 8 with level labels on the left; start / center / nm/D / stop;
  pointer readout (left) and RPT SGL STP (right).
- REF level, like the analyzer (manual p. 5-21; client decision 2026-12-16): 2 divisions below
  the top line in LOG scale, on the top line in linear scale. One constant sets the LOG position:
  `REF_DIVISIONS_FROM_TOP` in `aq6317/model/state.py`.
- Right of the screen, fixed width: 8 soft keys, menu name, MORE x/y.
  Key shapes: pointed left edge = takes a value; corner mark = opens a sub-level.
- Under the screen: compact function-key row (reflows when narrow). The same keys open with a
  right-click on the screen. Out-of-scope keys are greyed.
- View > Show front panel: the full front panel in a dock on the right (off by default), in the
  blue key style. Value box: yellow text on black. Keys outside Phase 1 are greyed. The keypad and
  knob do not set values in this version (a soft key opens the value window).
- View > Show log: log dock at the bottom (off by default).
- Status bar: dot + "Status: CONNECTED / DISCONNECTED" | DEMO or GPIB0::address | last message.

## Approval
Send the step 2b screenshots (`docs/screenshots/step2b_*.png`) to the team for approval.
