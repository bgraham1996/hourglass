---
FileType: 🚥 Dev Item
Type: Feature
Status: Planned
Priority: 🔴
Bucket: core
Cycle: "2"
DependsOn: "[[Project codes]], [[Parallel timers]]"
StartDate: 
EndDate: 
tags: [core, config, cli, tui]
---
# Summary
Named presets for timers, such as "deep work, 90 min, #writing, @HG" or "standup, 15 min, #meeting", so starting a timer you use often takes one key or one short command.

# Development Plan
- [ ] **Config:** `[templates.<key>]` tables in `config.toml`:
  ```toml
  [templates.deep]
  name = "deep work"
  minutes = 90          # omit for open-ended
  tags = ["writing"]
  project = "HG"
  kind = "focus"        # or "break"
  child = false         # true = start inside the active master by default
  key = "d"             # optional TUI quick key
  ```
  The parsing is strict: unknown keys are errors, and the types and keys are validated. Two templates with the same `key` is an error.
- [ ] **Settings:** add `Settings.templates: dict[str, Template]`. `Template` is a frozen dataclass.
- [ ] **Service:** `start_template(key, overrides...)`. Arguments given on the command line win over the template's values.
- [ ] **CLI:**
  - `hourglass start -T deep`, optionally with `-m 60` or `--in` to override
  - `hourglass templates` lists the templates
  - `hourglass config` prints them (still valid TOML)
- [ ] **TUI:**
  - [ ] `t` opens a picker (an `OptionList` modal) with the name, length, tags and project.
  - [ ] Templates with a `key` can be started directly from the main screen. Reserved keys (`s`, `n`, `q`, …) are rejected at config load.
  - [ ] The new-timer dialog gets a template dropdown that prefills the fields.
- [ ] **Tests:** parsing (valid, unknown key, bad type, duplicate key, clash with a reserved key), CLI overrides, and starting a template inside a master.
- [ ] **Docs:** add a Templates section to the README and cli.md.

# Decisions
- **Templates live in the config file, not the database:** they're easy to edit, they can live in dotfiles, and they need no migration. This can be revisited if templates should sync across machines through Postgres (open question in [[cycle-2-plan]]).

# Dependencies
##### Depends on
- [[Project codes]] (the `project` field)
- [[Parallel timers]] (`child = true`)
- [[Free mode - pomodoro opt-in]] (open-ended defaults)
##### Requires
- `app/config.py` and a TUI modal

# Links
##### Relevant Docs
- [[cycle-2-plan]]
##### Prerequisite for
-
