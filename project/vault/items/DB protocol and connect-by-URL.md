---
FileType: 🚥 Dev Item
Type: Feature
Status: Done
Priority: 🟡
Bucket: data
Cycle: "1"
DependsOn: "[[Fix auto-commit in SQLite execute]]"
StartDate: 2026-12-08
EndDate: 2026-12-08
tags: [db]
---
# Summary
Define a `Database` Protocol (`execute`, `query -> list[dict]`, `transaction()`) that the SQLite adapter implements, and a `connect(url)` factory that picks the backend. This interface is what makes adding Postgres later a single new class.

# Outcome
- `libs/db/base.py` — `Database` Protocol (`runtime_checkable`): `execute -> rowcount`, `query -> list[dict]` (also for `RETURNING`), `transaction()` **yields the Database itself** (not a driver connection), `close()`.
- `libs/db/sqlite.py` — `SQLite` renamed `SQLiteDatabase`; plain-dict rows; usable as a context manager. Raw helper renamed `open_connection`.
- `libs/db/url.py` — `connect(url)` + `sqlite_path(url)`; SQLAlchemy-style SQLite URLs (`sqlite:///rel`, `sqlite:////abs`, `~` expanded, `sqlite://` = memory); creates parent dirs; `postgresql://` raises `NotImplementedError`.
- `app/db.py` — hourglass settings: `HOURGLASS_DB_URL` > `$XDG_DATA_HOME/hourglass/hourglass.db` > `~/.local/share/hourglass/hourglass.db`; `open_database()`.
- Tests: `ops/tests/test_db_sqlite.py`, `test_db_url.py`, `test_app_db.py`.

# Development Plan
- [x] `Database` Protocol in `libs/db`
- [x] Adapt the SQLite helper to it; return plain `dict`s
- [x] Standardise on named `:name` params in all SQL
- [x] `connect(url)`: `sqlite:///…` (Postgres raises NotImplemented for now)
- [x] Read `HOURGLASS_DB_URL`, defaulting to `sqlite:///~/.local/share/hourglass/hourglass.db` (create parent dir)
- [x] Tests with `sqlite:///:memory:`

# Dependencies
##### Depends on
- [[Fix auto-commit in SQLite execute]]
##### Requires
- stdlib only

# Links
##### Relevant Docs
- [[db-layer]]
##### Prerequisite for
- [[Schema and migration runner]]
- [[TimerRepository]]
- [[Postgres backend]]
