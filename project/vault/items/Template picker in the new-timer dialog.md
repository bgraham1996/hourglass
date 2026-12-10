---
FileType: 🚥 Dev Item
Type: Enhancement
Status: Backlog
Priority: 🟢
Bucket: ui
Cycle: "3"
DependsOn: "[[Timer templates]]"
StartDate: 
EndDate: 
tags: [tui]
---
# Summary
This was parked from [[Timer templates]]. A **template** dropdown at the top of the new-timer (and child-timer) dialog would prefill the name, minutes, project and tags, so a template can be a starting point that you tweak before starting.

# Development Plan
- [ ] A Textual `Select` at the top of `NewTimerScreen`: "(none)" plus every template (only focus templates in the child dialog).
- [ ] Choosing one fills the fields, and they stay editable. Switching back to "(none)" restores the defaults.
- [ ] The result says which template was used, so `start_template` applies the edits as overrides. Plain `start` would lose the template's `child` behaviour.
- [ ] **Tests:** the fields prefill; edits override; a child dialog lists only focus templates.

# Dependencies
##### Depends on
- [[Timer templates]]
##### Requires
- Nothing

# Links
##### Relevant Docs
- [[cycle-3-plan]]
##### Prerequisite for
-
