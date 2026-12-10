"""Postgres adapter for the `Database` protocol — psycopg 3 (`uv sync --extra db`).

Same contract as `SQLiteDatabase`:
- SQL is written with named `:name` parameters; `translate()` turns them into
  psycopg's `%(name)s` (and `?` into `%s` for positional params), leaving `::casts`,
  string literals, quoted identifiers and comments alone, and escaping literal `%`.
- Rows come back as plain dicts. Values are the driver's own types (UUID columns
  give `uuid.UUID`, TIMESTAMPTZ gives aware `datetime`); repositories accept both
  those and SQLite's TEXT.
- The connection is in autocommit mode, so a statement outside `transaction()`
  commits on its own; `transaction()` issues explicit `BEGIN`/`COMMIT`/`ROLLBACK`,
  and nested blocks join the outer one.

`schema` sets the connection's `search_path` to that one schema, so unqualified
table names (`timers`, `tags`, `schema_version`, …) resolve there and never touch
other schemas such as `public`. If the schema doesn't exist, CREATE TABLE fails
rather than landing somewhere else.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from .base import Params, Row

IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


def translate(sql: str, positional: bool = False) -> str:
    """`:name` → `%(name)s` (or `?` → `%s`), outside literals, identifiers and comments.

    Every literal `%` is doubled, because psycopg reads `%` as a placeholder marker
    wherever it appears once parameters are passed.
    """
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        c = sql[i]
        if c in ("'", '"'):  # string literal or quoted identifier ('' / "" escape themselves)
            j = i + 1
            while j < n:
                if sql[j] == c:
                    if j + 1 < n and sql[j + 1] == c:
                        j += 2
                        continue
                    break
                j += 1
            out.append(sql[i:j + 1].replace("%", "%%"))
            i = j + 1
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            j = n if j == -1 else j
            out.append(sql[i:j].replace("%", "%%"))
            i = j
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            j = n if j == -1 else j + 2
            out.append(sql[i:j].replace("%", "%%"))
            i = j
        elif sql.startswith("::", i):
            out.append("::")
            i += 2
        elif c == ":" and i + 1 < n and (sql[i + 1].isalpha() or sql[i + 1] == "_"):
            j = i + 1
            while j < n and (sql[j].isalnum() or sql[j] == "_"):
                j += 1
            out.append(f"%({sql[i + 1:j]})s")
            i = j
        elif c == "?" and positional:
            out.append("%s")
            i += 1
        elif c == "%":
            out.append("%%")
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def mask_password(url: str) -> str:
    """The URL with any password replaced by `***` (for messages and reprs)."""
    parts = urlsplit(url)
    if parts.password is None:
        return url
    netloc = parts.netloc.replace(f":{parts.password}@", ":***@", 1)
    return urlunsplit(parts._replace(netloc=netloc))


class PostgresDatabase:
    """`Database` implementation backed by a Postgres connection (psycopg 3)."""

    dialect = "postgres"

    def __init__(self, url: str, *, schema: str | None = None) -> None:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError:
            raise RuntimeError(
                "Postgres needs psycopg: install hourglass with the db extra, e.g. "
                "`uv tool install --editable '.[db]'` (or `uv sync --extra db`)"
            ) from None
        if schema is not None and not IDENTIFIER.match(schema):
            raise ValueError(f"not a valid schema name: {schema!r} "
                             "(letters, digits and _, starting with a letter or _)")
        self.url = url
        self.schema = schema
        self._conn = psycopg.connect(url, autocommit=True, row_factory=dict_row)
        self._depth = 0
        if schema is not None:
            from psycopg import sql

            self._conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))

    def __repr__(self) -> str:
        schema = f", schema={self.schema!r}" if self.schema else ""
        return f"PostgresDatabase({mask_password(self.url)!r}{schema})"

    @property
    def in_transaction(self) -> bool:
        from psycopg.pq import TransactionStatus

        return self._conn.info.transaction_status != TransactionStatus.IDLE

    def _run(self, sql: str, params: Params):
        if not params:  # no parameters: psycopg sends the text as-is (a literal % is fine)
            return self._conn.execute(sql)
        positional = not hasattr(params, "keys")
        args: Any = list(params) if positional else dict(params)
        return self._conn.execute(translate(sql, positional), args)

    def execute(self, sql: str, params: Params = ()) -> int:
        """Run a statement; return affected rows. Commits immediately unless inside `transaction()`."""
        return self._run(sql, params).rowcount

    def query(self, sql: str, params: Params = ()) -> list[Row]:
        """Run a statement and return all rows as dicts."""
        return self._run(sql, params).fetchall()

    @contextmanager
    def transaction(self) -> Iterator[PostgresDatabase]:
        """Run the block in one transaction: commit on success, roll back on error.

        Nested calls join the outermost transaction (no savepoints).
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
                if self.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise
        finally:
            self._depth = 0

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> PostgresDatabase:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
