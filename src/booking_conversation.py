"""Reservation operations shared by the voice agent and the staff Inbox."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time

from src import booking_connector as api
from src.control_plane.booking_entitlement import booking_entitled

_AFFIRM = re.compile(
    r"(?:ya|iya|betul|benar|setuju|konfirmasi|oke|ok|yes|correct|confirmed)(?:[ ,]+(?:ya|betul|benar|silakan|lanjut|tolong|please|confirm|book it|sesuai|sudah benar))*",
    re.IGNORECASE,
)


def affirmative(text: str) -> bool:
    return bool(_AFFIRM.fullmatch(text.strip().strip(".!?").strip()))


def _key() -> bytes:
    return os.environ.get("BOOKING_INTERNAL_API_KEY", "").strip().encode()


def _digest(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def offer(tenant: str, conversation: str, action: str, details: dict, turn: int, intent: str) -> str:
    key = _key()
    if not key:
        raise ValueError("booking unavailable")
    body = json.dumps(
        [_digest(tenant, conversation), action, details, turn, intent, int(time.time())],
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()
    encoded = base64.urlsafe_b64encode(body).decode().rstrip("=")
    signature = hmac.new(key, b"booking-offer:" + encoded.encode(), hashlib.sha256).hexdigest()
    return encoded + "." + signature


def open_offer(value: str, tenant: str, conversation: str) -> tuple[str, dict, int, str] | None:
    try:
        encoded, signature = value.split(".", 1)
        key = _key()
        if not key or not hmac.compare_digest(
            hmac.new(key, b"booking-offer:" + encoded.encode(), hashlib.sha256).hexdigest(), signature
        ):
            return None
        owner, action, details, turn, intent, issued = json.loads(
            base64.urlsafe_b64decode(encoded + "===")
        )
        if owner == _digest(tenant, conversation) and 0 <= time.time() - issued <= 900:
            return action, details, turn, intent
    except (ValueError, TypeError, UnicodeError):
        pass
    return None


def published_booking_enabled(config: dict) -> bool:
    """True when the published agent config carries an enabled Booking tool."""
    tools = (config.get("blueprint") or {}).get("tools", [])
    return any(
        isinstance(tool, dict) and tool.get("kind") == "booking" and tool.get("enabled", True)
        for tool in tools
    )


def load_agent(tenant: str) -> dict | None:
    """Read the tenant publication row needed by the Booking seam.

    Returns the neutral shape the conversation code understands: tenant status,
    published provider agent id (may be null) and the published agent config.
    """
    import json
    import uuid as _uuid

    from src.control_plane import db

    try:
        tid = str(_uuid.UUID(str(tenant)))
    except (ValueError, TypeError, AttributeError):
        return None
    sql = (
        "SELECT jsonb_build_object("
        "'tenant_id', t.id::text, 'agent_id', p.agent_id, "
        "'status', t.status, 'config', coalesce(t.agent_config, '{}'::jsonb))::text "
        "FROM public.tenants t "
        "LEFT JOIN public.console_agent_publications p ON p.tenant_id = t.id "
        f"WHERE t.id = '{tid}'::uuid LIMIT 1"
    )
    try:
        raw = db.psql_service(sql).strip()
        parsed = json.loads(raw) if raw else None
    except Exception:  # noqa: BLE001 - an unreadable agent store is "not enabled"
        return None
    return parsed if isinstance(parsed, dict) else None


def agent_enabled(tenant: str, *, agent_id: str | None = None) -> bool:
    agent = load_agent(tenant) or {}
    if agent.get("status") in ("deleted", "suspended"):
        return False
    published_id = agent.get("agent_id")
    if agent_id is not None and published_id and published_id != agent_id:
        return False
    if published_booking_enabled(agent.get("config") or {}):
        return True
    try:
        from src.plugins.registry import get_plugin_registry

        return get_plugin_registry().is_enabled("booking")
    except Exception:  # noqa: BLE001 - no plugin registry => Booking off
        return False


def capture(tenant: str, source: str, conversation: str, intent: str, details: dict) -> dict:
    from src import storage

    slots = {
        "kebutuhan": "Permintaan reservasi",
        "nama": details.get("guest_name"),
        "tanggal": details.get("date"),
        "jam": details.get("time"),
        "pax": details.get("party_size"),
        "telepon": details.get("guest_phone_e164"),
        "source": source,
        "source_conversation_id": conversation,
        "catatan": details.get("special_requests"),
    }
    try:
        storage.init_db()
        ticket, _ = storage.insert_call_ticket_if_absent(
            tenant,
            "booking:" + _digest(conversation, intent),
            "restaurant",
            json.dumps({k: v for k, v in slots.items() if v is not None}, ensure_ascii=False),
        )
    except Exception:
        return {
            "status": "handoff_required",
            "message": "Reservasi belum tersimpan. Mohon hubungi staf.",
        }
    return {
        "status": "capture_only",
        "ticket_id": ticket,
        "message": "Permintaan sudah dicatat untuk staf. Staf perlu mengecek ketersediaan dan mengonfirmasi.",
    }


def execute(
    tenant: str,
    conversation: str,
    source: str,
    peer: str | None,
    operation: str,
    details: dict,
    *,
    turn: int,
    intent: str,
    proof: str = "",
    guest_reply: str = "",
    last_prompt: str | None = None,
) -> dict:
    """Only a subsequent affirmative turn can commit the signed, unchanged proposal."""
    if operation == "confirm":
        candidate = open_offer(proof, tenant, conversation)
        if (
            not candidate
            or candidate[0] == "collect"
            or turn <= candidate[2]
            or not affirmative(guest_reply)
        ):
            return {
                "status": "confirmation_required",
                "message": "Mohon konfirmasi kembali rincian reservasi.",
            }
        operation, details, _, intent = candidate
        if last_prompt is not None:
            normalize = lambda value: " ".join(re.findall(r"\w+", value.casefold()))
            expected = normalize(details.get("_readback", ""))
            if not expected or expected not in normalize(last_prompt):
                return {
                    "status": "confirmation_required",
                    "message": details.get("_readback", "Mohon konfirmasi kembali."),
                }
        committing = True
    else:
        committing = False
    if not booking_entitled(tenant_id=tenant):
        return capture(tenant, source, conversation, intent, details)
    ref = str(details.get("reference_code") or "").upper()
    booking_id = details.get("booking_id")
    if operation in ("lookup", "reschedule", "cancel") and not committing:
        if not peer or not ref:
            return {
                "status": "identity_required",
                "message": "Staf perlu memverifikasi nomor dan kode reservasi Anda.",
            }
        result = api.lookup_booking(tenant_id=tenant, reference_code=ref, guest_phone_e164=peer)
        if not result.get("ok"):
            return capture(tenant, source, conversation, intent, details)
        row = next((r for r in result.get("bookings", []) if r.get("reference_code") == ref), None)
        if not row:
            return {
                "status": "not_found",
                "message": "Reservasi aktif dengan nomor dan kode tersebut belum ditemukan.",
            }
        if operation == "lookup":
            return {
                "status": row["status"],
                "reference_code": ref,
                "message": f"{ref} pada {row['booking_date']} pukul {row['start_time']}, {row['party_size']} orang. Status {row['status']}.",
            }
        booking_id = row["id"]
        details = {**details, "booking_id": booking_id, "reference_code": ref}
    if not committing:
        if operation == "reserve":
            if not all(details.get(k) for k in ("date", "time", "party_size")):
                return {
                    "status": "details_required",
                    "message": "Mohon nama tamu, tanggal, jam, dan jumlah orang.",
                }
            result = api.check_availability(
                tenant_id=tenant,
                date=details["date"],
                time=details["time"],
                party_size=details["party_size"],
                duration_minutes=details.get("duration_minutes"),
                resource_category=details.get("resource_category"),
            )
            if not result.get("ok"):
                return capture(tenant, source, conversation, intent, details)
            if not result.get("available"):
                return {
                    "status": "unavailable",
                    "alternatives": result.get("alternatives", []),
                    "message": result.get("human_summary", "Jadwal tidak tersedia."),
                }
            if not details.get("guest_name"):
                return {
                    "status": "details_required",
                    "message": result.get("human_summary", "Jadwal tersedia.") + " Atas nama siapa?",
                }
        if operation not in ("reserve", "reschedule", "cancel"):
            return {"status": "invalid_operation", "message": "Aksi reservasi tidak dikenal."}
        if operation == "reschedule" and not (
            details.get("date") or details.get("time") or details.get("party_size")
        ):
            return {
                "status": "details_required",
                "message": "Ke tanggal atau jam berapa reservasi ingin dipindah?",
            }
        if operation == "cancel":
            summary = f"Batalkan reservasi {ref}?"
        else:
            subject = (
                f"Ubah jadwal {ref}"
                if operation == "reschedule"
                else f"Reservasi atas nama {details['guest_name']}"
            )
            parts = [
                x
                for x in (
                    details.get("date"),
                    details.get("time"),
                    f"{details['party_size']} orang" if details.get("party_size") else None,
                    details.get("resource_category"),
                    f"{details['duration_minutes']} menit" if details.get("duration_minutes") else None,
                )
                if x
            ]
            summary = f"{subject}, {', '.join(parts)}. Apakah sudah benar?"
        if not _key():
            return capture(tenant, source, conversation, intent, details)
        return {
            "status": "awaiting_guest",
            "message": summary,
            "offer": offer(
                tenant, conversation, operation, {**details, "_readback": summary}, turn, intent
            ),
        }
    dedup = "booking:" + _digest(tenant, conversation, intent, operation)
    if operation == "reserve":
        result = api.create_booking(
            tenant_id=tenant,
            confirmed_by_guest=True,
            date=details["date"],
            time=details["time"],
            party_size=details["party_size"],
            guest_name=details["guest_name"],
            guest_phone_e164=peer or details.get("guest_phone_e164"),
            phone_unverified=not bool(peer),
            source=source,
            source_conversation_id=conversation,
            source_call_id=conversation if source == "ai_voice" else None,
            special_requests=details.get("special_requests"),
            duration_minutes=details.get("duration_minutes"),
            resource_category=details.get("resource_category"),
            idempotency_key=dedup,
        )
    elif operation == "reschedule":
        result = api.reschedule_booking(
            tenant_id=tenant,
            booking_id=booking_id,
            idempotency_key=dedup,
            updates={
                **{
                    k: details[k]
                    for k in (
                        "date",
                        "time",
                        "party_size",
                        "duration_minutes",
                        "resource_category",
                        "special_requests",
                    )
                    if details.get(k) is not None
                },
                "allow_approval_downgrade": True,
            },
        )
    else:
        result = api.cancel_booking(tenant_id=tenant, booking_id=booking_id, idempotency_key=dedup)
    if result.get("fallback"):
        return capture(tenant, source, conversation, intent, details)
    if not result.get("ok"):
        return {
            "status": "conflict",
            "message": result.get("message") or "Jadwal berubah. Silakan pilih jadwal lain.",
            "alternatives": result.get("alternatives", []),
        }
    status, code = result.get("status"), result.get("reference_code")
    if status not in ("confirmed", "not_confirmed", "cancelled") or not code:
        return capture(tenant, source, conversation, intent, details)
    speech_facts = result.get("speech_facts")
    speech_facts = speech_facts if isinstance(speech_facts, dict) else {}
    if status == "confirmed" and "confirmed" in speech_facts and speech_facts["confirmed"] is not True:
        return {
            "status": "booking_status_unverified",
            "reference_code": code,
            "message": f"Status reservasi {code} belum bisa dipastikan. Mohon cek dengan staf.",
        }
    label = {
        "confirmed": "terkonfirmasi",
        "not_confirmed": "menunggu persetujuan staf",
        "cancelled": "dibatalkan",
    }[status]
    message = f"Reservasi {code} {label}."
    hold = speech_facts.get("hold_minutes", result.get("no_show_timer_minutes"))
    if status == "confirmed" and type(hold) is int and hold > 0:
        message += f" Tempat ditahan {hold} menit sejak jam kedatangan."
    return {"status": status, "reference_code": code, "message": message}
