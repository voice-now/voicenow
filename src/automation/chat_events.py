"""Run the automation attached to a published need after its chat reply is sent."""

from __future__ import annotations

import hashlib
import json
import time
import uuid

from src.automation.delivery import fingerprint

TABLES = (
    """CREATE TABLE IF NOT EXISTS chat_automation_events (
 tenant_id TEXT NOT NULL, conversation_id TEXT NOT NULL, message_id TEXT NOT NULL,
 need_id TEXT NOT NULL, automation_id TEXT NOT NULL, flow_hash TEXT NOT NULL, variables TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'pending', next_attempt INTEGER NOT NULL DEFAULT 0, claim TEXT, reason TEXT,
 PRIMARY KEY (tenant_id,message_id));""",
    """CREATE INDEX IF NOT EXISTS chat_automation_ready ON chat_automation_events(tenant_id,state,next_attempt);""",
)
ERASURE_TRIGGERS = (
    (
        "inbox_outbox",
        "chat_automation_erase_outbox",
        """CREATE TRIGGER IF NOT EXISTS chat_automation_erase_outbox
 AFTER DELETE ON inbox_outbox BEGIN
 DELETE FROM chat_automation_events WHERE tenant_id=OLD.tenant_id AND message_id=OLD.message_id; END;""",
    ),
    (
        "inbox_tenant_tombstones",
        "chat_automation_erase_tenant",
        """CREATE TRIGGER IF NOT EXISTS chat_automation_erase_tenant
 AFTER INSERT ON inbox_tenant_tombstones BEGIN DELETE FROM chat_automation_events WHERE tenant_id=NEW.tenant_id; END;""",
    ),
    (
        "inbox_outbox",
        "chat_automation_superseded",
        """CREATE TRIGGER IF NOT EXISTS chat_automation_superseded
 AFTER UPDATE OF status,kind ON inbox_outbox WHEN NEW.status='cancelled' OR OLD.kind<>NEW.kind
 BEGIN UPDATE chat_automation_events SET state='skipped',reason='reply_superseded'
 WHERE tenant_id=OLD.tenant_id AND message_id=OLD.message_id AND state='pending'; END;""",
    ),
)
SCHEMA = "\n".join(TABLES) + "\n" + "\n".join(s for _, _, s in ERASURE_TRIGGERS)


def _active_revision(snapshot, need_id, automation_id):
    for item in snapshot.for_trigger("agent", need=need_id):
        if (
            item.get("id") == automation_id
            and item.get("status", "active") == "active"
            and item.get("version")
        ):
            return fingerprint(item["version"])
    return None


def event_for(step, flow: dict, context: dict):
    if not step.need.get("automation") or step.action not in (
        "answer",
        "link",
        "capture",
        "handoff",
    ):
        return None
    variables = {
        "kebutuhan": step.need["name"],
        "nama_bisnis": context["knowledge"]["identity"]["name"],
    }
    for k in ("nama", "tanggal", "jam", "jumlah"):
        if step.data.get(k):
            variables[k] = str(step.data[k])
    from src.automation import runtime_config, scheduler
    from src.flow.schema import normalize_flow

    reason = None
    source_hash = fingerprint(flow)
    try:
        snap = (
            runtime_config.snapshot(context["tenant_id"], force=True)
            if scheduler.enabled()
            else None
        )
        if not snap or not snap.available or not isinstance(snap.flow, dict):
            reason = "automation_unproven_at_source"
        elif fingerprint(normalize_flow(snap.flow)) != source_hash:
            reason = "workflow_changed_at_source"
        elif snap.switches.get("automation_enabled") is False or snap.switches.get(
            "agent_paused"
        ):
            reason = "automation_disabled_at_source"
        else:
            variables["_automation_revision"] = _active_revision(
                snap, step.need["id"], step.need["automation"]
            )
            if not variables["_automation_revision"]:
                reason = "automation_inactive_at_source"
    except Exception:
        reason = "automation_unproven_at_source"
    return (
        step.need["id"],
        step.need["automation"],
        source_hash,
        json.dumps(variables, ensure_ascii=False),
        "skipped" if reason else "pending",
        reason,
    )


def reserve(c, tenant, conversation, message, event):
    """Called within the transaction inserting the actual final customer-facing reply."""
    if event:
        c.execute(
            """INSERT OR IGNORE INTO chat_automation_events
            (tenant_id,conversation_id,message_id,need_id,automation_id,flow_hash,variables,state,reason)
            SELECT tenant_id,conversation_id,message_id,?,?,?,?,?,? FROM inbox_outbox
            WHERE tenant_id=? AND conversation_id=? AND message_id=? AND status='pending'""",
            (*event, tenant, conversation, message),
        )


def drain_one(tenant: str):
    """One durable intent per worker beat. No locks are held while the scheduler runs."""
    from src import inbox_wa, storage
    from src.automation import runtime_config, scheduler
    from src.flow.schema import normalize_flow

    now = int(time.time())
    token = uuid.uuid4().hex
    with storage._conn() as c:
        row = c.execute(
            """SELECT e.*,o.generation AS sent_generation,s.generation AS current_generation,s.mode
            FROM chat_automation_events e JOIN inbox_outbox o USING(tenant_id,conversation_id,message_id)
            JOIN inbox_conversations s USING(tenant_id,conversation_id)
            WHERE e.tenant_id=? AND o.status='sent' AND e.state IN ('pending','running') AND e.next_attempt<=?
            ORDER BY e.rowid LIMIT 1""",
            (tenant, now),
        ).fetchone()
        if not row:
            return None
        with c:
            changed = c.execute(
                """UPDATE chat_automation_events SET state='running',claim=?,next_attempt=?
                WHERE tenant_id=? AND message_id=? AND state IN ('pending','running') AND next_attempt<=?""",
                (token, now + 300, tenant, row["message_id"], now),
            ).rowcount
        if not changed:
            return None

        def finish(state, reason=""):
            with c:
                c.execute(
                    """UPDATE chat_automation_events SET state=?,reason=?,next_attempt=?,claim=NULL
                          WHERE tenant_id=? AND message_id=? AND claim=?""",
                    (state, reason, now + 30, tenant, row["message_id"], token),
                )
            return state

        started_effect = False
        try:
            if not scheduler.enabled():
                return finish("skipped", "operator_disabled")
            if not inbox_wa.mode() or not inbox_wa.sends_enabled():
                return finish("skipped", "sender_disabled")
            access = inbox_wa.activation(tenant, max_age=20.0)
            if access is None:
                return finish("pending", "activation_unavailable")
            if not access.get("transport") or not access.get("ai"):
                return finish("skipped", "activation_disabled")
            if row["sent_generation"] != row["current_generation"]:
                return finish("skipped", "ownership_changed")
            snap = runtime_config.snapshot(tenant, force=True)
            if not snap.available:
                return finish("pending", "snapshot_unavailable")
            if (
                not isinstance(snap.flow, dict)
                or fingerprint(normalize_flow(snap.flow)) != row["flow_hash"]
            ):
                return finish("skipped", "workflow_changed")
            revision = _active_revision(snap, row["need_id"], row["automation_id"])
            if not revision:
                return finish("skipped", "automation_inactive")
            variables = json.loads(row["variables"])
            if revision != variables.pop("_automation_revision", None):
                return finish("skipped", "automation_changed")
            if snap.switches.get("automation_enabled") is False or snap.switches.get(
                "agent_paused"
            ):
                return finish("skipped", "automation_disabled")
            verified = inbox_wa.staff_verified_conversation(
                c, tenant, row["conversation_id"]
            )
            if (
                not verified
                or verified[0] != row["conversation_id"]
                or not inbox_wa.admitted(verified[1].get("title"), access)
                or any(
                    verified[1].get(k) for k in ("opt_out", "ambiguous", "ai_disabled")
                )
            ):
                return finish("skipped", "recipient_unverified")
            peer = verified[0]
            # A phone number typed in a workflow answer never authorizes a recipient.
            number = (
                peer
                if peer.isascii() and peer.isdigit() and 8 <= len(peer) <= 15
                else ""
            )
            if number:
                variables["nomor"] = number
            reference = (
                "chat-"
                + hashlib.sha256(
                    json.dumps([tenant, peer, row["message_id"]]).encode()
                ).hexdigest()[:40]
            )
            current = c.execute(
                "SELECT generation,mode FROM inbox_conversations WHERE tenant_id=? AND conversation_id=?",
                (tenant, row["conversation_id"]),
            ).fetchone()
            if not current or current["generation"] != row["sent_generation"]:
                return finish("skipped", "ownership_changed")
            # Customer workflow delivery currently uses the QR outbox. An official
            # channel receipt never authorizes delivering via a different writer.
            can_message = bool(
                number
                and current["mode"] == "ai"
                and verified[1].get("transport") != "official"
            )
            started_effect = True
            results = scheduler.agent_called(
                tenant,
                need_id=row["need_id"],
                automation_id=row["automation_id"],
                call_id=reference,
                variables=variables,
                recipient=number,
                recipient_verified=can_message,
                snapshot=snap,
            )
            if not results:
                return finish("skipped", "automation_disabled")
            result = results[0]
            status = result.get("status")
            if status == "skipped":
                return finish("skipped", str(result.get("skipped_reason") or status))
            return finish(
                "done"
                if status in ("completed", "done", "waiting", "deferred")
                else "unknown",
                str(status),
            )
        except Exception as exc:
            # The host reserves each irreversible workflow step by stable event reference.
            # An unexpected exception may already have crossed that boundary.
            return finish(
                "unknown" if started_effect else "pending", type(exc).__name__
            )
