"""Zero-config SQLite helper — a reach-for-it prototype database.

Thin convenience layer over the stdlib `sqlite3`: sensible defaults (row access
by name, foreign keys on, WAL), a context-managed transaction, and one-line
query/execute helpers. No third-party dependencies.

Transaction model: connections are opened with `autocommit=True` (Python 3.12+),
so the driver never opens implicit transactions behind our back. A statement run
outside `transaction()` commits on its own; inside `transaction()` everything
runs in one explicit `BEGIN … COMMIT`, rolled back as a unit on error.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    """Open a tuned SQLite connection (named-row access, FKs on, WAL, explicit transactions)."""
    conn = sqlite3.connect(str(path), autocommit=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


class SQLite:
    """A small, ergonomic wrapper around a SQLite database file."""

    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        self._conn = connect(self.path)
        self._depth = 0  # transaction nesting depth; inner blocks join the outer one

    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        """Run a statement. Commits immediately unless inside `transaction()`."""
        return self._conn.execute(sql, params)

    def query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        """Run a SELECT and return all rows."""
        return list(self._conn.execute(sql, params).fetchall())

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run the block in one transaction: commit on success, roll back on error.

        Nested calls join the outermost transaction (no savepoints), so an error
        anywhere rolls back the whole unit.
        """
        if self._depth:
            self._depth += 1
            try:
                yield self._conn
            finally:
                self._depth -= 1
            return

        self._conn.execute("BEGIN")
        self._depth = 1
        try:
            yield self._conn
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
