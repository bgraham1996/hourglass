"""Pick and open a `Database` from a URL.

    sqlite://                       in-memory
    sqlite:///:memory:              in-memory
    sqlite:///relative/path.db      relative to the current directory
    sqlite:////absolute/path.db     absolute (note the 4th slash)
    sqlite:///~/data/app.db         home-relative (~ is expanded)
    postgresql://user@host/dbname   Postgres (not implemented yet)

The SQLite forms follow the SQLAlchemy convention so URLs are familiar and
portable. Parent directories of a SQLite file are created on demand.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote, urlsplit

from .base import Database
from .sqlite import SQLiteDatabase

MEMORY = ":memory:"


def sqlite_path(url: str) -> str:
    """Resolve a `sqlite://` URL to a filesystem path (or `:memory:`)."""
    parts = urlsplit(url)
    if parts.scheme != "sqlite":
        raise ValueError(f"not a sqlite URL: {url!r}")
    if parts.netloc:
        raise ValueError(f"sqlite URLs take no host — use sqlite:///path (got {url!r})")
    raw = unquote(parts.path)
    if raw in ("", "/", f"/{MEMORY}"):
        return MEMORY
    # Strip exactly one leading slash: "/rel.db" -> "rel.db", "//abs.db" -> "/abs.db".
    return str(Path(raw[1:]).expanduser())


def connect(url: str) -> Database:
    """Open the database the URL points at."""
    scheme = urlsplit(url).scheme
    if scheme == "sqlite":
        path = sqlite_path(url)
        if path != MEMORY:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        return SQLiteDatabase(path)
    if scheme in ("postgresql", "postgres"):
        raise NotImplementedError(
            "Postgres backend not implemented yet (dev item: Postgres backend)"
        )
    raise ValueError(f"unsupported database URL scheme {scheme!r} in {url!r}")
