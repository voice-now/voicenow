"""The in-app Meta wizard must say what the verified checklist says.

`docs/setup/meta-app-checklist.md` was walked end to end against Meta's current
console. The wizard used to send self-hosters looking for an "add the WhatsApp
product" menu that no longer exists and led with a generated verify token. This
guard keeps the wizard's page names, order and warnings aligned with the
document, and rejects an example access token of the wrong shape.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIZARD = ROOT / "web" / "components" / "integrations" / "guided-meta-wizard.tsx"
CHECKLIST = ROOT / "docs" / "setup" / "meta-app-checklist.md"

# Present in both the document and the wizard, in this order.
ORDERED_STEPS = [
    "Create the Meta app",
    "App settings → Basic",
    "Use cases → Connect with customers through WhatsApp",
    "WhatsApp Manager → Phone numbers",
    "Step 1. Try it out",
    "docker compose up -d",
    "subscribed_apps",
    "message_template_status_update",
]

# The current console has no WhatsApp product group/menu; the document says so
# explicitly, so the wizard must not send anyone looking for it.
FORBIDDEN = [
    "add the whatsapp product",
    "whatsapp product",
    "whatsapp → configuration",
    "whatsapp > configuration",
    "valid ~24 h",
]

# A 32-character value is an app secret or a verify token, not a Cloud API token.
QUOTED_32_CHARS = re.compile(r"['\"`]([A-Za-z0-9_-]{32})['\"`]")


def _wizard() -> str:
    return WIZARD.read_text()


def _checklist() -> str:
    return CHECKLIST.read_text()


def test_the_checklist_still_defines_the_page_names_the_guard_expects():
    doc = _checklist().lower()
    for phrase in ORDERED_STEPS:
        if phrase == "docker compose up -d":
            continue
        assert phrase.lower() in doc, f"checklist no longer mentions {phrase!r}; update the guard"


def test_wizard_page_names_and_order_match_the_checklist():
    source = _wizard()
    positions = []
    for phrase in ORDERED_STEPS:
        index = source.find(phrase)
        assert index != -1, f"wizard is missing the checklist step {phrase!r}"
        positions.append(index)
    assert positions == sorted(positions), (
        "wizard steps are out of order: " + ", ".join(ORDERED_STEPS)
    )


def test_wizard_keeps_the_documents_warnings():
    source = _wizard()
    assert "no separate WhatsApp menu" in source
    assert "32-character value is an app secret or a verify token" in source
    assert "docker compose restart" in source and "does not" in source
    assert "CONNECTED" in source
    assert "EAA" in source and "EAG" in source and "about 200 characters" in source
    assert "starts with EA (such as EAA or EAG)" in source
    assert "over 100 characters" in source
    assert "message_template_status_update" in source
    assert "unpublished app still receives real messages" in source


def test_wizard_does_not_reintroduce_removed_console_copy():
    lowered = _wizard().lower()
    for phrase in FORBIDDEN:
        assert phrase not in lowered, f"wizard reintroduced removed console copy: {phrase!r}"


def test_wizard_shows_no_32_character_access_token_example():
    failures = QUOTED_32_CHARS.findall(_wizard())
    assert failures == [], f"wizard contains a 32-character token example: {failures}"
