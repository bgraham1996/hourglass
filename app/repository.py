"""TimerRepository — persist and load `Timer`s through any `Database`.

The repository owns all SQL and every Timer <-> row conversion, so nothing above
it knows about the schema and nothing below it knows about `Timer`. It talks only
to the `Database` protocol (named `:params`, dict rows), never a driver.

Conventions (see project/vault/wiki/db-layer.md):
- UUIDs are stored as TEXT.
- Timestamps are UTC TEXT in one fixed format, `isoformat(timespec="microseconds")`,
  so string comparison in SQL is time comparison. Naive datetimes are rejected.
- `planned_duration` is stored as whole seconds (`planned_seconds`).
- Tags are a set: stored once per timer, loaded back sorted by name.
- `parent_id` / `paused_by` are timer ids (TEXT) or NULL; see migration 004.
- A timer has at most one project code (free text, trimmed). Codes live in
  `projects` and are created the first time a timer uses them.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from uuid import UUID, uuid4

from app.templates import Template
from libs.db import Database, Row
from timer import Segment, Timer, TimerKind, TimerState, normalise_project, utcnow


# --------------------------------------------------------------------------- #
# conversions
# --------------------------------------------------------------------------- #

def to_db_ts(value: dt.datetime) -> str:
    """Aware datetime -> canonical UTC TEXT (`YYYY-MM-DDTHH:MM:SS.ffffff+00:00`)."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"refusing to store naive datetime {value!r}; use UTC-aware times")
    return value.astimezone(dt.UTC).isoformat(timespec="microseconds")


def from_db_ts(value: str | dt.datetime | None) -> dt.datetime | None:
    """Stored timestamp -> aware UTC datetime. SQLite gives TEXT; Postgres (TIMESTAMPTZ)
    gives a datetime already."""
    if value is None:
        return None
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value)
    return value.astimezone(dt.UTC)


def _seconds(value: dt.timedelta | None) -> int | None:
    return None if value is None else round(value.total_seconds())


def _id(value: UUID | None) -> str | None:
    return None if value is None else str(value)


def _union(spans: list[tuple[dt.datetime, dt.datetime]]) -> dt.timedelta:
    """Total length of `spans`, counting overlaps once."""
    total, cur_start, cur_end = dt.timedelta(), None, None
    for start, end in sorted(spans):
        if cur_end is None or start > cur_end:
            if cur_end is not None:
                total += cur_end - cur_start
            cur_start, cur_end = start, end
        else:
            cur_end = max(cur_end, end)
    return total + (cur_end - cur_start if cur_end is not None else dt.timedelta())


def _uuid(value: str | UUID | None) -> UUID | None:
    """Stored id -> UUID. SQLite gives TEXT; Postgres (UUID columns) gives a UUID already."""
    if value is None or isinstance(value, UUID):
        return value
    return UUID(value)


@dataclass(frozen=True)
class SegmentRow:
    """One stretch of running time with what the heatmap needs to know about its timer."""

    timer_id: UUID
    parent_id: UUID | None
    kind: TimerKind
    project: str | None
    started_at: dt.datetime
    ended_at: dt.datetime | None  # None while running


@dataclass(frozen=True)
class ProjectSummary:
    """A project code with its usage: how many timers and how much running time."""

    code: str
    name: str | None
    timers: int
    elapsed: dt.timedelta
    last_used: dt.datetime | None  # start of its most recent running stretch


# --------------------------------------------------------------------------- #
# repository
# --------------------------------------------------------------------------- #

class TimerRepository:
    def __init__(self, db: Database, *, clock: Callable[[], dt.datetime] = utcnow) -> None:
        self.db = db
        self.clock = clock  # handed to loaded Timers so their elapsed/remaining tick correctly

    # ------------------------------------------------------------- writes

    def save(self, timer: Timer) -> None:
        """Insert or update a timer together with its segments and tags, atomically."""
        tid = str(timer.id)
        project = normalise_project(timer.project)
        with self.db.transaction():
            if project is not None:
                self.db.execute(
                    "INSERT INTO projects (code) VALUES (:code) ON CONFLICT (code) DO NOTHING",
                    {"code": project},
                )
            self.db.execute(
                """
                INSERT INTO timers (id, name, kind, state, planned_seconds, ended_at, project_code,
                                    parent_id, paused_by)
                VALUES (:id, :name, :kind, :state, :planned_seconds, :ended_at, :project,
                        :parent_id, :paused_by)
                ON CONFLICT (id) DO UPDATE SET
                  name = excluded.name,
                  kind = excluded.kind,
                  state = excluded.state,
                  planned_seconds = excluded.planned_seconds,
                  ended_at = excluded.ended_at,
                  project_code = excluded.project_code,
                  parent_id = excluded.parent_id,
                  paused_by = excluded.paused_by
                """,
                {
                    "id": tid,
                    "name": timer.name,
                    "project": project,
                    "parent_id": _id(timer.parent_id),
                    "paused_by": _id(timer.paused_by),
                    "kind": str(timer.kind),
                    "state": str(timer.state),
                    "planned_seconds": _seconds(timer.planned_duration),
                    "ended_at": None if timer.ended_at is None else to_db_ts(timer.ended_at),
                },
            )

            self.db.execute("DELETE FROM timer_segments WHERE timer_id = :id", {"id": tid})
            for seg in timer.segments:
                self.db.execute(
                    "INSERT INTO timer_segments (timer_id, started_at, ended_at) "
                    "VALUES (:id, :started_at, :ended_at)",
                    {
                        "id": tid,
                        "started_at": to_db_ts(seg.started_at),
                        "ended_at": None if seg.ended_at is None else to_db_ts(seg.ended_at),
                    },
                )

            self.db.execute("DELETE FROM timer_tags WHERE timer_id = :id", {"id": tid})
            for tag_id in self._tag_ids(timer.tags):
                self.db.execute(
                    "INSERT INTO timer_tags (timer_id, tag_id) VALUES (:id, :tag_id)",
                    {"id": tid, "tag_id": tag_id},
                )

    def delete(self, timer_id: UUID) -> bool:
        """Delete a timer (segments and tag links cascade). True if it existed."""
        return self.db.execute("DELETE FROM timers WHERE id = :id", {"id": str(timer_id)}) > 0

    def _tag_ids(self, names: Iterable[str]) -> list[str]:
        """Get-or-create tags by name; returns their ids (deduplicated, order kept)."""
        ids: list[str] = []
        for name in dict.fromkeys(n.strip() for n in names if n and n.strip()):
            self.db.execute(
                "INSERT INTO tags (id, name) VALUES (:id, :name) ON CONFLICT (name) DO NOTHING",
                {"id": str(uuid4()), "name": name},
            )
            ids.append(self.db.query("SELECT id FROM tags WHERE name = :name", {"name": name})[0]["id"])
        return ids

    # -------------------------------------------------------------- reads

    def get(self, timer_id: UUID) -> Timer | None:
        rows = self.db.query("SELECT * FROM timers WHERE id = :id", {"id": str(timer_id)})
        return self._hydrate(rows[0]) if rows else None

    def list_between(self, start: dt.datetime, end: dt.datetime) -> list[Timer]:
        """Timers that were running at any moment in `[start, end)`, ordered by when they first started.

        A segment overlaps when it started before `end` and hadn't ended by `start`
        (open segments count as still running). Time spent paused doesn't count.
        """
        rows = self.db.query(
            """
            SELECT t.*,
                   (SELECT MIN(f.started_at) FROM timer_segments f
                    WHERE f.timer_id = t.id) AS first_start
            FROM timers t
            WHERE EXISTS (
              SELECT 1 FROM timer_segments s
              WHERE s.timer_id = t.id
                AND s.started_at < :end
                AND (s.ended_at IS NULL OR s.ended_at > :start)
            )
            ORDER BY first_start, t.id
            """,
            {"start": to_db_ts(start), "end": to_db_ts(end)},
        )
        return [self._hydrate(r) for r in rows]

    def active(self) -> list[Timer]:
        """Timers that are running or paused, ordered by when they first started."""
        rows = self.db.query(
            """
            SELECT t.*,
                   (SELECT MIN(f.started_at) FROM timer_segments f
                    WHERE f.timer_id = t.id) AS first_start
            FROM timers t
            WHERE t.state IN (:running, :paused)
            ORDER BY first_start, t.id
            """,
            {"running": str(TimerState.RUNNING), "paused": str(TimerState.PAUSED)},
        )
        return [self._hydrate(r) for r in rows]

    def children(self, parent_id: UUID) -> list[Timer]:
        """Every child of a master timer (finished ones too), ordered by when they first started."""
        rows = self.db.query(
            """
            SELECT t.*,
                   (SELECT MIN(f.started_at) FROM timer_segments f
                    WHERE f.timer_id = t.id) AS first_start
            FROM timers t
            WHERE t.parent_id = :parent
            ORDER BY first_start, t.id
            """,
            {"parent": str(parent_id)},
        )
        return [self._hydrate(r) for r in rows]

    def segments_between(self, start: dt.datetime, end: dt.datetime) -> list[SegmentRow]:
        """Every segment overlapping `[start, end)`, with its timer's parent, kind and project,
        in one query (loading whole timers would be one query per timer, too slow for a year)."""
        rows = self.db.query(
            """
            SELECT t.id AS timer_id, t.parent_id, t.kind, t.project_code, s.started_at, s.ended_at
            FROM timer_segments s JOIN timers t ON t.id = s.timer_id
            WHERE s.started_at < :end AND (s.ended_at IS NULL OR s.ended_at > :start)
            ORDER BY s.started_at
            """,
            {"start": to_db_ts(start), "end": to_db_ts(end)},
        )
        return [SegmentRow(_uuid(r["timer_id"]), _uuid(r["parent_id"]), TimerKind(r["kind"]),
                           r["project_code"], from_db_ts(r["started_at"]), from_db_ts(r["ended_at"]))
                for r in rows]

    def timer_ids_with_tag(self, tag: str) -> set[UUID]:
        rows = self.db.query(
            "SELECT tt.timer_id FROM timer_tags tt JOIN tags g ON g.id = tt.tag_id "
            "WHERE g.name = :name", {"name": tag.strip()})
        return {_uuid(r["timer_id"]) for r in rows}

    def list_tags(self) -> list[str]:
        return [r["name"] for r in self.db.query("SELECT name FROM tags ORDER BY name")]

    def list_projects(self) -> list[ProjectSummary]:
        """Every project code with its timer count and tracked time, most recently used first.

        Tracked time follows `tracked_time` (app/service.py): a child whose master is in
        the same project is part of the master's time, and overlapping timers count once.
        One query over projects → timers → segments; durations are worked out here
        rather than in SQL because SQLite timestamps are TEXT.
        """
        rows = self.db.query(
            """
            SELECT p.code, p.name, t.id AS timer_id, s.started_at, s.ended_at,
                   m.project_code AS master_project
            FROM projects p
            LEFT JOIN timers t ON t.project_code = p.code
            LEFT JOIN timers m ON m.id = t.parent_id
            LEFT JOIN timer_segments s ON s.timer_id = t.id
            """
        )
        now = self.clock()
        info: dict[str, dict] = {}
        for r in rows:
            p = info.setdefault(r["code"], {"name": r["name"], "timers": set(), "spans": [],
                                            "last": None})
            if r["timer_id"] is not None:
                p["timers"].add(r["timer_id"])
            if r["started_at"] is None:
                continue
            start = from_db_ts(r["started_at"])
            p["last"] = max(filter(None, (p["last"], start)))
            if r["master_project"] != r["code"]:  # inside a same-project master: already counted
                p["spans"].append((start, from_db_ts(r["ended_at"]) or now))
        summaries = [ProjectSummary(code, p["name"], len(p["timers"]), _union(p["spans"]), p["last"])
                     for code, p in info.items()]
        # Most recently used first; never-used codes last, alphabetically.
        return sorted(summaries, key=lambda s: (s.last_used is None,
                                                -(s.last_used.timestamp() if s.last_used else 0),
                                                s.code))

    def _hydrate(self, row: Row) -> Timer:
        tid = row["id"]
        segments = [
            Segment(from_db_ts(s["started_at"]), from_db_ts(s["ended_at"]))
            for s in self.db.query(
                "SELECT started_at, ended_at FROM timer_segments "
                "WHERE timer_id = :id ORDER BY started_at",
                {"id": tid},
            )
        ]
        tags = [
            r["name"]
            for r in self.db.query(
                "SELECT g.name FROM timer_tags tt JOIN tags g ON g.id = tt.tag_id "
                "WHERE tt.timer_id = :id ORDER BY g.name",
                {"id": tid},
            )
        ]
        planned = row["planned_seconds"]
        return Timer(
            name=row["name"],
            tags=tags,
            planned_duration=None if planned is None else dt.timedelta(seconds=planned),
            id=_uuid(tid),
            state=TimerState(row["state"]),
            segments=segments,
            ended_at=from_db_ts(row["ended_at"]),
            kind=TimerKind(row["kind"]),
            project=row["project_code"],
            parent_id=_uuid(row["parent_id"]),
            paused_by=_uuid(row["paused_by"]),
            clock=self.clock,
        )


# --------------------------------------------------------------------------- #
# templates
# --------------------------------------------------------------------------- #

class TemplateRepository:
    """Templates stored in the database (config-file defaults never come through here)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def list(self) -> list[Template]:
        return [self._hydrate(r) for r in self.db.query("SELECT * FROM templates ORDER BY key")]

    def get(self, key: str) -> Template | None:
        rows = self.db.query("SELECT * FROM templates WHERE key = :key", {"key": key})
        return self._hydrate(rows[0]) if rows else None

    def save(self, template: Template) -> None:
        """Insert or replace a template (its project code is created on first use)."""
        with self.db.transaction():
            if template.project is not None:
                self.db.execute(
                    "INSERT INTO projects (code) VALUES (:code) ON CONFLICT (code) DO NOTHING",
                    {"code": template.project},
                )
            self.db.execute(
                """
                INSERT INTO templates (key, name, planned_seconds, tags, project_code, kind,
                                       child, quick_key)
                VALUES (:key, :name, :planned_seconds, :tags, :project, :kind, :child, :quick_key)
                ON CONFLICT (key) DO UPDATE SET
                  name = excluded.name,
                  planned_seconds = excluded.planned_seconds,
                  tags = excluded.tags,
                  project_code = excluded.project_code,
                  kind = excluded.kind,
                  child = excluded.child,
                  quick_key = excluded.quick_key
                """,
                {
                    "key": template.key,
                    "name": template.name,
                    "planned_seconds": None if template.minutes is None
                    else round(template.minutes * 60),
                    "tags": json.dumps(list(template.tags)),
                    "project": template.project,
                    "kind": template.kind,
                    "child": template.child,  # a bool: 1/0 in SQLite, BOOLEAN in Postgres
                    "quick_key": template.quick_key,
                },
            )

    def delete(self, key: str) -> bool:
        return self.db.execute("DELETE FROM templates WHERE key = :key", {"key": key}) > 0

    @staticmethod
    def _hydrate(row: Row) -> Template:
        seconds = row["planned_seconds"]
        return Template(
            key=row["key"],
            name=row["name"],
            minutes=None if seconds is None else seconds / 60,
            # SQLite stores JSON TEXT; Postgres JSONB comes back already decoded.
            tags=tuple(json.loads(row["tags"]) if isinstance(row["tags"], str) else row["tags"]),
            project=row["project_code"],
            kind=row["kind"],
            child=bool(row["child"]),
            quick_key=row["quick_key"],
            source="db",
        )
