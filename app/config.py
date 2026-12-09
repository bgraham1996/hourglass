"""User settings: timer lengths and the pomodoro cycle, from a TOML file.

    # ~/.config/hourglass/config.toml  (or $XDG_CONFIG_HOME/hourglass/, or $HOURGLASS_CONFIG)
    [timers]
    focus_minutes = 25        # default `start` length
    short_break_minutes = 5
    long_break_minutes = 15
    long_break_every = 4      # finished focus timers per long break

Every key is optional; a missing file means all defaults. Unknown keys and bad
values are errors (so a typo doesn't silently fall back to a default).
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from pathlib import Path

CONFIG_ENV = "HOURGLASS_CONFIG"


class ConfigError(Exception):
    """The config file can't be read or holds invalid settings."""


@dataclass(frozen=True)
class Settings:
    focus_minutes: float = 25
    short_break_minutes: float = 5
    long_break_minutes: float = 15
    long_break_every: int = 4

    def to_toml(self) -> str:
        lines = ["[timers]"]
        for key, value in asdict(self).items():
            lines.append(f"{key} = {_fmt(value)}")
        return "\n".join(lines)


def _fmt(value: float) -> str:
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
    unknown_sections = set(data) - {"timers"}
    if unknown_sections:
        raise ConfigError(f"{source}: unknown section(s) {sorted(unknown_sections)}; expected [timers]")
    timers = data.get("timers", {})
    if not isinstance(timers, Mapping):
        raise ConfigError(f"{source}: [timers] must be a table")

    known = {f.name for f in fields(Settings)}
    unknown = set(timers) - known
    if unknown:
        raise ConfigError(f"{source}: unknown key(s) {sorted(unknown)} in [timers]; "
                          f"known: {', '.join(sorted(known))}")

    values: dict[str, float | int] = {}
    for key, value in timers.items():
        is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if key == "long_break_every":
            if not (isinstance(value, int) and not isinstance(value, bool) and value >= 1):
                raise ConfigError(f"{source}: timers.{key} must be a whole number ≥ 1, got {value!r}")
        elif not (is_number and value > 0):
            raise ConfigError(f"{source}: timers.{key} must be a number of minutes > 0, got {value!r}")
        values[key] = value
    return Settings(**values)
