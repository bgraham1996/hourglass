"""Timer templates: named presets (name, length, tags, project, ...) for quick starts.

Templates live in two places:

- the **database** (`templates` table, migration 005): created and edited from hourglass
  (`hourglass templates add|edit|save|rm`, or the TUI picker);
- the **config file** as read-only defaults:

      [templates.deep]
      name = "deep work"
      minutes = 90          # omit for open-ended
      tags = ["writing"]
      project = "HG"
      kind = "focus"        # or "break"
      child = false         # true: start inside the running master, if there is one
      quick_key = "d"       # optional: start it with one key in the TUI

When a key exists in both, the database version wins, so a default can be customised
without editing the file. This module has the model, the validation both sources
share, and the TOML conversion; it doesn't touch storage.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

from timer import normalise_project

KINDS = ("focus", "break")
FIELDS = ("name", "minutes", "tags", "project", "kind", "child", "quick_key")
KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")

# Single-character keys the TUI's main screen already uses; a template's quick key
# can't be one of them. ops/tests/test_templates.py checks this against the bindings.
RESERVED_KEYS = frozenset("jkpsSncbltqTa ")


class TemplateError(ValueError):
    """A template that can't be valid (bad key, length, kind, quick key, ...)."""


@dataclass(frozen=True)
class Template:
    key: str
    name: str
    minutes: float | None = None  # None = open-ended
    tags: tuple[str, ...] = ()
    project: str | None = None
    kind: str = "focus"           # "focus" or "break"
    child: bool = False           # start inside the running master, when there is one
    quick_key: str | None = None  # one key that starts it in the TUI
    source: str = field(default="db", compare=False)  # "db" or "config"

    @property
    def is_break(self) -> bool:
        return self.kind == "break"


def make_template(key: str, *, name: str | None = None, minutes: float | None = None,
                  tags: Iterable[str] = (), project: str | None = None, kind: str = "focus",
                  child: bool = False, quick_key: str | None = None,
                  source: str = "db") -> Template:
    """Build a normalised, validated template. Raises `TemplateError`."""
    if not isinstance(key, str) or not KEY_RE.match(key):
        raise TemplateError(f"template key {key!r} must be 1-32 letters, digits, '-' or '_' "
                            "(starting with a letter or digit)")
    name = (name or "").strip() or key
    if minutes is not None:
        if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or minutes < 0:
            raise TemplateError(f"template {key!r}: minutes must be a number ≥ 0, got {minutes!r}")
        minutes = float(minutes) or None  # 0 means open-ended, like `start -m 0`
    clean_tags = tuple(dict.fromkeys(t.strip() for t in tags if t and t.strip()))
    if kind not in KINDS:
        raise TemplateError(f"template {key!r}: kind must be 'focus' or 'break', got {kind!r}")
    if kind == "break" and child:
        raise TemplateError(f"template {key!r}: a break can't be a child timer")
    if quick_key is not None and quick_key != "":
        if not isinstance(quick_key, str) or len(quick_key) != 1 or not quick_key.isprintable():
            raise TemplateError(f"template {key!r}: quick_key must be a single character, "
                                f"got {quick_key!r}")
        if quick_key in RESERVED_KEYS:
            raise TemplateError(f"template {key!r}: quick_key {quick_key!r} is already a TUI key "
                                f"(reserved: {' '.join(sorted(RESERVED_KEYS - {' '}))} and space)")
    else:
        quick_key = None
    return Template(key=key, name=name, minutes=minutes, tags=clean_tags,
                    project=normalise_project(project), kind=kind, child=bool(child),
                    quick_key=quick_key, source=source)


def from_mapping(key: str, table: Mapping, source: str = "config") -> Template:
    """A template from a `[templates.<key>]` TOML table, with strict type checks."""
    if not isinstance(table, Mapping):
        raise TemplateError(f"[templates.{key}] must be a table")
    unknown = set(table) - set(FIELDS)
    if unknown:
        raise TemplateError(f"unknown key(s) {sorted(unknown)} in [templates.{key}]; "
                            f"known: {', '.join(FIELDS)}")
    expect = {"name": str, "tags": list, "project": str, "kind": str, "child": bool, "quick_key": str}
    for name, typ in expect.items():
        if name in table and not isinstance(table[name], typ):
            raise TemplateError(f"templates.{key}.{name} must be a {typ.__name__}, "
                                f"got {table[name]!r}")
    if any(not isinstance(t, str) for t in table.get("tags", [])):
        raise TemplateError(f"templates.{key}.tags must be a list of strings")
    return make_template(key, source=source, **table)


def check_quick_keys(templates: Iterable[Template]) -> None:
    """Raise `TemplateError` if two templates share a quick key."""
    seen: dict[str, str] = {}
    for t in templates:
        if t.quick_key is None:
            continue
        if t.quick_key in seen:
            raise TemplateError(f"quick_key {t.quick_key!r} is used by both {seen[t.quick_key]!r} "
                                f"and {t.key!r}")
        seen[t.quick_key] = t.key


def merge(db: Iterable[Template], config: Iterable[Template]) -> list[Template]:
    """Database templates plus config defaults, by key (the database wins), sorted by key.

    If a database template's quick key clashes with a config default's, the default
    loses its quick key (the database is what you edited most recently).
    """
    db = list(db)
    by_key = {t.key: t for t in config}
    by_key.update({t.key: t for t in db})
    taken = {t.quick_key for t in db if t.quick_key}
    merged = []
    for t in sorted(by_key.values(), key=lambda t: t.key):
        if t.source == "config" and t.quick_key in taken:
            t = replace(t, quick_key=None)
        merged.append(t)
    return merged


def _toml_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def to_toml(template: Template) -> str:
    """A `[templates.<key>]` block that `from_mapping` reads back to the same template."""
    lines = [f"[templates.{template.key}]", f"name = {_toml_str(template.name)}"]
    if template.minutes is not None:
        m = template.minutes
        lines.append(f"minutes = {int(m) if float(m).is_integer() else m}")
    if template.tags:
        lines.append("tags = [" + ", ".join(_toml_str(t) for t in template.tags) + "]")
    if template.project:
        lines.append(f"project = {_toml_str(template.project)}")
    if template.kind != "focus":
        lines.append(f"kind = {_toml_str(template.kind)}")
    if template.child:
        lines.append("child = true")
    if template.quick_key:
        lines.append(f"quick_key = {_toml_str(template.quick_key)}")
    return "\n".join(lines)
