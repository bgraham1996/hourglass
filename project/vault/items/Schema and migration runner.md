---
FileType: 🚥 Dev Item
Type: Feature
Status: Done
Priority: 🟡
Bucket: data
Cycle: "1"
DependsOn: "[[DB protocol and connect-by-URL]]"
StartDate: 2026-12-08
EndDate: 2026-12-08
tags: [db]
---
# Summary
Create the initial schema (`timers`, `tags`, `timer_tags`, `timer_segments`) as numbered migration files, plus a small runner tracked by a `schema_version` table so the schema can change safely over time.

# Outcome
- `src/libs/db/migrate.py` — generic forward-only runner: `migrate(db, dir)`, `current_version(db)`, `split_statements(sql)`, `MigrationError`. Files `NNN_name.sql`; each applied in its own transaction together with its `schema_version` row; duplicate versions and a DB ahead of the files are rejected; statements split with `sqlite3.complete_statement` (safe for `;` in strings/triggers).
- `app/migrations/001_init.sql` — `timers` (state CHECK new/running/paused/done, `planned_seconds`, `ended_at`), `timer_segments` (PK timer_id+started_at, CHECK ended ≥ started, index on started_at), `tags` (unique name), `timer_tags` (+ index on tag_id). FKs cascade on delete.
- `app/db.py` — `open_database()` now migrates to latest by default (`migrate_schema=False` to skip).
- **Timestamp convention:** UTC TEXT in one fixed format, `isoformat(timespec="microseconds")` (`YYYY-MM-DDTHH:MM:SS.ffffff+00:00`), so string comparison = time comparison.
- Removed the empty placeholder `src/libs/db/init.sql`.
- Tests: `ops/tests/test_db_migrate.py`, `test_schema.py`.

# Development Plan
- [x] Replace empty `init.sql` with `migrations/001_init.sql`
- [x] Mirror the `Timer` model: `timers.state` ∈ new/running/paused/done; `timer_segments(timer_id, started_at, ended_at)`; `timers.ended_at`; no stored elapsed
- [x] Portable SQL only: `TEXT` UUIDs, ISO-8601 UTC `TEXT` timestamps, no `AUTOINCREMENT`
- [x] `schema_version` table + runner (~30 lines): apply missing files in order, each in a transaction
- [x] Run migrations on `connect`/startup
- [x] Test: fresh DB migrates; re-running is a no-op

# Dependencies
##### Depends on
- [[DB protocol and connect-by-URL]]
- [[Timer model - UTC timestamps and derived fields]]
##### Requires
- stdlib only

# Links
##### Relevant Docs
- [[db-layer]]
##### Prerequisite for
- [[TimerRepository]]
