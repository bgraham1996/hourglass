---
type: doc
tags: [overview]
---

# Overview

*hourglass: a terminal time tracker and timer, with an optional pomodoro mode, a CLI and a live TUI.*

## Purpose

hourglass is for working in focused, timed blocks without leaving the terminal. You start a timer
for what you're working on (open-ended, or with a planned length), pause it when you're interrupted, and stop it
when you're done. Everything is recorded, so at the end of the day you can see what you actually
spent time on. It's a personal tool: one user, one machine, data in a local SQLite file.

## Features

- **Two modes:** free mode (the default) tracks time with open-ended timers and breaks that pause
  what's running; pomodoro mode (`[mode] pomodoro = true`) adds 25-minute focus timers, short/long
  breaks and the cycle line.
- **Timed sessions:** a planned length (`-m`, or `focus_minutes`), or open-ended. Overruns
  are shown as "OVER by …" rather than stopping the timer.
- **Pause/resume:** paused time never counts toward elapsed time.
- **Tags:** label timers (`-t work -t writing`), list them with `tags`.
- **Activity heatmap:** `hourglass activity` or `a` in the TUI: a GitHub-style grid of tracked time
  per day, with totals and streaks.
- **Templates:** presets (name, length, tags, project, break/child) started with `start -T KEY`,
  the TUI picker or a one-key shortcut; created from hourglass, with defaults in the config file.
- **Project codes:** one free-text code per timer (`-P HG`), separate from tags. `projects` lists them with their total time, and `log --project` filters by one.
- **Log:** `log` shows what ran today, on a given date or over the last N days, with totals.
- **Live TUI:** big countdown, progress bar, today's log panel, keyboard controls.
- **Alerts:** in the TUI, a terminal bell, a pop-up message and a desktop notification (macOS and
  Linux) when time's up.
- **Persistent and shared:** a timer started in one terminal can be paused from another. Quitting
  the TUI doesn't stop it.

Several timers can run at once: a master session with child timers inside it (`--sub`), or
unrelated timers side by side. Totals count a child's time once, as part of its master.

## Guides

- [[docs/cli|CLI]]: every command and option
- [[docs/tui|TUI]]: the live view and its keys
- Install and quick start: `README.md` at the repo root

For engineers: [[architecture]] explains how it works under the hood, and [[db-layer]] covers the
persistence design.

## Docs vs. wiki

- **`docs/`** (here): feature-facing, covering what the project does and how to use it.
- **`wiki/`**: engineering-facing, covering architecture, decisions and dev process.
