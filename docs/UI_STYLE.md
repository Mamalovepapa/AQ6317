# UI style (same family as the O/E Land tunable laser UI, Rev B, sent 2026-12-07)

## Colours
| Token | Hex | Use |
|---|---|---|
| header-top | #0F2742 | title bar gradient start |
| header-bottom | #16365A | title bar gradient end |
| background | #F2F5F9 | window background |
| panel | #FFFFFF | key panels, cards |
| accent | #1F6FD1 | selected key, focus, primary buttons |
| ok | #1E9E5A | connected, sweep done |
| warn | #F2A93B | sweeping, warnings |
| error | #D23A3A | errors, emergency/stop |
| text | #1B2430 | main text |
| text-muted | #5B6775 | labels |

## Display screen
- Screen background: very dark (#0B1420) like an instrument screen, grid #2A3A4D.
- Trace A #F2C94C (yellow), trace B #56CCF2 (cyan), trace C #EB5757 (red-pink).
- Markers white; line markers dashed #9AA7B6.
- Text on screen: monospace, 11–12 px.

## Fonts
Segoe UI 10 pt for UI, 9 pt for labels; Consolas for numbers on the screen and log.

## Layout
- Left: display (about 65% width). Under it: data line (marker readout, analysis results).
- Right of display: soft-key column (8 soft keys, like the analyzer).
- Far right: key groups in the order of the real front panel; SWEEP keys at the bottom right
  (AUTO, REPEAT, SINGLE, STOP — STOP in error colour).
- Top: toolbar (Connect, Demo/GPIB, Save CSV, Save PNG, Report, Local).
- Bottom: status bar (connection, model, address, sweep state, last error).
- Keys: rounded 6 px, 1 px border #C9D3DE, hover tint, selected = accent fill + white text.

## Before building the full UI
Send a screenshot of the layout (PLAN step 2) to the team for approval.
