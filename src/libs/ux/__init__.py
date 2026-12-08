"""ux — user-facing / interaction building blocks.

- `desktop_notify(title, message)` — fire-and-forget OS notification (`notify.py`).
"""

from .notify import desktop_notify, notification_command

__all__ = ["desktop_notify", "notification_command"]
