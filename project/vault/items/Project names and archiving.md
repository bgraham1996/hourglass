---
FileType: 🚥 Dev Item
Type: Enhancement
Status: Backlog
Priority: 🟢
Bucket: core
Cycle: "3"
DependsOn: "[[Project codes]]"
StartDate: 
EndDate: 
tags: [cli, tui]
---
# Summary
`projects.name` and `projects.archived` have existed since migration 003, but nothing sets them. This item lets you give a code a readable name, and archive codes you no longer use so they drop out of listings.

# Development Plan
- [ ] `hourglass projects rename CODE "Display name"` (an empty name clears it)
- [ ] `hourglass projects archive CODE` and `projects unarchive CODE`
- [ ] `projects` hides archived codes unless `--all` is given; it shows names where they're set.
- [ ] Starting a timer with an archived code still works, but warns: "project X is archived".
- [ ] **Where names show:**
  - reports ([[Reports and export]])
  - the TUI status line (`@HG hourglass`)
  - the activity screen's day panel
- [ ] **Tests:** rename, archive and unarchive; listing filters; the warning on start; both backends.

# Dependencies
##### Depends on
- [[Project codes]]
##### Requires
- No migration (the columns exist)

# Links
##### Relevant Docs
- [[cycle-3-plan]]
##### Prerequisite for
- [[Reports and export]]
- [[External project codes]]
