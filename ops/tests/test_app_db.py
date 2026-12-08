"""Tests for hourglass's database settings (app/db.py)."""

from __future__ import annotations

from pathlib import Path

from app.db import DB_URL_ENV, database_url, default_db_url, open_database
from libs.db import sqlite_path


def test_env_var_wins():
    assert database_url({DB_URL_ENV: "sqlite://"}) == "sqlite://"


def test_default_uses_xdg_data_home(tmp_path):
    url = database_url({"XDG_DATA_HOME": str(tmp_path)})
    assert Path(sqlite_path(url)) == tmp_path.resolve() / "hourglass" / "hourglass.db"


def test_default_falls_back_to_local_share(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    url = default_db_url({})
    assert Path(sqlite_path(url)) == tmp_path.resolve() / ".local" / "share" / "hourglass" / "hourglass.db"


def test_open_database_explicit_url_and_env(monkeypatch, tmp_path):
    db = open_database("sqlite://")
    assert db.query("SELECT 1 AS one") == [{"one": 1}]
    db.close()

    target = tmp_path / "env.db"
    monkeypatch.setenv(DB_URL_ENV, f"sqlite:///{target}")
    db = open_database()
    db.execute("CREATE TABLE t (v TEXT)")
    db.close()
    assert target.is_file()
