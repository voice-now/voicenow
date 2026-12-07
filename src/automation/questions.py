"""Bind a workflow question to one verified conversation and one observed outbound provider ID."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

TABLES = (
    """CREATE TABLE IF NOT EXISTS automation_questions (
 tenant_id TEXT NOT NULL, conversation_id TEXT NOT NULL, message_id TEXT NOT NULL,
 answer_type TEXT NOT NULL, options TEXT NOT NULL, timeout_seconds INTEGER NOT NULL,
 state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','awaiting','answered','timeout','cancelled','unknown')),
 answer TEXT, reply_id TEXT, deadline TEXT,
 PRIMARY KEY (tenant_id,message_id)
);""",
    """CREATE UNIQUE INDEX IF NOT EXISTS automation_question_one ON automation_questions(tenant_id,conversation_id)
 WHERE state IN ('pending','awaiting');""",
)

# Parent, trigger name and one complete SQLite statement.
ERASURE_TRIGGERS = (
    ("inbox_outbox", "automation_question_erase", """CREATE TRIGGER IF NOT EXISTS automation_question_erase AFTER DELETE ON inbox_outbox
 BEGIN DELETE FROM automation_questions WHERE tenant_id=OLD.tenant_id AND message_id=OLD.message_id; END;"""),
)

# Kept as a complete script for clients that initialize a full schema directly.
SCHEMA = "\n" + "\n".join(TABLES) + "\n" + "\n".join(sql for _, _, sql in ERASURE_TRIGGERS) + "\n"


def _utc(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def reserve(c, tenant, conversation, message_id, step):
    """Called in the same SQLite transaction as the outbox insert, under its tenant lock."""
    from src.automation.engine import _ask_timeout

    previous = c.execute(
        "SELECT message_id FROM automation_questions WHERE tenant_id=? AND conversation_id=? "
        "AND state IN ('pending','awaiting')",
        (tenant, conversation),
    ).fetchone()
    if previous and progress(c, tenant, previous[0], datetime.now(timezone.utc))[
        "status"
    ] in ("pending", "awaiting"):
        return False
    c.execute(
        "INSERT INTO automation_questions(tenant_id,conversation_id,message_id,answer_type,options,timeout_seconds) "
        "VALUES(?,?,?,?,?,?)",
        (
            tenant,
            conversation,
            message_id,
            step.get("answer") or "text",
            json.dumps(step.get("options") or [], ensure_ascii=False),
            int(_ask_timeout(step).total_seconds()),
        ),
    )
    return True


def progress(c, tenant, message_id, now):
    """Caller owns the transaction. The customer's timeout starts at the envelope receipt."""
    row = c.execute(
        """SELECT q.*,o.status AS out_status,o.provider_message_id,o.sent_at,o.generation,
       s.generation AS current_generation,s.mode,m.opt_out,m.ai_disabled,m.ambiguous FROM automation_questions q
       JOIN inbox_outbox o ON o.tenant_id=q.tenant_id AND o.message_id=q.message_id
       JOIN inbox_conversations s ON s.tenant_id=q.tenant_id AND s.conversation_id=q.conversation_id
       JOIN inbox_conversation_meta m ON m.tenant_id=q.tenant_id AND m.conversation_id=q.conversation_id
       WHERE q.tenant_id=? AND q.message_id=?""",
        (tenant, message_id),
    ).fetchone()
    if not row:
        return {"status": "cancelled"}
    state = row["state"]
    if state in ("answered", "timeout", "pending", "awaiting") and (
        row["generation"] != row["current_generation"]
        or row["mode"] != "ai"
        or row["opt_out"]
        or row["ai_disabled"]
        or row["ambiguous"]
    ):
        state = "cancelled"
    if state == "answered":
        return {"status": state, "answer": row["answer"]}
    deadline = row["deadline"]
    if state in ("pending", "awaiting"):
        if row["out_status"] in ("cancelled", "unknown"):
            state = row["out_status"]
        elif (
            row["out_status"] == "sent"
            and row["provider_message_id"]
            and row["sent_at"]
        ):
            deadline = (
                deadline
                or (
                    _utc(row["sent_at"]) + timedelta(seconds=row["timeout_seconds"])
                ).isoformat()
            )
            state = "timeout" if now >= _utc(deadline) else "awaiting"
        elif (
            row["out_status"] == "sent"
            and row["sent_at"]
            and now - _utc(row["sent_at"]) > timedelta(minutes=30)
        ):
            state = "unknown"
    if state != row["state"] or deadline != row["deadline"]:
        c.execute(
            "UPDATE automation_questions SET state=?,deadline=? WHERE tenant_id=? AND message_id=?",
            (state, deadline, tenant, message_id),
        )
    result = {"status": state}
    if state == "awaiting":
        result["deadline"] = deadline
    return result


def _answer(text, kind, options, now):
    text = str(text or "").strip()
    if not text or len(text) > 1000:
        return None
    if kind == "choice":
        for index, option in enumerate(options, 1):
            if text.casefold() in (str(index), str(option).strip().casefold()):
                return str(option)
        return None
    if kind == "yesno":
        return {
            "ya": "Ya",
            "iya": "Ya",
            "yes": "Ya",
            "tidak": "Tidak",
            "no": "Tidak",
        }.get(text.casefold())
    if kind == "rating":
        return text if text in ("1", "2", "3", "4", "5") else None
    if kind == "number":
        return (
            text.replace(",", ".")
            if re.fullmatch(r"-?[0-9]{1,15}(?:[.,][0-9]{1,6})?", text)
            else None
        )
    if kind == "date":
        from src.ticket_wa import resolve_request_date

        return resolve_request_date(text, now.isoformat()).get("date")
    return text if kind == "text" else None


def observe(c, tenant, conversation, msgs, now):
    """Consume the first valid incoming envelope *after* this question in the verified thread."""
    from src import inbox_state
    from src.automation import guards

    with inbox_state.tenant_lock(c, tenant), c:
        q = c.execute(
            """SELECT q.*,o.provider_message_id FROM automation_questions q
            JOIN inbox_outbox o ON o.tenant_id=q.tenant_id AND o.message_id=q.message_id
            WHERE q.tenant_id=? AND q.conversation_id=? AND q.state IN ('pending','awaiting')""",
            (tenant, conversation),
        ).fetchone()
        if not q or progress(c, tenant, q["message_id"], now)["status"] != "awaiting":
            return set()
        after = False
        for m in msgs:
            if not m.get("provider_hash"):
                continue
            if m.get("dir") == "out" and m.get("id") == q["provider_message_id"]:
                after = True
                continue
            if after and m.get("dir") == "out":
                # A newer business message changes the context of a bare answer.
                c.execute(
                    "UPDATE automation_questions SET state='cancelled' WHERE tenant_id=? AND message_id=?",
                    (tenant, q["message_id"]),
                )
                return set()
            if not after or m.get("dir") != "in" or not m.get("id") or m.get("media"):
                continue
            if guards.classify_inbound(m.get("text") or "")[
                "action"
            ] == "opt_out" or guards.resume_message(m.get("text") or ""):
                return set()
            value = _answer(
                m.get("text"), q["answer_type"], json.loads(q["options"]), now
            )
            if value is None:
                continue
            c.execute(
                "UPDATE automation_questions SET state='answered', answer=?, reply_id=? "
                "WHERE tenant_id=? AND message_id=? AND state='awaiting'",
                (value, m["id"], tenant, q["message_id"]),
            )
            return {m["id"]}
        return set()
