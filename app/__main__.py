"""`uv run -m app ...` — run the hourglass CLI (same as the `hourglass` script)."""

from app.cli import main

raise SystemExit(main())
