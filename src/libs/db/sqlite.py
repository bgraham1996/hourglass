"""SQLite adapter for the `Database` protocol — stdlib `sqlite3`, zero config.

Sensible defaults: foreign keys on, WAL for file databases, rows as plain dicts.

Transaction model: connections are opened with `autocommit=True` (Python 3.12+),
so the driver never opens implicit transactions behind our back. A statement run
outside `transaction()` commits on its own; inside `transaction()` everything
runs in one explicit `BEGIN … COMMIT`, rolled back as a unit on error.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .base import Params, Row


def _dict_row(cursor: sqlite3.Cursor, values: tuple) -> Row:
    return {col[0]: value for col, value in zip(cursor.description, values, strict=True)}


def open_connection(path: str | Path = ":memory:") -> sqlite3.Connection:
    """Open a tuned raw `sqlite3` connection (dict rows, FKs on, WAL, explicit transactions)."""
    conn = sqlite3.connect(str(path), autocommit=True)
    conn.row_factory = _dict_row
    conn.execute("PRAGMA foreign_keys = ON")
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


class SQLiteDatabase:
    """`Database` implementation backed by a SQLite file (or `:memory:`)."""

    dialect = "sqlite"

    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        self._conn = open_connection(self.path)
        self._depth = 0  # transaction nesting depth; inner blocks join the outer one

    def __repr__(self) -> str:
        return f"SQLiteDatabase({self.path!r})"

    @property
    def in_transaction(self) -> bool:
        return self._conn.in_transaction

    def execute(self, sql: str, params: Params = ()) -> int:
        """Run a statement; return affected rows. Commits immediately unless inside `transaction()`."""
        return self._conn.execute(sql, params).rowcount

    def query(self, sql: str, params: Params = ()) -> list[Row]:
        """Run a statement and return all rows as dicts."""
        return self._conn.execute(sql, params).fetchall()

    @contextmanager
    def transaction(self) -> Iterator[SQLiteDatabase]:
        """Run the block in one transaction: commit on success, roll back on error.

        Nested calls join the outermost transaction (no savepoints), so an error
        anywhere rolls back the whole unit.
        """
        if self._depth:
            self._depth += 1
            try:
                yield self
            finally:
                self._depth -= 1
            return

        self._conn.execute("BEGIN")
        self._depth = 1
        try:
            yield self
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            try:
                self._conn.execute("COMMIT")
            except BaseException:
                # e.g. a deferred FK violation: SQLite leaves the transaction open.
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise
        finally:
            self._depth = 0

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> SQLiteDatabase:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
