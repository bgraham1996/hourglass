"""A tiny forward-only migration runner for any `Database`.

Migrations are SQL files named `<version>_<name>.sql` (e.g. `001_init.sql`) in
one directory. Applied versions are recorded in a `schema_version` table, which
works on every backend (unlike SQLite's `PRAGMA user_version`).

Each migration file runs inside its own transaction together with its
`schema_version` row, so a failing migration leaves no trace and earlier ones
stay applied. Files are split into statements with `split_statements`, because
drivers execute one statement per call.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .base import Database

_FILENAME = re.compile(r"^(\d+)_([\w-]+)\.sql$")

SCHEMA_VERSION_DDL = """
CREATE TABLE IF NOT EXISTS schema_version (
  version    INTEGER PRIMARY KEY,
  name       TEXT NOT NULL,
  applied_at TEXT NOT NULL
)
"""


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    path: Path

    def statements(self) -> list[str]:
        return split_statements(self.path.read_text())


def split_statements(sql: str) -> list[str]:
    """Split a SQL script into complete statements.

    Uses `sqlite3.complete_statement` as a pure tokenizer (no database involved),
    so semicolons inside string literals, comments and `CREATE TRIGGER … END;`
    bodies don't split a statement. Comment-only chunks are dropped.
    """
    statements: list[str] = []
    buf = ""
    for line in sql.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            stmt = buf.strip()
            buf = ""
            if _has_code(stmt):
                statements.append(stmt)
    if _has_code(buf):
        raise MigrationError(f"incomplete SQL statement (missing ';'?): {buf.strip()[:80]!r}")
    return statements


def _has_code(sql: str) -> bool:
    without_comments = re.sub(r"--[^\n]*|/\*.*?\*/", "", sql, flags=re.S)
    return bool(without_comments.strip(" \t\r\n;"))


def discover(directory: str | Path) -> list[Migration]:
    """Find migration files in `directory`, sorted by version. Other files are ignored."""
    found: dict[int, Migration] = {}
    for path in sorted(Path(directory).iterdir()):
        m = _FILENAME.match(path.name)
        if not m or not path.is_file():
            continue
        version = int(m.group(1))
        if version in found:
            raise MigrationError(
                f"duplicate migration version {version}: {found[version].path.name}, {path.name}"
            )
        found[version] = Migration(version, m.group(2), path)
    return [found[v] for v in sorted(found)]


def applied_versions(db: Database) -> set[int]:
    db.execute(SCHEMA_VERSION_DDL)
    return {row["version"] for row in db.query("SELECT version FROM schema_version")}


def current_version(db: Database) -> int:
    """Highest applied version, or 0 for a fresh database."""
    return max(applied_versions(db), default=0)


def migrate(db: Database, directory: str | Path) -> list[Migration]:
    """Apply every pending migration in order; return the ones applied this call."""
    migrations = discover(directory)
    applied = applied_versions(db)
    known = {m.version for m in migrations}
    unknown = sorted(applied - known)
    if unknown:
        raise MigrationError(
            f"database has migrations {unknown} that aren't in {directory} — "
            "is this an older build of the app?"
        )

    done: list[Migration] = []
    for migration in migrations:
        if migration.version in applied:
            continue
        statements = migration.statements()
        try:
            with db.transaction():
                # Re-check inside the transaction in case another process got here first.
                if db.query(
                    "SELECT 1 FROM schema_version WHERE version = :v", {"v": migration.version}
                ):
                    continue
                for stmt in statements:
                    db.execute(stmt)
                db.execute(
                    "INSERT INTO schema_version (version, name, applied_at) "
                    "VALUES (:version, :name, :applied_at)",
                    {
                        "version": migration.version,
                        "name": migration.name,
                        "applied_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
                    },
                )
        except MigrationError:
            raise
        except Exception as exc:
            raise MigrationError(
                f"migration {migration.path.name} failed and was rolled back: {exc}"
            ) from exc
        done.append(migration)
    return done
