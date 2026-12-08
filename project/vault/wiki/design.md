---
type: wiki
subtype: design
tags: [design, architecture]
---

# Design

*Engineering-facing design notes for hourglass: architecture, decisions, process.*

## Project-management vault

Dev items are notes carrying `FileType: 🚥 Dev Item` frontmatter (create with the `dev-item`
template in `vault_infra/templates/`); the [[Dev Items]] Obsidian **Bases** board queries them
into Board / Backlog / By Bucket / By Cycle views.

## Data layer

SQLite-first persistence with a path to Postgres: driver adapters behind a `Database` Protocol,
backend selected by URL, and a `TimerRepository` the app talks to. Full design, schema and
migration plan: [[db-layer]].
