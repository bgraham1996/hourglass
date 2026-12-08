"""hourglass's database settings: which database to open, and opening it.

The URL comes from `HOURGLASS_DB_URL`; otherwise a SQLite file in the user's
data directory (`$XDG_DATA_HOME/hourglass/`, default `~/.local/share/hourglass/`).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from libs.db import Database, connect, migrate

DB_URL_ENV = "HOURGLASS_DB_URL"
MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def default_db_url(env: Mapping[str, str] = os.environ) -> str:
    data_home = Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return f"sqlite:///{(data_home / 'hourglass' / 'hourglass.db').expanduser().resolve()}"


def database_url(env: Mapping[str, str] = os.environ) -> str:
    return env.get(DB_URL_ENV) or default_db_url(env)


def open_database(url: str | None = None, *, migrate_schema: bool = True) -> Database:
    """Open hourglass's database (explicit `url` > `HOURGLASS_DB_URL` > default file).

    By default the schema is brought up to date (pending `app/migrations/` applied).
    """
    db = connect(url or database_url())
    if migrate_schema:
        try:
            migrate(db, MIGRATIONS_DIR)
        except BaseException:
            db.close()
            raise
    return db
