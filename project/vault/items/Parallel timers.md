---
FileType: 🚥 Dev Item
Type: Feature
Status: Planned
Priority: 🔴
Bucket: core
Cycle: "2"
DependsOn: 
StartDate: 
EndDate: 
tags: [core, cli, db]
---
# Summary
Run a **master timer** (for example "morning work session" or "focus") with smaller, more specific **child timers** inside it ("review PR", "reply to emails"). This drops today's rule of one active timer at a time. It's one of the main reasons hourglass exists rather than using an off-the-shelf timer.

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
  - [ ] `start(..., parent=...)` creates a child. A parent must be an active, top-level timer: one level only, if Ben confirms.
  - [ ] **Stopping a parent** stops its active children first.
  - [ ] **Pausing a parent** pauses its running children and records which ones it paused. **Resuming the parent** resumes only those. Open question.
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

# Open questions
- Are there **child timers deeper than one level**?
- Can **unrelated top-level timers run at once**? The plan says yes, with the overlap counted once.
- Should **pausing the parent cascade** to its children? The plan says yes.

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
