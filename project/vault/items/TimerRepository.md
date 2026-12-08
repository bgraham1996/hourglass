---
FileType: 🚥 Dev Item
Type: Feature
Status: Backlog
Priority: 🟡
Bucket: data
Cycle: "1"
DependsOn: "[[Schema and migration runner]]"
StartDate: 
EndDate: 
tags: [db]
---
# Summary
The app-facing persistence API: save, load and query timers and tags. It takes a `Database` and never imports a driver, so the TUI is independent of the backend.

# Development Plan
- [ ] `save(timer)` (upsert via `ON CONFLICT … DO UPDATE`)
- [ ] `get(id)`, `list_between(start, end)`
- [ ] Tag helpers (get-or-create tag, attach/detach)
- [ ] Save/load `Timer.segments` with the timer in one `transaction()`
- [ ] Row ↔ `Timer` conversion (UUID ↔ TEXT, datetime ↔ ISO-8601 UTC). **Always** format with `isoformat(timespec="microseconds")` — plain `isoformat()` drops `.000000` when microseconds are 0, which breaks string ordering against the schema's fixed format
- [ ] `planned_duration` ↔ integer `planned_seconds`
- [ ] Contract tests parametrised over backends (SQLite in-memory now)

# Dependencies
##### Depends on
- [[Schema and migration runner]]
- [[Timer model - UTC timestamps and derived fields]]
##### Requires
- pytest

# Links
##### Relevant Docs
- [[db-layer]]
##### Prerequisite for
- [[Postgres backend]]
