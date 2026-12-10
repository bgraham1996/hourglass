"""Shared test setup."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def isolated_config(tmp_path_factory, monkeypatch):
    """Never read the user's real ~/.config/hourglass/config.toml: point at a missing file.

    Tests that want settings write their own file and set HOURGLASS_CONFIG to it.
    """
    missing = tmp_path_factory.mktemp("config") / "config.toml"
    monkeypatch.setenv("HOURGLASS_CONFIG", str(missing))
    return missing


PG_URL_ENV = "HOURGLASS_TEST_PG_URL"


@pytest.fixture
def pg_url():
    """The test Postgres URL, or skip. Only ever touched through throwaway schemas."""
    import os

    url = os.environ.get(PG_URL_ENV)
    if not url:
        pytest.skip(f"set {PG_URL_ENV} to run the Postgres tests")
    pytest.importorskip("psycopg", reason="install the db extra: uv run --extra db pytest")
    return url


@pytest.fixture
def pg_schema(pg_url):
    """A fresh, uniquely named schema in the test database, dropped afterwards.

    Only the schema this fixture created is ever dropped, so the test database can
    hold other data safely.
    """
    import uuid

    from libs.db import connect

    name = f"hg_test_{uuid.uuid4().hex[:12]}"
    admin = connect(pg_url)
    admin.execute(f'CREATE SCHEMA "{name}"')
    try:
        yield name
    finally:
        admin.execute(f'DROP SCHEMA "{name}" CASCADE')
        admin.close()


@pytest.fixture
def pg_db(pg_url, pg_schema):
    """An initialised hourglass database in a throwaway Postgres schema."""
    from app.db import init_database
    from libs.db import connect

    db = connect(pg_url, schema=pg_schema)
    init_database(db)
    yield db
    db.close()
