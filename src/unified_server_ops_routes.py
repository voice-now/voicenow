# src/unified_server_ops_routes.py
"""Ops / reservations / metrics / SSE routes — extracted from unified_server.py (task 23).

D-24 (28 November 2026): seluruh endpoint manajemen host/container/placement dan jalur
audio lokal dihapus karena control plane stateless (0 container per tenant, panggilan
ditangani ElevenLabs). Yang tersisa hanya ops stateless berbasis SQLite host + SSE:
``/api/admin/ops``, ``/api/ops/state``, ``/api/ops/stream``, ``/api/reservations*``,
``/api/metrics``, ``/api/calls/live``. Dihapus di sini: ``/api/intervention/{call_id}``
(takeover panggilan Qwen S2S), ``/api/internal/events`` (ingest dari ``src/main.py``),
``/api/ops/inbox-health`` + ``/api/ops/inbox-metrics`` (inbox WA-Web), dan pembacaan
direktori rekaman audio.

SQL queries are preserved verbatim from unified_server.py:606-868,1384-1435.
SSE heartbeat semantics delegated to src.sse_bus.sse_response (15s idle).
"""
from __future__ import annotations

import os

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse

from src.web_admin_auth import _require_admin

router = APIRouter(tags=["ops"])

def _sse_allowed_tenant(request: Request) -> str | None:
    if not os.environ.get("SUPABASE_URL"):
        return None
    from src.tenant_scope import TenantResolutionError, resolve_tenant_strict

    try:
        return resolve_tenant_strict(request)
    except TenantResolutionError as exc:
        raise HTTPException(status_code=503 if exc.kind == "infra" else 403,
                            detail="tenant unavailable") from exc


def _require_bearer(authorization: str | None = Header(None)) -> None:
    from src.control_plane.usage import ingest_default_token_refusal

    reason = ingest_default_token_refusal()
    if reason:
        raise HTTPException(status_code=503, detail=reason)
    expected_token = os.environ.get("EVENT_INGEST_TOKEN", "dev-token").strip() or "dev-token"
    expected = f"Bearer {expected_token}"
    if authorization != expected:
        raise HTTPException(status_code=401, detail="invalid or missing bearer token")


# ---------- ops state + stream ------------------------------------------------


@router.get("/api/admin/ops", dependencies=[Depends(_require_admin)])
def admin_ops() -> dict:
    """OPS-01 — Dashboard usage + alert anomaly (admin).

    Read-only: baca hasil cron harian (data/ops-alerts.json, ditulis oleh
    `python -m src.control_plane.ops_alerts`) + ringkasan live ringkas
    (pemakaian 24 jam per tenant + jumlah tenant) via jalur baca yang sama
    dengan usage.py. TANPA tabel/DDL baru, tanpa write DB.
    """
    from src.control_plane import ops_alerts as oa

    try:
        live = oa.live_summary()
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"db unavailable: {e}")
    return {
        "file": oa.read_alerts_file(),
        "live": live,
    }


@router.get("/api/ops/state")
def ops_state(request: Request) -> dict:
    """Aggregate for Ops dashboard: active calls, open & escalated tickets."""
    from src.storage import _connect
    from src.tenant_scope import resolve_tenant

    tid = resolve_tenant(request)
    if tid is None:
        return {"active_calls": [], "open_tickets": [], "escalated": [], "recent_tickets": [], "calls": []}

    # Direct SQL for status-accurate queries (find_tickets LIKE is for slots_json)
    try:
        conn = _connect()
        try:
            cur = conn.execute(
                "SELECT id, vertical, call_id, created_at, updated_at, slots_json, status, notes, tenant_id "
                "FROM tickets WHERE status = 'open' AND tenant_id = ? ORDER BY updated_at DESC LIMIT 100",
                (tid,),
            )
            open_tix = [dict(r) for r in cur.fetchall()]
            cur = conn.execute(
                "SELECT id, vertical, call_id, created_at, updated_at, slots_json, status, notes, tenant_id "
                "FROM tickets WHERE status = 'escalated' AND tenant_id = ? ORDER BY updated_at DESC LIMIT 100",
                (tid,),
            )
            escalated = [dict(r) for r in cur.fetchall()]
            cur = conn.execute(
                "SELECT call_id, started_at, ended_at, caller, turns, e2e_median_ms, tenant_id "
                "FROM calls WHERE tenant_id = ? ORDER BY started_at DESC LIMIT 20",
                (tid,),
            )
            all_calls = [dict(r) for r in cur.fetchall()]
            active_calls = [c for c in all_calls if not c.get("ended_at")]
        finally:
            conn.close()
    except Exception:
        open_tix = []
        escalated = []
        active_calls = []
        all_calls = []

    try:
        conn = _connect()
        try:
            cur = conn.execute(
                "SELECT id, vertical, call_id, created_at, updated_at, slots_json, status, notes, tenant_id "
                "FROM tickets WHERE tenant_id = ? ORDER BY updated_at DESC LIMIT 20",
                (tid,),
            )
            recent = [dict(r) for r in cur.fetchall()]
        finally:
            conn.close()
    except Exception:
        recent = []

    return {
        "active_calls": active_calls,
        "open_tickets": open_tix,
        "escalated": escalated,
        "recent_tickets": recent,
        "calls": all_calls,
    }


@router.get("/api/ops/stream")
async def ops_stream(request: Request) -> StreamingResponse:
    """SSE for Ops dashboard — same queue as /api/calls/live."""
    from src.sse_bus import sse_response

    return sse_response(request, allowed_tenant=_sse_allowed_tenant(request))


# ---------- reservations + metrics (carry-over dari dashboard_server.py) ------


@router.get("/api/reservations")
def list_reservations_endpoint(
    request: Request,
    tanggal: str | None = None,
    nama: str | None = None,
    limit: int = 50,
    ticket: int | None = None,
    call: str | None = None,
) -> list[dict]:
    from src.storage import list_reservations
    from src.tenant_scope import resolve_tenant
    tid = resolve_tenant(request)
    if tid is None:
        return []
    return list_reservations(limit=limit, tanggal=tanggal, nama=nama, tenant_id=tid, ticket_id=ticket,
                             call_id=call)


@router.post("/api/reservations")
def create_reservation(request: Request, payload: dict) -> dict:
    from src.storage import list_reservations, save_reservation
    from src.tenant_scope import resolve_tenant
    tid = resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    rid = save_reservation(
        call_id=payload.get("call_id") or "dashboard",
        nama=payload["nama"],
        tanggal=payload["tanggal"],
        pax=int(payload["pax"]),
        malam=int(payload["malam"]),
        tenant_id=tid,
    )
    rows = [r for r in list_reservations(limit=rid + 1, tenant_id=tid) if r["id"] == rid]
    return rows[0] if rows else {"id": rid}


@router.patch("/api/reservations/{rid}")
def patch_reservation(request: Request, rid: int, payload: dict) -> dict:
    from src.storage import _connect
    from src.tenant_scope import resolve_tenant
    tid = resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    conn = _connect()
    try:
        row = conn.execute("SELECT tenant_id FROM reservations WHERE id = ?", (rid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"id {rid} tidak ditemukan")
        if row["tenant_id"] != tid:
            raise HTTPException(status_code=404, detail=f"id {rid} tidak ditemukan")
    finally:
        conn.close()
    from src.storage import update_reservation
    return update_reservation(id=rid, **payload)


@router.delete("/api/reservations/{rid}")
def delete_reservation(request: Request, rid: int) -> dict:
    from src.storage import _connect
    from src.tenant_scope import resolve_tenant
    tid = resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    conn = _connect()
    try:
        row = conn.execute("SELECT tenant_id FROM reservations WHERE id = ?", (rid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"id {rid} tidak ditemukan")
        if row["tenant_id"] != tid:
            raise HTTPException(status_code=404, detail=f"id {rid} tidak ditemukan")
        cur = conn.execute("DELETE FROM reservations WHERE id = ?", (rid,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"id {rid} tidak ditemukan")
    finally:
        conn.close()
    return {"ok": True}


# LF-012: statistik proses host (SEMUA tenant di host ini) — hanya admin. Pelanggan
# melihat angka milik sesinya sendiri, bukan rata-rata armada.
@router.get("/api/metrics", dependencies=[Depends(_require_admin)])
def metrics_endpoint(range: str = "24h") -> dict:
    from src.storage import _connect

    total_calls = 0
    durations_ms: list[float] = []
    tool_success_rate: float = 0
    halusinasi_count = 0
    try:
        conn = _connect()
        try:
            cur = conn.execute("SELECT COUNT(*) FROM calls")
            row = cur.fetchone()
            total_calls = int(row[0]) if row and row[0] is not None else 0

            try:
                cur = conn.execute("SELECT t_e2e FROM turns WHERE t_e2e IS NOT NULL")
                durations_ms = sorted(float(r[0]) * 1000 for r in cur.fetchall() if r[0] is not None)
            except Exception:
                durations_ms = []
            if not durations_ms:
                try:
                    cur = conn.execute("SELECT e2e_median_ms FROM calls WHERE e2e_median_ms IS NOT NULL")
                    durations_ms = sorted(float(r[0]) for r in cur.fetchall() if r[0] is not None)
                except Exception:
                    durations_ms = []

            try:
                cur = conn.execute("SELECT COUNT(*) FROM tickets")
                row = cur.fetchone()
                total_tix = int(row[0]) if row and row[0] is not None else 0
                if total_tix:
                    cur = conn.execute(
                        "SELECT COUNT(*) FROM tickets WHERE status != 'escalated' AND status != 'failed'"
                    )
                    row2 = cur.fetchone()
                    ok = int(row2[0]) if row2 and row2[0] is not None else 0
                    tool_success_rate = round(ok / total_tix, 3) if total_tix else 0
            except Exception:
                tool_success_rate = 0

            try:
                cur = conn.execute("SELECT COUNT(*) FROM tickets WHERE status = 'escalated'")
                row = cur.fetchone()
                halusinasi_count = int(row[0]) if row and row[0] is not None else 0
            except Exception:
                halusinasi_count = 0
        finally:
            conn.close()
    except Exception:
        total_calls = 0
        durations_ms = []
        tool_success_rate = 0

    if not durations_ms:
        return {
            "t_e2e_p50": 0, "t_e2e_p95": 0, "total_calls": total_calls,
            "tool_success_rate": tool_success_rate, "halusinasi_count": halusinasi_count,
        }
    n = len(durations_ms)
    p95_idx = int(n * 0.95) if n >= 20 else n - 1
    return {
        "t_e2e_p50": round(durations_ms[n // 2], 1),
        "t_e2e_p95": round(durations_ms[p95_idx], 1),
        "total_calls": total_calls,
        "tool_success_rate": tool_success_rate,
        "halusinasi_count": halusinasi_count,
    }


# ---------- SSE live events ---------------------------------------------------


@router.get("/api/calls/live")
async def calls_live(request: Request) -> StreamingResponse:
    """SSE stream of live call events. 15s heartbeat when idle."""
    from src.sse_bus import sse_response

    return sse_response(request, allowed_tenant=_sse_allowed_tenant(request))
