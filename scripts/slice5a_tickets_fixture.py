#!/usr/bin/env python3
"""Behavioural fixture for slice 5a: ticket engine, drafting and the WA queue.

Run on two trees and compare byte for byte::

    python scripts/slice5a_tickets_fixture.py artifacts/slice5a_base.json
    python scripts/slice5a_tickets_fixture.py artifacts/slice5a_after.json
    cmp artifacts/slice5a_base.json artifacts/slice5a_after.json

Covered, all with fixed inputs:

* the ticket engine's create / update / list paths (``src/ticket.py``),
  including capture, escalate and caller-intent detection;
* the WhatsApp ticket drafting and recipient paths (``src/ticket_wa.py``);
* the WhatsApp intent queue and sender sync (``src/storage/ticket_wa.py`` and
  ``src.ticket_wa.process_pending_intents``), with the channel seam stubbed.

The database is a throwaway SQLite file set up exactly the way the existing
test fixtures do it (``VOICE_AGENT_DB`` + ``storage.DB_PATH`` +
``storage.init_db()``); no live store and no network call is involved. The
channel seam and the knowledge authority are stubbed in-process, never reached.

Only genuinely volatile text is normalised: timestamps, the random attempt token
of the sender loop, and lock-file detail lines. Every other difference between
two runs is a behaviour change.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_ENV_CLEAR = (
    "TENANT_ID", "INGEST_KEY", "SUPABASE_URL", "AGENT_TZ", "NFX_NOW_ISO",
    "WA_TICKET_SENDER", "VN_TENANT_RUNTIME", "META_TECH_PROVIDER_APPROVED",
    "DATABASE_URL", "N02_ATTEMPT_LEASE_S",
)

_ISO = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?")
_HEX32 = re.compile(r"[0-9a-f]{32}")
_TOKEN = re.compile(r"attempt_token=[^\s,\"')]+")
_TS_KEYS = frozenset({
    "created_at", "updated_at", "attempt_at", "ts", "requested_at", "deadline_at",
    "next_before", "reconcile_after",
})


def _normalise(value, key: str | None = None):
    """Stable placeholder for the values that legitimately differ between runs."""
    if isinstance(value, dict):
        return {k: _normalise(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalise(v) for v in value]
    if isinstance(value, str):
        if key in _TS_KEYS:
            return "<timestamp>"
        text = _TOKEN.sub("attempt_token=<token>", value)
        text = _ISO.sub("<timestamp>", text)
        return _HEX32.sub("<hex32>", text)
    return value


def _clear_env() -> None:
    for name in _ENV_CLEAR:
        os.environ.pop(name, None)


def main(argv: list[str]) -> int:
    out_path = Path(argv[1]) if len(argv) > 1 else ROOT / "artifacts/slice5a_after.json"

    tmp = Path(tempfile.mkdtemp(prefix="slice5a-"))
    db = tmp / "fixture.db"
    os.environ["VOICE_AGENT_DB"] = str(db)
    os.environ["ALLOW_OPEN_API"] = "1"

    from src import storage, ticket, ticket_wa
    from src.booking import load_profile
    from src.storage import ticket_wa as twa

    # ``src/*`` loads a developer .env at import; the fixture owns its env.
    _clear_env()
    os.environ["VOICE_AGENT_DB"] = str(db)
    os.environ["ALLOW_OPEN_API"] = "1"

    storage.DB_PATH = db
    storage.init_db()

    profile = load_profile("villa")
    out: dict[str, object] = {}

    # --- ticket engine: create ------------------------------------------
    create_args = {
        "nama": "Budi", "tanggal": "2037-11-05", "pax": 2, "malam": 2,
        "_call_id": "call-fixture-1", "_tenant_id": "default", "confirmed": True,
    }
    created = ticket.create_ticket(create_args, profile)
    out["create_confirmed"] = created
    out["create_duplicate"] = ticket.create_ticket(dict(create_args), profile)
    out["create_missing_slot"] = ticket.create_ticket(
        {"nama": "Budi", "_call_id": "call-fixture-9", "_tenant_id": "default",
         "confirmed": True}, profile)
    out["create_honorific_name"] = ticket.create_ticket(
        {"nama": "Kak", "tanggal": "2037-11-05", "pax": 2, "_tenant_id": "default",
         "confirmed": True}, profile)
    out["create_unconfirmed"] = ticket.create_ticket(
        {"nama": "Budi", "tanggal": "2037-11-05", "pax": 2, "_tenant_id": "default"}, profile)
    out["create_bad_args"] = ticket.create_ticket([], profile)

    tid = created["id"]

    # --- ticket engine: update ------------------------------------------
    out["update_writable_slot"] = ticket.update_ticket(
        {"id": tid, "pax": 4, "_tenant_id": "default"}, profile)
    out["update_unknown_slot"] = ticket.update_ticket(
        {"id": tid, "warna": "biru", "_tenant_id": "default"}, profile)
    out["update_not_writable"] = ticket.update_ticket(
        {"id": tid, "nama": "Budi Lain", "_tenant_id": "default"}, profile)
    out["update_wrong_call"] = ticket.update_ticket(
        {"id": tid, "pax": 6, "_call_id": "call-other", "_tenant_id": "default"}, profile)
    out["update_bad_id"] = ticket.update_ticket(
        {"id": "1", "_tenant_id": "default"}, profile)
    out["update_missing_ticket"] = ticket.update_ticket(
        {"id": 999, "pax": 2, "_tenant_id": "default"}, profile)

    # --- ticket engine: list --------------------------------------------
    out["list_by_name"] = ticket.find_tickets({"nama": "Budi", "_tenant_id": "default"}, profile)
    out["list_all"] = ticket.find_tickets({"_tenant_id": "default"}, profile)
    out["list_other_tenant"] = ticket.find_tickets({"_tenant_id": "tenant-other"}, profile)

    # --- ticket engine: capture (NR-16) ---------------------------------
    out["capture_initial"] = ticket.capture_request(
        {"kebutuhan": "booking villa dua malam", "nama": "Sari", "pax": "banyak",
         "_call_id": "call-fixture-2", "_tenant_id": "default"}, profile)
    out["capture_correction"] = ticket.capture_request(
        {"kebutuhan": "tambahan: antar jemput", "nama": "Sari", "tanggal": "2037-12-01",
         "_call_id": "call-fixture-2", "_tenant_id": "default"}, profile)
    out["capture_too_long"] = ticket.capture_request(
        {"kebutuhan": "x" * 1001, "_call_id": "call-fixture-3", "_tenant_id": "default"},
        profile)
    out["capture_no_call"] = ticket.capture_request(
        {"kebutuhan": "permintaan tanpa panggilan", "_tenant_id": "default"}, profile)

    # Outside business hours: the tenant authority is stubbed with fixed hours.
    from src.prompts import knowledge as knowledge_mod

    saved_load_yaml = knowledge_mod.load_yaml
    knowledge_mod.load_yaml = lambda: {"policies": {"business_hours": "Senin-Sabtu 09.00-17.00"}}
    os.environ["TENANT_ID"] = "default"
    os.environ["NFX_NOW_ISO"] = "2037-11-04T03:00:00"
    try:
        out["capture_outside_hours"] = ticket.capture_request(
            {"kebutuhan": "makan malam", "tanggal": "2037-11-05", "jam": "22.00",
             "_call_id": "call-fixture-4", "_tenant_id": "default"}, profile)
        out["hours_state_outside"] = ticket_wa.detect_hours_state(
            {"tanggal": "2037-11-05", "jam": "22.00"})
        out["hours_state_inside"] = ticket_wa.detect_hours_state(
            {"tanggal": "2037-11-05", "jam": "10.00"})
        out["draft_inside_tenant"] = ticket_wa.build_draft(
            "confirm", {"nama": "Rina", "tanggal": "2037-11-05", "jam": "10.00", "pax": 2},
            created_at="2037-11-04 03:00:00", hours_state="inside", locale="id")
    finally:
        knowledge_mod.load_yaml = saved_load_yaml
        os.environ.pop("TENANT_ID", None)
        os.environ.pop("NFX_NOW_ISO", None)

    # --- ticket engine: escalate ----------------------------------------
    out["escalate_existing_call"] = ticket.escalate(
        {"reason": "minta dihubungi staf", "summary": "ringkasan", "_call_id": "call-fixture-1",
         "_tenant_id": "default"}, profile)
    out["escalate_without_call"] = ticket.escalate(
        {"reason": "keluhan", "_tenant_id": "default"}, profile)

    # --- ticket engine: lookups, intent detection -----------------------
    out["has_ticket_known"] = ticket.has_ticket_for_call("call-fixture-1", "default")
    out["has_ticket_unknown"] = ticket.has_ticket_for_call("call-missing", "default")
    out["has_ticket_none"] = ticket.has_ticket_for_call(None, "default")
    for label, text, vertical in (
        ("reservation", "Saya mau reservasi meja untuk empat orang besok", None),
        ("info_question", "Berapa harga kamar untuk dua orang?", None),
        ("human_request", "Apakah saya bisa bicara dengan manusia?", None),
        ("complaint", "Pesanan saya salah, saya kecewa", "restaurant"),
        ("negated_human", "Saya tidak mau bicara dengan staf", None),
        ("empty", "   ", None),
    ):
        out[f"intent_{label}"] = ticket.detect_caller_intent(text, vertical)

    # --- WhatsApp drafting (src/ticket_wa.py) ---------------------------
    created_at = "2037-11-04 03:00:00"
    draft_slots = {"nama": "Rina", "tanggal": "2037-11-05", "jam": "19.00", "pax": 4}
    out["draft_confirm_final"] = ticket_wa.build_draft(
        "confirm", dict(draft_slots), created_at=created_at, hours_state="inside")
    out["draft_confirm_unknown_hours"] = ticket_wa.build_draft(
        "confirm", dict(draft_slots), created_at=created_at, hours_state="unknown")
    out["draft_confirm_outside_hours"] = ticket_wa.build_draft(
        "confirm", dict(draft_slots), created_at=created_at, outside=True,
        business_hours="09.00-17.00")
    out["draft_confirm_missing_jam"] = ticket_wa.build_draft(
        "confirm", {"nama": "Rina", "tanggal": "2037-11-05"}, created_at=created_at,
        hours_state="inside")
    out["draft_confirm_missing_both"] = ticket_wa.build_draft(
        "confirm", {"nama": "Rina"}, created_at=created_at, hours_state="inside")
    out["draft_confirm_past"] = ticket_wa.build_draft(
        "confirm", {"nama": "Rina", "tanggal": "2020-01-01", "jam": "19.00"},
        created_at="2020-01-01 03:00:00", hours_state="inside")
    out["draft_confirm_en"] = ticket_wa.build_draft(
        "confirm", dict(draft_slots), created_at=created_at, hours_state="inside", locale="en")
    out["draft_follow_up_needs_body"] = ticket_wa.build_draft(
        "follow_up", dict(draft_slots), created_at=created_at)
    out["draft_follow_up_with_body"] = ticket_wa.build_draft(
        "follow_up", dict(draft_slots), body="  Silakan datang tepat waktu.  ",
        created_at=created_at)
    out["draft_no_name"] = ticket_wa.build_draft(
        "confirm", {"tanggal": "2037-11-05", "jam": "19.00"}, created_at=created_at,
        hours_state="inside")
    for label, value in (
        ("spoken", "tanggal sepuluh"),
        ("short", "tgl 2"),
        ("words", "dua puluh satu november"),
        ("invalid", "tanggal 31"),
        ("relative", "besok"),
        ("explicit", "2037-11-05"),
        ("empty", ""),
    ):
        out[f"resolve_date_{label}"] = ticket_wa.resolve_request_date(value, created_at)
    out["resolve_date_midnight_ambiguous"] = ticket_wa.resolve_request_date(
        "besok", "2037-11-03T18:00:00Z")
    for label, value in (("dot", "18.00"), ("colon", "7:30"), ("spoken", "jam 7 malam"),
                         ("empty", ""), ("garbage", "nanti sore")):
        out[f"normalize_time_{label}"] = ticket_wa.normalize_time(value)
    out["customer_name_plain"] = ticket_wa.customer_name({"nama": "Rina"})
    out["customer_name_caller_copy"] = ticket_wa.customer_name(
        {"nama": "Rina", "penelepon": "Rina"})
    out["customer_name_display_label"] = ticket_wa.customer_name({"nama": "~Rina"})
    out["human_date_id"] = ticket_wa.human_date("2037-11-05")
    out["human_date_en"] = ticket_wa.human_date("2037-11-05", "en")
    out["slots_for_hours_check"] = ticket_wa.slots_for_hours_check(
        {"tanggal": "besok", "jam": "19.00"}, created_at)
    out["hours_state_host"] = ticket_wa.detect_hours_state({"jam": "19.00"})
    out["detect_outside_hours_host"] = ticket_wa.detect_outside_hours({"jam": "19.00"})
    out["sender_enabled_default"] = ticket_wa.ticket_sender_enabled()

    # --- recipients (server-side identity) ------------------------------
    storage.start_call("call-fixture-1", caller="+6281234567890", tenant_id="default")
    storage.start_call("call-fixture-label", caller="Salsa", tenant_id="default")
    out["recipient_number"] = ticket_wa.resolve_recipient("call-fixture-1", "default")
    out["recipient_view_number"] = ticket_wa.recipient_view("call-fixture-1", "default")
    out["recipient_label_only"] = ticket_wa.resolve_recipient("call-fixture-label", "default")
    out["recipient_view_label_only"] = ticket_wa.recipient_view("call-fixture-label", "default")
    out["recipient_missing"] = ticket_wa.resolve_recipient("call-missing", "default")
    out["recipient_view_missing"] = ticket_wa.recipient_view("call-missing", "default")

    # --- WhatsApp intent queue (src/storage/ticket_wa.py) ---------------
    call_id = "call-fixture-1"
    inserted = twa.insert_intent(
        "default", tid, call_id, "follow_up", "Pesan pertama", "+6281234567890", "idem-insert-1")
    out["queue_insert_id_delta"] = inserted > 0
    out["queue_get"] = twa.get_intent(inserted, "default")
    out["queue_get_wrong_tenant"] = twa.get_intent(inserted, "tenant-other")
    out["queue_list"] = twa.list_intents("default", call_id)
    out["queue_pending"] = twa.list_pending_intents("default", limit=50)

    enqueued, duplicate, conflict, error = twa.enqueue_intent(
        "default", tid, call_id, "confirm", "Pesan konfirmasi", "+6281234567890", "idem-enqueue-1")
    out["queue_enqueue_new"] = {"intent": enqueued, "duplicate": duplicate,
                                "conflict": conflict, "error": error}
    out["queue_enqueue_duplicate"] = twa.enqueue_intent(
        "default", tid, call_id, "confirm", "Pesan konfirmasi", "+6281234567890", "idem-enqueue-1")
    out["queue_enqueue_action_mismatch"] = twa.enqueue_intent(
        "default", tid, call_id, "follow_up", "Pesan konfirmasi", "+6281234567890", "idem-enqueue-1")
    out["queue_enqueue_active_conflict"] = twa.enqueue_intent(
        "default", tid, call_id, "confirm", "Pesan konfirmasi lain", "+6281234567890",
        "idem-enqueue-2")
    out["queue_enqueue_missing_ticket"] = twa.enqueue_intent(
        "default", 999, call_id, "confirm", "Pesan", "+6281234567890", "idem-enqueue-3")

    target = enqueued["id"]
    out["queue_claim"] = twa.claim_intent(target, enqueued["revision"], enqueued["message"],
                                          "fixture-token-1")
    out["queue_claim_twice"] = twa.claim_intent(target, enqueued["revision"], enqueued["message"],
                                                "fixture-token-2")
    out["queue_touch"] = twa.touch_attempt(target, "fixture-token-1")
    out["queue_owned"] = twa.intent_owned_by(target, "fixture-token-1")
    out["queue_owned_wrong_token"] = twa.intent_owned_by(target, "fixture-token-2")
    out["queue_complete"] = twa.complete_attempt(target, "fixture-token-1", "sent",
                                                 event_kind="sent")
    out["queue_complete_events"] = twa.list_intent_events(target)

    out["queue_revise"] = twa.revise_intent(inserted, "Pesan sesudah revisi")
    out["queue_revise_again"] = twa.revise_intent(inserted, "Pesan revisi kedua")

    out["queue_set_status"] = twa.set_intent_status(inserted, "failed", "catatan")
    out["queue_set_status_again"] = twa.set_intent_status(inserted, "sent", "catatan")
    out["queue_set_status_invalid"] = twa.set_intent_status(inserted, "bogus")

    held_row, _d, _c, _e = twa.enqueue_intent(
        "default", tid, call_id, "follow_up", "Pesan resolve held", "+6281234567890",
        "idem-resolve-held")
    twa.claim_intent(held_row["id"], held_row["revision"], held_row["message"], "fixture-token-held")
    out["queue_resolve_held_first"] = twa.resolve_intent(
        held_row["id"], "default", "sent", "catatan staff")
    out["queue_resolve_held_second"] = twa.resolve_intent(
        held_row["id"], "default", "sent", "catatan staff")
    twa.hold_before_submit(held_row["id"], "fixture-token-held")
    out["queue_resolve_held_drained"] = twa.get_intent(held_row["id"], "default")
    out["queue_resolve_held_drain_status"] = twa.set_intent_status(
        held_row["id"], "failed", "drained after held lease")

    expired_row, _d, _c, _e = twa.enqueue_intent(
        "default", tid, call_id, "follow_up", "Pesan resolve expired", "+6281234567890",
        "idem-resolve-expired")
    twa.claim_intent(expired_row["id"], expired_row["revision"], expired_row["message"],
                     "fixture-token-expired")
    saved_lease = twa.attempt_lease_seconds
    twa.attempt_lease_seconds = lambda: 0
    try:
        out["queue_resolve_expired_first"] = twa.resolve_intent(
            expired_row["id"], "default", "sent", "catatan staff")
    finally:
        twa.attempt_lease_seconds = saved_lease
    out["queue_resolve_expired_second"] = twa.resolve_intent(
        expired_row["id"], "default", "sent", "catatan staff")

    hold_row, _d, _c, _e = twa.enqueue_intent(
        "default", tid, call_id, "follow_up", "Pesan hold", "+6281234567890", "idem-hold-1")
    twa.claim_intent(hold_row["id"], hold_row["revision"], hold_row["message"], "fixture-token-hold")
    out["queue_hold_before"] = twa.get_intent(hold_row["id"], "default")
    twa.hold_before_submit(hold_row["id"], "fixture-token-hold")
    out["queue_hold_after"] = twa.get_intent(hold_row["id"], "default")
    out["queue_hold_drain_status"] = twa.set_intent_status(
        hold_row["id"], "failed", "drained after hold")

    complete_row, _d, _c, _e = twa.enqueue_intent(
        "default", tid, call_id, "follow_up", "Pesan complete", "+6281234567890", "idem-complete-1")
    twa.claim_intent(complete_row["id"], complete_row["revision"], complete_row["message"],
                     "fixture-token-complete")
    out["queue_complete_intent"] = twa.complete_intent(
        complete_row["id"], "unknown", "sent", event_kind="sent")
    out["queue_complete_intent_again"] = twa.complete_intent(
        complete_row["id"], "unknown", "sent")

    # --- local ticket addressing ----------------------------------------
    out["ticket_by_call"] = twa.get_ticket_by_call("default", call_id)
    out["ticket_source"] = twa.ticket_source("default", call_id, tid)
    out["ticket_by_source_primary"] = twa.get_ticket_by_source("default", call_id, "primary")
    out["ticket_by_source_unknown_event"] = twa.get_ticket_by_source(
        "default", call_id, "event:sha256:" + "0" * 64)
    out["ticket_resolve_status"] = twa.resolve_ticket_status("default", call_id, "confirmed",
                                                            ticket_id=tid)
    out["ticket_by_call_after_status"] = twa.get_ticket_by_call("default", call_id)

    # --- sender sync (process_pending_intents) --------------------------
    out["sender_tick_disabled"] = ticket_wa.process_pending_intents("default", limit=5)

    for row in twa.list_pending_intents("default", limit=100):
        twa.set_intent_status(row["id"], "failed", "drained by fixture")

    sent_row, _d, _c, _e = twa.enqueue_intent(
        "default", tid, call_id, "confirm", "Pesan terkirim", "+6281234567890", "idem-send-1")
    delivered: list[dict] = []

    def fake_send(tenant_id, recipient, message, *, idempotency_key=None):
        delivered.append({"tenant_id": tenant_id, "recipient": recipient,
                          "message": message, "idempotency_key": idempotency_key})
        return "sent"

    saved_send = ticket_wa.send_via_channel
    os.environ["WA_TICKET_SENDER"] = "1"
    try:
        out["sender_enabled"] = ticket_wa.ticket_sender_enabled()
        ticket_wa.send_via_channel = fake_send
        out["sender_tick_sent_count"] = ticket_wa.process_pending_intents("default", limit=5)
        out["sender_delivered"] = delivered
        out["sender_sent_intent"] = twa.get_intent(sent_row["id"], "default")
        out["sender_sent_events"] = twa.list_intent_events(sent_row["id"])

        unavailable_row, _d, _c, _e = twa.enqueue_intent(
            "default", tid, call_id, "confirm", "Pesan kanal mati", "+6281234567890",
            "idem-send-2")

        def unavailable_send(*args, **kwargs):
            raise ticket_wa.ChannelSendUnavailable("fixture: channel offline")

        ticket_wa.send_via_channel = unavailable_send
        out["sender_unavailable_count"] = ticket_wa.process_pending_intents("default", limit=5)
        out["sender_unavailable_intent"] = twa.get_intent(unavailable_row["id"], "default")
        out["sender_unavailable_events"] = twa.list_intent_events(unavailable_row["id"])
    finally:
        ticket_wa.send_via_channel = saved_send
        os.environ.pop("WA_TICKET_SENDER", None)

    out["sender_enabled_after"] = ticket_wa.ticket_sender_enabled()

    normalised = _normalise(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(normalised, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
    print(f"wrote {out_path} ({len(normalised)} scenarios)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
