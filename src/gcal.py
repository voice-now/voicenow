"""B2B-13 — Google Calendar adapter (OAuth2 + freebusy, mock-only tested).

Read-only: hanya cek slot kosong via FreeBusy API. Tidak membuat event.

OAuth2 refresh-token grant via raw httpx (no google-client lib per
AGENTS.md §2.3). Lazy access-token cache: refresh on 401 atau expiry.

Safety default: malformed freebusy response (missing "busy") → assume BUSY
across the requested window. Lebih konservatif daripada bilang "free"
padahal response tak bisa dipercaya.

Live smoke DEFERRED (no GCAL_* in env per AGENTS.md §7.7) — pytest cover
happy + sad paths dengan mock httpx.
"""

from __future__ import annotations

import os
import time
from typing import Any

import httpx

_TOKEN_URL = "https://oauth2.googleapis.com/token"
_FREEBUSY_URL = "https://www.googleapis.com/calendar/v3/freeBusy"


class GCalClient:
    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        calendar_id: str,
        client: httpx.Client | None = None,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.calendar_id = calendar_id
        # Lazy: dibuat saat pertama dipakai (supaya make_gcal_from_env()
        # tidak langsung network di import time).
        self._http: httpx.Client | None = client
        # Token cache (instance, bukan class-level — multi-account safe).
        self._token: str | None = None
        self._token_expires_at: float = 0.0

    def _ensure_http(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0))
        return self._http

    def _access_token(self) -> str:
        now = time.monotonic()
        if self._token and now < self._token_expires_at:
            return self._token
        resp = self._ensure_http().post(
            _TOKEN_URL,
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self.refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=10.0,
        )
        try:
            data = resp.json()
        except Exception as e:
            raise RuntimeError("gcal_unavailable") from e
        token = data.get("access_token")
        if not token:
            raise RuntimeError("gcal_unavailable")
        expires_in = int(data.get("expires_in") or 3600)
        # Simpan 60s buffer supaya tidak me-refresh di detik terakhir.
        self._token = token
        self._token_expires_at = now + max(expires_in - 60, 60)
        return token

    def freebusy(self, *, time_min: str, time_max: str) -> list[dict[str, Any]]:
        """Return list busy intervals dalam window [time_min, time_max).

        ON malformed response (missing "busy" key) → return satu interval
        yang mencakup SELURUH window → assume BUSY.
        ON 401 → refresh token + retry sekali; kalau masih gagal → gcal_unavailable.
        ON network/JSON/unknown → raise RuntimeError("gcal_unavailable").
        """
        url = _FREEBUSY_URL
        body = {
            "timeMin": time_min,
            "timeMax": time_max,
            "items": [{"id": self.calendar_id}],
        }
        http = self._ensure_http()

        for attempt in (1, 2):
            headers = {"Authorization": f"Bearer {self._access_token()}"}
            try:
                resp = http.post(url, json=body, headers=headers, timeout=10.0)
            except httpx.HTTPError as e:
                raise RuntimeError("gcal_unavailable") from e
            if resp.status_code == 401 and attempt == 1:
                # Paksa refresh di attempt berikutnya.
                self._token = None
                self._token_expires_at = 0.0
                continue
            try:
                data = resp.json()
            except Exception as e:
                raise RuntimeError("gcal_unavailable") from e
            calendars = data.get("calendars") or {}
            entry = calendars.get(self.calendar_id) or {}
            busy = entry.get("busy")
            if busy is None:
                # Safety default: assume BUSY di seluruh window.
                return [{"start": time_min, "end": time_max}]
            return busy

        # Kedua attempt gagal karena 401 persisten.
        raise RuntimeError("gcal_unavailable")


def make_gcal_from_env() -> GCalClient:
    """Bangun GCalClient dari GCAL_* env vars. Raise RuntimeError bila ada
    yang hilang (caller escalates atau generic answer)."""
    cid = os.environ.get("GCAL_CLIENT_ID")
    secret = os.environ.get("GCAL_CLIENT_SECRET")
    rt = os.environ.get("GCAL_REFRESH_TOKEN")
    cal = os.environ.get("GCAL_CALENDAR_ID")
    if not (cid and secret and rt and cal):
        raise RuntimeError("gcal credentials missing")
    return GCalClient(
        client_id=cid,
        client_secret=secret,
        refresh_token=rt,
        calendar_id=cal,
    )
