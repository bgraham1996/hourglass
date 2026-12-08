---
FileType: 🚥 Dev Item
Type: Tech-Debt
Status: Planned
Priority: 🔴
Bucket: infra
Cycle: "1"
DependsOn: 
StartDate: 
EndDate: 
tags: [db]
---
# Summary
`libs/` was moved to `src/libs/` (uncommitted), but `pyproject.toml` still has `pythonpath = ["."]`, so imports resolve as `src.libs.db`. The db work builds on this, so pick one layout first.

# Development Plan
- [ ] Decide: move back to `libs/`, or keep `src/` and set `pythonpath = ["src", "."]` (→ `import libs.db`)
- [ ] Decide where `timer.py` / `app/` live relative to `src/`
- [ ] Update imports and the moved `ops/tests` so `uv run pytest` passes
- [ ] Commit the move

# Dependencies
##### Depends on
- Nothing
##### Requires
- `pyproject.toml` pytest config

# Links
##### Relevant Docs
- [[db-layer]]
##### Prerequisite for
- [[Fix auto-commit in SQLite execute]]
- [[DB protocol and connect-by-URL]]
