"""MKT-02 — bootstrap admin default, idempotent, fail-open.

Admin pertama tidak lagi diset manual via supabase/seed-admin.sql.example:
diset dari env ADMIN_EMAIL + ADMIN_PASSWORD dan di-bootstrap saat server boot
(dipanggil dari src/unified_server.py::lifespan) atau manual via
scripts/create_admin.py.

Perilaku ensure_default_admin() → salah satu string:
  - "skip-no-env"   : ADMIN_EMAIL/ADMIN_PASSWORD kosong → no-op (log warn).
  - "admin-exists"  : sudah ada profiles.role='admin' → no-op (idempotent,
                      TIDAK menyentuh password user yang sudah ada).
  - "promoted"      : user ADMIN_EMAIL sudah ada di profiles tapi role != admin
                      → PATCH role='admin'.
  - "created"       : user baru dibuat via GoTrue Admin API, lalu PATCH
                      role='admin' (row profiles dibuat trigger
                      on_auth_user_created — di-poll sebentar).
  - "error: <alasan>" : semua exception ditangkap — server boot fail-open.

ADMIN_BOOTSTRAP_RESET=1 (opsional): satu-satunya jalur yang menyentuh password
user yang sudah ada — reset password user ADMIN_EMAIL via PUT Admin API.
Tanpa flag: password user yang sudah ada TIDAK pernah diubah.

# TODO(verify): endpoint GoTrue Admin API (POST/PUT /auth/v1/admin/users)
# divalidasi live di acceptance test MKT-02 (created + reset path).
"""
from __future__ import annotations

import os
import sys
import time

import httpx

_TIMEOUT_S = 15.0
# Poll row profiles setelah create user — trigger on_auth_user_created bisa
# butuh beberapa ratus ms. Knob module-level agar test bisa set 0.
_POLL_ATTEMPTS = 10
_POLL_DELAY_S = 0.5


# ---------- helpers (pure, tanpa state global) --------------------------------

def _sb_base() -> str:
    return os.environ["SUPABASE_URL"].rstrip("/")


def _sb_headers() -> dict[str, str]:
    """Header PostgREST/GoTrue service role — bypass RLS (pola unified_server_agent_routes)."""
    key = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
           or os.environ.get("SUPABASE_ANON_KEY", "").strip())
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def _reset_flag() -> bool:
    return os.environ.get("ADMIN_BOOTSTRAP_RESET", "").strip() == "1"


def _count_admins() -> int:
    """Hitung profile role='admin' (limit 1 cukup — hanya butuh ada/tidak)."""
    url = f"{_sb_base()}/rest/v1/profiles"
    r = httpx.get(url, params={"select": "id", "role": "eq.admin", "limit": "1"},
                  headers=_sb_headers(), timeout=_TIMEOUT_S)
    if r.status_code >= 400:
        raise RuntimeError(f"profiles GET admin count: http {r.status_code}")
    return len(r.json() or [])


def _fetch_profile_by(field: str, value: str) -> dict | None:
    """Ambil satu row profiles by email/id via PostgREST, None kalau tidak ada."""
    url = f"{_sb_base()}/rest/v1/profiles"
    r = httpx.get(url, params={"select": "id,email,role", field: f"eq.{value}", "limit": "1"},
                  headers=_sb_headers(), timeout=_TIMEOUT_S)
    if r.status_code >= 400:
        raise RuntimeError(f"profiles GET by {field}: http {r.status_code}")
    rows = r.json() or []
    return rows[0] if rows else None


def _poll_profile(user_id: str) -> dict | None:
    """Poll row profiles by id sampai trigger on_auth_user_created selesai (bounded)."""
    for _ in range(_POLL_ATTEMPTS):
        prof = _fetch_profile_by("id", user_id)
        if prof:
            return prof
        time.sleep(_POLL_DELAY_S)
    return None


def _patch_role(profile_id: str) -> None:
    """PATCH profiles.role='admin' (service role bypass RLS)."""
    url = f"{_sb_base()}/rest/v1/profiles"
    r = httpx.patch(url, params={"id": f"eq.{profile_id}"}, headers=_sb_headers(),
                    json={"role": "admin"}, timeout=_TIMEOUT_S)
    if r.status_code >= 300:
        raise RuntimeError(f"profiles PATCH role: http {r.status_code}")


def _create_auth_user(email: str, password: str) -> str:
    """Buat user auth via GoTrue Admin API, email langsung confirmed. → user_id."""
    url = f"{_sb_base()}/auth/v1/admin/users"
    # TODO(verify): GoTrue admin API endpoint — divalidasi live di acceptance test
    r = httpx.post(url, headers=_sb_headers(),
                   json={"email": email, "password": password, "email_confirm": True},
                   timeout=_TIMEOUT_S)
    if r.status_code >= 300:
        raise RuntimeError(f"GoTrue create user: http {r.status_code} {r.text[:200]}")
    return str((r.json() or {}).get("id", ""))


def _reset_auth_password(user_id: str, password: str) -> None:
    """Reset password user auth via GoTrue Admin API (hanya ADMIN_BOOTSTRAP_RESET=1)."""
    url = f"{_sb_base()}/auth/v1/admin/users/{user_id}"
    # TODO(verify): GoTrue admin API update user — divalidasi live di acceptance test
    r = httpx.put(url, headers=_sb_headers(), json={"password": password}, timeout=_TIMEOUT_S)
    if r.status_code >= 300:
        raise RuntimeError(f"GoTrue reset password: http {r.status_code}")


# ---------- entry point ---------------------------------------------------------

def _ensure_default_admin_inner() -> str:
    email = os.environ.get("ADMIN_EMAIL", "").strip()
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not email or not password:
        print("[admin-bootstrap] ADMIN_EMAIL/ADMIN_PASSWORD kosong — skip bootstrap",
              file=sys.stderr)
        return "skip-no-env"

    # Idempoten: admin sudah ada → no-op. Bootstrap hanya menyalakan admin PERTAMA.
    if _count_admins() > 0:
        if _reset_flag():
            prof = _fetch_profile_by("email", email)
            if prof and prof.get("id"):
                _reset_auth_password(prof["id"], password)
                print(f"[admin-bootstrap] password reset untuk {email}", file=sys.stderr)
                if (prof.get("role") or "") != "admin":
                    _patch_role(prof["id"])
                    return "promoted"
        return "admin-exists"

    # Belum ada admin: promote user ADMIN_EMAIL kalau profile-nya sudah ada
    # (mis. signup manual), kalau tidak → buat user baru via GoTrue Admin API.
    prof = _fetch_profile_by("email", email)
    if prof and prof.get("id"):
        if _reset_flag():
            _reset_auth_password(prof["id"], password)
        _patch_role(prof["id"])
        print(f"[admin-bootstrap] promote {email} → admin", file=sys.stderr)
        return "promoted"

    user_id = _create_auth_user(email, password)
    if not user_id:
        raise RuntimeError("GoTrue create user: response without 'id'")
    if _poll_profile(user_id) is None:
        raise RuntimeError(f"row profiles untuk {email} tidak muncul "
                           f"({_POLL_ATTEMPTS}x poll) — boot berikutnya promote otomatis")
    _patch_role(user_id)
    print(f"[admin-bootstrap] admin {email} dibuat (user_id={user_id})", file=sys.stderr)
    return "created"


def ensure_default_admin() -> str:
    """Bootstrap admin default — TIDAK PERNAH raise (server boot fail-open)."""
    try:
        return _ensure_default_admin_inner()
    except Exception as e:
        print(f"[admin-bootstrap] fail-open: {e}", file=sys.stderr)
        return f"error: {e}"
