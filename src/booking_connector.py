"""HTTP Booking Connector (Voice Now -> api-booking.voicenow.id/internal/v1/*).

Fail-safe wajib: bila BOOKING_API_URL kosong, tenant tidak berhak, atau API timeout (>3s)/5xx,
seluruh fungsi mengembalikan ``{"fallback": "capture_only", ...}`` agar panggilan tetap berjalan
dengan mode tiket konfirmasi manual tanpa pernah mengarang ketersediaan meja.
"""

from __future__ import annotations

import os
import uuid
from urllib.parse import urlsplit

import httpx

TIMEOUT_SECONDS = 3.0


def _config() -> tuple[str, str]:
    base = os.environ.get("BOOKING_API_URL", "").strip().rstrip("/")
    key = os.environ.get("BOOKING_INTERNAL_API_KEY", "").strip()
    return base, key


def configured() -> bool:
    base, key = _config()
    try:
        url = urlsplit(base)
    except ValueError:
        return False
    return bool(key and url.scheme in ("http", "https") and url.hostname)


def _headers(tenant_id: str, api_key: str, idempotency_key: str | None = None) -> dict[str, str]:
    hdrs = {
        "Authorization": f"Bearer {api_key}",
        "X-Tenant-Id": tenant_id,
        "Content-Type": "application/json",
    }
    if idempotency_key:
        hdrs["X-Idempotency-Key"] = idempotency_key
    return hdrs


def _fallback(reason: str) -> dict:
    return {"ok": False, "fallback": "capture_only", "reason": reason}


def check_availability(
    *,
    tenant_id: str,
    date: str,
    time: str,
    party_size: int | None,
    duration_minutes: int | None = None,
    resource_category: str | None = None,
    entitled: bool = True,
) -> dict:
    if not entitled:
        return _fallback("not_entitled")
    if party_size is None or party_size < 1:
        return {"ok": False, "error": "party_size_required", "message": "Jumlah tamu wajib ditanyakan terlebih dahulu."}
    base, key = _config()
    if not base or not key:
        return _fallback("connector_unconfigured")

    payload: dict = {"date": date, "time": time, "party_size": int(party_size)}
    if duration_minutes is not None:
        payload["duration_minutes"] = int(duration_minutes)
    if resource_category:
        payload["resource_category"] = resource_category

    try:
        res = httpx.post(
            f"{base}/internal/v1/availability",
            json=payload,
            headers=_headers(tenant_id, key),
            timeout=TIMEOUT_SECONDS,
        )
        if res.status_code >= 500 or res.status_code in (401, 403, 429):
            return _fallback(f"upstream_{res.status_code}")
        if res.status_code == 404 and res.json().get("error") == "onboarding_required":
            return _fallback("onboarding_required")
        return {"ok": res.status_code < 400, **res.json()}
    except Exception:
        return _fallback("upstream_unreachable")


def create_booking(
    *,
    tenant_id: str,
    confirmed_by_guest: bool,
    date: str,
    time: str,
    party_size: int,
    guest_name: str,
    guest_phone_e164: str | None = None,
    phone_unverified: bool = False,
    special_requests: str | None = None,
    source: str = "ai_voice",
    source_call_id: str | None = None,
    source_conversation_id: str | None = None,
    duration_minutes: int | None = None,
    resource_id: str | None = None,
    resource_category: str | None = None,
    idempotency_key: str | None = None,
    entitled: bool = True,
) -> dict:
    if not entitled:
        return _fallback("not_entitled")
    if confirmed_by_guest is not True:
        return {"ok": False, "error": "confirm_gate_required"}

    base, key = _config()
    if not base or not key:
        return _fallback("connector_unconfigured")

    idem = idempotency_key or f"{source}:{source_call_id or source_conversation_id or uuid.uuid4()}"
    payload: dict = {
        "confirmed_by_guest": True,
        "date": date,
        "time": time,
        "party_size": int(party_size),
        "guest_name": guest_name,
        "guest_phone_e164": guest_phone_e164,
        "phone_unverified": bool(phone_unverified or not guest_phone_e164),
        "special_requests": special_requests,
        "source": source,
        "source_call_id": source_call_id,
        "source_conversation_id": source_conversation_id,
    }
    if duration_minutes is not None:
        payload["duration_minutes"] = int(duration_minutes)
    if resource_id:
        payload["resource_id"] = resource_id
    if resource_category:
        payload["resource_category"] = resource_category

    try:
        res = httpx.post(
            f"{base}/internal/v1/bookings",
            json=payload,
            headers=_headers(tenant_id, key, idem),
            timeout=TIMEOUT_SECONDS,
        )
        if res.status_code >= 500 or res.status_code in (401, 403, 429):
            return _fallback(f"upstream_{res.status_code}")
        result = res.json()
        if res.status_code == 409 and result.get("error") == "onboarding_required":
            return _fallback("onboarding_required")
        return {"ok": res.status_code in (200, 201), **result}
    except Exception:
        return _fallback("upstream_unreachable")


def lookup_booking(
    *,
    tenant_id: str,
    reference_code: str | None = None,
    guest_phone_e164: str | None = None,
    entitled: bool = True,
) -> dict:
    if not entitled:
        return _fallback("not_entitled")
    base, key = _config()
    if not base or not key:
        return _fallback("connector_unconfigured")
    try:
        res = httpx.post(
            f"{base}/internal/v1/bookings/lookup",
            json={k: v for k, v in {"reference_code": reference_code, "guest_phone_e164": guest_phone_e164}.items() if v},
            headers=_headers(tenant_id, key),
            timeout=TIMEOUT_SECONDS,
        )
        if res.status_code >= 500 or res.status_code in (401, 403, 429):
            return _fallback(f"upstream_{res.status_code}")
        return {"ok": res.status_code < 400, **res.json()}
    except Exception:
        return _fallback("upstream_unreachable")


def reschedule_booking(
    *,
    tenant_id: str,
    booking_id: str,
    updates: dict,
    idempotency_key: str | None = None,
    entitled: bool = True,
) -> dict:
    if not entitled:
        return _fallback("not_entitled")
    base, key = _config()
    if not base or not key:
        return _fallback("connector_unconfigured")
    try:
        res = httpx.patch(
            f"{base}/internal/v1/bookings/{booking_id}",
            json=updates,
            headers=_headers(tenant_id, key, idempotency_key or str(uuid.uuid4())),
            timeout=TIMEOUT_SECONDS,
        )
        if res.status_code >= 500 or res.status_code in (401, 403, 429):
            return _fallback(f"upstream_{res.status_code}")
        return {"ok": res.status_code < 400, **res.json()}
    except Exception:
        return _fallback("upstream_unreachable")


def cancel_booking(
    *,
    tenant_id: str,
    booking_id: str,
    reason: str | None = None,
    idempotency_key: str | None = None,
    entitled: bool = True,
) -> dict:
    if not entitled:
        return _fallback("not_entitled")
    base, key = _config()
    if not base or not key:
        return _fallback("connector_unconfigured")
    try:
        res = httpx.post(
            f"{base}/internal/v1/bookings/{booking_id}/cancel",
            json={"reason": reason} if reason else {},
            headers=_headers(tenant_id, key, idempotency_key or str(uuid.uuid4())),
            timeout=TIMEOUT_SECONDS,
        )
        if res.status_code >= 500 or res.status_code in (401, 403, 429):
            return _fallback(f"upstream_{res.status_code}")
        return {"ok": res.status_code < 400, **res.json()}
    except Exception:
        return _fallback("upstream_unreachable")


def business_timezone(tenant_id: str) -> str | None:
    base, key = _config()
    if not base or not key:
        return None
    try:
        response = httpx.get(f"{base}/internal/v1/context", headers=_headers(tenant_id, key), timeout=TIMEOUT_SECONDS)
        return response.json().get("timezone") if response.is_success else None
    except (httpx.HTTPError, ValueError):
        return None
