"""MT-12 container-side reporter — stdlib only, fire-and-forget.

Reads env:
  CONTROL_PLANE_URL  (default http://127.0.0.1:3000  — host control plane)
  INGEST_KEY         (per-tenant raw key, from provision docker_run env)
  TENANT_ID          (per-tenant UUID, from provision docker_run env)
  TELEMETRY_ENABLED  ("1" to enable hook in storage/webrtc; report_usage itself
                     is callable directly regardless — caller decides)

report_usage(call_id, seconds, kind="call_seconds"):
  Batch payload = [{tenant_id, call_id, seconds, kind, reported_at}] (array
  with one entry — shape satisfies control plane batch).
  Fire-and-forget with short timeout (2s), NEVER raises to caller.
  Returns True if HTTP 200/202 (best-effort), False otherwise (swallowed).
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone


# A public control-plane endpoint may sit behind a CDN that rejects the default
# "Python-urllib" user agent, so telemetry always sends its own UA.
_UA = "voice-now-container/1"

# The terminal capture is one application-owned event per tenant/call, not
# a claim that a provider transcription item survives reconnects.
CALL_END_REQUEST_EVENT = 'call-end-request:v1'


def ticket_relay_key(ticket: dict) -> str:
    import hashlib
    event = ticket.get('followup_event_id')
    suffix = ':' + hashlib.sha256(str(event).encode()).hexdigest() if event else ''
    return f"ticket:{ticket.get('call_id')}{suffix}"


def queue_ticket_in_transaction(conn, tenant: str, payload: dict) -> None:
    """Persist a new request and its relay in the SAME tenant SQLite commit."""
    if _env('VN_TENANT_RUNTIME') != '1' or _env('TENANT_ID') != tenant or not _env('INGEST_KEY'):
        return
    conn.execute(_OUTBOX_DDL)
    now = time.time()
    conflict = ('DO NOTHING' if payload.get('followup_event_id')
                else 'DO UPDATE SET payload=excluded.payload')
    conn.execute('''INSERT INTO relay_outbox(key,kind,payload,attempts,next_at,created_at)
        VALUES (?, 'ticket', ?, 0, ?, ?) ON CONFLICT(key) ''' + conflict,
        (ticket_relay_key(payload), json.dumps(payload, ensure_ascii=False), now, now))


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _http_url(url: str) -> bool:
    """True bila url ber-skema http/https (blokir file://, dsb.)."""
    from urllib.parse import urlparse

    try:
        return urlparse(url).scheme in ("http", "https")
    except Exception:
        return False


def _relay_url(base: str, path: str) -> str | None:
    """URL relay final dengan guard eksplisit (WA-TIME 3 Nov): skema wajib
    http/https dan host ter-parse non-kosong, dikunci ke env CONTROL_PLANE_URL
    milik operator — BUKAN input permintaan, sehingga loopback/host internal
    (mis. http://host.docker.internal:3010, default 127.0.0.1) adalah target
    yang DISENGAJA dari desain relay container→control-plane-host; tidak ada
    host lain yang pernah masuk sini. Return None bila tak lolos guard."""
    from urllib.parse import urlparse

    if not base or not path.startswith("/"):
        return None
    url = f"{base.rstrip('/')}{path}"
    try:
        parsed = urlparse(url)
    except Exception:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    return url


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Relay TIDAK mengikuti redirect — target dikunci ke env operator."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802
        return None


def _open_relay(url: str, data: bytes, timeout: float, headers: dict | None = None):
    """urlopen dengan guard boundary IP (WA-TIME 3 Nov): resolusi host dicek
    TANPA mengikuti redirect; alamat link-local/metadata cloud (169.254/16
    termasuk 169.254.169.254) selalu DITOLAK — satu-satunya pengecualian
    yang disengaja adalah loopback/private milik CONTROL_PLANE_URL operator
    (desain relay container→host). Host dikunci dari _relay_url, bukan input
    permintaan, sehingga tidak ada jalur SSRF dari data eksternal."""
    from urllib.parse import urlparse

    import socket

    host = urlparse(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None)
    except Exception as e:
        raise ValueError(f"relay host resolve gagal: {host}") from e
    for info in infos:
        ip = info[4][0]
        if ip.startswith("169.254."):
            raise ValueError(f"relay menolak alamat link-local/metadata: {host}")
    req = urllib.request.Request(url, data=data, method="POST")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    opener = urllib.request.build_opener(_NoRedirect)
    return opener.open(req, timeout=timeout)


def report_usage(call_id: str | None, seconds: int | float, kind: str = "call_seconds") -> bool:
    """Report call seconds to control plane. Never blocks or raises.

    Returns True on 200/202, False on any failure (logged to stderr).
    """
    # sanitize inputs
    try:
        secs = int(seconds)
    except Exception:
        print(f"[telemetry] invalid seconds={seconds!r} — skip", file=sys.stderr)
        return False
    if secs < 0:
        secs = 0
    tenant_id = _env("TENANT_ID") or _env("TENANT_IDS")  # fallback typo guard
    if not tenant_id:
        # No tenant context — skip silently (local dev without provision)
        return False
    ingest_key = _env("INGEST_KEY")
    if not ingest_key:
        return False
    url = _relay_url(_env("CONTROL_PLANE_URL", "http://127.0.0.1:3000"), "/control/v1/usage")
    if url is None:
        print("[telemetry] CONTROL_PLANE_URL tidak lolos guard — skip", file=sys.stderr)
        return False
    payload = [{
        "tenant_id": tenant_id,
        "call_id": call_id,
        "seconds": secs,
        "kind": kind,
        "reported_at": datetime.now(timezone.utc).isoformat(),
    }]
    if _send_usage(payload[0]):
        return True
    # LF-004: kept and retried — host dedups by (tenant, call_id, kind).
    _outbox_put("usage", f"usage:{call_id or payload[0]['reported_at']}:{kind}", payload[0])
    return False


def _send_usage(event: dict) -> bool:
    tenant_id, ingest_key = _env("TENANT_ID"), _env("INGEST_KEY")
    url = _relay_url(_env("CONTROL_PLANE_URL", "http://127.0.0.1:3000"), "/control/v1/usage")
    if not tenant_id or not ingest_key or url is None:
        return False
    headers = {
        "Content-Type": "application/json",
        "User-Agent": _UA,
        "Authorization": f"Bearer {ingest_key}",
    }
    try:
        with _open_relay(url, json.dumps([{**event, "tenant_id": tenant_id}]).encode(), 2, headers=headers) as r:
            body = r.read().decode()[:500]
            code = r.status
            if code in (200, 202):
                return True
            print(f"[telemetry] unexpected status {code}: {body}", file=sys.stderr)
            return False
    except urllib.error.HTTPError as e:
        # 401/400 etc — log but don't raise
        try:
            body = e.read().decode()[:500]
        except Exception:
            body = ""
        print(f"[telemetry] HTTPError {e.code}: {body[:200]}", file=sys.stderr)
        return False
    except Exception as e:
        # connection refused, timeout, DNS — must not fail call path
        print(f"[telemetry] report failed (swallowed): {e}", file=sys.stderr)
        return False


def report_usage_batch(events: list[dict]) -> bool:
    """Fire-and-forget batch variant (caller supplies tenant_id per event).
    Uses TENANT_ID from env for auth but sends provided tenant_ids.
    """
    if not events:
        return True
    tenant_id = _env("TENANT_ID")
    ingest_key = _env("INGEST_KEY")
    if not ingest_key or not tenant_id:
        return False
    url = _relay_url(_env("CONTROL_PLANE_URL", "http://127.0.0.1:3000"), "/control/v1/usage")
    if url is None:
        print("[telemetry] CONTROL_PLANE_URL tidak lolos guard — skip batch", file=sys.stderr)
        return False
    headers = {
        "Content-Type": "application/json",
        "User-Agent": _UA,
        "Authorization": f"Bearer {ingest_key}",
    }
    try:
        with _open_relay(url, json.dumps(events).encode(), 2, headers=headers) as r:
            return r.status in (200, 202)
    except Exception as e:
        print(f"[telemetry] batch report failed (swallowed): {e}", file=sys.stderr)
        return False


def report_ticket(ticket: dict) -> bool:
    """NR-17: tiket panggilan (catat & teruskan) → host /control/v1/tickets.

    Tiket WA tersimpan di SQLite container; dashboard pemilik membaca SQLite host,
    jadi tanpa relay ini "saya teruskan ke tim" tak pernah sampai ke siapa pun.
    Payload = state tiket penuh per panggilan (upsert di host by tenant+call_id).
    Fire-and-forget seperti report_usage: tak pernah raise.
    """
    if not _env("TENANT_ID") or not _env("INGEST_KEY"):
        return False  # host / dev tanpa provision: tiket sudah di SQLite yang dibaca dashboard
    key = ticket_relay_key(ticket)
    # Save before attempting HTTP; a restart after an uncertain response can
    # replay the same request identity without overwriting another request.
    _outbox_put('ticket', key, ticket)
    if _send_json("/control/v1/tickets", ticket):
        _outbox_drop(key, payload=ticket)
        return True
    return False


def _send_json(path: str, body: dict) -> bool:
    tenant_id, ingest_key = _env("TENANT_ID"), _env("INGEST_KEY")
    url = _relay_url(_env("CONTROL_PLANE_URL", "http://127.0.0.1:3000"), path)
    if not tenant_id or not ingest_key or url is None:
        return False
    headers = {
        "Content-Type": "application/json",
        "User-Agent": _UA,
        "Authorization": f"Bearer {ingest_key}",
    }
    try:
        with _open_relay(url, json.dumps({**body, "tenant_id": tenant_id}).encode(), 4, headers=headers) as r:
            return r.status in (200, 202)
    except Exception as e:
        print(f"[telemetry] relay {path} gagal (swallowed): {e}", file=sys.stderr)
        return False


def report_call(record: dict) -> bool:
    """WA-TIME (3 Nov): baris `calls` panggilan WA → host /control/v1/calls.

    Dulu panggilan WA hanya di SQLite container; halaman Calls + analytics
    membaca SQLite host → daftar selalu kosong padahal panggilan terjawab
    (bukti container 2 Nov: 2 panggilan terjawab, 0 baris di host). Upsert
    idempoten di host by call_id; fire-and-forget seperti report_ticket —
    tak pernah raise. Recovery push yang gagal lewat POST /api/calls/sync.
    """
    if not _env("TENANT_ID") or not _env("INGEST_KEY"):
        return False  # host / dev tanpa provision: calls sudah di SQLite yang dibaca dashboard
    if _send_json("/control/v1/calls", record):
        _outbox_drop(f"call:{record.get('call_id')}")
        return True
    _outbox_put("call", f"call:{record.get('call_id')}", record)  # LF-004
    return False


# ---------- durable relay outbox (LAUNCH-FINAL LF-004) ----------------------
# A relay that failed (API restart during a deploy, network blip) used to be
# lost: the caller heard "saya teruskan ke tim" but the owner never saw the
# ticket, and the minutes went unbilled. Failed relays now wait in the
# container DB and are retried with backoff; every host write is idempotent
# (tickets and calls upsert by call_id, usage dedups on tenant+call_id+kind).
_OUTBOX_DDL = (
    "CREATE TABLE IF NOT EXISTS relay_outbox (key TEXT PRIMARY KEY, kind TEXT NOT NULL, "
    "payload TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, next_at REAL NOT NULL DEFAULT 0, "
    "created_at REAL NOT NULL)"
)
_SENDERS = {
    "usage": lambda body: _send_usage(body),
    "ticket": lambda body: _send_json("/control/v1/tickets", body),
    "call": lambda body: _send_json("/control/v1/calls", body),
}


def _outbox_conn():
    from src import storage

    c = storage._connect()
    c.execute(_OUTBOX_DDL)
    return c


def _outbox_put(kind: str, key: str, payload: dict) -> None:
    if _env("VN_TENANT_RUNTIME") != "1":
        return  # outbox is a tenant-container feature (host/dev keep the old behaviour)
    try:
        c = _outbox_conn()
        try:
            now = time.time()
            c.execute(
                "INSERT INTO relay_outbox(key,kind,payload,attempts,next_at,created_at) VALUES (?,?,?,0,?,?) "
                "ON CONFLICT(key) DO UPDATE SET payload=excluded.payload",
                (key, kind, json.dumps(payload, ensure_ascii=False), now + 30, now))
            c.commit()
        finally:
            c.close()
    except Exception as e:
        print(f"[telemetry] outbox relay gagal disimpan: {e}", file=sys.stderr)


def _outbox_drop(key: str, *, payload: dict | None = None) -> None:
    if _env("VN_TENANT_RUNTIME") != "1":
        return
    try:
        c = _outbox_conn()
        try:
            if payload is None:
                c.execute("DELETE FROM relay_outbox WHERE key=?", (key,))
            else:
                c.execute('DELETE FROM relay_outbox WHERE key=? AND payload=?',
                          (key, json.dumps(payload, ensure_ascii=False)))
            c.commit()
        finally:
            c.close()
    except Exception as e:
        print(f"[telemetry] outbox drop gagal: {e}", file=sys.stderr)


_MAX_ATTEMPTS = 30  # ~12 h with the 30 min backoff cap; permanent rejections must not retry forever


def flush_relay_outbox(limit: int = 20) -> int:
    """Retry due relays (oldest first); returns how many were delivered. Never raises."""
    delivered = 0
    try:
        c = _outbox_conn()
    except Exception as e:
        print(f"[telemetry] outbox tidak bisa dibuka: {e}", file=sys.stderr)
        return 0
    try:
        rows = c.execute("SELECT key,kind,payload,attempts FROM relay_outbox WHERE next_at<=? "
                         "AND attempts<? ORDER BY created_at LIMIT ?", (time.time(), _MAX_ATTEMPTS, limit)).fetchall()
        for key, kind, payload, attempts in rows:
            sender = _SENDERS.get(kind)
            ok = bool(sender and sender(json.loads(payload)))
            if ok:
                # payload match: a newer state queued while sending stays for the next pass
                c.execute("DELETE FROM relay_outbox WHERE key=? AND payload=?", (key, payload))
                delivered += 1
            elif int(attempts) + 1 >= _MAX_ATTEMPTS:
                if kind == 'ticket':
                    # A human request must not disappear during a long outage.
                    # Park it durably for operator reconciliation; do not loop
                    # on a permanent conflict or change the event identity.
                    c.execute('UPDATE relay_outbox SET attempts=? WHERE key=? AND payload=?',
                              (_MAX_ATTEMPTS, key, payload))
                    print('[telemetry] ticket relay needs operator reconciliation; payload retained', file=sys.stderr)
                else:
                    c.execute("DELETE FROM relay_outbox WHERE key=? AND payload=?", (key, payload))
                    print(f"[telemetry] outbox: {kind} {key} dibuang setelah {_MAX_ATTEMPTS} percobaan", file=sys.stderr)
            else:
                c.execute("UPDATE relay_outbox SET attempts=attempts+1, next_at=? WHERE key=? AND payload=?",
                          (time.time() + min(1800, 30 * 2 ** min(int(attempts), 6)), key, payload))
            c.commit()
    except Exception as e:
        print(f"[telemetry] flush outbox gagal: {e}", file=sys.stderr)
    finally:
        c.close()
    if delivered:
        print(f"[telemetry] outbox: {delivered} relay tertunda terkirim", file=sys.stderr)
    return delivered


_FLUSHER_STARTED = False


def start_outbox_flusher(interval_s: float = 60.0) -> None:
    """Background retry loop for the tenant container (idempotent start)."""
    global _FLUSHER_STARTED
    if _FLUSHER_STARTED or _env("VN_TENANT_RUNTIME") != "1" or not _env("TENANT_ID") or not _env("INGEST_KEY"):
        return
    _FLUSHER_STARTED = True

    def _loop() -> None:
        while True:
            flush_relay_outbox()  # first pass right away, off the WA main thread
            time.sleep(interval_s)

    threading.Thread(target=_loop, daemon=True, name="relay-outbox").start()
