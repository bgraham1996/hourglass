---
FileType: 🚥 Dev Item
Type: Enhancement
Status: Planned
Priority: 🔴
Bucket: core
Cycle: "2"
DependsOn: 
StartDate: 
EndDate: 
tags: [core, config, cli, tui]
---
# Summary
Make plain timers the default, and the pomodoro cycle (25-minute focus, short and long breaks, the cycle line) an **opt-in mode**. hourglass is a time tracker first, and pomodoro is one way to use it.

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
