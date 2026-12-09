"""User settings: timer lengths, the pomodoro cycle and the TUI theme, from a TOML file.

    # ~/.config/hourglass/config.toml  (or $XDG_CONFIG_HOME/hourglass/, or $HOURGLASS_CONFIG)
    [timers]
    focus_minutes = 25        # default `start` length
    short_break_minutes = 5
    long_break_minutes = 15
    long_break_every = 4      # finished focus timers per long break

    [ui]
    theme = "hourglass"       # or "terminal": follow the terminal's own colours

Every key is optional; a missing file means all defaults. Unknown keys and bad
values are errors (so a typo doesn't silently fall back to a default).
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

CONFIG_ENV = "HOURGLASS_CONFIG"
THEMES = ("hourglass", "terminal")  # [ui] theme values; app/tui.py maps them to Textual themes

# Which [section] each Settings field lives in.
SECTIONS = {
    "timers": ("focus_minutes", "short_break_minutes", "long_break_minutes", "long_break_every"),
    "ui": ("theme",),
}


class ConfigError(Exception):
    """The config file can't be read or holds invalid settings."""


@dataclass(frozen=True)
class Settings:
    focus_minutes: float = 25
    short_break_minutes: float = 5
    long_break_minutes: float = 15
    long_break_every: int = 4
    theme: str = "hourglass"

    def to_toml(self) -> str:
        values = asdict(self)
        blocks = []
        for section, keys in SECTIONS.items():
            blocks.append("\n".join([f"[{section}]", *(f"{k} = {_fmt(values[k])}" for k in keys)]))
        return "\n\n".join(blocks)


def _fmt(value: float | str) -> str:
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
    unknown_sections = set(data) - set(SECTIONS)
    if unknown_sections:
        expected = ", ".join(f"[{s}]" for s in SECTIONS)
        raise ConfigError(f"{source}: unknown section(s) {sorted(unknown_sections)}; expected {expected}")

    values: dict[str, float | int | str] = {}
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
            values[key] = value
    return Settings(**values)


def _check(source: str, section: str, key: str, value: object) -> None:
    where = f"{source}: {section}.{key}"
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if key == "theme":
        if value not in THEMES:
            raise ConfigError(f"{where} must be one of {', '.join(map(repr, THEMES))}, got {value!r}")
    elif key == "long_break_every":
        if not (isinstance(value, int) and not isinstance(value, bool) and value >= 1):
            raise ConfigError(f"{where} must be a whole number ≥ 1, got {value!r}")
    elif not (is_number and value > 0):
        raise ConfigError(f"{where} must be a number of minutes > 0, got {value!r}")
