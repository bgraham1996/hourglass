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
tags: [core, config, cli, tui, db]
---
# Summary
Named presets for timers, such as "deep work, 90 min, #writing, @HG" or "standup, 15 min, #meeting", so starting a timer you use often takes one key or one short command. Templates are **stored in the database**. A few **defaults come from the config file**, and hourglass can **create, edit and delete** templates itself.

# Development Plan
- [ ] **Model:** `Template` is a frozen dataclass with these fields:
  - `key` and `name`
  - `minutes`: optional, and empty means open-ended
  - `tags` and `project`
  - `kind`: focus or break
  - `child`: start inside the active master
  - `quick_key`: an optional TUI shortcut
- [ ] **Schema:** add `005_templates.sql`:
  - a `templates` table with `key TEXT PRIMARY KEY` and the fields above
  - `tags` stored as a JSON TEXT list, because templates aren't queried by tag
  - `project_code` referencing `projects(code)`
- [ ] **Repository:** a `TemplateRepository` (`list`, `get`, `save`, `delete`) beside `TimerRepository`, using the same `Database` protocol.
- [ ] **Defaults from config:** `[templates.<key>]` tables in `config.toml`, parsed strictly as the other settings are:
  ```toml
  [templates.deep]
  name = "deep work"
  minutes = 90          # omit for open-ended
  tags = ["writing"]
  project = "HG"
  kind = "focus"        # or "break"
  child = false
  quick_key = "d"
  ```
  - Config templates are **read-only defaults**. They're never copied into the database, so editing the config file changes them.
  - **Merge rule:** the service lists database templates plus config defaults. If a key exists in both, the **database version wins** and is marked as overriding the default. `hourglass templates` shows where each template comes from (`db` or `config`).
- [ ] **Service:**
  - `templates()` returns the merged list
  - `start_template(key, overrides...)`: arguments given on the command line win over the template's values
  - `save_template(...)` and `delete_template(key)`
  - `template_from_timer(timer, key)` captures an existing timer's settings
- [ ] **CLI:**
  - [ ] `hourglass start -T deep`, optionally with `-m 60` or `--in` to override.
  - [ ] `hourglass templates` lists templates with their source.
  - [ ] `hourglass templates add KEY [NAME] [-m MIN] [-t TAG]... [-P CODE] [--break] [--child] [--quick-key K]` creates a template. `templates edit KEY ...` changes one.
  - [ ] `hourglass templates save KEY [--id PREFIX]` saves an active or recent timer as a template.
  - [ ] `hourglass templates rm KEY` deletes a database template. A config default can't be deleted from the CLI; the error says to edit the config file instead.
  - [ ] `hourglass templates export [KEY...]` prints templates as `[templates.*]` TOML, so they can be moved into the config defaults or dotfiles.
- [ ] **TUI:**
  - [ ] `t` opens a picker (an `OptionList` modal) with the name, length, tags, project and source.
  - [ ] In the picker, `a` adds a template, `e` edits one and `d` deletes one, using the new-timer dialog's fields plus a key field.
  - [ ] "Save as template" works on the selected timer.
  - [ ] Templates with a `quick_key` can be started directly from the main screen. Reserved keys (`s`, `n`, `q`, `c`, `t`, `a`, …) are rejected when a template is saved or the config is loaded.
  - [ ] The new-timer dialog gets a template dropdown that prefills the fields.
- [ ] **Validation, in one place for both config and database templates:**
  - keys are short slugs
  - minutes must be above 0 when set
  - `kind` must be valid
  - each `quick_key` must be unique across the merged list and not reserved
- [ ] **Tests:**
  - parsing the config defaults (valid, unknown key, bad type)
  - database CRUD and the merge rule (a database template overrides a default)
  - CLI `add`/`edit`/`save`/`rm`/`export`
  - export round-trips through the config parser
  - overrides at start time
  - starting a template inside a master
- [ ] **Docs:** add a Templates section to the README and cli.md, and the picker to tui.md.

# Decisions
- **Database plus config defaults** (decided by Ben, 2026-12-09):
  - Templates you create from hourglass go in the database, so they're shared across machines once Postgres is in use.
  - The config file holds a few defaults that come with your dotfiles.
  - The database wins on a key clash, so you can customise a default without editing the file.
- **`export` rather than writing to `config.toml`.** hourglass never edits the config file itself. It prints TOML that you paste in.

# Dependencies
##### Depends on
- [[Project codes]] (the `project` field)
- [[Parallel timers]] (`child = true`)
- [[Free mode - pomodoro opt-in]] (open-ended defaults)
##### Requires
- Migration `005`, `app/config.py` (defaults) and TUI modals

# Links
##### Relevant Docs
- [[cycle-2-plan]]
##### Prerequisite for
-
