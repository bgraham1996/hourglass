---
FileType: 🚥 Dev Item
Type: Enhancement
Status: Backlog
Priority: 🟢
Bucket: ui
Cycle: "3"
DependsOn: 
StartDate: 
EndDate: 
tags: [tui]
---
# Summary
The footer can't show every key at 100 columns: `S` (stop all), `T` (save as template) and `l` (today) are hidden, and template quick keys appear nowhere on the main screen. A `?` overlay should list them all.

# Development Plan
- [ ] `?` opens a modal **help** screen:
  - every binding, grouped (timers, views, templates)
  - each template's quick key with its name
  - the current mode (free or pomodoro) and the theme
- [ ] The footer shows `? help`. To make room, `c child` moves into the help screen when nothing selected can hold a child (it's already hidden then).
- [ ] The help screen is generated from the real bindings and templates, so it can't drift.
- [ ] **Tests:** every main-screen binding appears; quick keys are listed; the screen is modal, so its keys don't act on timers.

# Dependencies
##### Depends on
- Nothing
##### Requires
- Nothing

# Links
##### Relevant Docs
- [[cycle-3-plan]]
- [[docs/tui|TUI]]
##### Prerequisite for
- [[Template picker in the new-timer dialog]]
