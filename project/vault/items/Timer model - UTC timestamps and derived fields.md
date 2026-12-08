---
FileType: 🚥 Dev Item
Type: Tech-Debt
Status: Planned
Priority: 🟡
Bucket: core
Cycle: "1"
DependsOn: 
StartDate: 
EndDate: 
tags: [db]
---
# Summary
`Timer` (`src/timer.py`) uses naive `datetime.now()`, stores derived `seconds/minutes/hours`, and has `timer_name` duplicating `name`. Fix this before anything is persisted; fixing it afterwards means migrating stored rows.

# Development Plan
- [ ] Use `dt.datetime.now(dt.UTC)` everywhere
- [ ] Replace stored `seconds/minutes/hours` with a computed elapsed property
- [ ] Remove or repurpose `timer_name`
- [ ] Decide on pause/resume — determines whether a `timer_segments` table is needed
- [ ] Define the allowed `state` values

# Dependencies
##### Depends on
- Nothing
##### Requires
- Nothing

# Links
##### Relevant Docs
- [[db-layer]]
##### Prerequisite for
- [[Schema and migration runner]]
- [[TimerRepository]]
