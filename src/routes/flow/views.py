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


_CHECK_TEXT: dict[str, dict[str, str]] = {
    "no_active_needs": {
        "id": "Belum ada kebutuhan aktif. Agen hanya menjawab dari Pengetahuan.",
        "en": "No active needs yet. The agent only answers from Knowledge.",
    },
    "need_name_missing": {
        "id": "Ada kebutuhan tanpa nama.",
        "en": "A need has no name.",
    },
    "need_no_phrases": {
        "id": "{name}: tambahkan minimal satu contoh ucapan pelanggan.",
        "en": "{name}: add at least one customer utterance example.",
    },
    "need_no_required_field": {
        "id": "{name}: tentukan minimal satu data wajib untuk dicatat.",
        "en": "{name}: set at least one required field to record.",
    },
    "field_label_missing": {
        "id": "{name}: ada data tanpa nama.",
        "en": "{name}: a field has no name.",
    },
    "choice_too_few": {
        "id": '{name}: pilihan "{label}" butuh minimal dua opsi.',
        "en": '{name}: choice "{label}" needs at least two options.',
    },
    "link_missing": {
        "id": "{name}: isi tautan yang dikirim, diawali https://",
        "en": "{name}: fill in the link to send, starting with https://",
    },
    "automation_missing": {
        "id": "{name}: otomasi yang dipilih sudah dihapus.",
        "en": "{name}: the selected automation was deleted.",
    },
    "automation_inactive": {
        "id": '{name}: otomasi "{automation}" masih {state}, jadi belum berjalan.',
        "en": '{name}: automation "{automation}" is still {state}, so it does not run yet.',
    },
    "duplicate_phrase": {
        "id": 'Ucapan "{phrase}" dipakai dua kebutuhan. Agen bisa salah pilih.',
        "en": 'Utterance "{phrase}" is used by two needs. The agent might pick the wrong one.',
    },
    "hours_not_set": {
        "id": "Jam layanan belum diisi di Pengetahuan, jadi aturan di luar jam belum berlaku.",
        "en": "Service hours are not set in Knowledge, so after-hours rules are not active yet.",
    },
}


def _check_locale(ctx: dict[str, Any]) -> str:
    """Install language for check copy; legacy tenants without one stay Indonesian."""
    return "en" if str(ctx.get("language") or "").strip().lower().startswith("en") else "id"


def _flow_check(
    found: list[dict[str, Any]],
    level: str,
    code: str,
    loc: str,
    params: dict[str, str] | None = None,
    **extra: Any,
) -> None:
    params = dict(params or {})
    values = dict(params)
    if "name" in values:
        values["name"] = values["name"].strip() or ("Kebutuhan" if loc == "id" else "Need")
    if code == "automation_inactive":
        raw_state = values.get("state") or "draft"
        values["state"] = (
            ("nonaktif" if raw_state == "off" else "draf")
            if loc == "id"
            else ("inactive" if raw_state == "off" else "a draft")
        )
    item: dict[str, Any] = {
        "level": level,
        "code": code,
        "text": _CHECK_TEXT[code][loc].format(**values),
    }
    if params:
        item["params"] = params
    item.update(extra)
    found.append(item)


def _flow_checks(flow: dict[str, Any], ctx: dict[str, Any],
                 automations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pemeriksaan tetap alur (K20). Error menahan Terbitkan; warn tidak."""
    found: list[dict[str, Any]] = []
    loc = _check_locale(ctx)
    active = [n for n in flow.get("needs") or [] if n.get("on")]
    if not active:
        _flow_check(found, "warn", "no_active_needs", loc)
    for need in active:
        name = need.get("name") or ""
        if not name.strip():
            _flow_check(found, "error", "need_name_missing", loc, need=need.get("id"))
        if not need.get("when"):
            _flow_check(found, "error", "need_no_phrases", loc,
                        {"name": name}, need=need.get("id"))
        if need.get("action") == "capture" and not any(f.get("req") for f in need.get("fields") or []):
            _flow_check(found, "error", "need_no_required_field", loc,
                        {"name": name}, need=need.get("id"))
        for fld in need.get("fields") or []:
            if not str(fld.get("label") or "").strip():
                _flow_check(found, "error", "field_label_missing", loc,
                            {"name": name}, need=need.get("id"))
            if fld.get("type") == "choice":
                options = [o for o in fld.get("options") or [] if str(o).strip()]
                if len(options) < 2:
                    _flow_check(found, "error", "choice_too_few", loc,
                                {"name": name, "label": str(fld.get("label") or "")},
                                need=need.get("id"))
        if need.get("action") == "link" and not str(need.get("link") or "").startswith(("http://", "https://")):
            _flow_check(found, "error", "link_missing", loc,
                        {"name": name}, need=need.get("id"))
        if need.get("automation"):
            target = next((a for a in automations if a.get("id") == need["automation"]), None)
            if target is None:
                _flow_check(found, "error", "automation_missing", loc,
                            {"name": name}, need=need.get("id"))
            elif target.get("status") != "active":
                _flow_check(
                    found, "warn", "automation_inactive", loc,
                    {
                        "name": name,
                        "automation": str((target.get("live") or target.get("draft") or {}).get("name", "")),
                        "state": "off" if target.get("status") == "off" else "draft",
                    },
                    need=need.get("id"),
                )
    seen: dict[str, str] = {}
    for need in active:
        for phrase in need.get("when") or []:
            key = str(phrase).strip().lower()
            if key and key in seen and seen[key] != need.get("id"):
                _flow_check(found, "warn", "duplicate_phrase", loc,
                            {"phrase": str(phrase)}, need=need.get("id"))
            seen[key] = str(need.get("id") or "")
    if not ctx.get("hours_ready"):
        _flow_check(found, "warn", "hours_not_set", loc, tab="pengetahuan")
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
