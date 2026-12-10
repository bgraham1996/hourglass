---
FileType: 🚥 Dev Item
Type: Enhancement
Status: Done
Priority: 🔴
Bucket: core
Cycle: "2"
DependsOn: 
StartDate: 2026-12-10
EndDate: 2026-12-10
tags: [core, config, cli, tui]
---
# Summary
Make plain timers the default, and the pomodoro cycle (25-minute focus, short and long breaks, the cycle line) an **opt-in mode**. hourglass is a time tracker first, and pomodoro is one way to use it.

# Outcome (2026-12-10)
- **Config:**
  - `[mode] pomodoro` (bool, default `false`) in `Settings`, `SECTIONS` and `to_toml()`. Anything but `true`/`false` is an error.
  - `focus_minutes` now defaults to **None (unset)**, and `Settings.default_focus_minutes` turns that into open-ended (free mode) or `POMODORO_FOCUS_MINUTES` = 25 (pomodoro mode). A value you set yourself applies in both modes. This settles the open question as proposed.
  - `hourglass config` prints an unset `focus_minutes` commented out. That way `hourglass config > config.toml` doesn't quietly switch on 25-minute timers.
- **Free mode** (`TimerService`):
  - `start` uses `default_focus_minutes`.
  - `start_break()` starts an untimed `break` (stored as `short_break`) and pauses every running timer with `paused_by` set to the break. Ending the break resumes them. `-m` times it, and `--short`/`--long` use those names and lengths.
  - Nothing is stopped by a break.
- **Pomodoro mode:** unchanged behaviour (it stops the pomodoro, picks short or long, and pauses the rest).
- **TUI:**
  - The cycle panel shows only in pomodoro mode.
  - The new-timer dialog is prefilled with `default_focus_minutes` (0 = open-ended in free mode).
  - The `b` toast copes with untimed breaks (`Break — untimed`).
- **CLI:** help texts describe both modes.
- **Tests:** `ops/tests/test_free_mode.py` (22). The pomodoro suites (`test_breaks.py`, the break tests in `test_parallel.py`, and the service in `test_config.py`) now opt in with `Settings(pomodoro=True)` or a `[mode]` config file. Two tests were reworded for the new default. The suite is 295.
- **Ben's config** has no `[mode]`, so it is now free mode. Add `[mode] pomodoro = true` to get the old behaviour back.

# Development Plan
- [ ] **Config:** add `[mode] pomodoro = false` (the default) to `Settings`, `SECTIONS` and `to_toml()`. Strict validation, as with the other settings.
- [ ] **Free mode** (the default):
  - [ ] `start` with no `-m` is **open-ended**. It counts up and there's no plan, unless a template sets one.
  - [ ] `break` is a single plain break (`TimerKind.SHORT_BREAK`, untimed unless `-m` is given). It pauses running timers ([[Parallel timers]]) rather than stopping the focus timer.
  - [ ] There's no cycle line in the TUI, and the `cycle` panel is hidden.
- [ ] **Pomodoro mode:** today's behaviour, unchanged: `focus_minutes` default plan, automatic short or long breaks, and the cycle line.
- [ ] `hourglass config` shows the mode, and `README`/docs describe both modes.
- [ ] **Migrating Ben's setup:** whoever wants the old default adds `[mode] pomodoro = true`. Mention it in the commit message.
- [ ] **Tests:** each mode's defaults for `start` and `break`, the cycle panel hidden in free mode, and config parsing.

# Open questions
- In free mode, should `[timers] focus_minutes` still apply as a default plan when it's set? Proposal: only when it's set explicitly in the file.

# Dependencies
##### Depends on
- Nothing. It can go first as a quick win. Break-pausing needs [[Parallel timers]]; until then, `break` keeps its current stop-the-focus-timer behaviour.
##### Requires
- `app/config.py`

# Links
##### Relevant Docs
- [[cycle-2-plan]]
- [[Break timers]]
##### Prerequisite for
- [[Timer templates]]
