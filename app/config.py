"""User settings: the mode, timer lengths, the pomodoro cycle and the TUI theme, from a TOML file.

    # ~/.config/hourglass/config.toml  (or $XDG_CONFIG_HOME/hourglass/, or $HOURGLASS_CONFIG)
    [mode]
    pomodoro = false          # true: 25-minute focus timers, short/long breaks, the cycle line

    [timers]
    focus_minutes = 25        # default `start` length (unset: open-ended, or 25 in pomodoro mode)
    short_break_minutes = 5
    long_break_minutes = 15
    long_break_every = 4      # finished focus timers per long break

    [ui]
    theme = "hourglass"       # or "terminal": follow the terminal's own colours

    [activity]
    thresholds = [1, 3, 5]    # hours/day where the heatmap steps up a shade

    [database]
    url = "postgresql://ben@host/work"   # default: the local SQLite file
    schema = "hourglass"                 # Postgres only: where hourglass's tables live

    [templates.deep]          # default templates (see app/templates.py); any number
    name = "deep work"
    minutes = 90

Every key is optional; a missing file means all defaults. Unknown keys and bad
values are errors (so a typo doesn't silently fall back to a default).
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path

from app.templates import Template, TemplateError, check_quick_keys, from_mapping
from app.templates import to_toml as template_toml

CONFIG_ENV = "HOURGLASS_CONFIG"
THEMES = ("hourglass", "terminal")  # [ui] theme values; app/tui.py maps them to Textual themes

POMODORO_FOCUS_MINUTES = 25  # a classic pomodoro: the focus length in pomodoro mode when unset

# Which [section] each plain Settings field lives in. `[templates.<key>]` tables are
# handled separately: they become `Settings.templates`.
SECTIONS = {
    "mode": ("pomodoro",),
    "timers": ("focus_minutes", "short_break_minutes", "long_break_minutes", "long_break_every"),
    "ui": ("theme",),
    "activity": ("thresholds",),
    "database": ("url", "schema"),
}

# How an unset (None) setting is shown by `to_toml`: commented out, so a copy stays unset.
UNSET_LINES = {
    "focus_minutes": f"# focus_minutes = {POMODORO_FOCUS_MINUTES}   "
                     "# unset: open-ended timers (25 in pomodoro mode)",
    "url": '# url = "postgresql://user@host/dbname"   '
           "# unset: the local SQLite file (or HOURGLASS_DB_URL / --db)",
}
SCHEMA_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


class ConfigError(Exception):
    """The config file can't be read or holds invalid settings."""


@dataclass(frozen=True)
class Settings:
    # None = not set: open-ended timers in free mode, POMODORO_FOCUS_MINUTES in pomodoro mode.
    focus_minutes: float | None = None
    short_break_minutes: float = 5
    long_break_minutes: float = 15
    long_break_every: int = 4
    theme: str = "hourglass"
    # Free mode (False) is plain time tracking; pomodoro mode adds the focus/break cycle.
    pomodoro: bool = False
    # Heatmap shades: a day with tracked time below thresholds[0] hours is level 1, below
    # [1] level 2, below [2] level 3, anything more level 4 (0 = nothing tracked).
    thresholds: tuple[float, ...] = (1, 3, 5)
    # [database]: which database (None = HOURGLASS_DB_URL or the SQLite default; --db and
    # HOURGLASS_DB_URL win over this) and, for Postgres, the schema hourglass keeps its
    # tables in, so they never mix with other tables in a shared database.
    url: str | None = None
    schema: str = "hourglass"
    # Default templates from [templates.<key>] tables, sorted by key (read-only here;
    # templates created from hourglass live in the database).
    templates: tuple[Template, ...] = field(default=())

    @property
    def default_focus_minutes(self) -> float | None:
        """The plan for a focus timer started without a length; None means open-ended."""
        if self.focus_minutes is not None:
            return self.focus_minutes
        return POMODORO_FOCUS_MINUTES if self.pomodoro else None

    def to_toml(self) -> str:
        values = {f.name: getattr(self, f.name) for f in fields(self)}
        blocks = []
        for section, keys in SECTIONS.items():
            lines = [f"[{section}]"]
            for k in keys:
                if values[k] is None:  # unset: show it commented out, so a copy stays unset
                    lines.append(UNSET_LINES[k])
                else:
                    lines.append(f"{k} = {_fmt(values[k])}")
            blocks.append("\n".join(lines))
        blocks += [template_toml(t) for t in self.templates]
        return "\n\n".join(blocks)


def _fmt(value: float | str | bool | tuple) -> str:
    if isinstance(value, (tuple, list)):
        return "[" + ", ".join(_fmt(v) for v in value) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return f'"{value}"'
    return str(int(value)) if float(value).is_integer() else str(value)


def config_path(env: Mapping[str, str] = os.environ) -> Path:
    if explicit := env.get(CONFIG_ENV):
        return Path(explicit).expanduser()
    base = Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return (base / "hourglass" / "config.toml").expanduser()


def load_settings(path: Path | None = None, env: Mapping[str, str] = os.environ) -> Settings:
    path = path or config_path(env)
    try:
        data = tomllib.loads(path.read_text())
    except FileNotFoundError:
        return Settings()
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"can't read config {path}: {exc}") from None
    return parse_settings(data, source=str(path))


def parse_settings(data: Mapping, source: str = "config") -> Settings:
    unknown_sections = set(data) - set(SECTIONS) - {"templates"}
    if unknown_sections:
        expected = ", ".join([*(f"[{s}]" for s in SECTIONS), "[templates.<key>]"])
        raise ConfigError(f"{source}: unknown section(s) {sorted(unknown_sections)}; expected {expected}")

    values: dict[str, object] = {}
    for section, known in SECTIONS.items():
        table = data.get(section, {})
        if not isinstance(table, Mapping):
            raise ConfigError(f"{source}: [{section}] must be a table")
        unknown = set(table) - set(known)
        if unknown:
            raise ConfigError(f"{source}: unknown key(s) {sorted(unknown)} in [{section}]; "
                              f"known: {', '.join(sorted(known))}")
        for key, value in table.items():
            _check(source, section, key, value)
            values[key] = tuple(value) if isinstance(value, list) else value
    values["templates"] = _parse_templates(data.get("templates", {}), source)
    return Settings(**values)


def _parse_templates(table: object, source: str) -> tuple[Template, ...]:
    if not isinstance(table, Mapping):
        raise ConfigError(f"{source}: [templates] must hold [templates.<key>] tables")
    try:
        templates = tuple(from_mapping(key, t, source="config") for key, t in sorted(table.items()))
        check_quick_keys(templates)
    except TemplateError as exc:
        raise ConfigError(f"{source}: {exc}") from None
    return templates


def _check(source: str, section: str, key: str, value: object) -> None:
    where = f"{source}: {section}.{key}"
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if key == "url":
        if not (isinstance(value, str) and value.split("://", 1)[0] in
                ("sqlite", "postgresql", "postgres")):
            raise ConfigError(f"{where} must be a sqlite:// or postgresql:// URL, got {value!r}")
    elif key == "schema":
        if not (isinstance(value, str) and SCHEMA_RE.match(value)):
            raise ConfigError(f"{where} must be a plain schema name (letters, digits, _), "
                              f"got {value!r}")
    elif key == "thresholds":
        numbers = isinstance(value, list) and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
        if not (numbers and len(value) == 3 and 0 < value[0] < value[1] < value[2]):
            raise ConfigError(f"{where} must be 3 increasing numbers of hours > 0, "
                              f"like [1, 3, 5], got {value!r}")
    elif key == "pomodoro":
        if not isinstance(value, bool):
            raise ConfigError(f"{where} must be true or false, got {value!r}")
    elif key == "theme":
        if value not in THEMES:
            raise ConfigError(f"{where} must be one of {', '.join(map(repr, THEMES))}, got {value!r}")
    elif key == "long_break_every":
        if not (isinstance(value, int) and not isinstance(value, bool) and value >= 1):
            raise ConfigError(f"{where} must be a whole number ≥ 1, got {value!r}")
    elif not (is_number and value > 0):
        raise ConfigError(f"{where} must be a number of minutes > 0, got {value!r}")
