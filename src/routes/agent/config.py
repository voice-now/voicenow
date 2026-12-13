"""Agent routes — draft/publish config endpoints (docs/17 §4-§5, §7).

Imported by :mod:`src.unified_server_agent_routes`; see the package docstring of
:mod:`src.routes.agent` for the split layout.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, Request

from src.auth import get_bearer_token

from src.routes.agent.schemas import PatchBody
from src.routes.agent.shared import (
    DEFAULT_AGENT_MODEL,
    _AGENT_CONFIG_SECTIONS,
    _begin_console_publish,
    _empty_payload,
    _fetch_tenant_row,
    _finish_console_publish,
    _knowledge_document_count,
    _merge_dicts,
    _payload_from_row,
    _publish_identity,
    _read_wa_status,
    _readiness,
    _supabase_ready,
    _tenant_flow_of,
    _tid_or_http,
    _update_tenant_cols,
    _validate_persona_id,
    _with_knowledge_count,
    router,
)


# ---------- endpoints ----------------------------------------------------------

@router.get("/api/agents/me")
def get_agent_me(request: Request):
    tid = _tid_or_http(request)
    wa = _read_wa_status(request)
    if not _supabase_ready():
        payload = _empty_payload(tid, wa)
        payload["readiness"] = _readiness({}, {}, wa)
        return payload
    row = _fetch_tenant_row(tid)
    if row is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    payload = _payload_from_row(row, wa)
    if not payload["dirty"]:
        from src.booking_conversation import published_booking_enabled
        from src.plugins.registry import get_plugin_registry

        published_config = row.get("agent_config") or {}
        try:
            payload["dirty"] = published_booking_enabled(published_config) != get_plugin_registry().is_enabled("booking")
        except Exception:  # noqa: BLE001 - draft status must not break the read
            logging.getLogger(__name__).warning("Booking draft status could not be read.")
    count = _knowledge_document_count(tid)
    if count is not None:
        payload["draft"] = _with_knowledge_count(payload.get("draft") or {}, count)
    return payload


@router.patch("/api/agents/me/config")
def patch_agent_config(request: Request, body: PatchBody):
    # VP-06B: persona_id dihitung section bila dikirim eksplisit — termasuk
    # {"persona_id": null} yang berarti clear (bedakan dari "tidak dikirim").
    persona_id_sent = "persona_id" in body.model_fields_set
    exemplars_sent = "exemplars" in body.model_fields_set
    if body.persona is None and body.greeting is None and body.voice is None \
            and body.rules is None and body.workflow is None and body.calendar is None \
            and body.exemplars is None and body.language is None \
            and body.address_register is None \
            and not persona_id_sent and not exemplars_sent:
        raise HTTPException(status_code=422, detail="no sections were sent")
    tid = _tid_or_http(request)
    if not _supabase_ready():
        raise HTTPException(status_code=503, detail="SUPABASE_URL is not set (dev mode)")

    row = _fetch_tenant_row(tid)
    if row is None:
        raise HTTPException(status_code=404, detail="tenant not found")

    cols: dict[str, Any] = {}
    if any(getattr(body, s) is not None for s in _AGENT_CONFIG_SECTIONS) \
            or body.calendar is not None or body.exemplars is not None \
            or body.language is not None or body.address_register is not None \
            or persona_id_sent or exemplars_sent:
        draft = dict(row.get("agent_config_draft") or {})
        if persona_id_sent:
            pid = _validate_persona_id(body.persona_id)
            if pid:
                draft["persona_id"] = pid
            else:
                draft.pop("persona_id", None)
        if body.persona is not None:
            draft["persona"] = body.persona
        if body.language is not None:
            draft["language"] = body.language
        if body.address_register is not None:
            draft["address_register"] = body.address_register
        if body.greeting is not None:
            draft["greeting"] = body.greeting
        if body.voice is not None:
            patch = body.voice.model_dump(exclude_none=True)
            voice = _merge_dicts(draft.get("voice") or {}, patch)
            for key in ("speed", "volume", "pitch", "emotion", "fallback_voice_id",
                        "fallback_provider", "fallback_model", "language_boost"):
                voice.pop(key, None)
            voice.update(provider="elevenlabs", model=DEFAULT_AGENT_MODEL)
            draft["voice"] = voice
            if patch.get("voice_id"):
                draft["voice_id"] = patch["voice_id"]
        if body.rules is not None:
            patch = body.rules.model_dump(exclude_none=True)
            draft["rules"] = _merge_dicts(draft.get("rules") or {}, patch)
        if body.calendar is not None:
            # B-02: kalender per-tenant. enabled tanpa calendar_id → 422;
            # disabled → simpan apa adanya (state off tetap tercatat).
            cal = body.calendar.model_dump(exclude_none=True)
            if cal.get("enabled") and not str(cal.get("calendar_id") or "").strip():
                raise HTTPException(status_code=422, detail="calendar_id is required when enabled")
            draft["calendar"] = cal
        if exemplars_sent:
            # KB-03: exemplars milik user — null (dikirim eksplisit) = hapus;
            # objek = simpan apa adanya (validasi shape penuh ada di render KB-02,
            # tapi beri 422 awal bila dua-duanya kosong agar tak jadi draft mati).
            if body.exemplars is None:
                draft.pop("exemplars", None)
            else:
                ex = body.exemplars.model_dump()
                if not (str(ex.get("id") or "").strip() or str(ex.get("en") or "").strip()):
                    raise HTTPException(status_code=422, detail="exemplars need at least one of id/en to contain text")
                draft["exemplars"] = ex
        cols["agent_config_draft"] = draft
    if body.workflow is not None:
        # D-19 §4.2: setelah tenant punya Alur agen, perilaku agen HANYA diubah
        # lewat Alur agen. Menerima tulisan kedua akan membuat dua sumber
        # instruksi yang saling bertentangan (temuan audit 17 Nov 2026).
        if _tenant_flow_of(row) is not None:
            raise HTTPException(
                status_code=409,
                detail="This tenant's agent flow is already active. Change agent behaviour "
                       "in the agent flow (/agents/alur), not here.",
            )
        wf_patch = body.workflow.model_dump(exclude_none=True)
        cols["workflow_config"] = _merge_dicts(row.get("workflow_config") or {}, wf_patch)

    if not _update_tenant_cols(tid, cols):
        raise HTTPException(status_code=502, detail="could not save the draft")

    row = _fetch_tenant_row(tid) or row
    return {"ok": True, **{k: _payload_from_row(row, _read_wa_status(request))[k] for k in
                           ("draft", "workflow", "published", "dirty", "readiness", "published_at")}}


@router.post("/api/agents/me/publish")
async def publish_agent(request: Request):
    from src.providers.base import ProviderError
    from starlette.concurrency import run_in_threadpool

    tid = _tid_or_http(request)
    token = get_bearer_token(request)
    if not token:
        raise HTTPException(401, "missing bearer token")
    if not _supabase_ready():
        raise HTTPException(503, "Agent storage is not connected yet.")
    attempt = str(uuid4())
    snapshot = await run_in_threadpool(_begin_console_publish, tid, attempt, token)
    try:
        async with asyncio.timeout(90):
            agent_id = await run_in_threadpool(_publish_identity, snapshot)
    except Exception as exc:
        try:
            await run_in_threadpool(_finish_console_publish, tid, attempt, None)
        except Exception:
            logging.getLogger(__name__).exception("Failed to release console publication claim")
        if isinstance(exc, (ValueError, ProviderError)):
            raise HTTPException(422, "Check the agent identity and voice settings.") from exc
        raise HTTPException(503, "Publication could not be confirmed. The draft is saved and you can try again.") from exc
    try:
        # The open-source core ships no realtime provider, so `_publish_identity`
        # returns None. Posting NULL to `finish_console_agent_publish` only
        # releases the claim and publishes nothing, which used to make a
        # provider-less install unable to publish at all. Promote the captured
        # draft with a local marker instead; `provider_synced` stays false.
        publication_ref = agent_id or "local"
        receipt = await run_in_threadpool(_finish_console_publish, tid, attempt, publication_ref)
        if not receipt or not receipt.get("published_at"):
            raise ValueError("empty publication receipt")
    except Exception as exc:
        raise HTTPException(503, "The voice service accepted the change; the save confirmation did not finish. Reload before trying again.") from exc
    return {"ok": True, **receipt, "provider_synced": agent_id is not None, "agent_id": agent_id,
            "published": snapshot["agent_config"]}
