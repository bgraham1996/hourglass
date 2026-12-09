---
FileType: 🚥 Dev Item
Type: Feature
Status: Done
Priority: 🟡
Bucket: core
Cycle: "1"
DependsOn: "[[TUI - live timer view]]"
StartDate: 2026-12-09
EndDate: 2026-12-09
tags: [core, cli, tui, db]
---
# Summary
Short and long break timers following the pomodoro cycle, so hourglass covers the whole focus → break loop and not only the focus part.

# Outcome (2026-12-09)
- **Model:** `TimerKind` (`focus` · `short_break` · `long_break`, with `is_break`) on `Timer.kind`, defaulting to focus.
- **Schema:** migration `002_timer_kind.sql` adds `timers.kind` (NOT NULL, default `focus`, CHECK-constrained), so existing rows become focus timers.
- **Rules (`TimerService`):**
  - `start_break(kind=None, minutes=None)` picks the break kind with `next_break_kind()`: a long break (15 min) once `pomodoros_since_long_break()` reaches `LONG_BREAK_EVERY` = 4, and a short break (5 min) otherwise. The count is per local day and resets at each long break.
  - `start_break` stops an active focus timer first, so that timer counts toward the cycle. `start()` ends an active break. Every other "already active" case is still an error.
- **CLI:** `hourglass break [--short | --long] [-m MIN]` reports the timer it stopped as well as the one it started. `log` totals add `· focus X · breaks Y` when the day has breaks.
- **TUI:**
  - `b` takes a break, shown with a green countdown.
  - `n` is allowed during a break, and starting the new timer ends the break.
  - The alerts differ by kind: a focus timer's says to press `b`, and a break's says *Break's over*.
  - The Today header adds the break total.
- **Tests:** `ops/tests/test_breaks.py` (20 tests).

# Decisions
- **Kind is stored rather than inferred** from the name or plan length, so "since the last long break" is reliable and custom-length breaks still count as breaks.
- **Finished focus timers count toward the cycle** whether or not they reached their plan. That keeps the rule simple, and open-ended focus timers can't overrun anyway.
- **Durations are configurable** in the config file. The constants in `app/service.py` are now only the built-in defaults (from `Settings()`).

# Follow-up ideas
- ~~Make the break lengths and the cycle configurable~~ — done 2026-12-09: `app/config.py` reads `[timers]` from `~/.config/hourglass/config.toml` (`HOURGLASS_CONFIG` overrides the path) into a frozen `Settings`, which is passed to `TimerService(repo, settings)`. `focus_minutes` is configurable too, and `hourglass config` shows the settings in effect.
- Auto-start the next break or focus timer when the plan is up (an opt-in "flow" mode).
- ~~Show the cycle position in the TUI~~ — done 2026-12-09: `cycle_text()` line under the status (`●●◐○  pomodoro 3 of 4`). The counting moved to a pure `pomodoros_since_long_break(timers)` in `app/service.py`, so the TUI reuses its already-loaded today list.
