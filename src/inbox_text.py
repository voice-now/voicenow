"""Pure text helpers shared by the inbox transport, core and routes.

No DOM/WhatsApp dependency: this module must stay importable from anywhere
(transport layer, core orchestrator, UAT policy, request routes) without
pulling in Playwright or page state.
"""
from __future__ import annotations

import re
import unicodedata

_STOP = {'stop', 'berhenti', 'unsubscribe', 'jangan hubungi saya lagi', 'jangan kirim pesan lagi'}


def norm_title(title) -> str:
    return ' '.join(unicodedata.normalize('NFKC', str(title or '')).split()).casefold()


def number_digits(title) -> str | None:
    """Digits of a phone-number title (+62 812-3456-7890 / 0812…), else None."""
    text = str(title or '').strip()
    if not re.fullmatch(r'\+?[\d\s().-]{8,24}', text):
        return None
    digits = re.sub(r'\D', '', text)
    if digits.startswith('0'):
        digits = '62' + digits[1:]
    return digits if 8 <= len(digits) <= 15 else None


def norm_text(value) -> str:
    """Bandingkan teks pesan tanpa beda spasi/baris (DOM WA menggabung span)."""
    return ' '.join(str(value or '').split())


def loose_text(value) -> str:
    """Letters/digits only, casefolded: WhatsApp formatting (*bold*, _italic_) and
    emoji rendering never decide whether a bubble is ours."""
    text = unicodedata.normalize('NFKC', str(value or '')).casefold()
    return ''.join(ch for ch in text if ch.isalnum())


def is_stop(text) -> bool:
    return norm_text(text).casefold().strip(' .!') in _STOP
