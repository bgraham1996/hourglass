---
FileType: 🚥 Dev Item
Type: Feature
Status: Done
Priority: 🟡
Bucket: core
Cycle: "2"
DependsOn: 
StartDate: 2026-12-09
EndDate: 2026-12-09
tags: [core, cli, tui, db]
---
# Summary
Each timer gets an optional **project code**, a field separate from tags. Tags say what kind of work it was (`#writing`, `#review`). The project code says which piece of work the time belongs to (`HG`, `ROSMERTA`, `CLIENT-42`). That makes per-project totals reliable and gives other systems a key to join on (see [[Postgres - config and existing databases]]).

# Outcome (2026-12-09)
- **Schema:** `app/migrations/003_projects.sql` adds a `projects (code PK, name, archived 0/1)` table and a nullable, indexed `timers.project_code` foreign key. Existing timers get no project.
- **Model:** `Timer.project: str | None`. `normalise_project()` in `src/timer.py` trims the code, keeps its case, and treats blank as none.
- **Repository:**
  - `save()` creates the `projects` row on first use, in the same transaction.
  - `_hydrate()` loads the project.
  - `list_projects()` returns a `ProjectSummary` per code (timer count, total running time, last use, most recent first) from one query.
- **Service:** `start(..., project=)` and `projects()`. Breaks never get a project.
- **CLI:**
  - `start -P CODE`
  - `log -P CODE` filters to one project. `log` adds a `by project` line when more than one project (counting "no project") appears.
  - `hourglass projects`
  - `@CODE` in `status` and `log` lines
- **TUI:** a project field in the new-timer dialog, and `@CODE` (escaped) in the status line and today rows.
- **Tests:** `ops/tests/test_projects.py` (19) plus 4 in `test_cli.py` and 3 in `test_tui.py`. The suite is 226, all passing.

**Not done yet:**
- Child timers inheriting the project lands with [[Parallel timers]].
- A command to set a display name or archive a project wasn't needed yet. The columns exist.

# Development Plan
- [ ] **Schema:** add `003_projects.sql`:
  - a `projects (code TEXT PRIMARY KEY, name TEXT, archived INTEGER NOT NULL DEFAULT 0)` table
  - `timers.project_code TEXT REFERENCES projects(code)`, nullable
  - an index on `timers(project_code)`
- [ ] **Model:** add `Timer.project: str | None`.
- [ ] **Repository:**
  - Save and load `project_code`. Get-or-create the code on save, as `_tag_ids` does for tags.
  - Add `list_projects()`.
- [ ] **Normalise codes:** codes are **free text**. Trim the whitespace, keep the case as typed, and treat an empty string as no project. This is one function, `normalise_project()`.
- [ ] **CLI:**
  - `start ... -P/--project CODE`
  - `hourglass projects`: codes, names and total tracked time
  - `log --project CODE`
  - show `@CODE` in the status and log lines, next to `#tags`
- [ ] **TUI:**
  - a project field in the new-timer dialog
  - `@CODE` in the status line and in today's panel
- [ ] **Totals:** `log` gets a per-project breakdown when more than one project appears.
- [ ] **Children:** a child timer inherits its parent's project unless one is given (lands with [[Parallel timers]]).
- [ ] **Tests:** repository round-trip, the migration on an existing database (old rows get no project), CLI flags, and the `log` filter.
- [ ] **Docs:** update cli.md, tui.md and the `architecture` page's data model.

# Decisions
- **One code per timer, not a list.** That's what makes per-project totals add up. Anything with many values belongs in tags.
- **The code itself is the key** (not a UUID), so it's readable in SQL and in other systems.
- **Free text, created on first use** (decided 2026-12-09). No format check and no separate registration step. A project's display `name` can be set later (`hourglass projects rename CODE "Name"`).

# Dependencies
##### Depends on
- Nothing. This can start now.
##### Requires
- Migration `003`.

# Links
##### Relevant Docs
- [[cycle-2-plan]]
- [[db-layer]]
##### Prerequisite for
- [[Timer templates]] (a template can set a project)
- [[Activity heatmap]] (filter by project)
