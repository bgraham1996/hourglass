---
FileType: 🚥 Dev Item
Type: Enhancement
Status: Done
Priority: 🔴
Bucket: ui
Cycle: "2"
DependsOn: "[[Parallel timers]]"
StartDate: 2026-12-09
EndDate: 2026-12-09
tags: [tui]
---
# Summary
Rework the TUI from "one timer" to "a selectable tree of active timers", so you can start, pause, resume and stop any of them from the keyboard. This keeps the look from the dark terminal-dashboard restyle (titled panels and state colours).

# Outcome (2026-12-09)
- **Timers panel** (`#timers`, between the timer and cycle panels). It's shown only when 2 or more timers are active, and its subtitle says `N active`. The rows come from the pure `timers_text()` / `timer_row()`: a `▌` cursor, a state glyph, the name (`└ ` for children, cut to 24 characters), the remaining time, a 10-character mini bar and `@project`.
- **Selection:**
  - `j`/`k`/`↑`/`↓` move it (`action_move`, which stops at the ends).
  - The big countdown, status line, mode and top bar follow it.
  - It survives `sync()`. If the selected timer goes away, it falls back to `service.current()`.
  - Timers started elsewhere don't take the cursor; ones started here do.
- **Keys** act on the selected timer by id:
  - `space`/`p` and `s`
  - `S` stops all
  - `c` opens a child dialog inside the selected master, or inside the selected child's master. The dialog shows "inside session", and a blank project inherits the master's.
- **`check_action`** hides `j/k` and `S` with fewer than 2 timers, and hides `c` when nothing can hold a child (nothing selected, or a break). `c` on a paused master warns.
- **Footer** fits 100 columns: `space` is labelled "pause", and `S` is left out of the footer.
- **Alerts** fire for every active timer, not just the one on screen.
- **Glyphs** are single-width (`▶ ‖ !`). `⏸`/`⚠` are double-width emoji in many terminals and broke the columns.
- **Gotcha:** don't name an attribute `self._timers` on a Textual `App`. Textual uses that name internally for its interval timers, and the clash crashes the app.
- **Tests:** 8 new in `test_tui.py`: the row helper, panel visibility, selection, keys acting on the selection, the child key (and when it's hidden or warns), stop all, and alerts for timers that aren't on screen. One assertion changed to the stored (sorted) tag order. The suite is 272. A real-terminal run checked keys, the child dialog and a clean exit. Screenshots were checked in both themes.
- **Not done:** `t` for templates waits for [[Timer templates]].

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
