---
FileType: 🚥 Dev Item
Type: Tech-Debt
Status: Done
Priority: 🔴
Bucket: infra
Cycle: "1"
DependsOn: 
StartDate: 2026-12-08
EndDate: 2026-12-08
tags: [db]
---
# Summary
`libs/` was moved to `src/libs/` (uncommitted), but `pyproject.toml` still has `pythonpath = ["."]`, so imports resolve as `src.libs.db`. The db work builds on this, so pick one layout first.

# Outcome
Kept the `src/` layout (commit `5773c3a`): pytest `pythonpath = ["src", ".bootstrap", "."]`, `testpaths = ["ops/tests"]`; libs import as `libs.<domain>`; `add-lib` targets `src/libs/` when present. `app/` vs `src/` for app code still open.

# Development Plan
- [x] Decide: move back to `libs/`, or keep `src/` and set `pythonpath = ["src", "."]` (→ `import libs.db`)
- [x] Decide where `timer.py` / `app/` live relative to `src/`
- [x] Update imports and the moved `ops/tests` so `uv run pytest` passes
- [x] Commit the move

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
