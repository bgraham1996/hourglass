"""The backend-neutral database interface every adapter implements.

Code above the adapters (repositories, the app) depends only on `Database`, never
on a driver, so swapping SQLite for Postgres is one new adapter class.

Portable-SQL conventions (see project/vault/wiki/db-layer.md):
- Use **named** parameters, `:name`, with a dict of params. Adapters whose driver
  uses another style (psycopg2's `%(name)s`) translate.
- Rows come back as plain `dict`s, never driver row types.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from typing import Any, Protocol, runtime_checkable

Params = Mapping[str, Any] | Sequence[Any]
Row = dict[str, Any]


@runtime_checkable
class Database(Protocol):
    def execute(self, sql: str, params: Params = ()) -> int:
        """Run a statement; return the affected row count (-1 if not applicable).

        Outside `transaction()` the statement commits on its own.
        """
        ...

    def query(self, sql: str, params: Params = ()) -> list[Row]:
        """Run a statement that returns rows (SELECT, or DML with RETURNING)."""
        ...

    def transaction(self) -> AbstractContextManager[Database]:
        """Group statements atomically: commit on success, roll back on error.

        Yields the database itself; nested calls join the outer transaction.
        """
        ...

    def close(self) -> None:
        ...
