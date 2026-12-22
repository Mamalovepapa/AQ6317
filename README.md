# AQ6317 program — Claude Code starter kit

This folder is the starting point for building the AQ6317 / AQ6317B PC control program
with Claude Code. It holds the requirements, the verified command list and the build plan,
so Claude Code works from facts instead of guesses.

## How to use it
1. Follow `docs/PLAN.md` Step 0 (install Python, Git, Claude Code).
2. Copy this whole folder to `C:\Projects\aq6317` (or any folder).
3. Open PowerShell in that folder, run `git init`, then `claude`.
4. Do the plan one step per session, using the prompt given for each step.

Claude Code reads `CLAUDE.md` automatically when it starts in this folder,
so the project rules apply to every session.

## What is inside
| File | Purpose |
|---|---|
| CLAUDE.md | Project rules Claude Code follows every session |
| docs/SPEC.md | What the program must do, and acceptance criteria |
| docs/GPIB_COMMANDS.md | Command list, data format, sweep-end method (single source of truth) |
| docs/ARCHITECTURE.md | Modules, threading, simulator |
| docs/UI_STYLE.md | Colours, fonts, layout |
| docs/PLAN.md | Day-by-day steps with ready-to-paste prompts |
| docs/TEST_CHECKLIST.md | Demo and real-instrument tests |
| docs/OPEN_QUESTIONS.md | Items still waiting on Brian, and defaults |
| reference/AQ631xOPT_V2_notes.md | What the old O/E Land program used |
| requirements.txt | Python packages |

## Run (development)
```
python -m pip install -r requirements.txt
python -m aq6317.app --demo                                   # start in demo mode
python -m aq6317.app --demo --screenshot shot.png             # save a screenshot and exit
                                                              # (add --maximized or --front-panel)
python -m pytest                                              # tests
```
## Build the .exe (Windows)
Needs 64-bit Python 3.12 on Windows (python.org; tick "Add python.exe to PATH"). In a terminal in
this folder:
```
py -3.12 -m venv .venv                  # a separate Python for this project
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pytest                        # all tests must pass first
pyinstaller aq6317.spec                 # makes dist\AQ6317\AQ6317.exe (one folder)
dist\AQ6317\AQ6317.exe --demo
```
Send the whole `dist\AQ6317` folder (zipped). The user guide is `docs/USER_GUIDE.md`.

The AQ6317B manual is not stored in git: download it into `reference/AQ6317B_manual.pdf`
from the link at the top of `docs/GPIB_COMMANDS.md`.

## Key dates
Demo version: 2027-01-11. Final: about 5 working days after the analyzer and adapter arrive.
