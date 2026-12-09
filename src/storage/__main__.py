"""`python -m src.storage` — preserved CLI entry point (see src/storage/cli.py)."""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
