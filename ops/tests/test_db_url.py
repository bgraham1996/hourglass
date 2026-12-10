"""Tests for `libs.db.connect` / `sqlite_path` URL handling."""

from __future__ import annotations

from pathlib import Path

import pytest

from libs.db import Database, SQLiteDatabase, connect, sqlite_path


@pytest.mark.parametrize("url", ["sqlite://", "sqlite:///", "sqlite:///:memory:"])
def test_memory_urls(url):
    assert sqlite_path(url) == ":memory:"


def test_relative_and_absolute_paths():
    assert sqlite_path("sqlite:///data/app.db") == "data/app.db"
    assert sqlite_path("sqlite:////var/tmp/app.db") == "/var/tmp/app.db"


def test_tilde_is_expanded(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert sqlite_path("sqlite:///~/x/app.db") == str(tmp_path / "x" / "app.db")


def test_percent_encoded_path():
    assert sqlite_path("sqlite:////tmp/my%20dir/app.db") == "/tmp/my dir/app.db"


def test_host_is_rejected():
    with pytest.raises(ValueError):
        sqlite_path("sqlite://host/app.db")


def test_connect_sqlite_creates_parent_dirs(tmp_path):
    target = tmp_path / "nested" / "deeper" / "app.db"
    db = connect(f"sqlite:///{target}")
    try:
        assert isinstance(db, SQLiteDatabase) and isinstance(db, Database)
        db.execute("CREATE TABLE t (v TEXT)")
        assert target.is_file()
    finally:
        db.close()


def test_connect_memory():
    db = connect("sqlite://")
    try:
        assert db.query("SELECT 1 AS one") == [{"one": 1}]
    finally:
        db.close()


@pytest.mark.parametrize("url", ["postgresql://u@localhost/db", "postgres://u@localhost/db"])
def test_postgres_urls_go_to_the_postgres_adapter(url, monkeypatch):
    """Dispatch only: a stand-in adapter, so no test ever connects to a real server here."""
    import libs.db.postgres as pg

    opened = []

    class FakeAdapter:
        def __init__(self, url, *, schema=None):
            opened.append((url, schema))

    monkeypatch.setattr(pg, "PostgresDatabase", FakeAdapter)
    assert isinstance(connect(url, schema="hg"), FakeAdapter)
    assert opened == [(url, "hg")]


@pytest.mark.parametrize("url", ["mysql://u@h/db", "app.db", ""])
def test_unknown_scheme_rejected(url):
    with pytest.raises(ValueError):
        connect(url)
