"""Tenant runtime transport. The host reserves each published step before any external effect."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

# D-24: transport container tenant (`tenant_bridge`) dihapus. Efek otomasi
# dijalankan di host: kirim teks lewat kanal resmi Meta, atau kembalikan status
# bertipe bila runtime belum tersedia (tidak pernah diam-diam "sukses").
import asyncio
import sys
import threading


def fingerprint(value) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def _run_awaitable(coro, timeout: float):
    """Jalankan coroutine dari kode sinkron, baik di dalam maupun luar event loop."""
    async def _guarded():
        return await asyncio.wait_for(coro, timeout)

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_guarded())

    # Sudah ada loop berjalan (mis. dipanggil dari handler async): pakai thread.
    box: dict[str, object] = {}

    def _worker() -> None:
        try:
            box["value"] = asyncio.run(_guarded())
        except BaseException as exc:  # noqa: BLE001 - diteruskan ke pemanggil
            box["error"] = exc

    thread = threading.Thread(target=_worker, name="automation-transport", daemon=True)
    thread.start()
    thread.join(timeout + 1)
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box.get("value")


def _host_effect(payload: dict) -> dict:
    """Efek otomasi D-24 di host (tanpa container).

    - ``message``  → kirim teks lewat adapter kanal Meta (kredensial dari vault
      ``meta_channel.channel_credentials``).
    - ``notify``   → belum ada kanal notifikasi tim di runtime stateless.
    - ``webhook``  → definisi webhook belum dieksekusi di host.

    Status yang dikembalikan selalu bertipe; kegagalan tidak pernah dilaporkan
    sebagai sukses (``send_whatsapp`` memetakan ini ke hasil terkirim/gagal).
    """
    kind = str(payload.get("kind") or "")
    if kind == "message":
        recipient = str(payload.get("recipient") or "").strip()
        text = str(payload.get("text") or payload.get("variables", {}).get("text") or "").strip()
        if not recipient or not text:
            return {"status": "failed", "reason": "missing_recipient_or_text"}
        try:
            from src.channels.whatsapp_meta import send_text
        except Exception:  # noqa: BLE001 - kanal belum tersedia pada build ini
            return {"status": "failed", "reason": "channel_unavailable"}
        tenant = str(payload.get("tenant") or "").strip()
        try:
            result = _run_awaitable(
                send_text({"tenant_id": tenant}, recipient, text,
                          idempotency_key=str(payload.get("key") or "") or None),
                15.0,
            )
        except Exception as exc:  # noqa: BLE001 - dipetakan ke status bertipe
            print(f"[automation] send gagal: {type(exc).__name__}", file=sys.stderr)
            return {"status": "failed", "reason": "send_failed"}
        status = getattr(result, "status", None) or (result or {}).get("status")
        if status in ("sent", "accepted", "queued", "ok"):
            return {"status": "sent", "provider_id": getattr(result, "provider_message_id", None)}
        reason = getattr(result, "reason", None) or (result or {}).get("reason") or "send_failed"
        return {"status": "failed", "reason": str(reason)}
    if kind == "notify":
        return {"status": "skipped", "reason": "notify_runtime_pending"}
    if kind == "webhook":
        return {"status": "skipped", "reason": "webhook_runtime_pending"}
    return {"status": "skipped", "reason": "unknown_effect"}


def reconcile_receipts(tenant: str, pending: list, now: datetime) -> None:
    """Recover receipts lost between the SQLite dispatch and the host acknowledgement."""
    from src import inbox_state, storage

    reports = []
    with storage._conn() as c, inbox_state.tenant_lock(c, tenant):
        for item in pending:
            key = item["key"]
            row = c.execute(
                "SELECT status FROM inbox_outbox WHERE tenant_id=? AND message_id=?",
                (tenant, "workflow:" + key),
            ).fetchone()
            status = row[0] if row else None
            if status == "pending":
                continue
            if status is None:
                created = datetime.fromisoformat(
                    item["created_at"].replace("Z", "+00:00")
                )
                if now - created < timedelta(minutes=30):
                    continue
                status = "unknown"
            status = "skipped" if status == "cancelled" else status
            if item.get("status") != status:
                reports.append({"key": key, "status": status})
    for report in reports:
        # D-24: tidak ada runtime container yang menerima laporan; log metrik saja.
        print(f"[automation] effect-result {report.get('key')}={report.get('status')}", file=sys.stderr)


class WorkflowTransport:
    def __init__(
        self,
        tenant: str,
        automation: str,
        trigger: str,
        reference: str,
        version: dict,
        variables: dict,
    ):
        self.tenant = tenant
        self.variables = variables
        self.identity = {
            "automation_id": automation,
            "trigger": trigger,
            "reference": reference,
            "revision": fingerprint(version),
        }
        self.step = ""

    def select_step(self, step: dict) -> None:
        self.step = str(step.get("id") or "")
        self.definition = step

    def _effect(self, kind: str, recipient: str = "") -> dict:
        if not self.identity["reference"] or not self.step:
            return {"status": "failed", "reason": "missing_event_identity"}
        response = _host_effect(
            {
                **self.identity,
                "tenant": self.tenant,
                "key": self.identity.get("reference"),
                "step": self.step,
                "kind": kind,
                "recipient": recipient,
                "variables": self.variables,
            }
        )
        return response or {"status": "unknown", "reason": "host_unavailable"}

    def notify_team(self, text: str) -> dict:
        return self._effect("notify")

    def webhook(self, url: str, payload: dict) -> dict:
        return self._effect("webhook")

    def update_request(self, request_id: str, status: str) -> dict:
        return {"status": "skipped", "reason": "requires_staff_decision"}

    def send_whatsapp(self, recipient: str, text: str) -> dict:
        from src import inbox_wa, storage
        from src.automation import guards, wa_sender

        if not wa_sender.sender_enabled():
            return {"status": "skipped", "reason": "wa_sender_off"}
        if not wa_sender.recipient_verified(recipient):
            return {"status": "skipped", "reason": "recipient_unverified"}
        recipient = guards.normalize_recipient(recipient)
        decision = self._effect("message", recipient)
        if decision.get("status") != "reserved":
            if decision.get("status") == "sent" and decision.get("key"):
                decision["message_id"] = "workflow:" + decision["key"]
            return decision
        key = decision["key"]
        if not decision.get("acquired"):
            # A prior process may have queued/sent it before dying. Only replay its stored receipt.
            with storage._conn() as c:
                row = c.execute(
                    "SELECT status FROM inbox_outbox WHERE tenant_id=? AND message_id=?",
                    (self.tenant, "workflow:" + key),
                ).fetchone()
            return {
                "message_id": "workflow:" + key,
                "status": {"pending": "queued", "cancelled": "skipped"}.get(
                    row[0], row[0]
                )
                if row
                else "unknown",
            }
        question = self.definition if self.definition.get("type") == "ask" else None
        outcome = inbox_wa.queue_workflow_reply(
            self.tenant, recipient, decision.get("text", text), key, question=question
        )
        print(f"[automation] effect-result {key}={outcome['status']}", file=sys.stderr)
        return outcome
