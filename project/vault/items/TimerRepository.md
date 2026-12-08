---
FileType: 🚥 Dev Item
Type: Feature
Status: Done
Priority: 🟡
Bucket: data
Cycle: "1"
DependsOn: "[[Schema and migration runner]]"
StartDate: 2026-12-08
EndDate: 2026-12-08
tags: [db]
---
# Summary
The app-facing persistence API: save, load and query timers and tags. It takes a `Database` and never imports a driver, so the TUI is independent of the backend.

# Outcome
`app/repository.py` — `TimerRepository(db, clock=utcnow)`, talks only to the `Database` protocol:
- `save(timer)` — one transaction: upsert `timers` (`ON CONFLICT (id) DO UPDATE`), replace the timer's `timer_segments` and `timer_tags`, get-or-create tags by name. A failing save leaves the previous version intact.
- `get(id)`, `delete(id) -> bool` (segments/links cascade; tags survive), `active()` (running + paused, for restoring after restart), `list_tags()`.
- `list_between(start, end)` — timers running at any moment in half-open `[start, end)` (open segments count; paused time doesn't), ordered by each timer's **first** start.
- `to_db_ts` / `from_db_ts` enforce the fixed UTC format and reject naive datetimes; `planned_duration` ↔ whole `planned_seconds`.
- Loaded timers get the repository's clock, so a loaded running timer keeps ticking and can be paused/stopped.
- **Decision:** tags are a set — deduplicated, whitespace-trimmed, loaded back sorted by name (insertion order isn't stored).
- Tests: `ops/tests/test_repository.py` — `db` fixture parametrised by backend (`["sqlite"]` today) so Postgres slots in.

# Development Plan
- [x] `save(timer)` (upsert via `ON CONFLICT … DO UPDATE`)
- [x] `get(id)`, `list_between(start, end)`
- [x] Tag helpers (get-or-create tag, attach/detach)
- [x] Save/load `Timer.segments` with the timer in one `transaction()`
- [x] Row ↔ `Timer` conversion (UUID ↔ TEXT, datetime ↔ ISO-8601 UTC). **Always** format with `isoformat(timespec="microseconds")` — plain `isoformat()` drops `.000000` when microseconds are 0, which breaks string ordering against the schema's fixed format
- [x] `planned_duration` ↔ integer `planned_seconds`
- [x] Contract tests parametrised over backends (SQLite in-memory now)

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
