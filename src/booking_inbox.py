"""Use authenticated inbound messages and previously sent Booking proposals in the Inbox."""

import re
from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src import booking_conversation as bookings, inbox_wa
from src.booking_connector import business_timezone
from src.contracts.d24 import ChannelInboundEvent
from src.prompts.hours import net_slots
from src.providers.base import AgentReply

_INTENT = re.compile(
    r"\b(reservasi|booking|pesan meja|book a table|reservation)\b|\bVN-\d{6}\b", re.IGNORECASE
)
_REF = re.compile(r"\bVN-\d{6}\b", re.IGNORECASE)
_NAME = re.compile(r"(?:atas nama|nama saya|under the name|name is)\s+([^,.;!?\n]+)", re.IGNORECASE)


def previous_offer(tenant: str, chat: str, at) -> str:
    sql = f"""SELECT CASE WHEN direction='outbound' AND sender='ai' AND status IN ('sent','delivered','read')
                  THEN booking_offer END
            FROM public.inbox_messages WHERE tenant_id='{inbox_wa.tenant_uuid(tenant)}'
            AND channel='whatsapp' AND conversation_id={inbox_wa.literal(chat)}
            AND direction='outbound' AND created_at <= {inbox_wa.timestamp(at)} + interval '1 second'
            AND created_at > {inbox_wa.timestamp(at)} - interval '15 minutes'
            ORDER BY created_at DESC, id DESC LIMIT 1"""
    return inbox_wa._query(sql).strip()


def booking_reply(tenant: str, chat: str, event: ChannelInboundEvent) -> AgentReply | None:
    text = (event.text or "").strip()
    if event.channel != "whatsapp" or not text:
        return None
    explicit = bool(_INTENT.search(text))
    try:
        previous = previous_offer(tenant, chat, event.occurred_at) if not explicit else ""
    except Exception:
        previous = ""
    candidate = bookings.open_offer(previous, tenant, chat) if previous else None
    if not explicit and not candidate:
        return None
    raw = event.sender.lstrip("+")
    peer = "+" + raw if re.fullmatch(r"[1-9]\d{6,14}", raw) else None
    details = dict(candidate[1]) if candidate else {}
    turn = candidate[2] + 1 if candidate else 0
    try:
        enabled = bookings.agent_enabled(tenant)
    except Exception:
        enabled = False
    if candidate and bookings.affirmative(text) and candidate[0] != "collect":
        result = (
            bookings.execute(
                tenant,
                chat,
                "ai_chat",
                peer,
                "confirm",
                {},
                turn=turn,
                intent=event.event_id,
                proof=previous,
                guest_reply=text,
            )
            if enabled
            else bookings.capture(tenant, "ai_chat", chat, candidate[3], details)
        )
        return AgentReply(True, text=result["message"])
    if candidate and text.casefold().rstrip(".!") in ("tidak", "tidak jadi", "no", "batal", "jangan"):
        return AgentReply(True, text="Baik, permintaan itu tidak dilanjutkan.")
    slots = net_slots([text])
    name = _NAME.search(text)
    if name:
        details["guest_name"] = re.split(
            r"\s+(?:untuk|tanggal|besok|pukul|jam)\b", name[1], flags=re.IGNORECASE
        )[0].strip()[:120]
    elif (
        candidate
        and candidate[0] == "collect"
        and all(details.get(k) for k in ("date", "time", "party_size"))
        and not details.get("guest_name")
        and re.fullmatch(r"[A-ZÀ-Ö][\w' -]{1,59}", text)
    ):
        details["guest_name"] = text.strip()
    if slots.get("pax"):
        details["party_size"] = int(slots["pax"])
    if slots.get("jam"):
        details["time"] = slots["jam"].replace(".", ":")
    day = slots.get("tanggal", "")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        details["date"] = day
    elif day:
        offset = {
            "hari ini": 0,
            "malam ini": 0,
            "sore ini": 0,
            "today": 0,
            "tonight": 0,
            "besok": 1,
            "tomorrow": 1,
            "lusa": 2,
        }.get(day)
        tz = business_timezone(tenant) if offset is not None else None
        if tz:
            try:
                details["date"] = (
                    event.occurred_at.astimezone(ZoneInfo(tz)).date() + timedelta(days=offset)
                ).isoformat()
            except ZoneInfoNotFoundError:
                pass
    if (
        candidate
        and not explicit
        and not any(
            (name, slots, _REF.search(text), details.get("guest_name") != candidate[1].get("guest_name"))
        )
    ):
        return None
    ref = _REF.search(text)
    if ref:
        details["reference_code"] = ref[0].upper()
    operation = details.pop("requested_operation", None) or (
        candidate[0] if candidate and candidate[0] != "collect" else "reserve"
    )
    if re.search(r"\b(batal\w*|cancel)\b", text, re.IGNORECASE):
        operation = "cancel"
    elif re.search(r"\b(ubah|pindah|ganti|reschedule)\b", text, re.IGNORECASE):
        operation = "reschedule"
    elif ref:
        operation = "lookup"
    if not enabled or not bookings.booking_entitled(tenant_id=tenant) or not bookings._key():
        result = bookings.capture(
            tenant, "ai_chat", chat, event.event_id, {**details, "special_requests": text[:240]}
        )
    else:
        result = bookings.execute(
            tenant, chat, "ai_chat", peer, operation, details, turn=turn, intent=event.event_id
        )
        if result["status"] in ("details_required", "unavailable", "identity_required"):
            result["offer"] = bookings.offer(
                tenant,
                chat,
                "collect",
                {**details, "requested_operation": operation},
                turn,
                event.event_id,
            )
    return AgentReply(True, text=result["message"], booking_offer=result.get("offer"))
