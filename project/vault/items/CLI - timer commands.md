---
FileType: 🚥 Dev Item
Type: Feature
Status: Done
Priority: 🔴
Bucket: ui
Cycle: "1"
DependsOn: "[[TimerRepository]]"
StartDate: 2026-12-08
EndDate: 2026-12-08
tags: [cli]
---
# Summary
A usable command-line front-end on top of the db layer: start/pause/resume/stop/status/log/tags, persisting through `TimerRepository`.

# Outcome
- `app/service.py` — `TimerService`: the shared timer actions (one active timer at a time, `--id` prefix when ambiguous, transitions → `TimerError`). The TUI reuses it.
- `app/cli.py` — stdlib `argparse` (no new runtime deps, matching `main.py`); `main(argv, clock=, out=, err=)` is injectable for tests. Errors → stderr, exit 1.
- `app/__main__.py` — `uv run -m app`; adds `src/` to `sys.path` because the project isn't packaged.
- Usage doc: [[docs/cli|CLI]]. Tests: `ops/tests/test_service.py`, `test_cli.py` (incl. a real `python -m app` subprocess run).

# Development Plan
- [x] Service layer shared with the TUI
- [x] argparse CLI + `-m app` entry point
- [x] Usage doc

# Dependencies
##### Depends on
- [[TimerRepository]]
##### Requires
- stdlib only

# Links
##### Relevant Docs
- [[docs/cli|CLI]]
- [[db-layer]]
##### Prerequisite for
- [[TUI - live timer view]]
