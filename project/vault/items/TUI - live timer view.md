---
FileType: 🚥 Dev Item
Type: Feature
Status: Done
Priority: 🟡
Bucket: ui
Cycle: "1"
DependsOn: "[[CLI - timer commands]]"
StartDate: 2026-12-08
EndDate: 2026-12-08
tags: [tui]
---
# Summary
A live, keyboard-driven view of the active timer (countdown, pause/resume/stop keys, end-of-pomodoro alert) — the "TUI" half of hourglass.

# Outcome (first pass, 2026-12-08)
- **Framework: Textual** (8.2.x) — added as the one runtime dependency; imported lazily so plain CLI commands don't load it.
- `app/tui.py` — `HourglassApp` over `TimerService`: big `Digits` countdown (remaining rounded up · `+overrun` in red · elapsed when open-ended), status line, progress bar, `NewTimerScreen` modal. Redraws every 0.25 s from memory, re-reads the DB every 2 s.
- `uv run -m app tui`. Usage doc: [[docs/tui|TUI]]. Tests: `ops/tests/test_tui.py` (headless pilot + fake clock).

# Development Plan
- [x] **Decide the framework:** Textual (rich widgets; new dep, used in `alexandria`) · `rich.Live` + simple key reading (`ux` extra already declares `rich`) · stdlib `curses` (zero deps, more manual)
- [x] `tui` subcommand (or `uv run -m app` with no args) built on `TimerService`
- [x] Ticking countdown from `Timer.remaining`; overrun state
- [x] Keys: p pause/resume, s stop, n new, q quit (timer keeps running in the DB)
- [x] Notify when the plan completes — terminal bell + in-app toast
- [x] Desktop (macOS) notification, so the alert is seen when the terminal isn't focused — `src/libs/ux/notify.py` (`desktop_notify`: osascript on macOS, notify-send on Linux, args passed via `on run argv` so timer names can't inject AppleScript; fire-and-forget `Popen`); `tui --no-notify` disables
- [x] Refresh from the DB so CLI changes made in another shell show up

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

# Follow-up ideas
- ~~Today's log / total under the countdown~~ — done 2026-12-08: `today_text` panel (6 most recent + total, `l` toggles), `TimerService.today()` / `day_bounds()`, shared `log_line()` with the CLI
- ~~Launch the TUI when run with no command~~ — done 2026-12-09: bare `hourglass` opens it on a TTY, prints help otherwise
- ~~Break timers (short/long) after a pomodoro~~ — done 2026-12-09: [[Break timers]]
