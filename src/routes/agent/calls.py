"""Agent routes — call history and analytics (INT-06).

Imported by :mod:`src.unified_server_agent_routes`; see the package docstring of
:mod:`src.routes.agent` for the split layout.
"""
from __future__ import annotations

import json
import re as _re
from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException, Request

from src.routes.agent.shared import _tid_or_http, router


# ---------- call history (INT-06) ---------------------------------------------

_CALL_ID_RE = _re.compile(r"[A-Za-z0-9._-]{1,128}")


def _recordings_dir():
    from src.metrics import RECORDINGS_DIR

    return RECORDINGS_DIR


def _turns_detail(call_id: str) -> dict[str, Any]:
    """Metrik per-turn dari recordings/{call_id}_turns.jsonl (+ info file audio).

    `calls.turns` (SQLite) = INTEGER jumlah turn. DATA-PRIV: baris disaring
    allowlist metrik saat dibaca — file lama (HUM-09, sebelum DATA-PRIV)
    memuat user_text/agent_text dan tidak boleh keluar lewat API.
    """
    from pathlib import Path

    from src.metrics import turn_metrics_only

    detail: dict[str, Any] = {"turn_metrics": [], "has_recording": False}
    if not _CALL_ID_RE.fullmatch(str(call_id)):
        return detail
    jl = Path(_recordings_dir()) / f"{call_id}_turns.jsonl"
    if jl.exists():
        rows: list[dict] = []
        try:
            for line in jl.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(turn_metrics_only(json.loads(line)))
                except Exception:
                    continue
        except Exception:
            rows = []
        detail["turn_metrics"] = rows
    detail["has_recording"] = (Path(_recordings_dir()) / f"{call_id}_far.wav").exists()
    return detail


def _duration_s(started: str | None, ended: str | None) -> float | None:
    if not started or not ended:
        return None
    from datetime import datetime

    def _parse(v: str):
        try:
            return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except Exception:
            return None

    a, b = _parse(started), _parse(ended)
    if a is None or b is None:
        return None
    return max(0.0, round((b - a).total_seconds(), 1))


def _official_call_page(tenant_id: str, limit: int, offset: int, result: str, call_id: str | None = None):
    """Read finished calls recorded by the Meta channel call log."""
    from src.control_plane import db

    tid = str(UUID(tenant_id))
    conditions = {"all": "true", "terjawab": "answered", "tidak_terjawab": "not answered", "reservasi": "false"}
    condition = conditions[result]
    if call_id is not None:
        # call_detail has already validated the path against _CALL_ID_RE.
        condition += f" AND conversation_id = '{call_id}'"
    sql = f"""
        WITH scoped AS (
            SELECT call_id AS conversation_id, connected_at AS started_at,
                   ended_at,
                   GREATEST(0, EXTRACT(EPOCH FROM (ended_at - connected_at))::int) AS duration_seconds,
                   (ended_at IS NOT NULL) AS answered
              FROM public.meta_channel_calls
             WHERE tenant_id = '{tid}'::uuid AND ended_at IS NOT NULL
        ), filtered AS (SELECT * FROM scoped WHERE {condition}),
        page AS (
            SELECT conversation_id AS call_id, started_at, ended_at, duration_seconds AS duration_s,
                   CASE WHEN answered THEN 'terjawab' ELSE 'tidak_terjawab' END AS result,
                   NULL::text AS caller, NULL::integer AS turns, NULL::integer AS e2e_median_ms
              FROM filtered ORDER BY started_at DESC, conversation_id LIMIT {limit} OFFSET {offset}
        )
        SELECT json_build_object(
            'items', coalesce((SELECT json_agg(page ORDER BY started_at DESC, call_id) FROM page), '[]'),
            'total', (SELECT count(*) FROM filtered),
            'summary', (SELECT json_build_object('total_panggilan', count(*),
                        'terjawab', count(*) FILTER (WHERE answered))
                        FROM scoped WHERE started_at >= now() - interval '30 days')
        )
    """
    try:
        return json.loads(db.psql_service(sql))
    except (db.DatabaseError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Call history could not be loaded.") from exc


@router.get("/api/calls")
def list_calls(request: Request, limit: int = 20, offset: int = 0,
               result: Literal["all", "reservasi", "terjawab", "tidak_terjawab"] = "all",
               source: Literal["archive", "elevenlabs"] = "archive"):
    from src import storage

    tid = _tid_or_http(request)
    limit = max(1, min(100, limit))
    offset = max(0, offset)
    if source == "elevenlabs":
        return {**_official_call_page(tid, limit, offset, result), "limit": limit, "offset": offset}
    page = storage.list_calls_page(tid, limit=limit, offset=offset, result=result)
    for it in page["items"]:
        it["duration_s"] = _duration_s(it.get("started_at"), it.get("ended_at"))
    # FUN-02: hitungan per titik masuk demo (chips dashboard)
    return {
        "items": page["items"],
        "total": page["total"],
        "limit": limit,
        "offset": offset,
        "by_entry": storage.entry_context_summary(tid),
    }


@router.get("/api/calls/{call_id}")
def call_detail(request: Request, call_id: str, source: Literal["archive", "elevenlabs", "auto"] = "archive"):
    from src import storage

    tid = _tid_or_http(request)
    if not _CALL_ID_RE.fullmatch(str(call_id)):
        raise HTTPException(status_code=404, detail="call not found")
    if source in ("elevenlabs", "auto"):
        items = _official_call_page(tid, 1, 0, "all", call_id)["items"]
        if items:
            return {**items[0], "has_reservation": None, "turn_metrics": [], "has_recording": False}
        if source == "elevenlabs":
            raise HTTPException(status_code=404, detail="call not found")
    row = storage.get_call(call_id)
    if row is None or row.get("tenant_id") != tid:
        # 404 (bukan 403) agar tenant id tidak bocor
        raise HTTPException(status_code=404, detail="call not found")
    row["duration_s"] = _duration_s(row.get("started_at"), row.get("ended_at"))
    row["has_reservation"] = storage.has_reservation(call_id, tenant_id=tid)
    row.update(_turns_detail(call_id))
    return row


# POST /api/calls/sync (backfill of `calls` rows from a per-tenant SQLite file) was
# removed with per-tenant containers. Call metrics now come from the channel call
# log (meta_channel_calls) and /api/usage.
@router.get("/api/analytics/summary")
def analytics(request: Request, range: Literal["7d", "30d"] = "7d"):
    from src import storage

    tid = _tid_or_http(request)
    if not storage.DB_PATH.exists():
        # tanpa DB lokal: kembalikan angka nol (UI tetap render)
        return {"range": range, "total_panggilan": 0, "terjawab": 0,
                "durasi_rata_rata_s": 0.0, "reservasi_dibuat": 0, "dialihkan": 0,
                "per_hari": []}
    days = int(range.rstrip("d"))
    out = storage.analytics_summary(tid, days=days)
    out["range"] = range
    return out
