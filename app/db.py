"""hourglass's database settings: which database to open, and opening it.

The URL comes from `HOURGLASS_DB_URL`; otherwise a SQLite file in the user's
data directory (`$XDG_DATA_HOME/hourglass/`, default `~/.local/share/hourglass/`).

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

from libs.db import Database, Migration, connect, current_version, migrate
from libs.db.migrate import discover

DB_URL_ENV = "HOURGLASS_DB_URL"
MIGRATIONS_DIR = Path(__file__).parent / "migrations"            # SQLite
POSTGRES_MIGRATIONS_DIR = MIGRATIONS_DIR / "postgres"


class DatabaseSetupError(Exception):
    """The database can't be used as it is (not initialised, someone else's schema, ...)."""


def default_db_url(env: Mapping[str, str] = os.environ) -> str:
    data_home = Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return f"sqlite:///{(data_home / 'hourglass' / 'hourglass.db').expanduser().resolve()}"


def database_url(env: Mapping[str, str] = os.environ) -> str:
    return env.get(DB_URL_ENV) or default_db_url(env)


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


def init_database(db: Database) -> list[Migration]:
    """Set up (or upgrade) hourglass's schema; returns the migrations applied.

    Refuses a Postgres schema that has tables but no `schema_version`: that's
    another system's schema, and hourglass must not mix its tables into it.
    """
    if dialect(db) == "postgres":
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


def database_info(db: Database) -> DatabaseInfo:
    initialised = is_initialised(db)
    version = current_version(db) if initialised else 0
    pending = [m.version for m in discover(migrations_dir(db)) if m.version > version]
    return DatabaseInfo(dialect(db), current_schema(db), initialised, version, pending)


def open_database(url: str | None = None, *, migrate_schema: bool = True,
                  schema: str | None = None) -> Database:
    """Open hourglass's database (explicit `url` > `HOURGLASS_DB_URL` > default file).

    By default the schema is brought up to date: SQLite is created and migrated
    as needed; Postgres must have been set up with `hourglass db init` first, and
    is then migrated forward like SQLite.
    """
    db = connect(url or database_url(), schema=schema)
    if migrate_schema:
        try:
            if dialect(db) == "postgres" and not is_initialised(db):
                where = f"schema {current_schema(db)!r}" if current_schema(db) else "this database"
                raise DatabaseSetupError(f"hourglass isn't set up in {where} yet — "
                                         "run `hourglass db init` first")
            migrate(db, MIGRATIONS_DIR if dialect(db) == "sqlite" else POSTGRES_MIGRATIONS_DIR)
        except BaseException:
            db.close()
            raise
    return db
