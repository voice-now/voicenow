"""The onboarding consent copy must be the canonical AI Inbox notice.

`POST /api/inbox/consent` accepts an acceptance only when the text the owner
saw is byte-for-byte the canonical notice for that locale
(``compare_write``: ``displayed_text != notice.text`` -> 409). The onboarding
screen renders its own i18n copy and posts that same string, while the Settings
screen reads the notice from the API — so when the dictionary drifts, onboarding
can only grant consent from Settings.

The API is the single source of truth: the locale copy must be exactly
``_current_notice(locale).text`` and the notice version must not be duplicated
in the dashboard. Bump ``_NOTICE_VERSION`` and the text together in
``src/control_plane/ai_inbox_consent.py``; this test follows that one file.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.control_plane import ai_inbox_consent as consent

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT = REPO_ROOT / "web"
DICTIONARIES = {
    "en": WEB_ROOT / "lib" / "i18n" / "dictionaries" / "onboarding.en.ts",
    "id": WEB_ROOT / "lib" / "i18n" / "dictionaries" / "onboarding.id.ts",
}

_DISCLOSURE = re.compile(r"inboxDisclosure:\s*\n?\s*'((?:[^'\\]|\\.)*)'")
_JS_ESCAPES = {"\\'": "'", "\\\\": "\\", "\\n": "\n"}


def _displayed_copy(locale: str) -> str:
    path = DICTIONARIES[locale]
    match = _DISCLOSURE.search(path.read_text(encoding="utf-8"))
    assert match, f"{path.relative_to(REPO_ROOT)} has no inboxDisclosure string"
    raw = match.group(1)
    return re.sub(r"\\(['\\n])", lambda m: _JS_ESCAPES["\\" + m.group(1)], raw)


def _dashboard_sources() -> list[Path]:
    files: list[Path] = []
    for pattern in ("*.ts", "*.tsx"):
        files.extend(WEB_ROOT.rglob(pattern))
    return [
        path
        for path in files
        if "node_modules" not in path.parts and ".next" not in path.parts
    ]


@pytest.mark.parametrize("locale", ["en", "id"])
def test_onboarding_copy_is_the_canonical_notice(locale: str) -> None:
    notice = consent._current_notice(locale)
    displayed = _displayed_copy(locale)
    assert displayed == notice.text, (
        f"{DICTIONARIES[locale].relative_to(REPO_ROOT)} shows different text than "
        f"the canonical {locale!r} notice ({notice.version}); onboarding consent "
        "would 409 because displayed_text != notice.text"
    )


def test_notice_version_is_single_sourced() -> None:
    """Only the API module may name the notice version."""
    version = consent._current_notice("en").version
    owners = sorted(
        str(path.relative_to(REPO_ROOT))
        for path in [*REPO_ROOT.glob("src/**/*.py"), *_dashboard_sources()]
        if version in path.read_text(encoding="utf-8", errors="ignore")
    )
    assert owners == ["src/control_plane/ai_inbox_consent.py"], owners


@pytest.mark.parametrize("locale", ["en", "id"])
def test_notice_copy_has_no_commercial_language(locale: str) -> None:
    """The shipped copy must match the de-commercialised, English-first product."""
    text = consent._current_notice(locale).text.lower()
    for phrase in ("paid subscription", "langganan berbayar", "subscription tier", "paid plan"):
        assert phrase not in text, f"{locale} notice sells a subscription: {phrase!r}"
