"""hourglass TUI — a live, keyboard-driven view of the active timers (Textual).

    hourglass tui

The big countdown follows the *selected* timer. When several are active, a
`timers` panel lists them (children indented under their master); `j`/`k` move
the selection and the timer keys act on it.

The TUI is just another front-end on `TimerService`: every key press is one
service call that persists immediately, and the view re-reads the database every
couple of seconds, so CLI commands run in another shell show up here too.
Quitting the TUI does not stop a running timer.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import math
from collections.abc import Callable
from dataclasses import replace
from uuid import UUID

from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Center, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.theme import BUILTIN_THEMES, Theme
from textual.widgets import Button, Checkbox, Digits, Footer, Input, Label, OptionList, ProgressBar, Static
from textual.widgets.option_list import Option

from app.activity import (
    CELL_WIDTH,
    LABEL_WIDTH,
    SAND,
    ansi_palette,
    fmt_hours,
    heatmap_lines,
    legend,
    summarise,
    weeks_that_fit,
)
from app.cli import fmt_duration, log_line
from app.service import (
    DEFAULT_MINUTES,
    LONG_BREAK_EVERY,
    TimerError,
    TimerService,
    pomodoros_since_long_break,
    tracked_time,
    tree_order,
)
from app.templates import Template, TemplateError, make_template
from libs.ux import desktop_notify
from timer import Timer, TimerKind, TimerState, normalise_project

Notifier = Callable[[str, str], object]  # (title, message) -> anything

TICK_SECONDS = 0.25  # redraw cadence (cheap: in-memory Timer)
SYNC_SECONDS = 2.0   # DB re-read cadence (picks up changes made by the CLI)
TODAY_ROWS = 6       # most recent timers shown in the today panel
NAME_WIDTH = 24      # timers panel: names are cut to this many characters
BAR_WIDTH = 10       # timers panel: the mini progress bar

# Two themes, picked by `[ui] theme` in the config (see app/config.py). Both define
# the same `hg-*` variables, which the CSS uses instead of `$panel-lighten-N` etc.:
# derived shades can't be computed from the terminal's ANSI colours.
#
# "hourglass": a dark, low-chroma palette in the spirit of btop/lazygit: near-black
# background, hairline panel borders, one warm "sand" accent, and state colours that
# only show up where they mean something (break = green, paused = blue, overrun = red).
THEME = Theme(
    name="hourglass",
    primary="#E0A458",     # sand
    secondary="#7AA2F7",
    accent="#E0A458",
    foreground="#C9D1D9",
    background="#0E1116",
    surface="#0E1116",
    panel="#161B22",
    success="#8BD5A0",
    warning="#E5C07B",
    error="#F7768E",
    dark=True,
    variables={
        "border": "#E0A458",
        "border-blurred": "#30363D",
        "footer-background": "#0E1116",
        "footer-key-foreground": "#E0A458",
        "footer-key-background": "#0E1116",
        "footer-description-foreground": "#6E7681",
        "footer-item-background": "#0E1116",
        "input-selection-background": "#E0A458 35%",
        "block-cursor-background": "#E0A458",
        "block-cursor-foreground": "#0E1116",
        "hg-line": "#30363D",        # panel borders
        "hg-track": "#21262D",       # empty part of the progress bar
        "hg-bar": "#161B22",         # top bar background
        "hg-on-accent": "#0E1116",   # text on the coloured badge
        "hg-input": "#161B22",
        "hg-input-focus": "#1C2128",
        "hg-scrim": "#0E1116 70%",   # behind the new-timer dialog
    },
)

# "terminal": the same roles mapped onto the terminal's own 16 ANSI colours, with the
# terminal's default background and foreground, so the view follows your terminal
# colour scheme (as lazygit does). Built on Textual's ansi-dark theme.
_ANSI = BUILTIN_THEMES["ansi-dark"]
TERMINAL_THEME = replace(
    _ANSI,
    name="hourglass-terminal",
    primary="ansi_yellow",
    accent="ansi_yellow",
    secondary="ansi_blue",
    success="ansi_green",
    warning="ansi_yellow",
    error="ansi_red",
    variables={
        **_ANSI.variables,
        "border": "ansi_yellow",
        "border-blurred": "ansi_bright_black",
        "footer-background": "ansi_default",
        "footer-key-foreground": "ansi_yellow",
        "footer-key-background": "ansi_default",
        "footer-description-foreground": "ansi_bright_black",
        "footer-item-background": "ansi_default",
        "hg-line": "ansi_bright_black",
        "hg-track": "ansi_bright_black",
        "hg-bar": "ansi_default",
        "hg-on-accent": "ansi_black",
        "hg-input": "ansi_default",
        "hg-input-focus": "ansi_default",
        "hg-scrim": "ansi_default",
    },
)

THEMES = {"hourglass": THEME, "terminal": TERMINAL_THEME}  # config value -> Textual theme


def countdown_text(timer: Timer | None) -> str:
    """What the big digits show: remaining (rounded up), +overrun, or elapsed if open-ended."""
    if timer is None:
        return "--:--"
    if timer.planned_duration is None:
        return fmt_duration(timer.elapsed)
    if timer.overrun:
        return "+" + fmt_duration(timer.elapsed - timer.planned_duration)
    secs = math.ceil(timer.remaining.total_seconds())
    return fmt_duration(dt.timedelta(seconds=secs))


SEP = "  [dim]·[/dim]  "


def key(k: str) -> str:
    """A key hint, lazygit-style: the key in the accent colour."""
    return f"[b $primary]{k}[/]"


def status_text(timer: Timer | None) -> str:
    if timer is None:
        return (f"[dim]No active timer — press[/dim] {key('n')} [dim]to focus or[/dim] "
                f"{key('b')} [dim]for a break[/dim]")
    bits = [f"[b]{escape(timer.name)}[/b]"]
    if timer.planned_duration is not None:
        bits.append(f"[dim]plan[/dim] {fmt_duration(timer.planned_duration)}")
    bits.append(f"[dim]elapsed[/dim] {fmt_duration(timer.elapsed)}")
    if timer.project:
        bits.append(f"[$primary]{escape('@' + timer.project)}[/]")
    if timer.tags:
        bits.append(f"[$secondary]{escape('#' + ' #'.join(timer.tags))}[/]")
    return SEP.join(bits)


def _colour(timer: Timer) -> str:
    """The state colour used for a timer everywhere in the view."""
    if timer.overrun:
        return "$warning" if timer.kind.is_break else "$error"
    if timer.state is TimerState.PAUSED:
        return "$secondary"
    return "$success" if timer.kind.is_break else "$primary"


def mini_bar(timer: Timer, width: int = BAR_WIDTH) -> str:
    """A one-line progress bar for the timers panel; blank for open-ended timers."""
    if timer.planned_duration is None or not timer.planned_duration:
        return " " * width
    done = min(timer.elapsed / timer.planned_duration, 1.0)
    filled = round(done * width)
    return f"[{_colour(timer)}]{'━' * filled}[/][dim]{'─' * (width - filled)}[/dim]"


def timer_row(timer: Timer, *, selected: bool = False, child: bool = False) -> str:
    """One row of the timers panel: `▌ ▶ └ review PR        08:12  ━━━━──────  @HG`.

    State glyphs are single-width on purpose (▶ running, ‖ paused, ! overrun): the
    emoji-style ⏸/⚠ are double-width in many terminals and would break the columns.
    """
    glyph = "!" if timer.overrun else ("‖" if timer.state is TimerState.PAUSED else "▶")
    width = NAME_WIDTH - (2 if child else 0)
    raw = timer.name if len(timer.name) <= width else timer.name[: width - 1] + "…"
    name = ("└ " if child else "") + escape(raw) + " " * (width - len(raw))  # pad the visible text
    cursor = "[b $primary]▌[/]" if selected else " "
    name = f"[b]{name}[/b]" if selected else name
    project = f"  [$primary]{escape('@' + timer.project)}[/]" if timer.project else ""
    return (f"{cursor} [{_colour(timer)}]{glyph}[/] {name}  {countdown_text(timer):>8}  "
            f"{mini_bar(timer)}{project}")


def timers_text(timers: list[Timer], selected: UUID | None) -> str:
    """The timers panel: every active timer, masters followed by their children."""
    ids = {t.id for t in timers}
    return "\n".join(timer_row(t, selected=t.id == selected, child=t.parent_id in ids)
                     for t in tree_order(timers))


def mode_text(timer: Timer | None) -> str:
    """The timer panel's border subtitle: what kind of timer, and its state."""
    if timer is None:
        return "idle"
    kind = "focus" if timer.kind is TimerKind.FOCUS else timer.kind.replace("_", " ")
    state = "overrun" if timer.overrun else str(timer.state)
    return f"{kind} · {state}"


def cycle_text(timer: Timer | None, done: int, every: int = LONG_BREAK_EVERY) -> str:
    """Where we are in the pomodoro cycle, e.g. `●●◐○  pomodoro 3 of 4`.

    `done` is finished focus timers since the last long break: ● done, ◐ the focus
    timer in progress, ○ still to go. A long break shows the full cycle it rewards.
    """
    kind = timer.kind if timer is not None else None
    if kind is TimerKind.LONG_BREAK:
        return f"{'●' * every}  long break · cycle complete"
    filled = min(done, every)
    current = kind is TimerKind.FOCUS and done < every
    dots = "●" * filled + "◐" * current + "○" * (every - filled - current)
    due = done >= every
    if kind is TimerKind.FOCUS:
        label = f"pomodoro {done + 1}" + (" · long break due" if due else f" of {every}")
    else:
        label = f"{done} of {every} done"
        label += " · long break due" if due else (" · on a short break" if kind else "")
    return f"{dots}  {label}"


def cycle_markup(text: str, on_break: bool = False) -> str:
    """Colour `cycle_text`'s dots: done/current in the accent (green on a break), to-go dim."""
    dots, _, label = text.partition("  ")
    colour = "$success" if on_break else "$primary"
    dots = (dots.replace("●", f"[{colour}]●[/]").replace("◐", f"[b {colour}]◐[/]")
                .replace("○", "[dim]○[/dim]"))
    return f"{dots}  [dim]{label}[/dim]" if label else dots


def today_text(timers: list[Timer], rows: int = TODAY_ROWS) -> str:
    """The today panel: a summary header, then the most recent `rows` timers."""
    if not timers:
        return "[dim]nothing logged yet[/dim]"
    total = tracked_time(timers)  # children don't add to their master; overlaps count once
    noun = "timer" if len(timers) == 1 else "timers"
    header = (f"[b]{len(timers)}[/b] [dim]{noun}[/dim]{SEP}"
              f"[dim]total[/dim] [b $primary]{fmt_duration(total)}[/]")
    breaks = [t for t in timers if t.kind.is_break]
    if breaks:
        took = fmt_duration(tracked_time(breaks))
        header += f"{SEP}[dim]breaks[/dim] [$success]{took}[/]"
    lines = [header]
    hidden = len(timers) - rows
    if hidden > 0:
        lines.append(f"[dim]… {hidden} earlier[/dim]")
    ids = {t.id for t in timers}
    lines += [_today_row(t, t.parent_id in ids) for t in tree_order(timers)[-rows:]]
    return "\n".join(lines)


def _today_row(timer: Timer, child: bool = False) -> str:
    line = escape(log_line(timer, child))
    if timer.state is not TimerState.DONE:
        return f"[b {'$success' if timer.kind.is_break else '$primary'}]{line}[/]"
    return f"[dim $success]{line}[/]" if timer.kind.is_break else line


# --------------------------------------------------------------------------- #
# new-timer dialog
# --------------------------------------------------------------------------- #

NewTimer = tuple[str, float | None, list[str], str | None]


class NewTimerScreen(ModalScreen[NewTimer | None]):
    """Ask for name, planned minutes (0 = open-ended), a project code and comma-separated tags.

    With a `parent`, the dialog is for a child timer and says which master it goes in;
    a blank project then means "the master's".
    """

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, default_minutes: float | None = DEFAULT_MINUTES,
                 parent: Timer | None = None) -> None:
        super().__init__()
        self.default_minutes = default_minutes
        self.parent_timer = parent

    def compose(self) -> ComposeResult:
        parent = self.parent_timer
        with Vertical(id="dialog") as dialog:
            dialog.border_title = "new timer" if parent is None else "new child timer"
            dialog.border_subtitle = f"{key('enter')} [dim]start[/dim]  {key('esc')} [dim]cancel[/dim]"
            if parent is not None:
                yield Label(f"[dim]inside[/dim] [b $primary]{escape(parent.name)}[/]", id="inside",
                            classes="field")
            yield Label("name", classes="field")
            yield Input(value="focus", placeholder="what are you working on?", id="name", compact=True)
            yield Label("minutes [dim](0 = open-ended)[/dim]", classes="field")
            yield Input(value=f"{self.default_minutes or 0:g}", placeholder="minutes",
                        type="number", id="minutes", compact=True)
            yield Label("project [dim](optional code)[/dim]", classes="field")
            inherit = f"blank = {parent.project}" if parent is not None and parent.project else "e.g. HG"
            yield Input(placeholder=inherit, id="project", compact=True)
            yield Label("tags [dim](comma separated)[/dim]", classes="field")
            yield Input(placeholder="deep, writing", id="tags", compact=True)
            with Horizontal(id="buttons"):
                yield Button("start", variant="primary", id="start", compact=True)
                yield Button("cancel", id="cancel", compact=True)

    def on_input_submitted(self, _event: Input.Submitted) -> None:
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "start":
            self._submit()
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def _submit(self) -> None:
        name = self.query_one("#name", Input).value.strip() or "focus"
        raw_minutes = self.query_one("#minutes", Input).value.strip() or "0"
        try:
            minutes = float(raw_minutes)
            if minutes < 0:
                raise ValueError
        except ValueError:
            self.notify("minutes must be a number ≥ 0", severity="error")
            return
        tags = [t.strip() for t in self.query_one("#tags", Input).value.split(",") if t.strip()]
        project = normalise_project(self.query_one("#project", Input).value)
        self.dismiss((name, minutes or None, tags, project))


# --------------------------------------------------------------------------- #
# templates: the picker and the add/edit dialog
# --------------------------------------------------------------------------- #

PickerResult = tuple[str, str | None]  # (action, template key): start | add | edit | delete


class TemplatePicker(ModalScreen[PickerResult | None]):
    """Pick a template: enter starts it; a adds, e edits, d deletes (database ones)."""

    BINDINGS = [
        Binding("escape", "cancel", "close"),
        Binding("a", "pick('add')", "add"),
        Binding("e", "pick('edit')", "edit"),
        Binding("d", "pick('delete')", "delete"),
    ]

    def __init__(self, templates: list[Template], overrides: set[str]) -> None:
        super().__init__()
        self.templates = templates
        self.overrides = overrides  # keys whose database template overrides a config default

    def compose(self) -> ComposeResult:
        with Vertical(id="picker") as box:
            box.border_title = "templates"
            box.border_subtitle = (f"{key('enter')} [dim]start[/dim]  {key('a')} [dim]add[/dim]  "
                                   f"{key('e')} [dim]edit[/dim]  {key('d')} [dim]delete[/dim]  "
                                   f"{key('esc')} [dim]close[/dim]")
            if self.templates:
                yield OptionList(*(Option(self._row(t), id=t.key) for t in self.templates),
                                 id="template-list")
            else:
                yield Static("[dim]no templates yet — press[/dim] " + key("a") + " [dim]to add one[/dim]",
                             id="no-templates")

    def _row(self, t: Template) -> str:
        length = "open" if t.minutes is None else fmt_duration(dt.timedelta(minutes=t.minutes))
        bits = [f"[b]{escape(t.key)}[/b]", escape(t.name), f"[dim]{length}[/dim]"]
        if t.is_break:
            bits.append("[$success]break[/]")
        if t.project:
            bits.append(f"[$primary]{escape('@' + t.project)}[/]")
        if t.tags:
            bits.append(f"[$secondary]{escape('#' + ' #'.join(t.tags))}[/]")
        if t.child:
            bits.append("[dim]child[/dim]")
        if t.quick_key:
            bits.append(f"[dim]key[/dim] {key(escape(t.quick_key))}")
        source = "db·overrides" if t.key in self.overrides else t.source
        bits.append(f"[dim]({source})[/dim]")
        return "  ".join(bits)

    def _highlighted(self) -> str | None:
        if not self.templates:
            return None
        options = self.query_one("#template-list", OptionList)
        if options.highlighted is None:
            return None
        return options.get_option_at_index(options.highlighted).id

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(("start", event.option.id))

    def action_pick(self, action: str) -> None:
        chosen = self._highlighted()
        if action != "add" and chosen is None:
            return
        self.dismiss((action, chosen))

    def action_cancel(self) -> None:
        self.dismiss(None)


class Tick(Checkbox):
    """A checkbox that's visibly empty when off: Textual's draws a dim "X" either way,
    which reads as ticked (and can't be hidden with the terminal theme's ANSI colours)."""

    BUTTON_INNER = " "

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.BUTTON_INNER = "x" if self.value else " "  # the watcher doesn't run for the initial value

    def watch_value(self) -> None:
        self.BUTTON_INNER = "x" if self.value else " "
        super().watch_value()


class TemplateDialog(ModalScreen[dict | None]):
    """Add or edit a template; returns `make_template` fields (with `key`).

    With `template`, its fields prefill the form. With `editing`, the key can't change.
    """

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, template: Template | None = None, *, editing: bool = False,
                 title: str = "new template") -> None:
        super().__init__()
        self.template = template
        self.editing = editing
        self.title_text = title

    def compose(self) -> ComposeResult:
        t = self.template
        minutes = "" if t is None or t.minutes is None else f"{t.minutes:g}"
        with Vertical(id="dialog") as dialog:
            dialog.border_title = self.title_text
            dialog.border_subtitle = f"{key('enter')} [dim]save[/dim]  {key('esc')} [dim]cancel[/dim]"
            yield Label("key [dim](for `start -T`)[/dim]", classes="field")
            yield Input(value=t.key if t and self.editing else "", placeholder="e.g. deep",
                        id="key", compact=True, disabled=self.editing)
            yield Label("name", classes="field")
            yield Input(value=t.name if t else "", placeholder="defaults to the key", id="name",
                        compact=True)
            yield Label("minutes [dim](blank or 0 = open-ended)[/dim]", classes="field")
            yield Input(value=minutes, placeholder="open-ended", type="number", id="minutes",
                        compact=True)
            yield Label("project", classes="field")
            yield Input(value=(t.project or "") if t else "", placeholder="e.g. HG", id="project",
                        compact=True)
            yield Label("tags [dim](comma separated)[/dim]", classes="field")
            yield Input(value=", ".join(t.tags) if t else "", placeholder="deep, writing",
                        id="tags", compact=True)
            yield Label("quick key [dim](one key that starts it here)[/dim]", classes="field")
            yield Input(value=(t.quick_key or "") if t else "", placeholder="optional", id="quick",
                        max_length=1, compact=True)
            with Horizontal(id="flags"):
                yield Tick("break", value=bool(t and t.is_break), id="is-break", compact=True)
                yield Tick("child timer", value=bool(t and t.child), id="child", compact=True)
            with Horizontal(id="buttons"):
                yield Button("save", variant="primary", id="save", compact=True)
                yield Button("cancel", id="cancel", compact=True)

    def on_mount(self) -> None:
        self.query_one("#name" if self.editing else "#key", Input).focus()

    def on_input_submitted(self, _event: Input.Submitted) -> None:
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save":
            self._submit()
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def _submit(self) -> None:
        value = lambda wid: self.query_one(f"#{wid}", Input).value.strip()  # noqa: E731
        raw_minutes = value("minutes")
        try:
            minutes = float(raw_minutes) if raw_minutes else None
        except ValueError:
            self.notify("minutes must be a number", severity="error")
            return
        fields = {
            "key": value("key") if not self.editing else self.template.key,
            "name": value("name") or None,
            "minutes": minutes,
            "project": value("project") or None,
            "tags": [t.strip() for t in value("tags").split(",") if t.strip()],
            "quick_key": value("quick") or None,
            "kind": "break" if self.query_one("#is-break", Checkbox).value else "focus",
            "child": self.query_one("#child", Checkbox).value,
        }
        try:
            make_template(**fields)  # the same checks the service runs; keep the form open on error
        except TemplateError as exc:
            self.notify(str(exc), severity="error")
            return
        self.dismiss(fields)


# --------------------------------------------------------------------------- #
# activity heatmap
# --------------------------------------------------------------------------- #

class ActivityScreen(ModalScreen[None]):
    """A GitHub-style heatmap of tracked time with a day cursor (see app/activity.py).

    Modal (but full-size and opaque) so the main screen's keys — `s` stop, `space`
    pause, … — can't act on timers you can't see from here.
    """

    BINDINGS = [
        Binding("h", "move(-7)", "week", key_display="h/l"),
        Binding("left", "move(-7)", "week", show=False),
        Binding("l", "move(7)", "week", show=False),
        Binding("right", "move(7)", "week", show=False),
        Binding("k", "move(-1)", "day", key_display="j/k"),
        Binding("up", "move(-1)", "day", show=False),
        Binding("j", "move(1)", "day", show=False),
        Binding("down", "move(1)", "day", show=False),
        Binding("escape", "close", "back"),
        Binding("a", "close", "back", show=False),
        Binding("q", "close", "back", show=False),
    ]

    def __init__(self, service: TimerService) -> None:
        super().__init__()
        self.service = service
        self.totals: dict[dt.date, dt.timedelta] = {}
        self.first = self.end = self.cursor = dt.date.today()
        self.weeks = 52

    def compose(self) -> ComposeResult:
        with Vertical(id="activity-main"):
            with Vertical(id="activity-panel", classes="panel") as panel:
                panel.border_title = "activity"
                yield Static("", id="heatmap")
                yield Static("", id="legend")
            day = Static("", id="day", classes="panel")
            day.border_title = "day"
            yield day
            summary = Static("", id="summary", classes="panel")
            summary.border_title = "summary"
            yield summary
        yield Footer()

    @property
    def palette(self):
        """Sand shades for the hourglass theme; dim/size shading for the ANSI terminal theme."""
        return SAND if self.app.theme == THEME.name else ansi_palette("$primary")

    def on_mount(self) -> None:
        self.weeks = weeks_that_fit(self.app.size.width - 6)
        # The column is as wide as the grid: label + cells, plus the panel's border and padding.
        width = LABEL_WIDTH + CELL_WIDTH * self.weeks - 1 + 4
        self.query_one("#activity-main").styles.width = max(width, 60)
        self.totals, self.first, self.end = self.service.activity(self.weeks)
        self.cursor = self.end
        self.query_one("#activity-panel").border_subtitle = (
            f"{self.first:%d %b %Y} → {self.end:%d %b %Y}")
        s = summarise(self.totals, self.first, self.end)
        days = lambda n: f"{n} day" + ("" if n == 1 else "s")  # noqa: E731
        lines = [f"[b $primary]{fmt_hours(s.total)}[/] [dim]tracked in {self.weeks} weeks · "
                 f"{days(s.active_days).replace('day', 'active day')}[/dim]"]
        if s.active_days:
            lines.append(f"[dim]average[/dim] {fmt_hours(s.average)}{SEP}"
                         f"[dim]streak[/dim] {days(s.current_streak)}{SEP}"
                         f"[dim]longest[/dim] {days(s.longest_streak)}{SEP}"
                         f"[dim]best[/dim] {s.best_day:%d %b} ({fmt_hours(s.best_total)})")
        self.query_one("#summary", Static).update("\n".join(lines))
        self.query_one("#legend", Static).update(legend(self.palette, self.service.settings.thresholds))
        self._draw()

    def _draw(self) -> None:
        lines = heatmap_lines(self.totals, self.end, self.weeks, self.service.settings.thresholds,
                              palette=self.palette, cursor=self.cursor,
                              cursor_style="b reverse $primary")
        self.query_one("#heatmap", Static).update("\n".join(lines))
        total = self.totals.get(self.cursor, dt.timedelta())
        text = f"[b]{self.cursor:%a %d %b %Y}[/b]{SEP}"
        if not total:
            text += "[dim]nothing tracked[/dim]"
        else:
            text += f"[b $primary]{fmt_hours(total)}[/]"
            for project, spent in self.service.day_by_project(self.cursor):
                label = escape("@" + project) if project else "[dim]no project[/dim]"
                text += f"{SEP}{label} {fmt_hours(spent)}"
        self.query_one("#day", Static).update(text)

    def action_move(self, days: int) -> None:
        self.cursor = min(self.end, max(self.first, self.cursor + dt.timedelta(days=days)))
        self._draw()

    def action_close(self) -> None:
        self.dismiss()


# --------------------------------------------------------------------------- #
# main app
# --------------------------------------------------------------------------- #

class HourglassApp(App[None]):
    TITLE = "hourglass"

    CSS = """
    Screen { align: center top; background: $background; }

    /* top bar: badge left, clock right (btop-ish) */
    #topbar { dock: top; height: 1; background: $hg-bar; }
    #brand { width: auto; padding: 0 1; background: $primary; color: $hg-on-accent; text-style: bold; }
    #topstate { width: 1fr; padding: 0 1; color: $text-muted; }
    #clock { width: auto; padding: 0 1; color: $text-muted; }
    #topbar.idle #brand { background: $hg-line; color: $foreground; }
    #topbar.break #brand { background: $success; }
    #topbar.paused #brand { background: $secondary; }
    #topbar.overrun #brand { background: $error; }

    #main { width: 76; max-width: 100%; height: auto; margin-top: 1; }
    #main Center { height: auto; }

    /* panels: rounded hairline borders with the title set into the border */
    .panel {
        width: 100%; height: auto; padding: 0 1;
        border: round $hg-line;
        border-title-color: $text-muted; border-title-style: bold;
        border-subtitle-color: $text-muted;
    }
    #timer-panel { border: round $primary; border-title-color: $primary; border-subtitle-color: $primary; }
    #countdown { width: auto; margin: 1 0 0 0; color: $primary; }
    #status { width: auto; max-width: 100%; margin: 1 0; }
    #progress { width: 100%; margin: 0 0 1 0; }
    #progress Bar { width: 1fr; }
    #progress Bar > .bar--bar { color: $primary; background: $hg-track; }
    #progress Bar > .bar--complete { color: $primary; background: $hg-track; }
    #progress PercentageStatus { color: $text-muted; }

    /* state colours: the whole timer panel follows the timer */
    .idle #timer-panel {
        border: round $hg-line; border-title-color: $text-muted; border-subtitle-color: $text-muted;
    }
    .idle #countdown { color: $text-muted; }
    .break #timer-panel {
        border: round $success; border-title-color: $success; border-subtitle-color: $success;
    }
    .break #countdown { color: $success; }
    .break #progress Bar > .bar--bar, .break #progress Bar > .bar--complete { color: $success; }
    .paused #timer-panel {
        border: round $secondary; border-title-color: $secondary; border-subtitle-color: $secondary;
    }
    .paused #countdown { color: $secondary; text-style: dim; }
    .paused #progress Bar > .bar--bar { color: $secondary; }
    .overrun #timer-panel, .break.overrun #timer-panel {
        border: round $error; border-title-color: $error; border-subtitle-color: $error;
    }
    .overrun #countdown { color: $error; }
    .break.overrun #countdown { color: $warning; }
    .overrun #progress Bar > .bar--complete { color: $error; }

    #timers { margin-top: 0; }
    #cycle { margin-top: 0; }
    #today { margin-top: 0; }

    Footer { background: $background; }

    Toast { background: $hg-bar; border-left: outer $primary; }
    Toast.-error { border-left: outer $error; }
    Toast.-warning { border-left: outer $warning; }

    NewTimerScreen { align: center middle; background: $hg-scrim; }
    #dialog {
        width: 54; height: auto; padding: 0 2 1 2;
        border: round $primary; background: $background;
        border-title-color: $primary; border-title-style: bold;
        border-subtitle-color: $text-muted;
    }
    #dialog .field { margin-top: 1; color: $text-muted; }
    #dialog Input { background: $hg-input; border-left: outer $hg-line; padding-left: 1; }
    #dialog Input:focus { background: $hg-input-focus; border-left: outer $primary; }
    #buttons { height: auto; margin-top: 1; align-horizontal: right; }
    #buttons Button { margin-left: 2; min-width: 10; }
    #flags { height: auto; margin-top: 1; }
    #flags Checkbox { margin-right: 3; background: $background; border: none; }
    #flags Checkbox > .toggle--button { color: $primary; background: $hg-input; text-style: bold; }
    #flags Checkbox:focus > .toggle--label { color: $primary; }

    TemplatePicker, TemplateDialog { align: center middle; background: $hg-scrim; }
    #picker {
        width: 90; max-width: 100%; height: auto; max-height: 80%; padding: 1 1;
        border: round $primary; background: $background;
        border-title-color: $primary; border-title-style: bold;
        border-subtitle-color: $text-muted;
    }
    #template-list { height: auto; max-height: 20; border: none; background: $background; }
    #template-list > .option-list--option-highlighted {
        background: $hg-input-focus; color: $foreground; text-style: none;
    }
    #template-list:focus > .option-list--option-highlighted { background: $hg-line; }
    #no-templates { padding: 1 1; }

    ActivityScreen { align: center top; background: $background; }
    #activity-main { max-width: 100%; height: auto; margin-top: 1; }
    #legend { margin-top: 1; }
    """

    BINDINGS = [
        Binding("j", "move(1)", "select", key_display="j/k"),
        Binding("down", "move(1)", "select", show=False),
        Binding("k", "move(-1)", "select", show=False),
        Binding("up", "move(-1)", "select", show=False),
        Binding("space", "toggle", "pause"),
        Binding("p", "toggle", "pause", show=False),
        Binding("s", "stop", "stop"),
        Binding("S", "stop_all", "stop all", show=False),  # kept out of the footer for width
        Binding("n", "new", "new"),
        Binding("c", "new_child", "child"),
        Binding("b", "take_break", "break"),
        Binding("l", "toggle_today", "today", show=False),  # kept out of the footer for width
        Binding("t", "templates", "templates"),
        Binding("a", "activity", "activity"),
        Binding("T", "save_template", "save as template", show=False),
        Binding("q", "quit", "quit"),
    ]

    def __init__(self, service: TimerService, *, notifier: Notifier | None = desktop_notify) -> None:
        super().__init__()
        for theme in THEMES.values():
            self.register_theme(theme)
        self.theme = THEMES[service.settings.theme].name
        self.service = service
        self.notifier = notifier  # desktop notification on time-up; None disables
        self.timer: Timer | None = None      # the selected timer: what the big view shows
        self.active: list[Timer] = []        # every active timer, masters before children
        self.selected: UUID | None = None    # kept across re-reads, so the cursor doesn't jump
        self.templates: list[Template] = []  # for the picker and quick keys
        self.today: list[Timer] = []
        self._alerted: set[UUID] = set()

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static("hourglass", id="brand")
            yield Static("", id="topstate")
            yield Static("", id="clock")
        with Vertical(id="main"):
            with Vertical(id="timer-panel", classes="panel") as panel:
                panel.border_title = "timer"
                with Center():
                    yield Digits("--:--", id="countdown")
                with Center():
                    yield Static("", id="status")
                yield ProgressBar(id="progress", show_eta=False)
            timers = Static("", id="timers", classes="panel")
            timers.border_title = "timers"
            yield timers
            cycle = Static("", id="cycle", classes="panel")
            cycle.border_title = "cycle"
            yield cycle
            today = Static("", id="today", classes="panel")
            today.border_title = "today"
            yield today
        yield Footer()

    def on_mount(self) -> None:
        # Grab the main screen's widgets once. `self.query_one` searches the *active*
        # screen, so querying from the tick while the new-timer dialog is open would
        # raise NoMatches.
        self._main = self.query_one("#main", Vertical)
        self._panel = self.query_one("#timer-panel", Vertical)
        self._topbar = self.query_one("#topbar", Horizontal)
        self._topstate = self.query_one("#topstate", Static)
        self._clock = self.query_one("#clock", Static)
        self._countdown = self.query_one("#countdown", Digits)
        self._status = self.query_one("#status", Static)
        self._cycle = self.query_one("#cycle", Static)
        self._cycle.display = self.service.settings.pomodoro  # the cycle only means something there
        self._progress = self.query_one("#progress", ProgressBar)
        self._today = self.query_one("#today", Static)
        self._timer_list = self.query_one("#timers", Static)
        self.sync()
        self.set_interval(TICK_SECONDS, self.refresh_view)
        self.set_interval(SYNC_SECONDS, self.sync)

    # ------------------------------------------------------------- view

    def sync(self) -> None:
        """Re-read the active timers and today's timers from the database.

        The selection survives the re-read. If the selected timer has gone (stopped
        here or from the CLI), the selection moves to what `service.current()` picks:
        the most recently started running timer, else the newest paused one.
        """
        try:
            self.active = self.service.active()
            if self.selected not in {t.id for t in self.active}:
                current = self.service.current()
                self.selected = None if current is None else current.id
        except TimerError as exc:
            self.active, self.selected = [], None
            self.notify(str(exc), severity="error")
        self._select(self.selected)
        self.today = self.service.today()
        try:
            self.templates = self.service.templates()
        except TimerError:
            self.templates = []
        self.refresh_view()

    def _select(self, timer_id: UUID | None) -> None:
        self.selected = timer_id
        self.timer = next((t for t in self.active if t.id == timer_id), None)

    def _after_action(self, timer: Timer | None = None) -> None:
        """Reload after an action, selecting `timer` if it's still active."""
        if timer is not None and timer.state is not TimerState.DONE:
            self.selected = timer.id
        self.sync()

    def refresh_view(self) -> None:
        timer = self.timer
        main = self._main
        self._countdown.update(countdown_text(timer))
        self._status.update(status_text(timer))
        on_break = timer is not None and timer.kind.is_break
        self._cycle.update(cycle_markup(cycle_text(timer, pomodoros_since_long_break(self.today),
                                                   self.service.settings.long_break_every), on_break))
        self._panel.border_subtitle = mode_text(timer)
        others = len(self.active) - (timer is not None)
        more = f"  [dim]+{others} more active[/dim]" if others > 0 else ""
        self._topstate.update(("" if timer is None else escape(timer.name)) + more)
        # The list only earns its space with more than one timer; with one, the big view says it all.
        self._timer_list.display = len(self.active) > 1
        if self._timer_list.display:
            self._timer_list.update(timers_text(self.active, self.selected))
            self._timer_list.border_subtitle = f"{len(self.active)} active"
        now = dt.datetime.now().astimezone()
        self._clock.update(f"{now:%a %d %b}  [b]{now:%H:%M}[/b]")

        bar = self._progress
        planned = timer.planned_duration if timer else None
        bar.display = planned is not None
        if planned is not None:
            total = planned.total_seconds()
            bar.update(total=total, progress=min(timer.elapsed.total_seconds(), total))

        self._today.update(today_text(self.today))

        for node in (main, self._topbar):
            node.set_class(timer is None, "idle")
            node.set_class(timer is not None and timer.state is TimerState.PAUSED, "paused")
            node.set_class(timer is not None and timer.overrun, "overrun")
            node.set_class(on_break, "break")
        self.sub_title = "" if timer is None else f"{timer.name} — {timer.state}"
        for t in self.active:  # every timer alerts, not only the one on screen
            self._maybe_alert(t)

    def _maybe_alert(self, timer: Timer | None) -> None:
        """Alert once per timer when its planned time is up: bell, toast, desktop notification."""
        if timer is None or not timer.overrun or timer.id in self._alerted:
            return
        self._alerted.add(timer.id)
        self.bell()
        if timer.kind.is_break:
            toast = "Break's over — press n to start focusing"
            title = "hourglass — break's over"
        else:
            toast = f"Time's up for '{escape(timer.name)}' — press b for a break, s to stop"
            title = "hourglass — time's up"
        self.notify(toast, title="hourglass", timeout=15)
        if self.notifier is not None:
            planned = fmt_duration(timer.planned_duration)
            with contextlib.suppress(Exception):  # a failed notification must not take down the TUI
                self.notifier(title, f"{timer.name} ({planned}) is done")

    # ---------------------------------------------------------- actions

    def _run(self, call, *args) -> Timer | None:
        try:
            return call(*args)
        except TimerError as exc:
            self.notify(str(exc), severity="error")
            return None

    def action_toggle(self) -> None:
        if self.timer is None:
            self.notify("no active timer — press n to start one", severity="warning")
            return
        # Act on the timer on screen, not whichever the service would pick by default.
        call = self.service.resume if self.timer.state is TimerState.PAUSED else self.service.pause
        if (timer := self._run(call, str(self.timer.id))) is not None:
            self._after_action(timer)

    def action_stop(self) -> None:
        if self.timer is None:
            self.notify("no active timer to stop", severity="warning")
            return
        if (timer := self._run(self.service.stop, str(self.timer.id))) is not None:
            self.notify(f"Stopped '{escape(timer.name)}' after {fmt_duration(timer.elapsed)}")
            self._after_action()

    def action_stop_all(self) -> None:
        stopped = self._run(self.service.stop_all)
        if stopped:
            noun = "timer" if len(stopped) == 1 else "timers"
            self.notify(f"Stopped {len(stopped)} {noun}")
        self._after_action()

    def action_move(self, step: int) -> None:
        """Move the selection down (`step` 1) or up (-1) the timers panel."""
        order = [t.id for t in tree_order(self.active)]
        if not order:
            return
        i = order.index(self.selected) if self.selected in order else 0
        self._select(order[max(0, min(len(order) - 1, i + step))])
        self.refresh_view()

    def _master_for_child(self) -> Timer | None:
        """Where `c` puts a new child: the selected master, or the selected child's master."""
        t = self.timer
        if t is None or t.kind.is_break:
            return None
        if t.parent_id is None:
            return t
        return next((m for m in self.active if m.id == t.parent_id), None)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """Hide keys that can't do anything right now (the footer drops them)."""
        if action == "move":
            return len(self.active) > 1
        if action == "stop_all":
            return len(self.active) > 1
        if action == "new_child":
            return self._master_for_child() is not None
        return True

    def action_new(self) -> None:
        # Other timers keep running; an active break ends when the new timer starts.
        self.push_screen(NewTimerScreen(self.service.settings.default_focus_minutes),
                         self._start_from_dialog)

    def action_new_child(self) -> None:
        master = self._master_for_child()
        if master is None:
            self.notify("select a timer to start a child inside", severity="warning")
            return
        if master.state is not TimerState.RUNNING:
            self.notify(f"'{escape(master.name)}' is paused — resume it first", severity="warning")
            return
        self.push_screen(NewTimerScreen(self.service.settings.default_focus_minutes, parent=master),
                         lambda result: self._start_from_dialog(result, master.id))

    def action_take_break(self) -> None:
        """Take a break: everything running pauses until it ends. In pomodoro mode the
        current pomodoro is stopped instead and the break is short or long."""
        if (timer := self._run(self.service.start_break)) is not None:
            length = "untimed" if timer.planned_duration is None else fmt_duration(timer.planned_duration)
            self.notify(f"{escape(timer.name).capitalize()} — {length}")
            self._after_action(timer)

    def action_activity(self) -> None:
        self.push_screen(ActivityScreen(self.service))

    # ------------------------------------------------------- templates

    def action_templates(self) -> None:
        defaults = {t.key for t in self.service.settings.templates}
        overrides = {t.key for t in self.templates if t.source == "db" and t.key in defaults}
        self.push_screen(TemplatePicker(self.templates, overrides), self._picked)

    def _picked(self, result: PickerResult | None) -> None:
        if result is None:
            return
        action, chosen = result
        if action == "start":
            self._start_template(chosen)
        elif action == "add":
            self.push_screen(TemplateDialog(), self._save_template)
        elif action == "edit":
            template = next(t for t in self.templates if t.key == chosen)
            self.push_screen(TemplateDialog(template, editing=True, title=f"edit {chosen}"),
                             self._save_template)
        elif action == "delete" and self._run(self.service.delete_template, chosen) is not None:
            self.notify(f"Deleted template '{escape(chosen)}'")
            self.sync()
            self.action_templates()

    def _save_template(self, fields: dict | None) -> None:
        if fields is None:
            return
        if (saved := self._run(lambda: self.service.save_template(**fields))) is not None:
            self.notify(f"Saved template '{escape(saved.key)}'")
            self.sync()
            self.action_templates()

    def action_save_template(self) -> None:
        """Save the selected timer as a new template (the dialog asks for its key)."""
        t = self.timer
        if t is None:
            self.notify("no timer selected to save as a template", severity="warning")
            return
        minutes = None if t.planned_duration is None else t.planned_duration.total_seconds() / 60
        draft = Template(key="new", name=t.name, minutes=minutes, tags=tuple(t.tags),
                         project=t.project, kind="break" if t.kind.is_break else "focus",
                         child=t.parent_id is not None)
        self.push_screen(TemplateDialog(draft, title="save as template"), self._save_template)

    def _start_template(self, template_key: str) -> None:
        if (timer := self._run(self.service.start_template, template_key)) is not None:
            self.notify(f"Started '{escape(timer.name)}' from template '{escape(template_key)}'")
            self._after_action(timer)

    def on_key(self, event) -> None:
        """A template's quick key starts it, on the main screen only."""
        if self.screen is not self.screen_stack[0] or not event.character:
            return
        match = next((t for t in self.templates if t.quick_key == event.character), None)
        if match is not None:
            event.stop()
            self._start_template(match.key)

    def action_toggle_today(self) -> None:
        self._today.display = not self._today.display

    def _start_from_dialog(self, result: NewTimer | None, parent: UUID | None = None) -> None:
        if result is None:
            return
        name, minutes, tags, project = result
        if (timer := self._run(self.service.start, name, minutes, tags, project, parent)) is not None:
            self._after_action(timer)


def run(service: TimerService, *, desktop_notifications: bool = True) -> None:
    HourglassApp(service, notifier=desktop_notify if desktop_notifications else None).run()
