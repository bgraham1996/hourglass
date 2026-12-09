---
FileType: 🚥 Dev Item
Type: Feature
Status: Done
Priority: 🔴
Bucket: core
Cycle: "2"
DependsOn: 
StartDate: 2026-12-09
EndDate: 2026-12-09
tags: [core, cli, db]
---
# Summary
Run a **master timer** (for example "morning work session" or "focus") with smaller, more specific **child timers** inside it ("review PR", "reply to emails"). This drops today's rule of one active timer at a time. It's one of the main reasons hourglass exists rather than using an off-the-shelf timer.

# Outcome (2026-12-09)
- **Schema:** `app/migrations/004_timer_parent.sql` adds `timers.parent_id` (indexed, `ON DELETE CASCADE`) and `timers.paused_by` (`ON DELETE SET NULL`). `paused_by` is what makes the cascades exact: it records which master or break paused a timer, so only those timers resume. A manual pause clears it.
- **Model:** `Timer.parent_id` and `Timer.paused_by`. `resume()` at the same instant as the pause now reopens the zero-length segment instead of adding a second segment with the same start, which the segments table's primary key would reject.
- **Repository:** saves and loads both fields. Adds `children(parent_id)`. `active()` is ordered by first start.
- **Service (`TimerService`):**
  - The one-active-timer rule is gone.
  - `start(..., parent=)` creates a child. The master must be a running, top-level focus timer; nesting is one level. The child inherits the master's project.
  - `resolve_parent(ref)` finds the master: the newest running top-level timer by default, otherwise by id prefix or name.
  - Cascades: stopping a master stops its children. Pausing a master pauses its running children, and resuming it resumes exactly those. A child can't be resumed while its master is paused.
  - `find(id_prefix, name, action=)` picks the target: the newest timer the action applies to, falling back to the newest active timer so the error explains why. `current()` uses it and no longer raises on several active.
  - `stop_all()`.
  - Breaks (pomodoro behaviour): stop the current pomodoro (the newest non-master focus timer) and pause everything else, with `paused_by` set to the break. Ending the break resumes those timers. A child whose master was re-paused by hand waits for its master instead.
  - `pomodoros_since_long_break` skips masters.
  - Pure `tracked_time()` (the union of top-level running intervals) and `tree_order()`.
- **CLI:**
  - `start --sub | --in REF`
  - `pause/resume/stop/status --name`, and `stop --all`
  - `status` prints a tree, and `log` indents children (`└ review`)
  - Every command reports what it did to other timers (`paused   review`, `resumed  session`)
  - Totals and the `by project` line use `tracked_time`
- **TUI (minimal; the full view is [[TUI - multi-timer view]]):**
  - It shows `service.current()` and acts on that timer by id.
  - `n` starts a timer alongside the others instead of refusing.
  - The top bar shows `+N more active`.
  - The today panel indents children, and its total is tracked time.
- **Tests:** `ops/tests/test_parallel.py` (34), 1 in `test_timer.py` and 2 in `test_tui.py`. 5 old one-timer tests were rewritten for the new rules. The suite is 264.

**Left for [[TUI - multi-timer view]]:**
- selecting between timers
- a child key (`c`)
- alerts for timers that aren't on screen (today only the timer on screen alerts)

# Development Plan
- [ ] **Schema:** add `004_timer_parent.sql`:
  - `timers.parent_id TEXT REFERENCES timers(id) ON DELETE CASCADE`, nullable
  - an index on `timers(parent_id)`
- [ ] **Model:** add `Timer.parent_id: UUID | None`. The `Timer` methods stay per-timer; the rules that span timers go in the service.
- [ ] **Repository:**
  - save and load `parent_id`
  - `children(parent_id)`
  - `active()` returns parents before children, so callers can build the tree
- [ ] **Service rules (`TimerService`):**
  - [ ] Remove the single-active check in `_end_active`. Starting a focus timer no longer refuses because something else is active.
  - [ ] `start(..., parent=...)` creates a child. A parent must be an active, top-level timer. Nesting is **one level only** (decided).
  - [ ] **Stopping a parent** stops its active children first.
  - [ ] **Pausing a parent** pauses its running children and records which ones it paused. **Resuming the parent** resumes only those (decided).
  - [ ] A child can't be resumed while its parent is paused.
  - [ ] **Breaks:** a break pauses every running timer, and ending the break resumes them. This replaces "stop the focus timer" in [[Free mode - pomodoro opt-in]]. In pomodoro mode the current behaviour stays.
  - [ ] **Target choice** for commands that act on one timer: by `--id` prefix, then by `--name`, then the most recently started running timer (see [[cycle-2-plan#Which timer a CLI command acts on]]).
  - [ ] **Tracked time:** a pure `tracked_time(timers, start, end)` that unions the top-level running intervals. `log` and the today panel switch to it.
- [ ] **CLI:**
  - `start NAME --in PARENT` (an id prefix or a name), or `--sub`, short for "inside the newest active top-level timer"
  - `stop --all`
  - `status` prints active timers as a tree
  - `log` indents children under their parent
- [ ] **Tests:**
  - parent and child lifecycle
  - cascades (stop and pause)
  - target choice
  - `tracked_time` with overlapping and nested intervals, and with intervals crossing midnight
  - the "already active" tests change from errors to allowed

# Decisions
- **A parent link on `timers`**, not a separate sessions table. A session is just a timer, so it gets pause, plans, tags and project for free.
- **Children don't add to tracked time.** The parent's running time is the total, and the children break it down.
- **Answered 2026-12-09:**
  - Nesting is one level.
  - Unrelated top-level timers can run at the same time, with the overlap counted once.
  - Pausing a parent pauses its children.

# Dependencies
##### Depends on
- Nothing hard. Do it after [[Project codes]] so that children can inherit the project.
##### Requires
- Migration `004`.

# Links
##### Relevant Docs
- [[cycle-2-plan]]
- [[architecture]]
##### Prerequisite for
- [[TUI - multi-timer view]]
- [[Timer templates]]
- [[Activity heatmap]]
