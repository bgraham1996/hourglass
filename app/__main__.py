"""`uv run -m app ...` — run the hourglass CLI.

`src/` (home of `timer.py` and `libs/`) is only on the import path under pytest,
so put it there for direct runs too. Drop this once the project is packaged.
"""

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from app.cli import main  # noqa: E402

raise SystemExit(main())
