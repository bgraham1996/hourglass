"""Settings from the config file (app/config.py) and how the CLI/TUI/service use them."""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import time

import pytest
from textual.widgets import Input

from app.cli import main
from app.config import ConfigError, Settings, config_path, load_settings, parse_settings
from app.db import open_database
from app.repository import TimerRepository
from app.service import TimerService
from app.tui import HourglassApp, NewTimerScreen
from timer import TimerKind

T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)

CUSTOM = """
[timers]
focus_minutes = 50
short_break_minutes = 10
long_break_minutes = 30
long_break_every = 2
"""


class FakeClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += dt.timedelta(**kw)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def custom(isolated_config):
    isolated_config.write_text(CUSTOM)
    return isolated_config


# ------------------------------------------------------------------ loading

def test_missing_file_means_defaults(isolated_config):
    assert not isolated_config.exists()
    assert load_settings() == Settings()


def test_config_path_precedence():
    assert config_path({"HOURGLASS_CONFIG": "/x/h.toml", "XDG_CONFIG_HOME": "/y"}).as_posix() == "/x/h.toml"
    assert config_path({"XDG_CONFIG_HOME": "/y"}).as_posix() == "/y/hourglass/config.toml"
    assert config_path({}).as_posix().endswith("/.config/hourglass/config.toml")


def test_full_file(custom):
    assert load_settings() == Settings(50, 10, 30, 2)


def test_partial_file_keeps_other_defaults():
    s = parse_settings({"timers": {"short_break_minutes": 3.5}})
    assert s == Settings(short_break_minutes=3.5)


@pytest.mark.parametrize("data, match", [
    ({"timers": {"short_break": 5}}, "unknown key"),
    ({"timer": {}}, "unknown section"),
    ({"timers": 5}, "must be a table"),
    ({"timers": {"long_break_minutes": 0}}, "> 0"),
    ({"timers": {"long_break_minutes": "15"}}, "> 0"),
    ({"timers": {"focus_minutes": True}}, "> 0"),
    ({"timers": {"long_break_every": 0}}, "≥ 1"),
    ({"timers": {"long_break_every": 2.5}}, "≥ 1"),
])
def test_invalid_settings(data, match):
    with pytest.raises(ConfigError, match=match):
        parse_settings(data)


def test_unparseable_toml(isolated_config):
    isolated_config.write_text("[timers\n")
    with pytest.raises(ConfigError, match="can't read config"):
        load_settings()


def test_to_toml_round_trips():
    s = Settings(50, 7.5, 30, 3)
    import tomllib

    assert parse_settings(tomllib.loads(s.to_toml())) == s


# ------------------------------------------------------------------ service

@pytest.fixture
def svc(clock):
    db = open_database("sqlite://")
    yield TimerService(TimerRepository(db, clock=clock), Settings(50, 10, 30, 2, pomodoro=True))
    db.close()


def test_service_uses_configured_lengths_and_cycle(svc, clock):
    assert svc.start("a").planned_duration == dt.timedelta(minutes=50)
    clock.advance(minutes=50)
    brk = svc.start_break()
    assert (brk.kind, brk.planned_duration) == (TimerKind.SHORT_BREAK, dt.timedelta(minutes=10))
    svc.start("b"); clock.advance(minutes=50)
    brk = svc.start_break()  # every 2nd pomodoro
    assert (brk.kind, brk.planned_duration) == (TimerKind.LONG_BREAK, dt.timedelta(minutes=30))


def test_explicit_minutes_still_win(svc):
    assert svc.start("a", minutes=5).planned_duration == dt.timedelta(minutes=5)
    assert svc.start_break(minutes=2).planned_duration == dt.timedelta(minutes=2)


def test_open_ended_still_works(svc):
    assert svc.start("a", minutes=None).planned_duration is None


# ------------------------------------------------------------------ CLI

@pytest.fixture(autouse=True)
def utc_local_time(monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def run(tmp_path, clock):
    url = f"sqlite:///{tmp_path / 'cli.db'}"

    def _run(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = main(["--db", url, *argv], clock=clock, out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    return _run


def test_cli_uses_config(run, custom):
    assert "remaining 50:00" in run("start", "write")[1]
    assert "remaining 10:00" in run("break", "--short")[1]  # free mode: a forced kind uses its length
    assert "remaining 05:00" in run("start", "-m", "5")[1]


def test_cli_config_command(run, custom, tmp_path):
    code, out, _ = run("config")
    assert code == 0
    assert f"# config file: {custom}" in out and "not found" not in out
    assert "short_break_minutes = 10" in out and "long_break_every = 2" in out
    assert not (tmp_path / "cli.db").exists()  # config doesn't touch the database


def test_cli_config_command_with_defaults(run):
    out = run("config")[1]
    assert "not found — using defaults" in out and "focus_minutes = 25" in out


def test_cli_bad_config_is_a_clean_error(run, isolated_config):
    isolated_config.write_text("[timers]\nshort_break_minutes = -1\n")
    code, out, err = run("status")
    assert code == 1 and out == ""
    assert err.startswith("hourglass: ") and "short_break_minutes" in err


# ------------------------------------------------------------------ TUI

def test_tui_new_dialog_and_cycle_use_settings(svc):
    class Quiet(HourglassApp):
        def notify(self, *a, **kw) -> None:
            pass

    async def scenario():
        app = Quiet(svc, notifier=None)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert "0 of 2 done" in str(app.query_one("#cycle").content)
            await pilot.press("n")
            assert isinstance(app.screen, NewTimerScreen)
            assert app.screen.query_one("#minutes", Input).value == "50"

    asyncio.run(scenario())


# ------------------------------------------------------------------ [ui] theme

def test_sections_cover_every_setting():
    from dataclasses import fields

    from app.config import SECTIONS

    plain = sorted(f.name for f in fields(Settings) if f.name != "templates")  # [templates.<key>] tables
    assert sorted(k for keys in SECTIONS.values() for k in keys) == plain


def test_theme_setting():
    assert Settings().theme == "hourglass"
    assert parse_settings({"ui": {"theme": "terminal"}}) == Settings(theme="terminal")
    s = Settings(50, 7.5, 30, 3, "terminal")
    import tomllib

    assert parse_settings(tomllib.loads(s.to_toml())) == s
    assert '[ui]\ntheme = "terminal"' in s.to_toml()


@pytest.mark.parametrize("data, match", [
    ({"ui": {"theme": "solarized"}}, "must be one of 'hourglass', 'terminal'"),
    ({"ui": {"theme": 1}}, "must be one of"),
    ({"ui": {"colour": "x"}}, r"unknown key\(s\) \['colour'\] in \[ui\]"),
    ({"ui": "terminal"}, r"\[ui\] must be a table"),
])
def test_invalid_theme(data, match):
    with pytest.raises(ConfigError, match=match):
        parse_settings(data)


def test_cli_config_shows_theme(run):
    assert '[ui]\ntheme = "hourglass"' in run("config")[1]


@pytest.mark.parametrize("setting, textual_theme, ansi", [
    ("hourglass", "hourglass", False),
    ("terminal", "hourglass-terminal", True),
])
def test_tui_theme_follows_setting(clock, setting, textual_theme, ansi):
    db = open_database("sqlite://")
    svc = TimerService(TimerRepository(db, clock=clock), Settings(theme=setting))

    class Quiet(HourglassApp):
        def notify(self, *a, **kw) -> None:
            pass

    async def scenario():
        app = Quiet(svc, notifier=None)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert app.theme == textual_theme
            assert app.native_ansi_color is ansi  # ANSI theme: colours pass through to the terminal
            svc.start("a"); app.sync()
            await pilot.press("b")  # break state styles
            await pilot.press("n")  # dialog styles
            assert isinstance(app.screen, NewTimerScreen)

    try:
        asyncio.run(scenario())
    finally:
        db.close()
