---
FileType: 🚥 Dev Item
Type: Feature
Status: Planned
Priority: 🟡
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
*Updated 2026-12-09 for the cycle 2 plan ([[cycle-2-plan]]). Config and existing-database targeting are split out into [[Postgres - config and existing databases]].*

- [ ] **Driver:** build the adapter on **psycopg 3** (`psycopg[binary]`) rather than `psycopg2`, and update the `db` extra. This is open question 6 in [[cycle-2-plan]].
- [ ] **Params and rows:** translate `:name` params to `%(name)s`, ignoring `::casts` and string literals. Return plain dicts (`dict_row`).
- [ ] **Transactions:** `transaction()` has the same semantics as SQLite: nested blocks join the outer transaction, and `execute()` never commits on its own.
- [ ] **Connection URLs:** wire `postgresql://` / `postgres://` into `connect(url)` in `src/libs/db/url.py`. It currently raises `NotImplementedError`.
- [ ] **Migrations:** use per-dialect migration directories, `app/migrations/sqlite/` and `app/migrations/postgres/`.
  - [ ] Postgres starts from **one consolidated baseline** that matches the SQLite schema at the time, using native types: `UUID`, `TIMESTAMPTZ`, `BOOLEAN`. Native types are what other systems want to query.
  - [ ] `split_statements` currently relies on `sqlite3.complete_statement`. Postgres files either need a dialect-neutral splitter or must avoid `$$` function bodies.
- [ ] **Repository conversions:** `from_db_ts` and the UUID conversions accept the driver's native values (`datetime` and `UUID`) as well as TEXT, so `TimerRepository` stays backend-neutral.
- [ ] **Tests:** run the repository contract tests against Postgres when `HOURGLASS_TEST_PG_URL` is set, and skip them otherwise.

# Dependencies
##### Depends on
- [[TimerRepository]]
- [[DB protocol and connect-by-URL]]
##### Requires
- `psycopg[binary]` (psycopg 3), a reachable Postgres (LAN box, or a throwaway Docker container for tests)

# Links
##### Relevant Docs
- [[db-layer]]
##### Prerequisite for
- [[Postgres - config and existing databases]]
