"""`python -m src.meta_onboarding <command>` entry point."""

from __future__ import annotations

from src.meta_onboarding.cli import main

if __name__ == "__main__":  # pragma: no cover - module entry point
    raise SystemExit(main())
