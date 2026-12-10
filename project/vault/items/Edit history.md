---
FileType: 🚥 Dev Item
Type: Feature
Status: Backlog
Priority: 🔴
Bucket: core
Cycle: "3"
DependsOn: 
StartDate: 
EndDate: 
tags: [core, cli, tui]
---
# Summary
Make the history correctable: add a timer you forgot to start, fix its start or end, rename or re-tag it, stop one you left running, and delete a wrong entry. Today the only way to change a past timer is SQL.

# Development Plan
- [ ] **Add after the fact:** `hourglass add NAME --from HH:MM --to HH:MM [--date YYYY-MM-DD] [-P CODE] [-t TAG]… [--in REF] [--break]`
  - It creates a DONE timer with one segment. A child must fall inside its master's span.
  - A time before `--from` on the same day means `--to` is the next day (crossing midnight).
- [ ] **Stop retroactively:** `hourglass stop --at HH:MM` closes the open segment at that time instead of now. This is the "I forgot to stop it" fix.
- [ ] **Edit:** `hourglass edit (--id PREFIX | --last) [--name N] [-P CODE] [-t TAG]… [--no-tags] [--start HH:MM] [--end HH:MM] [--plan MIN]`
  - `--start` moves the first segment's start, and `--end` moves the last segment's end (DONE timers only).
  - Pauses in between are kept. An edit that would make a segment negative, or overlap its neighbour, is refused.
- [ ] **Delete:** `hourglass rm (--id PREFIX | --last)`
  - It shows what it will delete and asks first; `--yes` skips the question.
  - Deleting a master deletes its children (the existing `ON DELETE CASCADE`), and the prompt says so.
  - Soft or hard delete is an open question.
- [ ] **Service:** `add_past()`, `edit()`, `stop(at=)` and `delete()`. Each runs in one transaction and goes through `Timer`/segment validation.
- [ ] **Reminder for forgotten timers:** `status` and the TUI flag a timer that has been running longer than `[timers] warn_after_hours` (default 8), and suggest `stop --at`.
- [ ] **TUI:** `e` on the selected active timer opens a small edit dialog (name, project, tags, plan). History editing stays in the CLI for now.
- [ ] **Tests:**
  - time maths (midnight, local time zone, DST)
  - refusals (negative or overlapping segments, a child outside its master)
  - cascades on delete
  - `--last`
  - the CLI confirmation

# Open questions
- Should `rm` delete for good, or soft-delete with an undo (`hourglass undo`)?

# Dependencies
##### Depends on
- Nothing
##### Requires
- No migration, unless deletes are soft (that would add a `deleted_at` column)

# Links
##### Relevant Docs
- [[cycle-3-plan]]
- [[architecture]]
##### Prerequisite for
- [[Reports and export]]
- [[Flow mode]] (`stop --at`)
