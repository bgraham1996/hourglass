---
FileType: 🚥 Dev Item
Type: Feature
Status: Backlog
Priority: 🟡
Bucket: data
Cycle: "1"
DependsOn: "[[Fix auto-commit in SQLite execute]]"
StartDate: 
EndDate: 
tags: [db]
---
# Summary
Define a `Database` Protocol (`execute`, `query -> list[dict]`, `transaction()`) that the SQLite adapter implements, and a `connect(url)` factory that picks the backend. This interface is what makes adding Postgres later a single new class.

# Development Plan
- [ ] `Database` Protocol in `libs/db`
- [ ] Adapt the SQLite helper to it; return plain `dict`s
- [ ] Standardise on named `:name` params in all SQL
- [ ] `connect(url)`: `sqlite:///…` (Postgres raises NotImplemented for now)
- [ ] Read `HOURGLASS_DB_URL`, defaulting to `sqlite:///~/.local/share/hourglass/hourglass.db` (create parent dir)
- [ ] Tests with `sqlite:///:memory:`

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
