"""hourglass's database settings: which database to open, and opening it.

The URL is the first of: `--db`, `HOURGLASS_DB_URL`, `[database] url` in the config
file, and a SQLite file in the user's data directory (`$XDG_DATA_HOME/hourglass/`,
default `~/.local/share/hourglass/`). A Postgres database is always used through
its own schema, `[database] schema` (default `hourglass`).

SQLite is created and migrated automatically on open. Postgres is treated more
carefully, because it may be a shared database with other tables in it:

- Opening never creates anything. A Postgres database that hasn't been set up
  is an error that points at `hourglass db init`.
- `init_database()` (`hourglass db init`) refuses a schema that already has tables
  but no `schema_version`: that schema belongs to something else.
- Migrations only create or alter hourglass's own tables, in the connection's
  schema (see `connect(..., schema=)`), and never drop anything.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from typing import TYPE_CHECKING

from libs.db import Database, Migration, connect, current_version, migrate
from libs.db.migrate import discover

if TYPE_CHECKING:
    from app.config import Settings

DB_URL_ENV = "HOURGLASS_DB_URL"
MIGRATIONS_DIR = Path(__file__).parent / "migrations"            # SQLite
POSTGRES_MIGRATIONS_DIR = MIGRATIONS_DIR / "postgres"
DEFAULT_SCHEMA = "hourglass"


class DatabaseSetupError(Exception):
    """The database can't be used as it is (not initialised, someone else's schema, ...)."""


def default_db_url(env: Mapping[str, str] = os.environ) -> str:
    data_home = Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return f"sqlite:///{(data_home / 'hourglass' / 'hourglass.db').expanduser().resolve()}"


def database_url(env: Mapping[str, str] = os.environ, settings: Settings | None = None) -> str:
    """`HOURGLASS_DB_URL`, else `[database] url`, else the default SQLite file
    (the caller puts `--db` in front of all of these)."""
    return env.get(DB_URL_ENV) or (settings.url if settings else None) or default_db_url(env)


def is_postgres_url(url: str) -> bool:
    return url.split("://", 1)[0] in ("postgresql", "postgres")


def dialect(db: Database) -> str:
    return getattr(db, "dialect", "sqlite")


def migrations_dir(db: Database) -> Path:
    return POSTGRES_MIGRATIONS_DIR if dialect(db) == "postgres" else MIGRATIONS_DIR


def is_initialised(db: Database) -> bool:
    """Has hourglass's schema been set up here? (Doesn't create anything to find out.)"""
    if dialect(db) == "postgres":
        return db.query("SELECT to_regclass('schema_version') IS NOT NULL AS ok")[0]["ok"]
    return bool(db.query(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_version'"))


def schema_tables(db: Database) -> list[str]:
    """Tables in the schema hourglass would use (Postgres: the current schema)."""
    if dialect(db) == "postgres":
        rows = db.query("SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = current_schema() ORDER BY table_name")
        return [r["table_name"] for r in rows]
    rows = db.query("SELECT name FROM sqlite_master WHERE type = 'table' "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name")
    return [r["name"] for r in rows]


def current_schema(db: Database) -> str | None:
    if dialect(db) != "postgres":
        return None
    return db.query("SELECT current_schema() AS s")[0]["s"]


def schema_name(db: Database) -> str | None:
    """The Postgres schema hourglass uses here (configured, even if it doesn't exist yet)."""
    if dialect(db) != "postgres":
        return None
    return getattr(db, "schema", None) or current_schema(db)


def init_database(db: Database) -> list[Migration]:
    """Set up (or upgrade) hourglass's schema; returns the migrations applied.

    Refuses a Postgres schema that has tables but no `schema_version`: that's
    another system's schema, and hourglass must not mix its tables into it.
    """
    if dialect(db) == "postgres":
        wanted = getattr(db, "schema", None)
        if current_schema(db) is None and wanted:
            # Our own schema: create it (needs CREATE on the database). The connection's
            # search_path already names it, so it's in use straight away.
            db.execute(f'CREATE SCHEMA IF NOT EXISTS "{wanted}"')
        schema = current_schema(db)
        if schema is None:
            raise DatabaseSetupError("the connection has no schema to use — does the schema "
                                     "exist? (create it, or set one that does)")
        if not is_initialised(db) and (tables := schema_tables(db)):
            shown = ", ".join(tables[:5]) + (" …" if len(tables) > 5 else "")
            raise DatabaseSetupError(
                f"schema {schema!r} already has tables ({shown}) that aren't hourglass's — "
                "use a schema of its own")
    return migrate(db, migrations_dir(db))


@dataclass(frozen=True)
class DatabaseInfo:
    backend: str
    schema: str | None
    initialised: bool
    version: int
    pending: list[int]


def pending_migrations(db: Database) -> list[Migration]:
    """Migrations `migrate` would apply now (none are applied)."""
    version = current_version(db) if is_initialised(db) else 0
    return [m for m in discover(migrations_dir(db)) if m.version > version]


HOURGLASS_TABLES = ("projects", "tags", "timers", "timer_segments", "timer_tags", "templates")


def table_counts(db: Database) -> dict[str, int]:
    return {t: db.query(f"SELECT COUNT(*) AS n FROM {t}")[0]["n"] for t in HOURGLASS_TABLES}


def copy_database(source: Database, target: Database) -> dict[str, int]:
    """Copy everything hourglass stores from `source` into an empty `target` (e.g. a SQLite
    history into Postgres), in one transaction; the target is set up first if needed
    (with `init_database`'s safety checks). Returns rows copied per table.

    Rows go through plain SQL in dependency order, so ids, timestamps, parents and tags
    survive as they are; each side's types are converted the same way the repository
    does it (TEXT ↔ native).
    """
    from app.repository import _uuid, from_db_ts, to_db_ts

    init_database(target)  # set it up (or upgrade it); refuses a schema with other tables
    if any(table_counts(target).values()):
        raise DatabaseSetupError("the target already has hourglass data — copy only into an "
                                 "empty database")

    def ts(value):
        return None if value is None else to_db_ts(from_db_ts(value))

    def uid(value):
        return None if value is None else str(_uuid(value))

    def flag(value):
        return bool(value)

    def tags_json(value):
        import json

        return value if isinstance(value, str) else json.dumps(list(value))

    plan = [
        ("projects", "code, name, archived", lambda r: {**r, "archived": flag(r["archived"])}),
        ("tags", "id, name", lambda r: {**r, "id": uid(r["id"])}),
        # paused_by can point at any timer, so it's filled in once all timers exist.
        ("timers", "id, name, state, planned_seconds, ended_at, kind, project_code, parent_id",
         lambda r: {**r, "id": uid(r["id"]), "ended_at": ts(r["ended_at"]),
                    "parent_id": uid(r["parent_id"])}),
        ("timer_segments", "timer_id, started_at, ended_at",
         lambda r: {"timer_id": uid(r["timer_id"]), "started_at": ts(r["started_at"]),
                    "ended_at": ts(r["ended_at"])}),
        ("timer_tags", "timer_id, tag_id",
         lambda r: {"timer_id": uid(r["timer_id"]), "tag_id": uid(r["tag_id"])}),
        ("templates", "key, name, planned_seconds, tags, project_code, kind, child, quick_key",
         lambda r: {**r, "tags": tags_json(r["tags"]), "child": flag(r["child"])}),
    ]
    copied: dict[str, int] = {}
    with target.transaction():
        for table, columns, convert in plan:
            names = [c.strip() for c in columns.split(",")]
            order = " ORDER BY parent_id IS NOT NULL" if table == "timers" else ""
            rows = source.query(f"SELECT {columns} FROM {table}{order}")
            insert = (f"INSERT INTO {table} ({columns}) "
                      f"VALUES ({', '.join(':' + n for n in names)})")
            for row in rows:
                target.execute(insert, convert(row))
            copied[table] = len(rows)
        for row in source.query("SELECT id, paused_by FROM timers WHERE paused_by IS NOT NULL"):
            target.execute("UPDATE timers SET paused_by = :p WHERE id = :id",
                           {"p": uid(row["paused_by"]), "id": uid(row["id"])})
    return copied


def database_info(db: Database) -> DatabaseInfo:
    initialised = is_initialised(db)
    version = current_version(db) if initialised else 0
    pending = [m.version for m in discover(migrations_dir(db)) if m.version > version]
    return DatabaseInfo(dialect(db), schema_name(db), initialised, version, pending)


def open_database(url: str | None = None, *, migrate_schema: bool = True,
                  schema: str | None = None, settings: Settings | None = None) -> Database:
    """Open hourglass's database: explicit `url` > `HOURGLASS_DB_URL` > `[database] url`
    > the default SQLite file. Postgres is opened in `schema`, else `[database] schema`,
    else `hourglass`.

    By default the schema is brought up to date: SQLite is created and migrated
    as needed; Postgres must have been set up with `hourglass db init` first, and
    is then migrated forward like SQLite.
    """
    url = url or database_url(settings=settings)
    if is_postgres_url(url):
        schema = schema or (settings.schema if settings else DEFAULT_SCHEMA)
    db = connect(url, schema=schema)
    if migrate_schema:
        try:
            if dialect(db) == "postgres" and not is_initialised(db):
                where = f"schema {schema_name(db)!r}" if schema_name(db) else "this database"
                raise DatabaseSetupError(f"hourglass isn't set up in {where} yet — "
                                         "run `hourglass db init` first")
            migrate(db, MIGRATIONS_DIR if dialect(db) == "sqlite" else POSTGRES_MIGRATIONS_DIR)
        except BaseException:
            db.close()
            raise
    return db
