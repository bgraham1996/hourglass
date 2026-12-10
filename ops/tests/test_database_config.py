"""Choosing the database from the config file, migrations on demand, copying a
history between databases, and the timer_log view.

The SQLite parts always run; the Postgres parts need HOURGLASS_TEST_PG_URL.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import uuid

import pytest

from app.cli import main
from app.config import ConfigError, Settings, parse_settings
from app.db import (
    DEFAULT_SCHEMA,
    DatabaseSetupError,
    copy_database,
    database_url,
    init_database,
    open_database,
    pending_migrations,
    table_counts,
)
from app.repository import TimerRepository
from app.service import TimerService
from libs.db import connect

T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)


class FakeClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += dt.timedelta(**kw)


# ---------------------------------------------------------------- settings

def test_database_settings_parse_and_round_trip():
    s = parse_settings({"database": {"url": "postgresql://ben@host/work", "schema": "hg_work"}})
    assert (s.url, s.schema) == ("postgresql://ben@host/work", "hg_work")
    import tomllib
    assert parse_settings(tomllib.loads(s.to_toml())) == s
    default = Settings()
    assert (default.url, default.schema) == (None, "hourglass")
    assert '# url = "postgresql://' in default.to_toml()          # unset: commented out
    assert parse_settings(tomllib.loads(default.to_toml())) == default


@pytest.mark.parametrize("table, message", [
    ({"url": "mysql://x"}, "sqlite:// or postgresql://"),
    ({"url": 5}, "sqlite:// or postgresql://"),
    ({"schema": "my-schema"}, "plain schema name"),
    ({"schema": 'x"; drop'}, "plain schema name"),
    ({"host": "x"}, "unknown key"),
])
def test_bad_database_settings(table, message):
    with pytest.raises(ConfigError, match=message):
        parse_settings({"database": table})


def test_url_precedence():
    configured = Settings(url="postgresql://ben@host/work")
    assert database_url({"HOURGLASS_DB_URL": "sqlite:///env.db"}, configured) == "sqlite:///env.db"
    assert database_url({}, configured) == "postgresql://ben@host/work"
    assert database_url({"XDG_DATA_HOME": "/data"}, Settings()).endswith("/data/hourglass/hourglass.db")


def test_config_command_masks_a_password(isolated_config):
    isolated_config.write_text('[database]\nurl = "postgresql://ben:hunter2@host/work"\n')
    out = io.StringIO()
    main(["config"], out=out, err=io.StringIO())
    text = out.getvalue()
    assert "hunter2" not in text and 'url = "postgresql://ben:***@host/work"' in text
    assert "warning: [database] url contains a password" in text


def test_cli_uses_the_configured_sqlite_url(tmp_path, isolated_config, monkeypatch):
    monkeypatch.delenv("HOURGLASS_DB_URL", raising=False)
    db_file = tmp_path / "from-config.db"
    isolated_config.write_text(f'[database]\nurl = "sqlite:///{db_file}"\n')
    out = io.StringIO()
    main(["db", "info"], out=out, err=io.StringIO())
    assert f"sqlite:///{db_file}  (config [database] url)" in out.getvalue()
    main(["start", "x"], out=io.StringIO(), err=io.StringIO())
    assert db_file.exists()


# ---------------------------------------------------------------- migrations on demand

def test_pending_migrations_and_dry_run(tmp_path):
    url = f"sqlite:///{tmp_path / 'h.db'}"
    db = open_database(url, migrate_schema=False)
    assert [m.version for m in pending_migrations(db)] == [1, 2, 3, 4, 5, 6]
    db.close()
    out = io.StringIO()
    main(["--db", url, "db", "migrate", "--dry-run"], out=out, err=io.StringIO())
    assert "-- would apply 001_init" in out.getvalue() and "CREATE VIEW timer_log" in out.getvalue()
    err = io.StringIO()
    assert main(["--db", url, "db", "migrate"], out=io.StringIO(), err=err) == 1
    assert "run `hourglass db init`" in err.getvalue()
    main(["--db", url, "db", "init"], out=io.StringIO(), err=io.StringIO())
    out = io.StringIO()
    main(["--db", url, "db", "migrate"], out=out, err=io.StringIO())
    assert "nothing to migrate" in out.getvalue()


# ---------------------------------------------------------------- copy

def seed(db) -> TimerService:
    """A small history with everything copy has to carry over."""
    clock = FakeClock()
    svc = TimerService(TimerRepository(db, clock=clock), Settings(pomodoro=True))
    master = svc.start("session", minutes=0, project="HG", tags=["deep"])
    clock.advance(minutes=5)
    svc.start("review", minutes=20, parent=master.id, tags=["code"])
    clock.advance(minutes=10)
    svc.start("side", minutes=0)
    clock.advance(minutes=1)
    svc.start_break()                     # stops 'side', pauses the rest (paused_by)
    svc.save_template("deep", minutes=90, tags=["writing"], project="HG", child=True,
                      quick_key="d")
    db.execute("UPDATE projects SET name = 'hourglass' WHERE code = 'HG'")
    return svc


def snapshot(db) -> dict:
    """Everything stored, in a backend-neutral form."""
    svc = TimerService(TimerRepository(db, clock=FakeClock()))
    timers = svc.repo.list_between(T0 - dt.timedelta(days=1), T0 + dt.timedelta(days=1))
    return {
        "timers": sorted((str(t.id), t.name, t.state, t.kind, t.project, t.tags,
                          str(t.parent_id), str(t.paused_by), t.planned_duration,
                          [(s.started_at, s.ended_at) for s in t.segments], t.ended_at)
                         for t in timers),
        "projects": db.query("SELECT code, name FROM projects ORDER BY code"),
        "tags": svc.tags(),
        "templates": svc.templates(),
    }


def test_copy_sqlite_to_sqlite(tmp_path):
    source = open_database(f"sqlite:///{tmp_path / 'a.db'}")
    seed(source)
    target = connect(f"sqlite:///{tmp_path / 'b.db'}")      # not set up: copy does it
    copied = copy_database(source, target)
    assert copied == {"projects": 1, "tags": 2, "timers": 4, "timer_segments": 4,
                      "timer_tags": 2, "templates": 1}
    assert snapshot(target) == snapshot(source)
    with pytest.raises(DatabaseSetupError, match="already has hourglass data"):
        copy_database(source, target)
    source.close(); target.close()


def test_cli_copy(tmp_path):
    src, dst = f"sqlite:///{tmp_path / 'a.db'}", f"sqlite:///{tmp_path / 'b.db'}"
    seed(open_database(src))
    out = io.StringIO()
    assert main(["--db", src, "db", "copy", "--to", dst], out=out, err=io.StringIO()) == 0
    assert out.getvalue().startswith("copied 1 projects, 2 tags, 4 timers")
    err = io.StringIO()
    assert main(["--db", src, "db", "copy", "--to", dst], out=io.StringIO(), err=err) == 1
    assert "already has hourglass data" in err.getvalue()


def test_copy_into_postgres_and_back(tmp_path, pg_url, pg_schema):
    source = open_database(f"sqlite:///{tmp_path / 'a.db'}")
    seed(source)
    pg = connect(pg_url, schema=pg_schema)
    copy_database(source, pg)
    assert snapshot(pg) == snapshot(source)
    back = connect(f"sqlite:///{tmp_path / 'c.db'}")
    copy_database(pg, back)
    assert snapshot(back) == snapshot(source)
    source.close(); pg.close(); back.close()


def test_copy_refuses_a_foreign_schema(tmp_path, pg_url, pg_schema):
    source = open_database(f"sqlite:///{tmp_path / 'a.db'}")
    pg = connect(pg_url, schema=pg_schema)
    pg.execute("CREATE TABLE customers (id int)")
    with pytest.raises(DatabaseSetupError, match="aren't hourglass's"):
        copy_database(source, pg)
    source.close(); pg.close()


# ---------------------------------------------------------------- Postgres schema handling

def test_postgres_defaults_to_the_hourglass_schema(pg_url, monkeypatch):
    import libs.db.postgres as pg

    seen = []

    class Spy(pg.PostgresDatabase):
        def __init__(self, url, *, schema=None):
            seen.append(schema)
            raise RuntimeError("stop here")

    monkeypatch.setattr(pg, "PostgresDatabase", Spy)
    for settings, expected in ((None, DEFAULT_SCHEMA), (Settings(schema="work_hg"), "work_hg")):
        with pytest.raises(RuntimeError):
            open_database(pg_url, settings=settings)
        assert seen[-1] == expected


def test_init_creates_the_schema(pg_url):
    name = f"hg_test_{uuid.uuid4().hex[:12]}"
    db = connect(pg_url, schema=name)
    try:
        assert [m.version for m in init_database(db)] == [5, 6]
        assert db.query("SELECT current_schema() AS s") == [{"s": name}]
        assert all(n == 0 for n in table_counts(db).values())
    finally:
        db.execute(f'DROP SCHEMA "{name}" CASCADE')
        db.close()


# ---------------------------------------------------------------- the timer_log view

def view_rows(db):
    rows = db.query("SELECT name, project_code, running_seconds, tags FROM timer_log "
                    "ORDER BY started_at, name")
    return [(r["name"], r["project_code"], r["running_seconds"],
             json.loads(r["tags"]) if isinstance(r["tags"], str) else list(r["tags"]))
            for r in rows]


def test_timer_log_view_sqlite(tmp_path):
    db = open_database(f"sqlite:///{tmp_path / 'a.db'}")
    seed(db)
    db.execute("UPDATE timer_segments SET ended_at = started_at WHERE ended_at IS NULL")
    rows = view_rows(db)
    assert rows[0] == ("session", "HG", 16 * 60, ["deep"])
    assert ("review", "HG", 11 * 60, ["code"]) in rows
    db.close()


def test_timer_log_view_postgres(pg_db):
    seed(pg_db)
    pg_db.execute("UPDATE timer_segments SET ended_at = started_at WHERE ended_at IS NULL")
    assert view_rows(pg_db)[0] == ("session", "HG", 16 * 60, ["deep"])
