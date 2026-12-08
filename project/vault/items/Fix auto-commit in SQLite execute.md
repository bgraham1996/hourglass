---
FileType: 🚥 Dev Item
Type: Tech-Debt
Status: Done
Priority: 🔴
Bucket: data
Cycle: "1"
DependsOn: "[[Settle libs location and import path]]"
StartDate: 2026-12-08
EndDate: 2026-12-08
tags: [db]
---
# Summary
`SQLite.execute()` in `libs/db/sqlite.py` commits after every statement. Inside `with db.transaction():` that commits mid-transaction, so the rollback on error does nothing and a half-written timer can persist.

# Outcome
Connections now open with `autocommit=True` so the driver never starts implicit transactions; `transaction()` issues explicit `BEGIN`/`COMMIT`/`ROLLBACK`, nested blocks join the outer one, and a failed `COMMIT` (e.g. deferred FK) is rolled back. `execute()` no longer calls `commit()`. Tests: `ops/tests/test_db_sqlite.py`.

# Development Plan
- [x] Write a failing test: two writes in `transaction()`, raise after the first, assert nothing persisted
- [x] Split into a non-committing `execute` vs. an explicit auto-commit convenience (or commit only outside a transaction)
- [x] Consider `sqlite3.connect(..., autocommit=False)` (Python 3.12+) for explicit transaction control
- [x] Test passes

# Dependencies
##### Depends on
- [[Settle libs location and import path]]
##### Requires
- stdlib `sqlite3`, pytest

# Links
##### Relevant Docs
- [[db-layer]]
##### Prerequisite for
- [[DB protocol and connect-by-URL]]
