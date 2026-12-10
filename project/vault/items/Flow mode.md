---
FileType: 🚥 Dev Item
Type: Feature
Status: Backlog
Priority: 🟡
Bucket: core
Cycle: "3"
DependsOn: 
StartDate: 
EndDate: 
tags: [core, tui, config]
---
# Summary
This was parked from [[Break timers]]: an opt-in auto-advance. When a timer's plan is up, hourglass starts the next one by itself (focus → break → focus, or a template's chosen successor), so a pomodoro run needs no key presses.

# Development Plan
- [ ] **Config:** `[mode] flow = false` (the default).
  - With pomodoro mode: focus → the next break kind → focus (resuming what the break paused).
  - Templates can name a successor: `next = "coffee"`.
- [ ] **Where it runs:** in the TUI tick, next to `_maybe_alert`. When the selected chain's timer overruns:
  - the TUI alerts, then waits a grace period (`[mode] flow_grace_seconds`, default 10) with a "starting break in 10s — space to hold" toast
  - then it advances through the service, so all the normal rules apply
- [ ] **Without the TUI**, nothing runs in the background. A CLI command run after a missed hand-over can say "(flow) 'write' ran 12 min over — start the break?" instead of acting by itself.
- [ ] **Holding:** a key holds the hand-over (the toast says which). An auto-started timer is marked in the log, e.g. `(auto)`.
- [ ] **Tests:** with a fake clock, the chain advances after the grace period and only once; holding works; breaks resume what they paused; there are no double starts across a re-read.

# Open questions
- Is it OK for flow mode to work only while the TUI is open?
- Which transitions: just the pomodoro cycle, or template chains (`next =`)?

# Dependencies
##### Depends on
- Nothing hard. It reads best after [[Edit history]] (`stop --at`), which fixes overruns.
##### Requires
- Nothing

# Links
##### Relevant Docs
- [[cycle-3-plan]]
- [[Break timers]]
##### Prerequisite for
-
