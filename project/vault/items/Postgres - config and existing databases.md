---
FileType: 🚥 Dev Item
Type: Feature
Status: Planned
Priority: 🟡
Bucket: data
Cycle: "2"
DependsOn: "[[Postgres backend]]"
StartDate: 
EndDate: 
tags: [db, config]
---
# Summary
Choose the database in `config.toml`, and point hourglass safely at an **existing Postgres database** that already has other tables and data, so other systems can join on hourglass's data. hourglass must never touch tables it doesn't own.

# Development Plan
- [ ] **Config:** add a `[database]` section:
  ```toml
  [database]
  url = "postgresql://ben@10.0.0.1/work"   # default: the local SQLite file
  schema = "hourglass"                      # Postgres only: where hourglass's tables live
  ```
  - Precedence: `--db`, then `HOURGLASS_DB_URL`, then `[database] url`, then the SQLite default. `app/db.py` `database_url()` takes `Settings`.
  - **No passwords in the config file.** Use libpq's `~/.pgpass`, `PGPASSWORD` or `PGSERVICE`. If a URL contains a password, warn and mask it in `hourglass config` and in error messages.
- [ ] **Namespacing in an existing database:** all of hourglass's tables go in their own **Postgres schema** (default `hourglass`). The adapter runs `SET search_path TO <schema>` per connection, so:
  - The generic names (`timers`, `tags`, `projects`, `schema_version`) can't collide with existing `public.*` tables.
  - The repository SQL doesn't change at all.
  - Other systems read `hourglass.timers` and so on.
  - The schema name is validated as an identifier and quoted. It's never interpolated raw.
- [x] **Safety on first contact:** done early, with [[Postgres backend]] (`DatabaseSetupError`, `init_database()`, `hourglass db init|info`). Still to do from this list: `db migrate --dry-run`.
  - [ ] Never auto-create anything in a Postgres database on open. `hourglass db init` creates the schema (`CREATE SCHEMA IF NOT EXISTS`) and applies the migrations. After that, opening auto-migrates as SQLite does.
  - [ ] Refuse to run if the target schema already has tables but no `schema_version` table. That's someone else's schema, so stop with a clear error.
  - [ ] Migrations only create or alter objects inside the hourglass schema. Never `DROP`, and never touch `public`.
- [ ] **`hourglass db` commands:**
  - `db info`: the backend, the URL with the password masked, the schema, the schema version and pending migrations
  - `db init`
  - `db migrate --dry-run`
- [ ] **For integration:** document the tables, or add a stable read-only view. For example, `hourglass.timer_log` has one row per timer with its project, tags (as an array), first start, end, `tracked_seconds` and the parent. Then other systems can depend on the view rather than the internal tables.
- [ ] **Moving data:** `hourglass db copy --to URL` copies an existing SQLite history into a fresh Postgres target through the repository: read all, save all, in one transaction.
- [ ] **Tests:**
  - config precedence and password masking (no database needed)
  - the schema-ownership refusal, `db init` and `search_path` isolation (a fake `public.timers` table stays untouched) against a real Postgres when `HOURGLASS_TEST_PG_URL` is set, skipped otherwise

# Later (not this cycle)
- **External project lists:** check project codes against a table that already exists in the database, for example `[database] projects_table = "public.projects"`. Ben wants this eventually; it's deferred past cycle 2 (2026-12-09).

# Dependencies
##### Depends on
- [[Postgres backend]]
##### Requires
- A reachable Postgres: the LAN box, or a local throwaway in Docker for tests
- A role with `CREATE` on the database, or a pre-created schema it owns

# Links
##### Relevant Docs
- [[db-layer]]
- [[cycle-2-plan]]
##### Prerequisite for
-
