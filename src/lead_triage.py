"""Sales Lite — deterministic lead triage for the Human Inbox.

The Human Inbox is a queue, not a CRM. A lead that arrives through a published
link usually opens with a pre-filled intro message; this module reads that one
message and extracts the few facts a person needs before taking over:

* ``goal`` — what the business wants the receptionist to do;
* ``message_volume`` — how many chats it expects (per day/week/month);
* ``site_scale`` — pages, products, locations or team size;
* ``meta_ready`` — whether a Meta app / WABA / verified business is in place.

Those facts are stored next to a single optional tag:

===============  =========================================================
``hot``          Strong, immediate fit: real volume, a concrete goal, and
                 Meta readiness or an explicit "start now" signal.
``warm``         Engaged and relevant, but at least one buying signal is
                 missing (volume, scale, readiness).
``not_interested`` The person said so plainly; stop the automation here.
``qualified``    Set by a human or the agent after a real qualification
                 conversation. Never assigned by the classifier.
===============  =========================================================

Everything here is pure and cheap (no model call, no network), so it can run
inline when a message is stored and the result is reproducible in a test. The
classifier only raises a tag when there is evidence; a plain "hi" stays
unclassified so the queue is not filled with false positives.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

LEAD_TAGS: tuple[str, ...] = ("hot", "warm", "not_interested", "qualified")
CLASSIFIER_VERSION = "sales-lite-v1"

# A tag only the classifier may produce. `qualified` is a human decision.
CLASSIFIER_TAGS: tuple[str, ...] = ("hot", "warm", "not_interested")

_NEGATIVE = (
    "not interested",
    "no thanks",
    "no thank you",
    "not for us",
    "just browsing",
    "only browsing",
    "just looking",
    "stop messaging",
    "tidak tertarik",
    "tidak minat",
    "belum butuh",
)

_URGENT = (
    "asap",
    "urgent",
    "right away",
    "this week",
    "today",
    "tomorrow",
    "secepatnya",
    "segera",
    "minggu ini",
    "hari ini",
)

_BUYING = (
    "demo",
    "set up",
    "setup",
    "integrate",
    "implementation",
    "implement",
    "onboard",
    "migrate",
    "automate",
    "automation",
    "go live",
    "subscribe",
    "purchase",
    "budget",
    "retainer",
    "coba",
    "pasang",
)

_META_READY = (
    "meta business",
    "meta app",
    "meta cloud api",
    "whatsapp business account",
    "whatsapp business api",
    "waba",
    "system user token",
    "business verification",
    "verified business",
    "tech provider",
    "akun whatsapp business",
)

_META_NOT_READY = re.compile(
    r"(?:no|not|without|do not have|don't have|does not have|belum|tidak)\s+"
    r"(?:\w+\s+){0,3}(?:meta|whatsapp business|waba|verified)",
    re.IGNORECASE,
)

_GOAL_LABEL = re.compile(
    r"(?:goal|objective|use case|tujuan|kebutuhan)\s*[:=-]\s*([^\n\r.!?]{3,180})",
    re.IGNORECASE,
)
_GOAL_STRONG = re.compile(
    r"(?:we want to|we need to|looking for|looking to|i want to|"
    r"saya mau|kami mau|butuh)\s+([^\n\r.!?]{3,180})",
    re.IGNORECASE,
)
# "1,200 messages per month" and "Messages per month: 1,200" are both common.
_VOLUME_AFTER = re.compile(
    r"(\d[\d.,]*)\s*(messages?|chats?|conversations?|pesan|percakapan|leads?)\s*"
    r"(?:(?:per|/|a|each)\s*(day|week|month|hari|minggu|bulan))?",
    re.IGNORECASE,
)
_VOLUME_BEFORE = re.compile(
    r"(?:messages?|chats?|conversations?|pesan|percakapan|leads?)\s*"
    r"(?:(?:per|/|a|each)\s*)?(day|week|month|hari|minggu|bulan)?\s*"
    r"[:=-]?\s*(\d[\d.,]*)",
    re.IGNORECASE,
)
_SCALE = re.compile(
    r"(\d[\d.,]*)\s*(pages?|products?|locations?|branches?|agents?|staff|"
    r"halaman|produk|cabang|karyawan)\b",
    re.IGNORECASE,
)

_PERIODS = {
    "day": "day",
    "hari": "day",
    "week": "week",
    "minggu": "week",
    "month": "month",
    "bulan": "month",
}

_UNITS = {
    "page": "pages",
    "pages": "pages",
    "halaman": "pages",
    "product": "products",
    "products": "products",
    "produk": "products",
    "location": "locations",
    "locations": "locations",
    "branch": "locations",
    "branches": "locations",
    "cabang": "locations",
    "agent": "agents",
    "agents": "agents",
    "staff": "staff",
    "karyawan": "staff",
}


def normalize_lead_tag(value: Any) -> str | None:
    """Validate one tag from an API/tool caller; ``None`` clears the tag.

    Raises ``ValueError`` for anything outside :data:`LEAD_TAGS` so a route can
    answer 422 and a tool can refuse without guessing.
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    if text not in LEAD_TAGS:
        raise ValueError("unknown lead tag")
    return text


def _number(raw: str) -> int | None:
    """Parse ``1,200`` / ``1.200`` / ``1200`` into an int; ``None`` if unusable."""
    text = str(raw or "").strip().rstrip(".,")
    if not text:
        return None
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", text):
        text = re.sub(r"[.,]", "", text)
    else:
        text = text.replace(",", ".").split(".")[0]
        if not text.isdigit():
            return None
    try:
        value = int(text)
    except ValueError:
        return None
    return value if 0 < value < 10_000_000 else None


def _goal_of(text: str) -> str | None:
    """A labelled goal, or a strongly worded one of at least three words."""
    match = _GOAL_LABEL.search(text)
    if not match:
        strong = _GOAL_STRONG.search(text)
        if not strong or len(strong.group(1).split()) < 3:
            return None
        match = strong
    value = re.sub(r"\s+", " ", match.group(1)).strip(" .,;:-")
    return value[:180] or None


def _volume_of(text: str) -> tuple[int, str] | None:
    match = _VOLUME_AFTER.search(text)
    if match:
        value = _number(match.group(1))
        if value is not None:
            return value, _PERIODS.get((match.group(3) or "month").lower(), "month")
    match = _VOLUME_BEFORE.search(text)
    if not match:
        return None
    value = _number(match.group(2))
    if value is None:
        return None
    return value, _PERIODS.get((match.group(1) or "month").lower(), "month")


def _scale_of(text: str) -> tuple[int, str] | None:
    match = _SCALE.search(text)
    if not match:
        return None
    value = _number(match.group(1))
    if value is None:
        return None
    unit = _UNITS.get(match.group(2).lower(), "units")
    return value, unit


def _meta_ready(text: str) -> bool | None:
    lowered = text.lower()
    if _META_NOT_READY.search(lowered):
        return False
    if any(marker in lowered for marker in _META_READY):
        return True
    return None


def _contains_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


def classify_lead_intent(
    text: Any,
    *,
    message_volume: int | None = None,
    site_scale: int | None = None,
    meta_ready: bool | None = None,
) -> dict[str, Any]:
    """Classify one inbound message into ``hot``/``warm``/``not_interested``.

    ``message_volume``, ``site_scale`` and ``meta_ready`` let a caller pass
    facts it already knows (for example from a lead form) when the message
    itself does not repeat them.

    Returns ``{"lead_tag": str | None, "lead_context": dict}``. An empty
    ``lead_context`` with ``lead_tag=None`` means "no evidence yet": callers
    should leave the conversation unclassified rather than guess.
    """
    body = re.sub(r"\s+", " ", str(text or "")).strip()
    if not body:
        return {"lead_tag": None, "lead_context": {}}
    lowered = body.lower()

    if _contains_any(lowered, _NEGATIVE):
        return {
            "lead_tag": "not_interested",
            "lead_context": {
                "source": "intro",
                "classifier": CLASSIFIER_VERSION,
                "signals": ["declined"],
            },
        }

    context: dict[str, Any] = {"source": "intro", "classifier": CLASSIFIER_VERSION}
    signals: list[str] = []
    score = 0

    goal = _goal_of(body)
    if goal:
        context["goal"] = goal
        signals.append("goal")
        score += 1

    volume = _volume_of(body)
    if volume:
        count, period = volume
        context["message_volume"] = count
        context["message_period"] = period
        signals.append("message_volume")
        if count >= 500:
            score += 2
        elif count >= 100:
            score += 1
    elif isinstance(message_volume, int) and message_volume > 0:
        context["message_volume"] = message_volume
        context["message_period"] = "month"
        context["message_volume_source"] = "form"
        signals.append("message_volume")
        if message_volume >= 500:
            score += 2
        elif message_volume >= 100:
            score += 1

    scale = _scale_of(body)
    if scale:
        count, unit = scale
        context["site_scale"] = count
        context["site_unit"] = unit
        signals.append("site_scale")
        if count >= 20:
            score += 1
    elif isinstance(site_scale, int) and site_scale > 0:
        context["site_scale"] = site_scale
        context["site_scale_source"] = "form"
        signals.append("site_scale")

    ready = _meta_ready(body) if meta_ready is None else bool(meta_ready)
    if ready is not None:
        context["meta_ready"] = ready
        signals.append("meta_ready")
        if ready:
            score += 1

    if _contains_any(lowered, _URGENT):
        signals.append("urgent")
        score += 1
    if _contains_any(lowered, _BUYING):
        signals.append("buying_intent")
        score += 1

    context["signals"] = signals
    if not signals:
        return {"lead_tag": None, "lead_context": {}}
    if score >= 3:
        return {"lead_tag": "hot", "lead_context": context}
    if score >= 1:
        return {"lead_tag": "warm", "lead_context": context}
    return {"lead_tag": None, "lead_context": {}}


def set_lead_tag(
    tenant_id: str,
    conversation: str,
    tag: Any,
    *,
    context: Mapping[str, Any] | None = None,
    channel: str | None = None,
    actor_id: str | None = None,
) -> dict[str, Any]:
    """Agent-callable hook: persist one tag (and optional evidence) on a thread.

    Thin wrapper over :func:`src.inbox_wa.set_lead_tag` so an orchestrator or
    tool caller only has to import this module.
    """
    from src import inbox_wa

    return inbox_wa.set_lead_tag(
        tenant_id,
        conversation,
        normalize_lead_tag(tag),
        context=context,
        channel=channel,
        actor_id=actor_id,
    )


def classify_and_tag(
    tenant_id: str,
    conversation: str,
    *,
    text: str | None = None,
    channel: str | None = None,
    overwrite: bool = False,
    actor_id: str | None = None,
) -> dict[str, Any]:
    """Classify a thread from its first inbound message and store the result.

    When ``text`` is omitted the earliest customer message is read from the
    Inbox. An existing tag is kept unless ``overwrite`` is true, so a human's
    ``qualified`` decision is never silently replaced by a heuristic.
    """
    from src import inbox_wa

    body = text
    if body is None:
        body = inbox_wa.first_inbound_text(tenant_id, conversation, channel=channel or "whatsapp")
    classified = classify_lead_intent(body or "")
    tag = classified.get("lead_tag")
    result: dict[str, Any] = {
        "conversation_id": conversation,
        "lead_tag": None,
        "lead_context": classified.get("lead_context") or {},
        "applied": False,
    }
    if not tag:
        return result
    if not overwrite:
        current = inbox_wa.thread(tenant_id, conversation, channel=channel or "whatsapp")
        if current and current.get("lead_tag"):
            result["lead_tag"] = current.get("lead_tag")
            return result
    row = inbox_wa.set_lead_tag(
        tenant_id,
        conversation,
        tag,
        context=classified.get("lead_context"),
        channel=channel,
        actor_id=actor_id,
    )
    result.update(
        {
            "lead_tag": row.get("lead_tag"),
            "lead_context": row.get("lead_context") or {},
            "applied": True,
        }
    )
    return result


def auto_tag_inbound(
    tenant_id: str,
    conversation: str,
    *,
    text: str | None,
    channel: str | None = None,
) -> dict[str, Any] | None:
    """Tag a new inbound message when the classifier is confident.

    Called on the inbound path; returns ``None`` (and writes nothing) when the
    text carries no signal, so ordinary chat traffic never touches the table.
    """
    classified = classify_lead_intent(text or "")
    tag = classified.get("lead_tag")
    if not tag:
        return None
    from src import inbox_wa

    try:
        return inbox_wa.set_lead_tag(
            tenant_id,
            conversation,
            tag,
            context=classified.get("lead_context"),
            channel=channel,
            only_if_unset=True,
        )
    except (inbox_wa.InboxError, inbox_wa.InboxStoreUnavailable):
        return None


__all__ = [
    "CLASSIFIER_TAGS",
    "CLASSIFIER_VERSION",
    "LEAD_TAGS",
    "auto_tag_inbound",
    "classify_and_tag",
    "classify_lead_intent",
    "normalize_lead_tag",
    "set_lead_tag",
]
