---
FileType: 🚥 Dev Item
Type: Feature
Status: Done
Priority: 🟡
Bucket: data
Cycle: "2"
DependsOn: "[[TimerRepository]]"
StartDate: 2026-12-10
EndDate: 2026-12-10
tags: [db]
---
# Summary
A `PostgresDatabase` adapter implementing the `Database` Protocol, so hourglass can use Postgres (e.g. the LAN server) by changing `HOURGLASS_DB_URL` only.

# Outcome (2026-12-10)
- **Driver:** psycopg 3 (`psycopg[binary]>=3.2`) replaced `psycopg2-binary` in the `db` extra.
- **Adapter** (`src/libs/db/postgres.py`):
  - `:name` → `%(name)s` translation that leaves literals, identifiers, comments and `::casts` alone and doubles literal `%`
  - dict rows, and autocommit with explicit transactions that nest
  - an optional `schema` (sets `search_path`; the name is validated and quoted)
  - a masked-password repr
  - `connect(url, schema=)` loads it lazily, and a missing driver gives a clear install hint
- **Schema:** `app/migrations/postgres/005_baseline.sql` has native `UUID`/`TIMESTAMPTZ`/`BOOLEAN`/`JSONB` types, numbered to match SQLite's version. `migrations_dir(db)` picks the folder by `dialect`.
- **Repository:** the readers accept both SQLite TEXT and Postgres native values, and flags are written as bools. No SQL changed.
- **Safety and CLI** (pulled forward from [[Postgres - config and existing databases]] because the backend isn't safe without them):
  - Opening never creates anything in Postgres; it says to run `hourglass db init`.
  - `init_database()` refuses a schema holding other tables.
  - `hourglass db info|init`.
  - Open failures print `hourglass: can't use the database at <url, password masked>: …` instead of a traceback.
- **Also fixed:** `hourglass projects` double-counted a same-project child and overlapping timers. `list_projects()` now uses tracked time, so the projects listing agrees with `log`.
- **Tests:**
  - The repository contract tests run on both backends.
  - `ops/tests/test_postgres.py` covers translation, the adapter, transactions, setup safety, native types, the CLI and the features end to end.
  - The old "not implemented" URL test is now a no-connection dispatch test. It had started reaching the real local server on port 5432.
  - Totals: 386 passed and 23 skipped without a server, 409 passed with one. Postgres was a throwaway Postgres 16 cluster: socket only, in the job's temp directory, port 54329.
- **Left for [[Postgres - config and existing databases]]:** `[database] url/schema` in the config file (until then, a schema needs `?options=-csearch_path%3D…` on the URL), `db migrate --dry-run`, `db copy`, and the integration view.

# Development Plan
*Updated 2026-12-09 for the cycle 2 plan ([[cycle-2-plan]]). Config and existing-database targeting are split out into [[Postgres - config and existing databases]].*

- [ ] **Driver:** build the adapter on **psycopg 3** (`psycopg[binary]`) rather than `psycopg2`, and update the `db` extra (agreed 2026-12-09).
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
