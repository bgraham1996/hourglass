---
FileType: 🚥 Dev Item
Type: Enhancement
Status: Planned
Priority: 🔴
Bucket: ui
Cycle: "2"
DependsOn: "[[Parallel timers]]"
StartDate: 
EndDate: 
tags: [tui]
---
# Summary
Rework the TUI from "one timer" to "a selectable tree of active timers", so you can start, pause, resume and stop any of them from the keyboard. This keeps the look from the dark terminal-dashboard restyle (titled panels and state colours).

# Development Plan
- [ ] **Layout:**
  - [ ] Add a new **`timers` panel** above `cycle` and `today`. It shows active timers as a tree: master, then indented children. Each row has the name, the state glyph (`▶` / `⏸` / `⚠` overrun), elapsed or remaining time, `@project` and a mini progress bar.
  - [ ] The big `#countdown` and `#progress` follow the **selected** timer. By default that's the newest running child, otherwise the master.
  - [ ] The top bar shows the master's name, and the panel's border subtitle shows the selected timer's mode.
- [ ] **Selection:** use `j`/`k` or `↑`/`↓` to move. Use a Textual `ListView` or `Tree`, so focus and highlight come for free.
- [ ] **Keys** (they act on the selection):
  - `space`/`p` pause or resume the selection
  - `s` stops the selection
  - `S` stops all timers
  - `n` starts a new top-level timer
  - `c` starts a new child inside the selected master
  - `b` takes a break
  - `t` opens the template picker (with [[Timer templates]])
  - `l`, `q` and the other existing keys are unchanged
  - A key is hidden in the footer when it doesn't apply, using `check_action`
- [ ] **New-timer dialog:**
  - a project field (from [[Project codes]])
  - a "parent" line that shows where the timer will go
  - prefilled from the chosen template
- [ ] **Alerts:** alert per timer when its plan is up. One alert per timer, using the existing `alerted` flag, made per-id.
- [ ] **Refresh:** `refresh_view` re-reads `repo.active()` once per tick, as it does now, and rebuilds the rows without losing the selection, so the CLI and TUI stay in step.
- [ ] **Today panel:** indent children under their parent. The header total uses `tracked_time`.
- [ ] **Tests:**
  - the pure text helpers (row formatting)
  - a Textual `run_test` pilot: start a master and a child, select the child, pause it, and check that the master keeps running
- [ ] **Screenshots** for both themes (hourglass and terminal), using the SVG→PNG workflow.

# Decisions
- **Selection-based keys rather than numbered keys** (`1`–`9`). They scale to any number of timers and match lazygit-style navigation.

# Dependencies
##### Depends on
- [[Parallel timers]]
##### Requires
- Textual 8.x `ListView` or `Tree`

# Links
##### Relevant Docs
- [[docs/tui|TUI]]
- [[cycle-2-plan]]
##### Prerequisite for
- [[Timer templates]] (the TUI picker)
