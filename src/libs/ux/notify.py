"""Desktop notifications — fire-and-forget, stdlib only.

macOS: `osascript` (`display notification`). Linux: `notify-send` if installed.
Anything else, or a missing tool: quietly does nothing and returns False.

Title/message are passed to osascript as *arguments* (`on run argv`), never
interpolated into the AppleScript source, so quotes or backslashes in user text
(e.g. a timer name) can't break or inject into the script.

Note (macOS): notifications posted via osascript are attributed to "Script
Editor"; if none appear, allow notifications for Script Editor in
System Settings → Notifications.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence

_APPLESCRIPT = (
    "on run argv",
    "  if (count of argv) > 2 and item 3 of argv is not \"\" then",
    "    display notification (item 2 of argv) with title (item 1 of argv) sound name (item 3 of argv)",
    "  else",
    "    display notification (item 2 of argv) with title (item 1 of argv)",
    "  end if",
    "end run",
)

Spawner = Callable[[Sequence[str]], object]


def _spawn(argv: Sequence[str]) -> object:
    """Start the command without waiting for it or inheriting the terminal's I/O."""
    return subprocess.Popen(
        list(argv),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def notification_command(title: str, message: str, *, sound: str | None = "Glass",
                         platform: str = sys.platform,
                         which: Callable[[str], str | None] = shutil.which) -> list[str] | None:
    """The argv that would show the notification here, or None if unsupported."""
    if platform == "darwin" and which("osascript"):
        argv = ["osascript"]
        for line in _APPLESCRIPT:
            argv += ["-e", line]
        return [*argv, title, message, sound or ""]
    if platform.startswith("linux") and which("notify-send"):
        return ["notify-send", "--app-name", title, title, message]
    return None


def desktop_notify(title: str, message: str, *, sound: str | None = "Glass",
                   spawn: Spawner = _spawn, **detect) -> bool:
    """Show a desktop notification. Returns True if one was dispatched."""
    argv = notification_command(title, message, sound=sound, **detect)
    if argv is None:
        return False
    try:
        spawn(argv)
    except OSError:
        return False
    return True
