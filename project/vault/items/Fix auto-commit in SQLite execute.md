---
FileType: 🚥 Dev Item
Type: Tech-Debt
Status: Planned
Priority: 🔴
Bucket: data
Cycle: "1"
DependsOn: "[[Settle libs location and import path]]"
StartDate: 
EndDate: 
tags: [db]
---
# Summary
`SQLite.execute()` in `libs/db/sqlite.py` commits after every statement. Inside `with db.transaction():` that commits mid-transaction, so the rollback on error does nothing and a half-written timer can persist.

# Development Plan
- [ ] Write a failing test: two writes in `transaction()`, raise after the first, assert nothing persisted
- [ ] Split into a non-committing `execute` vs. an explicit auto-commit convenience (or commit only outside a transaction)
- [ ] Consider `sqlite3.connect(..., autocommit=False)` (Python 3.12+) for explicit transaction control
- [ ] Test passes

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
