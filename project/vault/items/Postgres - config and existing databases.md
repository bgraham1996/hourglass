---
FileType: 🚥 Dev Item
Type: Feature
Status: Done
Priority: 🟡
Bucket: data
Cycle: "2"
DependsOn: "[[Postgres backend]]"
StartDate: 2026-12-10
EndDate: 2026-12-10
tags: [db, config]
---
# Summary
Choose the database in `config.toml`, and point hourglass safely at an **existing Postgres database** that already has other tables and data, so other systems can join on hourglass's data. hourglass must never touch tables it doesn't own.

# Outcome (2026-12-10)
- **Config:** `[database] url` (`sqlite://` or `postgresql://`; None = unset, printed commented out) and `schema` (a plain identifier, default `hourglass`). The order is `--db` > `HOURGLASS_DB_URL` > `[database] url` > the SQLite default. `db info` says which one won.
- **Namespacing:** Postgres is always used through `SET search_path` to the configured schema. `init_database()` creates it if missing and still refuses a schema holding other tables. The default, an `hourglass` schema, means `public` is never touched.
- **Commands:**
  - `db migrate [--dry-run]` (dry run prints the SQL)
  - `db copy --to URL [--to-schema NAME]`, which initialises the target, refuses one that already has data, copies in one transaction and works in either direction
  - `db info` reports a schema that doesn't exist yet
- **Integration:** migration `006_timer_log` adds a read-only view, one row per timer with `running_seconds` and the tags, in both dialects. It's documented in the README with an example query.
- **Secrets:** `hourglass config` masks a password in `[database] url` and prints a warning recommending `~/.pgpass`, `PGPASSWORD` or `PGSERVICE`. Errors and `db info` were already masked.
- **Changed from the plan:** `db copy` sets the target up itself rather than requiring `db init` first, because `db init` only knows the configured schema. It's just as safe: `init`'s checks apply, and the target must be empty.
- **Tests:**
  - `ops/tests/test_database_config.py` (22): settings, precedence, masking, the configured SQLite URL, dry-run migrations, copying SQLite→SQLite plus SQLite→Postgres→SQLite with snapshot equality, a foreign schema refused, schema creation and default, and the view in both dialects.
  - Two Postgres tests updated (v6, and the schema via config).
  - Totals: 399 passed and 28 skipped without a server, 427 passed with one.
- **End to end:** the 5-month seeded history copied into Postgres gives identical `hourglass activity` numbers on both backends.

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
