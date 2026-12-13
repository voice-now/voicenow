"""Flow routes — flow/automation views and the shared readiness checks.

Imported by :mod:`src.unified_server_flow_routes`; see the package docstring of
:mod:`src.routes.flow` for the split layout.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import src.unified_server_flow_routes as _facade  # late-bound patch seam
from src.flow import schema as flow_schema

from src.routes.flow.common import _AUTOMATION_COLS


def _published_flow(row: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    published = row.get("agent_config") if isinstance(row.get("agent_config"), dict) else {}
    workflow = row.get("workflow_config") if isinstance(row.get("workflow_config"), dict) else {}
    return flow_schema.flow_from_tenant(published, workflow, vertical=str(row.get("vertical") or ""))


def _draft_flow(row: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    draft = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
    workflow = row.get("workflow_config") if isinstance(row.get("workflow_config"), dict) else {}
    return flow_schema.flow_from_tenant(draft, workflow, vertical=str(row.get("vertical") or ""))


def _flow_checks(flow: dict[str, Any], ctx: dict[str, Any],
                 automations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pemeriksaan tetap alur (K20). Error menahan Terbitkan; warn tidak."""
    found: list[dict[str, Any]] = []
    active = [n for n in flow.get("needs") or [] if n.get("on")]
    if not active:
        found.append({"level": "warn", "text": "Belum ada kebutuhan aktif. Agen hanya menjawab dari Pengetahuan."})
    for need in active:
        name = need.get("name") or ""
        if not name.strip():
            found.append({"level": "error", "need": need.get("id"), "text": "Ada kebutuhan tanpa nama."})
        if not need.get("when"):
            found.append({"level": "error", "need": need.get("id"),
                          "text": f"{name or 'Kebutuhan'}: tambahkan minimal satu contoh ucapan pelanggan."})
        if need.get("action") == "capture" and not any(f.get("req") for f in need.get("fields") or []):
            found.append({"level": "error", "need": need.get("id"),
                          "text": f"{name or 'Kebutuhan'}: tentukan minimal satu data wajib untuk dicatat."})
        for fld in need.get("fields") or []:
            if not str(fld.get("label") or "").strip():
                found.append({"level": "error", "need": need.get("id"),
                              "text": f"{name or 'Kebutuhan'}: ada data tanpa nama."})
            if fld.get("type") == "choice":
                options = [o for o in fld.get("options") or [] if str(o).strip()]
                if len(options) < 2:
                    found.append({"level": "error", "need": need.get("id"),
                                  "text": f"{name or 'Kebutuhan'}: pilihan \"{fld.get('label')}\" butuh minimal dua opsi."})
        if need.get("action") == "link" and not str(need.get("link") or "").startswith(("http://", "https://")):
            found.append({"level": "error", "need": need.get("id"),
                          "text": f"{name or 'Kebutuhan'}: isi tautan yang dikirim, diawali https://"})
        if need.get("automation"):
            target = next((a for a in automations if a.get("id") == need["automation"]), None)
            if target is None:
                found.append({"level": "error", "need": need.get("id"),
                              "text": f"{name or 'Kebutuhan'}: otomasi yang dipilih sudah dihapus."})
            elif target.get("status") != "active":
                found.append({"level": "warn", "need": need.get("id"),
                              "text": f"{name or 'Kebutuhan'}: otomasi \"{(target.get('live') or target.get('draft') or {}).get('name', '')}\" "
                                      f"masih {'nonaktif' if target.get('status') == 'off' else 'draf'}, jadi belum berjalan."})
    seen: dict[str, str] = {}
    for need in active:
        for phrase in need.get("when") or []:
            key = str(phrase).strip().lower()
            if key and key in seen and seen[key] != need.get("id"):
                found.append({"level": "warn", "need": need.get("id"),
                              "text": f'Ucapan "{phrase}" dipakai dua kebutuhan. Agen bisa salah pilih.'})
            seen[key] = str(need.get("id") or "")
    if not ctx.get("hours_ready"):
        found.append({"level": "warn", "tab": "pengetahuan",
                      "text": "Jam layanan belum diisi di Pengetahuan, jadi aturan di luar jam belum berlaku."})
    for error in flow_schema.validate_flow(flow):
        found.append({"level": "error", "text": error})
    return found


def _automations(tenant_id: str) -> list[dict[str, Any]]:
    rows = _facade._select("automations", {
        "select": _AUTOMATION_COLS, "tenant_id": f"eq.{tenant_id}",
        "order": "created_at.asc", "limit": "200",
    })
    return rows or []


def _run_counts(tenant_id: str) -> dict[str, int]:
    since = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    rows = _facade._select("automation_runs", {
        "select": "automation_id", "tenant_id": f"eq.{tenant_id}",
        "started_at": f"gte.{since}", "limit": "2000",
    }) or []
    counts: dict[str, int] = {}
    for row in rows:
        key = str(row.get("automation_id") or "")
        counts[key] = counts.get(key, 0) + 1
    return counts


def _automation_view(row: dict[str, Any], counts: dict[str, int]) -> dict[str, Any]:
    live = row.get("live") if isinstance(row.get("live"), dict) else {}
    draft = row.get("draft") if isinstance(row.get("draft"), dict) else {}
    return {
        "id": row.get("id"),
        "template_id": row.get("template_id"),
        "status": row.get("status"),
        "audience": row.get("audience"),
        "live": live,
        "draft": draft,
        "dirty": live != draft,
        "runs_7d": counts.get(str(row.get("id")), 0),
        "activated_at": row.get("activated_at"),
        "updated_at": row.get("updated_at"),
    }
