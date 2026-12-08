---
FileType: 🚥 Dev Item
Type: Feature
Status: Backlog
Priority: 🟢
Bucket: data
Cycle: "2"
DependsOn: "[[TimerRepository]]"
StartDate: 
EndDate: 
tags: [db]
---
# Summary
A `PostgresDatabase` adapter implementing the `Database` Protocol, so hourglass can use Postgres (e.g. the LAN server) by changing `HOURGLASS_DB_URL` only.

# Development Plan
- [ ] Adapter on `psycopg2` (already in the `db` extra: `uv sync --extra db`)
- [ ] Translate `:name` params → `%(name)s`; return dicts (`RealDictCursor`)
- [ ] Wire `postgresql://` into `connect(url)`
- [ ] Run the repository contract tests against Postgres when a test-DB URL env var is set; skip otherwise
- [ ] Decide: shared schema vs. per-dialect migration files (`TIMESTAMPTZ`, `UUID`)

# Dependencies
##### Depends on
- [[TimerRepository]]
- [[DB protocol and connect-by-URL]]
##### Requires
- `psycopg2-binary`, a reachable Postgres (LAN box `10.0.0.1`)

# Links
##### Relevant Docs
- [[db-layer]]
##### Prerequisite for
-
