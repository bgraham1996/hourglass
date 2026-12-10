"""Timer templates: the model, config defaults, storage, service rules, CLI and TUI."""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import shutil
import tomllib

import pytest
from textual.widgets import Input, OptionList

from app.cli import main
from app.config import ConfigError, Settings, parse_settings
from app.db import MIGRATIONS_DIR, open_database
from app.repository import TemplateRepository, TimerRepository
from app.service import TimerError, TimerService
from app.templates import (
    RESERVED_KEYS,
    TemplateError,
    check_quick_keys,
    from_mapping,
    make_template,
    merge,
    to_toml,
)
from app.tui import HourglassApp, TemplateDialog, TemplatePicker, Tick
from libs.db import connect, migrate
from timer import TimerKind, TimerState

T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)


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
def db():
    database = open_database("sqlite://")
    yield database
    database.close()


@pytest.fixture
def repo(db, clock):
    return TimerRepository(db, clock=clock)


DEFAULTS = parse_settings({"templates": {
    "deep": {"name": "deep work", "minutes": 90, "tags": ["writing"], "project": "HG",
             "quick_key": "d"},
    "coffee": {"kind": "break", "minutes": 10},
}})


@pytest.fixture
def svc(repo):
    return TimerService(repo, DEFAULTS)


# ---------------------------------------------------------------- model

def test_make_template_normalises():
    t = make_template("deep", minutes=0, tags=[" a ", "a", "", "b"], project="  HG ", quick_key="")
    assert (t.name, t.minutes, t.tags, t.project, t.quick_key) == ("deep", None, ("a", "b"), "HG", None)
    assert make_template("x", minutes=2.5).minutes == 2.5


@pytest.mark.parametrize("kwargs, message", [
    ({"key": "has space"}, "template key"),
    ({"key": "-dash"}, "template key"),
    ({"key": "x" * 33}, "template key"),
    ({"key": "k", "minutes": -1}, "minutes must be"),
    ({"key": "k", "minutes": True}, "minutes must be"),
    ({"key": "k", "kind": "nap"}, "kind must be"),
    ({"key": "k", "kind": "break", "child": True}, "can't be a child"),
    ({"key": "k", "quick_key": "dd"}, "single character"),
    ({"key": "k", "quick_key": "s"}, "already a TUI key"),
    ({"key": "k", "quick_key": " "}, "already a TUI key"),
])
def test_make_template_rejects(kwargs, message):
    with pytest.raises(TemplateError, match=message):
        make_template(**kwargs)


def test_reserved_keys_cover_the_tuis_main_bindings():
    singles = {b.key for b in HourglassApp.BINDINGS if len(b.key) == 1} | {" "}
    assert singles <= RESERVED_KEYS


def test_from_mapping_checks_types_and_keys():
    with pytest.raises(TemplateError, match="unknown key"):
        from_mapping("x", {"lenght": 5})
    with pytest.raises(TemplateError, match="tags must be a list"):
        from_mapping("x", {"tags": "writing"})
    with pytest.raises(TemplateError, match="list of strings"):
        from_mapping("x", {"tags": [1]})
    with pytest.raises(TemplateError, match="child must be a bool"):
        from_mapping("x", {"child": 1})
    assert from_mapping("x", {}).source == "config"


@pytest.mark.parametrize("template", [
    make_template("a"),
    make_template("b", name='say "hi" \\ there', minutes=2.5, tags=["x y", "z"], project="P Q",
                  kind="break", quick_key="9"),
    make_template("c", minutes=25, child=True),
])
def test_toml_round_trip(template):
    data = tomllib.loads(to_toml(template))
    assert from_mapping(template.key, data["templates"][template.key]) == template


def test_merge_database_wins_and_takes_quick_keys():
    config = [make_template("deep", minutes=90, quick_key="d", source="config"),
              make_template("zen", quick_key="z", source="config")]
    db = [make_template("deep", minutes=60), make_template("alpha", quick_key="z")]
    merged = merge(db, config)
    assert [t.key for t in merged] == ["alpha", "deep", "zen"]
    assert merged[1].minutes == 60 and merged[1].source == "db"
    assert merged[2].quick_key is None  # clashed with the database template 'alpha'


def test_check_quick_keys():
    with pytest.raises(TemplateError, match="used by both 'a' and 'b'"):
        check_quick_keys([make_template("a", quick_key="x"), make_template("b", quick_key="x")])


# ---------------------------------------------------------------- config

def test_config_templates_parse_and_round_trip():
    assert [t.key for t in DEFAULTS.templates] == ["coffee", "deep"]
    assert all(t.source == "config" for t in DEFAULTS.templates)
    assert parse_settings(tomllib.loads(DEFAULTS.to_toml())) == DEFAULTS
    assert "[templates.deep]" in DEFAULTS.to_toml()


@pytest.mark.parametrize("data, message", [
    ({"templates": {"x": {"minutes": -5}}}, "minutes must be"),
    ({"templates": {"x": 5}}, r"\[templates.x\] must be a table"),
    ({"templates": {"a": {"quick_key": "x"}, "b": {"quick_key": "x"}}}, "used by both"),
    ({"templates": {"bad key": {}}}, "template key"),
])
def test_bad_config_templates(data, message):
    with pytest.raises(ConfigError, match=message):
        parse_settings(data)


# ---------------------------------------------------------------- storage

def test_repository_crud(db):
    tr = TemplateRepository(db)
    t = make_template("deep", name="deep work", minutes=2.5, tags=["a", "b"], project="HG",
                      kind="focus", child=True, quick_key="x")
    tr.save(t)
    assert tr.get("deep") == t and tr.list() == [t]
    assert db.query("SELECT code FROM projects") == [{"code": "HG"}]
    tr.save(make_template("deep", minutes=None))
    assert tr.get("deep").minutes is None and tr.get("deep").tags == ()
    assert tr.delete("deep") and tr.get("deep") is None and not tr.delete("deep")


def test_quick_keys_unique_in_the_table(db):
    tr = TemplateRepository(db)
    tr.save(make_template("a", quick_key="x"))
    with pytest.raises(Exception):
        tr.save(make_template("b", quick_key="x"))


def test_migration_005_on_an_existing_database(tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    for f in sorted(MIGRATIONS_DIR.glob("00[1234]_*.sql")):
        shutil.copy(f, old / f.name)
    url = f"sqlite:///{tmp_path / 'h.db'}"
    conn = connect(url)
    migrate(conn, old)
    conn.close()
    database = open_database(url)
    try:
        assert TemplateRepository(database).list() == []
    finally:
        database.close()


# ---------------------------------------------------------------- service

def test_templates_merge_database_and_config(svc):
    assert [(t.key, t.source) for t in svc.templates()] == [("coffee", "config"), ("deep", "config")]
    svc.edit_template("deep", minutes=60)          # editing a default stores an override
    deep = svc.template("deep")
    assert (deep.source, deep.minutes, deep.name, deep.quick_key) == ("db", 60, "deep work", "d")
    svc.delete_template("deep")                     # the default shows again
    assert svc.template("deep").minutes == 90


def test_template_errors(svc):
    with pytest.raises(TimerError, match="no template 'nope'"):
        svc.template("nope")
    with pytest.raises(TimerError, match="default from the config file"):
        svc.delete_template("coffee")
    with pytest.raises(TimerError, match="no template 'nope'"):
        svc.delete_template("nope")
    with pytest.raises(TimerError, match="used by both"):
        svc.save_template("other", quick_key="d")   # 'deep' (config) has it
    with pytest.raises(TimerError, match="template key"):
        svc.save_template("bad key")


def test_start_template_with_overrides(svc, repo):
    t = svc.start_template("deep")
    assert (t.name, t.planned_duration, t.tags, t.project) == (
        "deep work", dt.timedelta(minutes=90), ["writing"], "HG")
    t = svc.start_template("deep", name="chapter 3", minutes=30, tags=["extra"], project="book")
    assert (t.name, t.planned_duration, t.project) == ("chapter 3", dt.timedelta(minutes=30), "book")
    assert sorted(t.tags) == ["extra", "writing"]     # extra tags are added
    assert svc.start_template("deep", minutes=None).planned_duration is None


def test_open_ended_template_ignores_focus_minutes(repo):
    svc = TimerService(repo, Settings(focus_minutes=40))
    svc.save_template("open")
    assert svc.start_template("open").planned_duration is None


def test_break_template(svc, repo, clock):
    work = svc.start("work"); clock.advance(minutes=5)
    brk = svc.start_template("coffee")
    assert (brk.name, brk.kind, brk.planned_duration) == (
        "coffee", TimerKind.SHORT_BREAK, dt.timedelta(minutes=10))
    assert repo.get(work.id).state is TimerState.PAUSED


def test_child_template(svc, clock):
    svc.save_template("review", minutes=25, child=True)
    lone = svc.start_template("review")
    assert lone.parent_id is None                    # nothing running to go inside
    svc.stop(str(lone.id)); clock.advance(minutes=1)
    master = svc.start("session", minutes=0, project="HG"); clock.advance(minutes=1)
    child = svc.start_template("review")
    assert child.parent_id == master.id and child.project == "HG"
    assert svc.start_template("review", top=True).parent_id is None


def test_template_from_timer(svc, clock):
    with pytest.raises(TimerError, match="no timer to make a template from"):
        svc.template_from_timer("x")
    master = svc.start("session", minutes=0, project="HG", tags=["a"]); clock.advance(minutes=1)
    svc.start("review", minutes=20, parent=master.id)
    t = svc.template_from_timer("rev")                # the newest active timer
    assert (t.name, t.minutes, t.child, t.project) == ("review", 20, True, "HG")
    t = svc.template_from_timer("ses", str(master.id)[:8], quick_key="9")
    assert (t.name, t.minutes, t.tags, t.child, t.quick_key) == ("session", None, ("a",), False, "9")
    svc.stop_all()
    assert svc.template_from_timer("last").name == "review"  # nothing active: the last timer today


# ---------------------------------------------------------------- CLI

@pytest.fixture
def run(tmp_path, clock, isolated_config):
    isolated_config.write_text(DEFAULTS.to_toml())
    url = f"sqlite:///{tmp_path / 'cli.db'}"

    def _run(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = main(["--db", url, *argv], clock=clock, out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    return _run


def test_cli_templates_list_add_edit_rm(run):
    out = run("templates")[1]
    assert "coffee" in out and "(config)" in out
    code, out, _ = run("templates", "add", "standup", "daily standup", "-m", "15", "-t", "meeting",
                       "-P", "team", "--quick-key", "u")
    assert code == 0 and out.startswith("saved    standup  daily standup  15:00  @team  #meeting  key u")
    run("templates", "edit", "deep", "-m", "60", "--no-tags")
    lines = run("templates", "list")[1].splitlines()
    deep = next(line for line in lines if line.startswith("deep"))
    assert "1:00:00" in deep and "#" not in deep and "(db, overrides config)" in deep
    assert run("templates", "rm", "deep")[1] == "removed  deep\n"
    code, _, err = run("templates", "rm", "coffee")
    assert code == 1 and "default from the config file" in err


def test_cli_edit_flags(run):
    run("templates", "add", "r", "-m", "25", "-t", "a")
    out = run("templates", "edit", "r", "--child", "-t", "b", "-P", "X", "--name", "review")[1]
    assert "review  25:00  @X  #b  child" in out
    out = run("templates", "edit", "r", "--no-child", "-P", "", "--break")[1]
    assert "break" in out and "child" not in out and "@" not in out


def test_cli_start_from_template(run):
    out = run("start", "-T", "deep", "chapter 3", "-t", "extra")[1]
    assert "started  chapter 3" in out and "remaining 1:30:00" in out and "@HG" in out
    code, _, err = run("start", "-T", "nope")
    assert code == 1 and "no template 'nope'" in err


def test_cli_save_and_export(run, clock):
    run("start", "write", "-m", "45", "-P", "book", "-t", "draft")
    out = run("templates", "save", "write", "--quick-key", "w")[1]
    assert out.startswith("saved    write  write  45:00  @book  #draft  key w")
    exported = run("templates", "export", "write")[1]
    assert parse_settings(tomllib.loads(exported)).templates == (make_template(
        "write", minutes=45, tags=["draft"], project="book", quick_key="w"),)
    assert "[templates.coffee]" in run("templates", "export")[1]


def test_cli_no_templates_message(tmp_path, clock):
    out = io.StringIO()
    main(["--db", f"sqlite:///{tmp_path / 'x.db'}", "templates"], clock=clock, out=out,
         err=io.StringIO())
    assert "no templates yet" in out.getvalue()


# ---------------------------------------------------------------- TUI

class RecordingApp(HourglassApp):
    def __init__(self, service: TimerService) -> None:
        super().__init__(service, notifier=lambda t, m: None)
        self.notes: list[tuple[str, str]] = []

    def bell(self) -> None:
        pass

    def notify(self, message, *, severity="information", **kw) -> None:
        self.notes.append((severity, message))


def drive(app, scenario) -> None:
    async def runner() -> None:
        async with app.run_test(size=(100, 40)) as pilot:
            await pilot.pause()
            await scenario(app, pilot)

    asyncio.run(runner())


def test_tui_picker_starts_a_template(svc):
    async def scenario(app, pilot):
        await pilot.press("t")
        assert isinstance(app.screen, TemplatePicker)
        options = app.screen.query_one(OptionList)
        assert [options.get_option_at_index(i).id for i in range(options.option_count)] == [
            "coffee", "deep"]
        await pilot.press("down", "enter")
        await pilot.pause()
        assert not isinstance(app.screen, TemplatePicker)
        assert app.timer is not None and app.timer.name == "deep work"

    drive(RecordingApp(svc), scenario)


def test_tui_add_edit_delete(svc):
    async def scenario(app, pilot):
        await pilot.press("t", "a")
        assert isinstance(app.screen, TemplateDialog)
        app.screen.query_one("#key", Input).value = "standup"
        app.screen.query_one("#minutes", Input).value = "15"
        app.screen.query_one("#tags", Input).value = "meeting, team"
        app.screen.query_one("#child", Tick).value = True
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, TemplatePicker)  # back in the picker
        saved = svc.template("standup")
        assert (saved.minutes, saved.tags, saved.child) == (15, ("meeting", "team"), True)

        await pilot.press("down", "down", "e")           # coffee, deep, standup
        assert isinstance(app.screen, TemplateDialog)
        assert app.screen.query_one("#key", Input).disabled
        assert app.screen.query_one("#child", Tick).value is True
        app.screen.query_one("#minutes", Input).value = "10"
        await pilot.press("enter")
        await pilot.pause()
        assert svc.template("standup").minutes == 10

        await pilot.press("down", "down", "d")
        await pilot.pause()
        assert all(t.key != "standup" for t in svc.templates())
        await pilot.press("d")                           # coffee: a config default
        await pilot.pause()
        assert app.notes[-1][0] == "error" and "config file" in app.notes[-1][1]

    drive(RecordingApp(svc), scenario)


def test_tui_dialog_rejects_bad_input(svc):
    async def scenario(app, pilot):
        await pilot.press("t", "a")
        app.screen.query_one("#key", Input).value = "bad key"
        await pilot.press("enter")
        assert isinstance(app.screen, TemplateDialog)    # stays open
        assert app.notes[-1][0] == "error" and "template key" in app.notes[-1][1]

    drive(RecordingApp(svc), scenario)


def test_tui_save_selected_timer_as_template(svc):
    svc.start("write", minutes=45, project="book", tags=["draft"])

    async def scenario(app, pilot):
        await pilot.press("T")
        assert isinstance(app.screen, TemplateDialog)
        assert app.screen.query_one("#key", Input).value == ""
        assert app.screen.query_one("#name", Input).value == "write"
        app.screen.query_one("#key", Input).value = "write"
        await pilot.press("enter")
        await pilot.pause()

    drive(RecordingApp(svc), scenario)
    assert svc.template("write") == make_template("write", minutes=45, project="book", tags=["draft"])


def test_tui_quick_key_starts_a_template(svc):
    async def scenario(app, pilot):
        await pilot.press("d")
        await pilot.pause()
        assert app.timer is not None and app.timer.name == "deep work"
        await pilot.press("n")                           # in a dialog, 'd' is just typing
        await pilot.press("d")
        assert len(svc.active()) == 1

    drive(RecordingApp(svc), scenario)


def test_tick_shows_its_state():
    assert Tick("x").BUTTON_INNER == " " and Tick("x", value=True).BUTTON_INNER == "x"
