---
FileType: 🚥 Dev Item
Type: Tech-Debt
Status: Done
Priority: 🟡
Bucket: core
Cycle: "1"
DependsOn: 
StartDate: 2026-12-08
EndDate: 2026-12-08
tags: [db]
---
# Summary
`Timer` (`src/timer.py`) uses naive `datetime.now()`, stores derived `seconds/minutes/hours`, and has `timer_name` duplicating `name`. Fix this before anything is persisted; fixing it afterwards means migrating stored rows.

# Outcome
`Timer` is now a dataclass with UTC-aware timestamps (injectable `clock`), states `new → running ⇄ paused → done` (`TimerState`), and running time stored as `Segment`s — **pause/resume supported**, so the schema needs `timer_segments`. `elapsed` / `remaining` / `overrun` are derived; `seconds/minutes/hours`, `timer_name` and the `get_updates` stub are gone; `start_timer` → `start`. `load_timer` no longer nests tag lists. Tests: `ops/tests/test_timer.py`.

# Development Plan
- [x] Use `dt.datetime.now(dt.UTC)` everywhere
- [x] Replace stored `seconds/minutes/hours` with a computed elapsed property
- [x] Remove or repurpose `timer_name`
- [x] Decide on pause/resume — determines whether a `timer_segments` table is needed
- [x] Define the allowed `state` values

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
