---
FileType: 🚥 Dev Item
Type: Feature
Status: Backlog
Priority: 🟡
Bucket: ui
Cycle: "1"
DependsOn: "[[CLI - timer commands]]"
StartDate: 
EndDate: 
tags: [tui]
---
# Summary
A live, keyboard-driven view of the active timer (countdown, pause/resume/stop keys, end-of-pomodoro alert) — the "TUI" half of hourglass. Not started: needs a framework decision.

# Development Plan
- [ ] **Decide the framework:** Textual (rich widgets; new dep, used in `alexandria`) · `rich.Live` + simple key reading (`ux` extra already declares `rich`) · stdlib `curses` (zero deps, more manual)
- [ ] `tui` subcommand (or `uv run -m app` with no args) built on `TimerService`
- [ ] Ticking countdown from `Timer.remaining`; overrun state
- [ ] Keys: p pause/resume, s stop, n new, q quit (timer keeps running in the DB)
- [ ] Notify when the plan completes (terminal bell / macOS notification)
- [ ] Refresh from the DB so CLI changes made in another shell show up

# Dependencies
##### Depends on
- [[CLI - timer commands]]
##### Requires
- Framework choice (see plan)

# Links
##### Relevant Docs
- [[docs/cli|CLI]]
##### Prerequisite for
-
