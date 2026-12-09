---
FileType: 🚥 Dev Item
Type: Feature
Status: Planned
Priority: 🟡
Bucket: core
Cycle: "2"
DependsOn: 
StartDate: 
EndDate: 
tags: [core, cli, tui, db]
---
# Summary
Each timer gets an optional **project code**, a field separate from tags. Tags say what kind of work it was (`#writing`, `#review`). The project code says which piece of work the time belongs to (`HG`, `ROSMERTA`, `CLIENT-42`). That makes per-project totals reliable and gives other systems a key to join on (see [[Postgres - config and existing databases]]).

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
