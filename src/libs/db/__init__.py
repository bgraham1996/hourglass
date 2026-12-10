"""db — database building blocks.

- `Database` — the backend-neutral protocol app code depends on (`base.py`).
- `SQLiteDatabase` — stdlib SQLite adapter (`sqlite.py`).
- `connect(url)` — open a database from a URL, e.g. `sqlite:///~/app.db` (`url.py`).
- `migrate(db, dir)` — apply pending `NNN_name.sql` migrations, tracked in `schema_version`
  (`migrate.py`).

- `PostgresDatabase` — psycopg 3 adapter (`postgres.py`), imported lazily by `connect` so the
  `db` extra stays optional.
"""

from .base import Database, Params, Row
from .migrate import Migration, MigrationError, current_version, migrate, split_statements
from .sqlite import SQLiteDatabase, open_connection
from .url import connect, sqlite_path

__all__ = [
    "Database",
    "Migration",
    "MigrationError",
    "Params",
    "Row",
    "SQLiteDatabase",
    "connect",
    "current_version",
    "migrate",
    "open_connection",
    "split_statements",
    "sqlite_path",
]
