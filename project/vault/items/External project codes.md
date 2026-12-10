---
FileType: 🚥 Dev Item
Type: Feature
Status: Backlog
Priority: 🟢
Bucket: data
Cycle: "3"
DependsOn: "[[Postgres - config and existing databases]], [[Project names and archiving]]"
StartDate: 
EndDate: 
tags: [db, config]
---
# Summary
When hourglass shares a Postgres database with other systems, project codes should come from **the projects table you already have**, not be invented ad hoc. This was deferred in cycle 2 ("in the future").

# Development Plan
- [ ] **Config:**
  ```toml
  [database]
  projects_table = "public.projects"   # schema-qualified
  projects_code = "code"               # column holding the code
  projects_name = "name"               # optional: column for display names
  projects_strict = false              # true: refuse unknown codes; false: warn
  ```
- [ ] **Read-only:** hourglass only ever SELECTs from that table. Identifiers are validated and quoted, never interpolated raw.
- [ ] `start`/`add`/`edit -P CODE` check the code there: an unknown code is refused or warned about, per `projects_strict`.
- [ ] `hourglass projects --external` lists the external codes with their names, and marks which have hourglass time.
- [ ] Names from the external table are preferred in reports and the TUI.
- [ ] Postgres only. On SQLite these settings are a config error.
- [ ] **Tests** (Postgres): a fake external table in the throwaway schema; strict vs warn; quoting; no writes, checked with a read-only role.

# Open questions
- Which table and column hold your project codes?
- Strict refusal or a warning?

# Dependencies
##### Depends on
- [[Postgres - config and existing databases]]
- [[Project names and archiving]]
##### Requires
- A reachable Postgres with that table, and SELECT on it

# Links
##### Relevant Docs
- [[cycle-3-plan]]
- [[db-layer]]
##### Prerequisite for
-
