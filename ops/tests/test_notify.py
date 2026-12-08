"""Tests for libs.ux.notify — command construction only; nothing is actually posted."""

from __future__ import annotations

import pytest

from libs.ux import desktop_notify, notification_command

HAS = lambda name: f"/usr/bin/{name}"  # noqa: E731
MISSING = lambda name: None  # noqa: E731


def test_macos_passes_text_as_arguments_not_script():
    tricky = 'say "hi" \\ & end run'
    argv = notification_command("hourglass", tricky, platform="darwin", which=HAS)
    assert argv[0] == "osascript"
    assert argv[-3:] == ["hourglass", tricky, "Glass"]
    script = " ".join(argv[1:-3])
    assert tricky not in script and "hourglass" not in script  # user text never in the source


def test_macos_without_sound():
    argv = notification_command("t", "m", sound=None, platform="darwin", which=HAS)
    assert argv[-1] == ""


def test_linux_uses_notify_send():
    argv = notification_command("t", "m", platform="linux", which=HAS)
    assert argv == ["notify-send", "--app-name", "t", "t", "m"]


@pytest.mark.parametrize("platform, which", [("darwin", MISSING), ("linux", MISSING), ("win32", HAS)])
def test_unsupported_returns_none(platform, which):
    assert notification_command("t", "m", platform=platform, which=which) is None


def test_desktop_notify_dispatches_via_spawn():
    calls = []
    assert desktop_notify("t", "m", spawn=calls.append, platform="darwin", which=HAS) is True
    assert calls and calls[0][0] == "osascript"


def test_desktop_notify_unsupported_or_failing_is_false():
    assert desktop_notify("t", "m", spawn=lambda a: None, platform="win32", which=HAS) is False

    def boom(argv):
        raise OSError("gone")

    assert desktop_notify("t", "m", spawn=boom, platform="darwin", which=HAS) is False
