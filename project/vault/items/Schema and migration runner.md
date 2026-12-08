---
FileType: 🚥 Dev Item
Type: Feature
Status: Backlog
Priority: 🟡
Bucket: data
Cycle: "1"
DependsOn: "[[DB protocol and connect-by-URL]]"
StartDate: 
EndDate: 
tags: [db]
---
# Summary
Create the initial schema (`timers`, `tags`, `timer_tags`, maybe `timer_segments`) as numbered migration files, plus a small runner tracked by a `schema_version` table so the schema can change safely over time.

# Development Plan
- [ ] Replace empty `init.sql` with `migrations/001_init.sql`
- [ ] Portable SQL only: `TEXT` UUIDs, ISO-8601 UTC `TEXT` timestamps, no `AUTOINCREMENT`
- [ ] `schema_version` table + runner (~30 lines): apply missing files in order, each in a transaction
- [ ] Run migrations on `connect`/startup
- [ ] Test: fresh DB migrates; re-running is a no-op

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
