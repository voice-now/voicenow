#!/usr/bin/env python3
"""Behavioural fixture for slice 5b: control plane, booking and policy metadata.

Run on two trees and compare byte for byte::

    python scripts/slice5b_control_booking_fixture.py artifacts/slice5b_base.json
    python scripts/slice5b_control_booking_fixture.py artifacts/slice5b_after.json
    cmp artifacts/slice5b_base.json artifacts/slice5b_after.json

The same file can be pointed at another checkout with ``SLICE5B_ROOT`` (run it
from that checkout's working directory so ``data/profiles`` resolves there)::

    SLICE5B_ROOT=/path/to/base PYTHONPATH=/path/to/base \
        python /path/to/worktree/scripts/slice5b_control_booking_fixture.py \
        artifacts/slice5b_base.json

Covered, all with fixed inputs:

* usage accounting (``src/control_plane/usage.py``): payload normalisation and
  its integer seconds coercion (3.9 s is stored as 3 s), the idempotent insert
  and the SQL it sends, the ingest-key check, the offline spool and its flush
  arithmetic (including mixed-tenant groups and a mid-flush DB outage), and the
  HTTP relay answers (200/202/400/401);
* admin permissions (``src/control_plane/admin.py``): ``require_admin`` allowed
  and denied (missing token, bad token, non-admin role, DB down), the denied
  tenant-list predicates (422), the allowed tenant list and CSV export with the
  minute rounding case (``59.9`` -> ``59``), the AI Inbox flag write, and the
  CSV formula guard;
* booking decisions (``src/booking.py``): availability available/full/blocked
  for the restaurant, villa (pax) and Google Calendar verticals, the confirm
  gate, and the find/create/update round trip on a throwaway SQLite file;
* policy metadata (``src/policy_metadata.py``): candidate policy, metadata
  validation, the 30/14/37-day retention clocks, purge holds, the durable
  verified deletion-request store, and the protected activation state readback.

The SQL transport, the JWT verifier, the calendar client and the schedule
lookup are stubbed in-process; the database is a throwaway SQLite file set up
the way the existing test fixtures do it (``VOICE_AGENT_DB`` +
``storage.DB_PATH`` + ``storage.init_db()``). No live store, no network.

Stubs are installed on the module paths callers actually patch
(``usage._psql``, ``admin._psql``, ``booking._gcal_client``,
``src.storage.find_schedule``); that is the point of the split: the fixture
would change if a part read its own binding instead of the module namespace.

Only genuinely volatile text is normalised: timestamps and the date embedded in
an export filename. Every other difference between two runs is a behaviour
change.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(os.environ.get("SLICE5B_ROOT") or Path(__file__).resolve().parent.parent)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_ENV_CLEAR = (
    "TENANT_ID", "TENANT_VERTICAL", "TENANT_CALENDAR_ID", "TENANT_CALENDAR_TZ",
    "INGEST_KEY", "SUPABASE_URL", "AGENT_TZ", "NFX_NOW_ISO", "EVENT_INGEST_TOKEN",
    "ALLOW_OPEN_API", "USAGE_SPOOL_PATH", "DATA_POLICY_STATE", "DATABASE_URL",
)

_ISO = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?")
_HEX32 = re.compile(r"[0-9a-f]{32}")
_EXPORT_NAME = re.compile(rb"(?:demo-sessions|tenants-export)-\d{4}-\d{2}-\d{2}\.csv")
_TS_KEYS = frozenset({"created_at", "updated_at", "effective_at", "requested_at",
                      "reported_at", "due"})


def _normalise(value, key: str | None = None):
    """Stable placeholder for the values that legitimately differ between runs."""
    if isinstance(value, dict):
        return {k: _normalise(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalise(v) for v in value]
    if isinstance(value, str):
        if key in _TS_KEYS:
            return "<timestamp>"
        text = _ISO.sub("<timestamp>", value)
        return _HEX32.sub("<hex32>", text)
    return value


def _clear_env() -> None:
    for name in _ENV_CLEAR:
        os.environ.pop(name, None)


def _outcome(func):
    """Call ``func`` and turn an exception into a stable description."""
    try:
        return {"ok": True, "value": func()}
    except Exception as exc:  # noqa: BLE001 - the fixture records, never hides
        detail = getattr(exc, "detail", None)
        record = {"ok": False, "error": type(exc).__name__, "message": str(exc)}
        if detail is not None:
            record["detail"] = detail
        status = getattr(exc, "status_code", None)
        if status is not None:
            record["status"] = status
        return record


def _awaited(func, *args, **kwargs):
    return asyncio.run(func(*args, **kwargs))


@contextlib.contextmanager
def patched(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        yield
    finally:
        setattr(obj, name, old)


class Recorder:
    """Deterministic ``_psql`` stand-in keyed on the statement text."""

    def __init__(self, handler):
        self.handler = handler
        self.calls: list[str] = []

    def __call__(self, sql, *args, **kwargs):
        self.calls.append(sql)
        return self.handler(sql, *args, **kwargs)


def _main(argv: list[str]) -> int:
    out_path = Path(argv[1]) if len(argv) > 1 else ROOT / "artifacts/slice5b_after.json"

    tmp = Path(tempfile.mkdtemp(prefix="slice5b-"))
    db_path = tmp / "fixture.db"
    spool = tmp / "spool.jsonl"
    state_one = tmp / "state.json"
    state_two = tmp / "state-two.json"
    request_db = tmp / "requests.db"
    os.environ["VOICE_AGENT_DB"] = str(db_path)
    os.environ["ALLOW_OPEN_API"] = "1"

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import src.control_plane.admin as admin
    import src.control_plane.usage as usage
    import src.policy_metadata as policy
    from src import auth, booking, storage
    from src.call_context import call_id_var
    from src.control_plane import db as cp_db
    from src.prompts import knowledge

    _clear_env()
    os.environ["VOICE_AGENT_DB"] = str(db_path)
    os.environ["ALLOW_OPEN_API"] = "1"
    storage.DB_PATH = db_path
    storage.init_db()

    tenant = "a540b24a-8599-40dc-9b9a-147922de847d"
    tenant_other = "11111111-1111-1111-1111-111111111111"
    token = "fixture-ingest-token-123"
    out: dict[str, object] = {}

    # =====================================================================
    # usage — payload normalisation (arithmetic and shape)
    # =====================================================================
    usage_cases: dict[str, object] = {}

    def norm(raw):
        return _outcome(lambda: usage._normalize_payload(raw))

    fixed_event = {
        "tenant_id": tenant,
        "call_id": "call-fixture-1",
        "seconds": "90",
        "kind": "call_seconds",
        "reported_at": "2037-01-01T00:00:00+00:00",
    }
    usage_cases["single_event"] = norm(dict(fixed_event))
    usage_cases["adjustment"] = norm(dict(fixed_event, kind="adjustment", call_id=None))
    usage_cases["list_of_two"] = norm([
        dict(fixed_event),
        dict(fixed_event, call_id="call-fixture-2", seconds=0),
    ])
    usage_cases["fractional_seconds_truncate"] = norm(dict(fixed_event, seconds=3.9))
    usage_cases["string_seconds"] = norm(dict(fixed_event, seconds="120"))
    usage_cases["fractional_string_rejected"] = norm(dict(fixed_event, seconds="3.9"))
    usage_cases["negative_seconds"] = norm(dict(fixed_event, seconds=-1))
    usage_cases["over_7_days"] = norm(dict(fixed_event, seconds=86400 * 7 + 1))
    usage_cases["bad_kind"] = norm(dict(fixed_event, kind="bogus"))
    usage_cases["empty_body"] = norm(None)
    usage_cases["empty_list"] = norm([])
    usage_cases["batch_too_large"] = norm([dict(fixed_event) for _ in range(101)])
    usage_cases["mixed_tenants"] = norm([dict(fixed_event), dict(fixed_event, tenant_id=tenant_other)])
    usage_cases["call_id_too_long"] = norm(dict(fixed_event, call_id="c" * 129))
    usage_cases["conversation_id_too_long"] = norm(dict(fixed_event, conversation_id="c" * 161))
    usage_cases["bad_reported_at"] = norm(dict(fixed_event, reported_at="not-a-date"))
    usage_cases["non_object_item"] = norm([dict(fixed_event), "nope"])
    usage_cases["blank_call_id"] = norm(dict(fixed_event, call_id="   "))
    out["usage_payload"] = usage_cases

    # =====================================================================
    # usage — SQL escaping, idempotent insert, spool arithmetic
    # =====================================================================
    usage_helpers: dict[str, object] = {}
    usage_helpers["sql_escape_none"] = usage._sql_escape(None)
    usage_helpers["sql_escape_quote"] = usage._sql_escape("O'Hara")
    usage_helpers["is_db_unreachable_timeout"] = usage._is_db_unreachable(
        cp_db.DatabaseTimeoutError("statement timeout"))
    usage_helpers["is_db_unreachable_refused"] = usage._is_db_unreachable(
        RuntimeError("could not connect to server: Connection refused"))
    usage_helpers["is_db_unreachable_other"] = usage._is_db_unreachable(
        RuntimeError("syntax error at or near SELECT"))
    out["usage_helpers"] = usage_helpers

    insert_calls = Recorder(lambda sql, *a, **k: f"{tenant}|call-fixture-1|90")
    events = [
        {"tenant_id": tenant, "call_id": "call-fixture-1", "conversation_id": None,
         "seconds": 90, "kind": "call_seconds", "reported_at": "2037-01-01T00:00:00+00:00"},
        {"tenant_id": tenant, "call_id": "call-fixture-2", "conversation_id": None,
         "seconds": 30, "kind": "call_seconds", "reported_at": "2037-01-01T00:05:00+00:00"},
    ]
    with patched(usage, "_psql", insert_calls):
        inserted = usage._insert_events(events)
        empty_insert = usage._insert_events([])
    out["usage_insert"] = {
        "returned_rows": len(insert_calls.calls),
        "inserted_count": inserted,
        "empty_count": empty_insert,
        "sql": insert_calls.calls[0] if insert_calls.calls else None,
    }

    idempotent = Recorder(lambda sql, *a, **k: f"{tenant}|call-fixture-1|90")
    with patched(usage, "_psql", idempotent):
        out["usage_insert_idempotent"] = usage._insert_events(events)

    malformed = Recorder(lambda sql, *a, **k: "\n".join([
        "not-a-uuid|call-x|90",
        f"{tenant}|call-fixture-9|not-a-number",
        f"{tenant}|call-fixture-8|45",
    ]))
    with patched(usage, "_psql", malformed):
        out["usage_insert_malformed_rows"] = usage._insert_events(events[:1])

    with patched(usage, "SPOOL_PATH", spool):
        with patched(usage, "_psql", Recorder(lambda sql, *a, **k: f"{tenant}|call-fixture-1|90")):
            usage._append_spool(events)
            out["usage_spool_appended"] = spool.read_text(encoding="utf-8")
            out["usage_flush_ok"] = usage.flush_spool()
            out["usage_spool_exists_after"] = spool.exists()

        def refuse(sql, *a, **k):
            raise RuntimeError("could not connect to server")

        with patched(usage, "_psql", Recorder(refuse)):
            usage._append_spool(events)
            out["usage_flush_unreachable"] = usage.flush_spool()
            out["usage_spool_preserved"] = [line for line in
                                            spool.read_text(encoding="utf-8").splitlines() if line]

        def mixed(sql, *a, **k):
            if tenant in sql:
                return f"{tenant}|call-fixture-1|90"
            if tenant_other in sql:
                return f"{tenant_other}|call-fixture-2|30"
            return ""

        spool.unlink(missing_ok=True)
        usage._append_spool([events[0], dict(events[0], tenant_id=tenant_other, call_id="call-other")])
        with patched(usage, "_psql", Recorder(mixed)):
            out["usage_flush_mixed_ok"] = usage.flush_spool()
            out["usage_spool_exists_mixed"] = spool.exists()

        # One tenant lands, the next raises: the un-flushed group stays queued.
        def first_ok_then_down(sql, *a, **k):
            if tenant in sql:
                return f"{tenant}|call-fixture-1|90"
            raise RuntimeError("connection refused")

        spool.unlink(missing_ok=True)
        usage._append_spool([events[0], dict(events[0], tenant_id=tenant_other, call_id="call-other")])
        with patched(usage, "_psql", Recorder(first_ok_then_down)):
            out["usage_flush_partial"] = usage.flush_spool()
            out["usage_spool_partial_left"] = [line for line in
                                               spool.read_text(encoding="utf-8").splitlines() if line]
        spool.unlink(missing_ok=True)
        out["usage_flush_no_spool"] = usage.flush_spool()

    # =====================================================================
    # usage — ingest key and HTTP relay answers
    # =====================================================================
    usage_auth: dict[str, object] = {}
    usage_auth["hash"] = usage._hash_key("fixture-key")
    os.environ["EVENT_INGEST_TOKEN"] = token
    allowed = Recorder(lambda sql, *a, **k: tenant)
    with patched(usage, "_psql", allowed):
        usage_auth["allowed"] = _outcome(lambda: usage._verify_ingest_key(token, tenant))
        usage_auth["denied"] = _outcome(lambda: usage._verify_ingest_key("wrong-token", tenant))
        usage_auth["not_uuid"] = _outcome(lambda: usage._verify_ingest_key(token, "tenant-slug"))
    usage_auth["token_ok"] = usage._check_ingest_token(f"Bearer {token}")
    usage_auth["token_bad"] = usage._check_ingest_token("Bearer nope")
    usage_auth["token_missing"] = usage._check_ingest_token(None)
    usage_auth["refusal_open"] = usage.ingest_default_token_refusal()
    os.environ["SUPABASE_URL"] = "https://example.invalid"
    usage_auth["refusal_prod_default_token"] = usage.ingest_default_token_refusal()
    os.environ["ALLOW_OPEN_API"] = "1"
    usage_auth["refusal_allowed_open"] = usage.ingest_default_token_refusal()
    os.environ["EVENT_INGEST_TOKEN"] = token
    usage_auth["refusal_custom_token"] = usage.ingest_default_token_refusal()
    out["usage_auth"] = usage_auth

    def tenant_then_insert(sql, *a, **k):
        if sql.startswith("SELECT id::text FROM public.tenants"):
            return tenant
        if sql.startswith("INSERT INTO public.usage_events"):
            return f"{tenant}|call-fixture-1|90"
        return ""

    app = FastAPI()
    app.include_router(usage.router)
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}
    with patched(usage, "_psql", tenant_then_insert), \
            patched(usage, "SPOOL_PATH", spool):
        ok = client.post("/control/v1/usage", json=dict(fixed_event), headers=headers)
        bad_key = client.post("/control/v1/usage", json=dict(fixed_event),
                              headers={"Authorization": "Bearer wrong-token"})
        no_bearer = client.post("/control/v1/usage", json=dict(fixed_event))
        bad_payload = client.post("/control/v1/usage", json={"tenant_id": tenant},
                                  headers=headers)
        denied_ticket = client.post("/control/v1/tickets", json={})
        out["usage_http"] = {
            "ok": {"status": ok.status_code, "body": ok.json()},
            "bad_key": {"status": bad_key.status_code, "body": bad_key.json()},
            "no_bearer": {"status": no_bearer.status_code, "body": no_bearer.json()},
            "bad_payload": {"status": bad_payload.status_code, "body": bad_payload.json()},
            "ticket_denied": {"status": denied_ticket.status_code,
                              "body": denied_ticket.json()},
        }

        def db_down(sql, *a, **k):
            raise RuntimeError("could not connect to server")

        spool.unlink(missing_ok=True)
        with patched(usage, "_psql", db_down):
            queued = client.post("/control/v1/usage", json=dict(fixed_event), headers=headers)
        out["usage_http_db_down"] = {"status": queued.status_code, "body": queued.json(),
                                     "spooled": [line for line in
                                                 spool.read_text(encoding="utf-8").splitlines() if line]}
        spool.unlink(missing_ok=True)

    # =====================================================================
    # admin — permission checks, denied predicates, allowed list/export
    # =====================================================================
    admin_out: dict[str, object] = {}
    role_holder = {"role": "admin", "raise": None}
    psql_calls: list[str] = []

    def admin_psql(sql, *a, **k):
        psql_calls.append(sql)
        if role_holder["raise"] is not None:
            raise role_holder["raise"]
        if "FROM public.profiles" in sql:
            return f"{role_holder['role']}\n"
        if sql.startswith("SELECT COUNT(*) FROM public.tenants"):
            return "2\n"
        if "FROM public.tenants t" in sql:
            return "\n".join([
                f"{tenant}|Villa Budi|villa|active|59.9|2037-01-01 00:00:00",
                f"{tenant_other}|Resto Sari|restaurant|draft|-1.9|2037-01-02 00:00:00",
            ])
        if "FROM public.tenants WHERE id=" in sql:
            return (f"{tenant}|Villa Budi|villa|active|{{\"x\": 1}}|2037-01-01 00:00:00")
        if "FROM public.usage_events WHERE tenant_id=" in sql:
            return "900\n" if "30 days" in sql else "59.9\n"
        if "FROM public.containers WHERE tenant_id=" in sql:
            return (f"cid-1|{tenant}|villa-budi|8080|active|"
                    "2037-01-01 00:00:00|2037-01-01 00:00:00")
        return ""

    with patched(admin, "_psql", admin_psql):
        role_holder["role"] = "admin"
        admin_out["query_role_admin"] = _outcome(lambda: admin._query_role("admin-1"))
        role_holder["role"] = "user"
        admin_out["query_role_user"] = _outcome(lambda: admin._query_role("admin-1"))
        admin_out["query_role_sql"] = psql_calls[-1]
        role_holder["role"] = "admin"
        role_holder["raise"] = RuntimeError("db down")
        admin_out["query_role_db_down"] = _outcome(lambda: admin._query_role("admin-1"))
        role_holder["raise"] = None

        def set_verify(fake):
            auth.verify_jwt = fake

        saved_verify = auth.verify_jwt
        try:
            admin_out["require_missing"] = _outcome(
                lambda: _awaited(admin.require_admin, authorization=None))
            admin_out["require_empty"] = _outcome(
                lambda: _awaited(admin.require_admin, authorization="Bearer "))

            def denied_perm(token_value):
                raise PermissionError("tenant mismatch")

            set_verify(denied_perm)
            admin_out["require_permission_error"] = _outcome(
                lambda: _awaited(admin.require_admin, authorization="Bearer tok"))

            def verify_http(token_value):
                from fastapi import HTTPException

                raise HTTPException(status_code=401, detail="expired")

            set_verify(verify_http)
            admin_out["require_http_error"] = _outcome(
                lambda: _awaited(admin.require_admin, authorization="Bearer tok"))

            def verify_bad(token_value):
                raise ValueError("bad signature")

            set_verify(verify_bad)
            admin_out["require_bad_signature"] = _outcome(
                lambda: _awaited(admin.require_admin, authorization="Bearer tok"))

            set_verify(lambda token_value: {})
            admin_out["require_missing_sub"] = _outcome(
                lambda: _awaited(admin.require_admin, authorization="Bearer tok"))

            set_verify(lambda token_value: {"sub": "admin-1"})
            role_holder["role"] = "admin"
            allowed_call = _outcome(
                lambda: _awaited(admin.require_admin, authorization="Bearer tok"))
            admin_out["require_admin_allowed"] = allowed_call

            role_holder["role"] = "user"
            admin_out["require_admin_denied"] = _outcome(
                lambda: _awaited(admin.require_admin, authorization="Bearer tok"))
            role_holder["role"] = "admin"
            role_holder["raise"] = RuntimeError("db down")
            admin_out["require_admin_db_down"] = _outcome(
                lambda: _awaited(admin.require_admin, authorization="Bearer tok"))
            role_holder["raise"] = None
        finally:
            auth.verify_jwt = saved_verify

        # Denied tenant-list predicates (422) and the SQL escaping that is allowed.
        admin_out["clause_ok"] = _outcome(
            lambda: admin._tenant_list_clause("Bu%i_", "active", "villa", "name", "asc"))
        admin_out["clause_bad_sort"] = _outcome(
            lambda: admin._tenant_list_clause(None, None, None, "password", "desc"))
        admin_out["clause_bad_status"] = _outcome(
            lambda: admin._tenant_list_clause(None, "bogus", None, "created_at", "desc"))
        admin_out["clause_bad_vertical"] = _outcome(
            lambda: admin._tenant_list_clause(None, None, "bogus", "created_at", "desc"))
        admin_out["clause_bad_order"] = _outcome(
            lambda: admin._tenant_list_clause(None, None, None, "created_at", "sideways"))
        admin_out["clause_long_q"] = _outcome(
            lambda: admin._tenant_list_clause("q" * 201, None, None, "created_at", "desc"))
        admin_out["select_sql"] = admin._tenant_select_sql(" WHERE t.status = 'active'",
                                                          "t.name ASC, t.id ASC", 2, 4)
        admin_out["count_sql"] = admin._tenant_count_sql("")

        admin_out["parse_rows"] = admin._parse_tenant_list_rows("\n".join([
            f"{tenant}|Villa Budi|villa|active|59.9|2037-01-01 00:00:00",
            f"{tenant_other}|Resto Sari|restaurant|draft|-1.9|2037-01-02 00:00:00",
            "broken|row",
        ]))
        admin_out["parse_count"] = [admin._parse_count("12\n"), admin._parse_count("-3\n"),
                                    admin._parse_count("nope\n")]
        admin_out["demo_days"] = [admin._demo_days(30), admin._demo_days(7),
                                  admin._demo_days("30"), admin._demo_days(None)]
        admin_out["csv_safe"] = [admin._csv_safe("=1+1"), admin._csv_safe("+x"),
                                 admin._csv_safe("-1"), admin._csv_safe("@name"),
                                 admin._csv_safe("\tx"), admin._csv_safe(None),
                                 admin._csv_safe("plain")]

        admin_out["tenants_allowed"] = _outcome(
            lambda: _awaited(admin.admin_tenants, limit=2, offset=0, q=None, status=None,
                             vertical=None, sort="created_at", order="desc"))
        export = _awaited(admin.admin_tenants_export, q=None, status=None, vertical=None,
                          sort="created_at", order="desc", ids=None, limit=5000)
        admin_out["tenants_export"] = {
            "status": export.status_code,
            "content_type": export.media_type,
            "body": export.body.decode("utf-8"),
            "headers": {k: _EXPORT_NAME.sub(b"<export>.csv", v.encode()).decode()
                        for k, v in export.headers.items()},
        }

        admin_out["fetch_tenant"] = _outcome(lambda: admin._fetch_tenant(tenant))
        admin_out["fetch_usage"] = _outcome(lambda: admin._fetch_usage(tenant))
        admin_out["fetch_containers"] = _outcome(lambda: admin._fetch_containers(tenant))
        admin_out["fetch_tenant_missing"] = _outcome(lambda: admin._fetch_tenant("none"))

        flag_sql: list[str] = []

        def flag_psql(sql, *a, **k):
            flag_sql.append(sql)
            if "to_regclass" in sql:
                return "true"
            if sql.startswith("INSERT INTO public.tenant_admin_flags"):
                return ""
            return json.dumps({"disabled": True, "reason": "O'Brien"})

        with patched(admin, "_psql", flag_psql):
            body = admin.AiInboxFlag(disabled=True, reason="O'Brien")
            admin_out["ai_inbox_set"] = _outcome(
                lambda: _awaited(admin.admin_ai_inbox_set, tenant, body))
            admin_out["ai_inbox_sql"] = flag_sql[1] if len(flag_sql) > 1 else None
            admin_out["ai_inbox_bad_id"] = _outcome(
                lambda: _awaited(admin.admin_ai_inbox_get, "tenant-slug"))
    out["admin"] = admin_out

    # =====================================================================
    # booking — profiles, slot validation, availability decisions
    # =====================================================================
    booking_out: dict[str, object] = {}
    restaurant = booking.load_profile("restaurant")
    villa = booking.load_profile("villa")
    booking_out["profiles"] = {
        "restaurant": {"vertical": restaurant["vertical"],
                       "resource_noun": restaurant["resource_noun"],
                       "slots": sorted(restaurant["slots"]),
                       "mode": restaurant["availability"]["mode"]},
        "villa": {"vertical": villa["vertical"],
                  "resource_noun": villa["resource_noun"],
                  "slots": sorted(villa["slots"]),
                  "mode": villa["availability"]["mode"],
                  "caveat": villa["availability"]["caveat"]},
        "unknown": _outcome(lambda: booking.load_profile("galaxy")),
    }
    booking_out["vertical_pin"] = {
        "none": booking.pinned_vertical(),
        "args_fallback": booking.active_vertical({"vertical": "restaurant"}),
        "unknown_falls_back": booking.active_vertical({"vertical": "galaxy"}),
    }
    token_v = booking.vertical_var.set("restaurant")
    try:
        booking_out["vertical_pin"]["pinned"] = booking.pinned_vertical()
        booking_out["vertical_pin"]["pinned_wins"] = booking.active_vertical({"vertical": "villa"})
    finally:
        booking.vertical_var.reset(token_v)
    booking_out["calendar_cfg_env_absent"] = booking.tenant_calendar_cfg()
    os.environ["TENANT_CALENDAR_ID"] = "tenant@cal"
    os.environ["TENANT_CALENDAR_TZ"] = "+08:00"
    booking_out["calendar_cfg_env"] = booking.tenant_calendar_cfg()
    _clear_env()
    os.environ["VOICE_AGENT_DB"] = str(db_path)
    os.environ["ALLOW_OPEN_API"] = "1"

    canonical_state = {"nama": "Rina", "tanggal": "2037-11-05", "pax": 2,
                       "room_pref": "Deluxe Villa"}
    booking_out["slot_errors_villa_canonical"] = {
        "before": canonical_state["room_pref"],
        "result": booking.slot_errors(villa, canonical_state),
        "after": canonical_state["room_pref"],
    }
    booking_out["slot_errors_missing"] = booking.slot_errors(restaurant, {"nama": "Budi"})
    booking_out["slot_errors_invalid"] = booking.slot_errors(
        restaurant, {"nama": "Budi", "tanggal": "2037-11-05", "jam": "19.00", "pax": 99,
                     "area": "rooftop"})
    booking_out["canonical_option"] = [
        booking._canonical_option("Deluxe Villa", ["Deluxe", "Private Pool Villa"]),
        booking._canonical_option("private pool", ["Deluxe", "Private Pool Villa"]),
        booking._canonical_option("rooftop", ["Deluxe", "Private Pool Villa"]),
        booking._canonical_option(None, ["Deluxe"]),
    ]
    booking_out["missing_required"] = booking.missing_required_slots(villa, {})

    def schedule(rows_by_call):
        def fake(resource_type, date, slot_label=None):
            return list(rows_by_call.get((resource_type, slot_label), rows_by_call.get(resource_type, [])))
        return fake

    saved_schedule = storage.find_schedule
    try:
        # restaurant: available, alternatives for a full slot, fully full, blocked,
        # no schedule and closed hours.
        storage.find_schedule = schedule({"restaurant": [
            {"slot_label": "19:00", "capacity": 20, "blackout": 0}]})
        restaurant_out: dict[str, object] = {}
        restaurant_out["available"] = booking.check_availability(
            {"tanggal": "2037-11-05", "jam": "19.00", "pax": 4}, restaurant)

        storage.find_schedule = schedule({"restaurant": [
            {"slot_label": "19:00", "capacity": 2, "blackout": 0},
            {"slot_label": "20:00", "capacity": 20, "blackout": 0}]})
        restaurant_out["full_with_alternative"] = booking.check_availability(
            {"tanggal": "2037-11-06", "jam": "19.00", "pax": 4}, restaurant)

        storage.find_schedule = schedule({"restaurant": [
            {"slot_label": "19:00", "capacity": 2, "blackout": 0}]})
        restaurant_out["full_no_alternative"] = booking.check_availability(
            {"tanggal": "2037-11-07", "jam": "19.00", "pax": 4}, restaurant)

        storage.find_schedule = schedule({"restaurant": [
            {"slot_label": "19:00", "capacity": 20, "blackout": 1}]})
        restaurant_out["blocked"] = booking.check_availability(
            {"tanggal": "2037-11-08", "jam": "19.00", "pax": 2}, restaurant)

        storage.find_schedule = schedule({})
        restaurant_out["no_schedule"] = booking.check_availability(
            {"tanggal": "2037-11-09", "jam": "19.00", "pax": 2}, restaurant)
        restaurant_out["closed_hours"] = booking.check_availability({"jam": "23.00"}, restaurant)
        restaurant_out["unreadable_time"] = booking.check_availability(
            {"jam": "nanti malam"}, restaurant)
        restaurant_out["bad_pax"] = booking.check_availability({"pax": "many"}, restaurant)
        restaurant_out["unknown_mode"] = booking.check_availability(
            {"pax": 2}, {"vertical": "x", "availability": {"mode": "?"}})
        restaurant_out["no_calendar"] = booking.check_availability(
            {"pax": 2}, {"vertical": "retail", "availability": {"mode": "none"}})
        booking_out["availability_restaurant"] = restaurant_out

        # villa pax filter: blackout, available options, impossible pax, closed sheet.
        storage.find_schedule = schedule({"villa": [
            {"slot_label": None, "capacity": 0, "blackout": 1}]})
        booking_out["availability_villa_blocked"] = booking.check_availability(
            {"tanggal": "2037-11-05", "pax": 2}, villa)

        storage.find_schedule = schedule({"villa": []})
        saved_yaml = knowledge.load_yaml
        knowledge.load_yaml = lambda: {"offerings": [
            {"name": "Deluxe", "pax": 2}, {"name": "Private Pool Villa", "pax": 4}]}
        try:
            booking_out["availability_villa"] = {
                "available": booking.check_availability({"tanggal": "2037-11-05", "pax": 2}, villa),
                "too_many": booking.check_availability({"tanggal": "2037-11-05", "pax": 12}, villa),
                "no_date": booking.check_availability({"pax": 0}, villa),
                "no_pax": booking.check_availability({"tanggal": "2037-11-05"}, villa),
            }
        finally:
            knowledge.load_yaml = saved_yaml

        # gcal freebusy, through the monkeypatch seam on the module path.
        gcal_profile = {"vertical": "properti",
                        "availability": {"mode": "gcal_freebusy", "tz_offset": "+07:00"}}

        class BusyClient:
            def __init__(self, busy):
                self.busy = busy

            def freebusy(self, *, time_min, time_max):
                return self.busy

        saved_client = booking._gcal_client
        try:
            booking._gcal_client = lambda profile: BusyClient([])
            booking_out["availability_gcal_available"] = booking.check_availability(
                {"tanggal": "2037-11-05", "jam": "14.00"}, gcal_profile)
            booking._gcal_client = lambda profile: BusyClient([{"start": "x"}])
            booking_out["availability_gcal_busy"] = booking.check_availability(
                {"tanggal": "2037-11-05", "jam": "14.00"}, gcal_profile)
            booking_out["availability_gcal_unreadable"] = booking.check_availability(
                {"jam": "nanti"}, gcal_profile)

            def missing_credentials(profile):
                raise RuntimeError("gcal credentials missing")

            booking._gcal_client = missing_credentials
            booking_out["availability_gcal_missing_credentials"] = booking.check_availability(
                {"tanggal": "2037-11-05", "jam": "14.00"}, gcal_profile)

            def unavailable(profile):
                raise RuntimeError("boom")

            booking._gcal_client = unavailable
            booking_out["availability_gcal_unavailable"] = booking.check_availability(
                {"tanggal": "2037-11-05", "jam": "14.00"}, gcal_profile)
        finally:
            booking._gcal_client = saved_client
    finally:
        storage.find_schedule = saved_schedule

    # =====================================================================
    # booking — confirm gate and the write round trip
    # =====================================================================
    gate: dict[str, object] = {}
    full = {"nama": "Budi", "tanggal": "2037-11-05", "pax": 4, "vertical": "restaurant"}
    gate["missing_confirmation"] = booking.create_booking(dict(full, jam="19.00"), restaurant)
    gate["missing_slot"] = booking.create_booking(dict(full, confirmed=True), restaurant)
    gate["invalid_pax"] = booking.create_booking(
        dict(full, jam="19.00", pax=99, confirmed=True), restaurant)
    call_token = call_id_var.set("call-fixture-booking")
    try:
        created = booking.create_booking(
            dict(full, jam="19.00", area="outdoor", confirmed=True), restaurant)
        gate["created"] = created
        gate["found"] = booking.find_bookings({"nama": "Budi", "vertical": "restaurant"},
                                              restaurant)
        gate["found_other_vertical"] = booking.find_bookings({"nama": "Budi"}, villa)
        gate["updated"] = booking.update_booking({"id": created["id"], "pax": 6}, restaurant)
        gate["updated_missing_id"] = booking.update_booking({"pax": 6}, restaurant)
        gate["updated_unknown_id"] = booking.update_booking({"id": 999999, "pax": 2}, restaurant)
        gate["escalate"] = booking.escalate({"reason": "minta staf"}, restaurant)
    finally:
        call_id_var.reset(call_token)

    connection = sqlite3.connect(db_path)
    try:
        gate["booking_rows"] = int(connection.execute(
            "SELECT COUNT(*) FROM bookings").fetchone()[0])
    finally:
        connection.close()
    out["booking"] = booking_out
    out["booking_gate"] = gate

    # =====================================================================
    # policy metadata — candidate, retention clocks and purge decisions
    # =====================================================================
    policy_out: dict[str, object] = {}
    policy_out["current"] = policy.current_policy()
    policy_out["demo_candidate"] = policy.demo_text_candidate()
    policy_out["validate"] = {
        "not_a_dict": policy.validate_policy("nope"),
        "wrong_version": policy.validate_policy(dict(policy.current_policy(), terms_version="v0")),
        "candidate": policy.validate_policy(dict(policy.current_policy())),
        "active_without_effective": policy.validate_policy(
            dict(policy.current_policy(), status="active")),
        "active_with_bad_effective": policy.validate_policy(
            dict(policy.current_policy(), status="active", effective_at="soon")),
        "active_with_effective": policy.validate_policy(
            dict(policy.current_policy(), status="active",
                 effective_at="2037-01-01T00:00:00+00:00")),
        "extra_keys_dropped": policy.validate_policy(
            dict(policy.current_policy(), injected="x")),
    }

    base = datetime(2037, 1, 1, tzinfo=timezone.utc)
    requested = "2037-01-01T00:00:00+00:00"
    windows = {}
    for label, now in (
        ("within", datetime(2037, 1, 15, tzinfo=timezone.utc)),
        ("on_due", datetime(2037, 1, 31, tzinfo=timezone.utc)),
        ("overdue", datetime(2037, 2, 15, tzinfo=timezone.utc)),
        ("before_request", datetime(2036, 12, 31, tzinfo=timezone.utc)),
    ):
        windows[label] = policy.request_window(requested_iso=requested, now=now)
    windows["invalid"] = policy.request_window(requested_iso="not-a-date", now=base)
    windows["none"] = policy.request_window(requested_iso=None, now=base)
    policy_out["request_window"] = windows
    policy_out["due"] = {
        "verified": policy.verified_delete_due(requested, now=base),
        "verified_invalid": policy.verified_delete_due("soon", now=base),
        "snapshot": policy.snapshot_retention_due(requested, now=base),
        "technical_log": policy.technical_log_due(requested, now=base),
    }
    policy_out["ledger_expiry"] = {
        "36_days": policy.ledger_expiry_eligible("2036-12-01T00:00:00+00:00",
                                                 now=datetime(2037, 1, 6, tzinfo=timezone.utc)),
        "37_days": policy.ledger_expiry_eligible("2036-12-01T00:00:00+00:00",
                                                 now=datetime(2037, 1, 7, tzinfo=timezone.utc)),
        "invalid": policy.ledger_expiry_eligible("nope", now=base),
        "none": policy.ledger_expiry_eligible(None, now=base),
    }
    first = "2036-12-01T00:00:00+00:00"
    latest = "2036-12-02T00:00:00+00:00"
    later = datetime(2037, 1, 10, tzinfo=timezone.utc)
    policy_out["purge_decision"] = {
        "unknown_dependency": policy.ledger_purge_decision(
            first_entry_iso=first, latest_entry_iso=latest, backup_dependency=None, now=later),
        "coverage_unknown": policy.ledger_purge_decision(
            first_entry_iso=first, latest_entry_iso=latest, backup_dependency=False,
            coverage_known=False, now=later),
        "latest_unknown": policy.ledger_purge_decision(
            first_entry_iso=first, latest_entry_iso="soon", backup_dependency=False, now=later),
        "min_not_reached": policy.ledger_purge_decision(
            first_entry_iso=later.isoformat(), latest_entry_iso=later.isoformat(),
            backup_dependency=False, now=later),
        "recent_tombstone": policy.ledger_purge_decision(
            first_entry_iso=first, latest_entry_iso="2037-01-05T00:00:00+00:00",
            backup_dependency=False, now=later),
        "backup_dependency": policy.ledger_purge_decision(
            first_entry_iso=first, latest_entry_iso=latest, backup_dependency=True, now=later),
        "purge": policy.ledger_purge_decision(
            first_entry_iso=first, latest_entry_iso=latest, backup_dependency=False, now=later),
    }

    requests_out: dict[str, object] = {}
    requests_out["created"] = _outcome(lambda: policy.register_verified_request(
        tenant=tenant, verified_by="ops-1", receipt="receipt-abcdef", db=str(request_db), now=base))
    requests_out["duplicate"] = _outcome(lambda: policy.register_verified_request(
        tenant=tenant, verified_by="ops-2", receipt="receipt-zzzzzz",
        db=str(request_db), now=base + timedelta(days=3)))
    requests_out["bad_tenant"] = _outcome(lambda: policy.register_verified_request(
        tenant="default", verified_by="ops-1", receipt="receipt-abcdef", db=str(request_db)))
    requests_out["missing_verifier"] = _outcome(lambda: policy.register_verified_request(
        tenant=tenant, verified_by="  ", receipt="receipt-abcdef", db=str(request_db)))
    requests_out["bad_db_suffix"] = _outcome(lambda: policy.register_verified_request(
        tenant=tenant, verified_by="ops-1", receipt="receipt-abcdef",
        db=str(tmp / "requests.txt"), now=base))
    requests_out["read"] = _outcome(
        lambda: policy.get_verified_request(tenant=tenant, db=str(request_db)))
    requests_out["read_unknown_tenant"] = _outcome(
        lambda: policy.get_verified_request(tenant=tenant_other, db=str(request_db)))
    requests_out["read_missing_db"] = _outcome(
        lambda: policy.get_verified_request(tenant=tenant, db=str(tmp / "absent.db")))
    requests_out["read_bad_tenant"] = _outcome(
        lambda: policy.get_verified_request(tenant="default", db=str(request_db)))

    requests_out["purge_active"] = policy.tenant_purge_eligible(
        tenant=tenant, active=True, db=str(request_db), now=base)
    requests_out["purge_no_request"] = policy.tenant_purge_eligible(
        tenant=tenant_other, active=False, db=str(request_db), now=base)
    requests_out["purge_within"] = policy.tenant_purge_eligible(
        tenant=tenant, active=False, db=str(request_db),
        now=datetime(2037, 1, 10, tzinfo=timezone.utc))
    requests_out["purge_overdue"] = policy.tenant_purge_eligible(
        tenant=tenant, active=False, db=str(request_db),
        now=datetime(2037, 2, 15, tzinfo=timezone.utc))
    policy.register_verified_request(
        tenant=tenant_other, verified_by="ops-1", receipt="receipt-future",
        db=str(request_db), now=datetime(2037, 3, 1, tzinfo=timezone.utc))
    requests_out["purge_future_request"] = policy.tenant_purge_eligible(
        tenant=tenant_other, active=False, db=str(request_db),
        now=datetime(2037, 2, 1, tzinfo=timezone.utc))
    policy_out["requests"] = requests_out

    state_out: dict[str, object] = {}
    state_out["activated"] = _outcome(lambda: policy.activate_policy_state(
        confirmed=True, approved_by="ops-1", gate_receipt="gate-receipt-1234567890",
        state_file=str(state_one), now=base))
    state_out["effective_now"] = _outcome(
        lambda: policy.effective_policy(state_file=str(state_one), now=base))
    state_out["effective_before"] = _outcome(
        lambda: policy.effective_policy(state_file=str(state_one),
                                        now=base - timedelta(seconds=1)))
    tampered = json.loads(state_one.read_text(encoding="utf-8"))
    tampered["approved_by"] = "someone-else"
    state_one.write_text(json.dumps(tampered), encoding="utf-8")
    state_out["effective_tampered"] = _outcome(
        lambda: policy.effective_policy(state_file=str(state_one), now=base))
    state_out["effective_missing"] = _outcome(
        lambda: policy.effective_policy(state_file=str(tmp / "none.json"), now=base))

    state_out["scheduled"] = _outcome(lambda: policy.activate_policy_state(
        confirmed=True, approved_by="ops-1", gate_receipt="gate-receipt-1234567890",
        effective_at=(base + timedelta(days=1)).isoformat(), state_file=str(state_two),
        now=base))
    state_out["scheduled_before"] = _outcome(
        lambda: policy.effective_policy(state_file=str(state_two), now=base))
    state_out["scheduled_after"] = _outcome(
        lambda: policy.effective_policy(state_file=str(state_two),
                                        now=base + timedelta(days=2)))
    state_out["receipt_short"] = policy._valid_receipt("short")
    state_out["receipt_ok"] = policy._valid_receipt("12345678")
    state_out["activate_unconfirmed"] = _outcome(lambda: policy.activate_policy(
        confirmed=False, approved_by="ops-1", now=base))
    state_out["activate_unapproved"] = _outcome(lambda: policy.activate_policy(
        confirmed=True, approved_by="  ", now=base))
    state_out["activate_ok"] = _outcome(lambda: policy.activate_policy(
        confirmed=True, approved_by="ops-1", now=base))
    state_out["activate_explicit"] = _outcome(lambda: policy.activate_policy(
        confirmed=True, approved_by="ops-1",
        effective_at="2037-02-01T00:00:00+00:00", now=base))
    state_out["activate_bad_effective"] = _outcome(lambda: policy.activate_policy(
        confirmed=True, approved_by="ops-1", effective_at="soon", now=base))
    policy_out["state"] = state_out
    out["policy"] = policy_out

    normalised = _normalise(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(normalised, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
