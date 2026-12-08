"""Locale selection shared by every prompt block (no prompt text lives here).

Each block owns its ``{"en": ..., "id": ...}`` table and calls :func:`localized`
to pick a row, so the language choice never adds a branch to control flow.
English is the default: an unknown or missing locale falls back to ``en``.
"""

from __future__ import annotations

LOCALES: tuple[str, ...] = ("en", "id")


def normalize_locale(locale: str | None) -> str:
    """Canonical locale key: ``"en"`` for anything that is not ``"id"``."""
    return locale if locale in LOCALES else "en"


def localized(table: dict[str, str], locale: str | None) -> str:
    """Pick the row for ``locale`` from a per-block ``en``/``id`` table."""
    return table[normalize_locale(locale)]
