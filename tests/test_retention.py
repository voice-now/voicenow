"""DATA-03 — src.retention: preview/apply pada fixture sintetis saja.

Tidak ada data pelanggan; semua file/baris dibuat di tmp_path. Canary
memastikan plan/jurnal/stdout tidak memuat isi data.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path

import pytest

from src import retention as rt
from src import storage

CANARY = "CANARY-isi-percakapan-Budi-0812"
TENANT_A = "11111111-1111-4111-8111-111111111111"
TENANT_B = "22222222-2222-4222-8222-222222222222"
OLD = time.time() - 3 * 86400


def _snapshot(*roots: Path) -> dict:
    out = {}
    for root in roots:
        for p in sorted(root.rglob("*")):
            if p.is_file() and not p.is_symlink():
                st = p.stat()
                out[str(p)] = (hashlib.sha256(p.read_bytes()).hexdigest(), st.st_mtime_ns)
    return out


def _old(p: Path, t: float = OLD) -> Path:
    os.utime(p, (t, t))
    return p


@pytest.fixture()
def rec(tmp_path, monkeypatch):
    monkeypatch.setenv("TENANT_ID", TENANT_A)  # container tenant A
    r = tmp_path / "app" / "recordings"
    r.mkdir(parents=True)
    for name, body in {
        "call_1_far.wav": b"RIFF" + CANARY.encode(),
        "call_1_near.wav": b"RIFF" + CANARY.encode(),
        "call_1_turns.jsonl": (json.dumps({"turn_id": "t1", "user_text": CANARY, "t_e2e": 0.4}) + "\n").encode(),
        "call_2_turns.jsonl": (json.dumps({"turn_id": "t1", "t_e2e": 0.4, "latency_audio_first_ms": 400}) + "\n").encode(),
        "call_3_turns.jsonl": b"{not json " + CANARY.encode(),
        "greet_default.wav": b"RIFF-greeting-sintetis",       # bukan pola call_*_{far,near}
        "notes.txt": CANARY.encode(),
    }.items():
        (r / name).write_bytes(body)
        _old(r / name)
    (r / "s2s_conv_utt").mkdir()
    (r / "s2s_conv_utt" / "abc_far.wav").write_bytes(b"sintetis-harness")
    _old(r / "s2s_conv_utt" / "abc_far.wav")
    (r / "call_9_far.wav").write_bytes(b"RIFF-aktif")  # baru ditulis → guard
    outside = tmp_path / "outside_far.wav"
    outside.write_bytes(b"jangan-dihapus")
    _old(outside)
    (r / "call_5_far.wav").symlink_to(outside)
    return r


def _plan(rec: Path, category: str, **kw) -> dict:
    return rt.preview(category, TENANT_A, root=str(rec), **kw)


# ---------------------------------------------------------------------------
# file categories
# ---------------------------------------------------------------------------

def test_preview_is_dry_run_and_contentless(rec, tmp_path):
    before = _snapshot(tmp_path)
    p_audio = _plan(rec, "call-audio")
    p_tx = _plan(rec, "call-transcript")
    assert _snapshot(tmp_path) == before, "preview mengubah file"
    assert [t["id"] for t in p_audio["targets"]] == ["call_1_far.wav", "call_1_near.wav"]
    reasons = {s["id"]: s["reason"] for s in p_audio["skipped"]}
    assert reasons == {"call_5_far.wav": "symlink", "call_9_far.wav": "active_or_recent"}
    assert [t["id"] for t in p_tx["targets"]] == ["call_1_turns.jsonl"]
    assert {s["id"]: s["reason"] for s in p_tx["skipped"]} == {
        "call_2_turns.jsonl": "metrics_only", "call_3_turns.jsonl": "unparseable"}
    assert CANARY not in json.dumps(p_audio) + json.dumps(p_tx)


def test_apply_deletes_only_category_and_respects_guard(rec, tmp_path):
    outside = tmp_path / "outside_far.wav"
    res = rt.apply(_plan(rec, "call-audio"), "call-audio", TENANT_A, journal=str(tmp_path / "j.jsonl"))
    assert res["deleted"] == ["call_1_far.wav", "call_1_near.wav"] and not res["errors"]
    left = sorted(p.name for p in rec.iterdir())
    assert "call_9_far.wav" in left and "call_5_far.wav" in left  # aktif + symlink
    assert outside.read_bytes() == b"jangan-dihapus"               # target symlink utuh
    assert (rec / "greet_default.wav").exists() and (rec / "s2s_conv_utt" / "abc_far.wav").exists()
    assert (rec / "call_1_turns.jsonl").exists()                   # kategori lain tak disentuh
    res2 = rt.apply(_plan(rec, "call-transcript"), "call-transcript", TENANT_A, journal=str(tmp_path / "j.jsonl"))
    assert res2["deleted"] == ["call_1_turns.jsonl"]
    assert (rec / "call_2_turns.jsonl").exists() and (rec / "call_3_turns.jsonl").exists()
    jr = (tmp_path / "j.jsonl").read_text(encoding="utf-8")
    assert CANARY not in jr and '"logical_delete": true' in jr


def test_guard_boundary(rec):
    now = time.time()
    _old(rec / "call_1_far.wav", now - 900 - 5)   # tepat lewat guard → eligible
    _old(rec / "call_1_near.wav", now - 900 + 30)  # masih dalam guard → skip
    plan = rt.preview("call-audio", TENANT_A, root=str(rec), now=now)
    assert [t["id"] for t in plan["targets"]] == ["call_1_far.wav"]
    assert {s["id"]: s["reason"] for s in plan["skipped"]}["call_1_near.wav"] == "active_or_recent"
    assert rt.preview("call-audio", TENANT_A, root=str(rec), guard_s=1, now=now)["guard_s"] == rt.MIN_GUARD_S


def test_tenant_root_and_traversal_guards(rec, tmp_path, monkeypatch):
    with pytest.raises(rt.RetentionError, match="identitas proses"):
        rt.preview("call-audio", TENANT_B, root=str(rec))         # tenant lain di container A
    plan = _plan(rec, "call-audio")
    with pytest.raises(rt.RetentionError, match="argumen"):
        rt.apply(plan, "call-audio", TENANT_B)
    monkeypatch.setenv("TENANT_ID", TENANT_B)                   # plan A dibawa ke container B
    with pytest.raises(rt.RetentionError, match="identitas proses"):
        rt.apply(plan, "call-audio", TENANT_A)
    monkeypatch.setenv("TENANT_ID", TENANT_A)
    data = tmp_path / "app" / "data"
    data.mkdir()
    with pytest.raises(rt.RetentionError, match="recordings"):
        rt.preview("call-audio", TENANT_A, root=str(data))       # bukan root recordings
    with pytest.raises(rt.RetentionError, match="recordings"):
        rt.preview("call-audio", TENANT_A, root=str(rec / ".." / ".." / ".."))
    link = tmp_path / "x" / "recordings"
    link.parent.mkdir()
    link.symlink_to(rec)
    with pytest.raises(rt.RetentionError, match="symlink"):
        rt.preview("call-audio", TENANT_A, root=str(link))
    # target berisi traversal di plan yang dipalsukan → plan_id rusak
    plan["targets"].append({"id": "../../outside_far.wav", "fp": [0, 0, 0]})
    with pytest.raises(rt.RetentionError, match="plan_id"):
        rt.apply(plan, "call-audio", TENANT_A)
    # bahkan bila plan_id dihitung ulang, nama non-pola tidak lolos validasi ulang
    plan["plan_id"] = rt._plan_id(plan)
    with pytest.raises(rt.RetentionError, match="nama target"):
        rt.apply(plan, "call-audio", TENANT_A, journal=str(tmp_path / "j.jsonl"))
    assert (tmp_path / "outside_far.wav").exists()


def test_changed_plan_policy_and_host_abort_or_skip(rec, monkeypatch):
    plan = _plan(rec, "call-audio")
    (rec / "call_1_far.wav").write_bytes(b"RIFF-berubah-setelah-preview-lebih-panjang")
    _old(rec / "call_1_far.wav")
    res = rt.apply(plan, "call-audio", TENANT_A, journal=str(rec.parent / "j.jsonl"))
    assert {"id": "call_1_far.wav", "reason": "changed_since_plan"} in res["skipped"]
    assert (rec / "call_1_far.wav").exists() and res["deleted"] == ["call_1_near.wav"]
    plan2 = _plan(rec, "call-audio")
    monkeypatch.setattr(rt, "POLICY_VERSION", "DATA-PRIV-next")
    with pytest.raises(rt.RetentionError, match="policy_version"):
        rt.apply(plan2, "call-audio", TENANT_A)
    monkeypatch.setattr(rt, "POLICY_VERSION", plan2["policy_version"])
    monkeypatch.setattr(rt.socket, "gethostname", lambda: "host-lain")
    with pytest.raises(rt.RetentionError, match="host lain"):
        rt.apply(plan2, "call-audio", TENANT_A)


def test_retry_idempotent_and_new_files_untouched(rec):
    plan = _plan(rec, "call-audio")
    assert len(rt.apply(plan, "call-audio", TENANT_A, journal=str(rec.parent / "j.jsonl"))["deleted"]) == 2
    (rec / "call_7_far.wav").write_bytes(b"baru-setelah-plan")
    _old(rec / "call_7_far.wav")
    res = rt.apply(plan, "call-audio", TENANT_A, journal=str(rec.parent / "j.jsonl"))  # retry plan yang sama
    assert res["deleted"] == [] and sorted(res["already_absent"]) == ["call_1_far.wav", "call_1_near.wav"]
    assert (rec / "call_7_far.wav").exists(), "file di luar plan tidak boleh ikut terhapus"


def test_partial_failure_recorded_then_retry(rec, monkeypatch):
    plan = _plan(rec, "call-audio")
    real = os.unlink

    def flaky(p, *a, **k):
        if str(p).endswith("call_1_far.wav"):
            raise PermissionError("simulasi")
        return real(p, *a, **k)

    monkeypatch.setattr(rt.os, "unlink", flaky)
    res = rt.apply(plan, "call-audio", TENANT_A, journal=str(rec.parent / "j.jsonl"))
    assert res["errors"] == [{"id": "call_1_far.wav", "error": "PermissionError"}]
    assert res["deleted"] == ["call_1_near.wav"]
    monkeypatch.setattr(rt.os, "unlink", real)
    res2 = rt.apply(_plan(rec, "call-audio"), "call-audio", TENANT_A, journal=str(rec.parent / "j.jsonl"))
    assert res2["deleted"] == ["call_1_far.wav"] and not res2["errors"]


def test_batch_and_time_limits(rec):
    plan = _plan(rec, "call-audio", max_items=1)
    assert len(plan["targets"]) == 1 and plan["summary"]["skipped_by_reason"]["batch_limit"] == 1
    res = rt.apply(_plan(rec, "call-audio"), "call-audio", TENANT_A, max_items=1, journal=str(rec.parent / "j.jsonl"))
    assert len(res["deleted"]) == 1 and res["remaining"] == 1
    res = rt.apply(_plan(rec, "call-audio"), "call-audio", TENANT_A, max_seconds=-1, journal=str(rec.parent / "j.jsonl"))
    assert res["deleted"] == [] and res["remaining"] == 1


def test_cli_preview_default_and_exit_codes(rec, tmp_path, capsys):
    out = tmp_path / "plan.json"
    assert rt.main(["preview", "--tenant", TENANT_A, "--category", "call-audio", "--root", str(rec),
                    "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert '"eligible": 2' in printed and CANARY not in printed and (rec / "call_1_far.wav").exists()
    assert rt.main(["apply", "--tenant", TENANT_B, "--category", "call-audio", "--plan", str(out),
                    "--journal", str(tmp_path / "j.jsonl")]) == 3
    assert rt.main(["apply", "--tenant", TENANT_A, "--category", "call-audio", "--plan", str(out),
                    "--journal", str(tmp_path / "j.jsonl")]) == 0
    assert not (rec / "call_1_far.wav").exists()


# ---------------------------------------------------------------------------
# SQLite categories
# ---------------------------------------------------------------------------

def _ts(age_s: float) -> str:
    from datetime import datetime
    return datetime.fromtimestamp(time.time() - age_s).isoformat()


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.delenv("TENANT_ID", raising=False)  # host multi-tenant
    p = tmp_path / "data" / "voice_agent.db"
    monkeypatch.setattr(storage, "DB_PATH", p)
    storage.init_db()
    c = sqlite3.connect(p)
    old, new = _ts(5 * 86400), _ts(10)
    c.executemany("INSERT INTO demo_events(session_id, ts, event_type, detail) VALUES (?,?,?,?)", [
        ("s1", old, "user_turn", json.dumps({"text": CANARY})),
        ("s1", old, "agent_turn", json.dumps({"text": CANARY})),
        ("s1", old, "tool_called", json.dumps({"tool": "x"})),
        ("s2", new, "user_turn", json.dumps({"text": CANARY})),
    ])
    for t in (TENANT_A, TENANT_B):
        c.execute("INSERT INTO calls(call_id, started_at, ended_at, caller, turns, tenant_id) VALUES (?,?,?,?,?,?)",
                  (f"call_{t[:4]}_old", old, old, CANARY, 3, t))
        c.execute("INSERT INTO calls(call_id, started_at, ended_at, caller, turns, tenant_id) VALUES (?,?,?,?,?,?)",
                  (f"call_{t[:4]}_live", new, None, CANARY, 0, t))
        c.execute("INSERT INTO tickets(vertical, call_id, created_at, updated_at, slots_json, status, tenant_id) VALUES (?,?,?,?,?,?,?)",
                  ("restaurant", f"call_{t[:4]}_old", "2026-10-01 01:00:00", "2026-10-01 01:00:00", json.dumps({"nama": CANARY}), "closed", t))
        c.execute("INSERT INTO tickets(vertical, call_id, created_at, updated_at, slots_json, status, tenant_id) VALUES (?,?,?,?,?,?,?)",
                  ("restaurant", f"call_{t[:4]}_old", "2026-10-01 01:00:00", "2026-10-01 01:00:00", json.dumps({"nama": CANARY}), "open", t))
        c.execute("INSERT INTO reservations(call_id, created_at, nama, tenant_id) VALUES (?,?,?,?)",
                  (f"call_{t[:4]}_old", old, CANARY, t))
        c.execute("INSERT INTO chat_events(ts, thread_key, preview_text, tenant_id) VALUES (?,?,?,?)",
                  (old, CANARY, CANARY, t))
    c.commit()
    c.close()
    return p


def _count(db: Path, sql: str, *params) -> int:
    with sqlite3.connect(db) as c:
        return c.execute(sql, params).fetchone()[0]


def test_demo_transcript_rows(db, tmp_path, monkeypatch):
    h = hashlib.sha256(db.read_bytes()).hexdigest()
    plan = rt.preview("demo-transcript", "platform", db=str(db))
    assert hashlib.sha256(db.read_bytes()).hexdigest() == h, "preview mengubah DB"
    assert len(plan["targets"]) == 2 and CANARY not in json.dumps(plan)
    res = rt.apply(plan, "demo-transcript", "platform", journal=str(tmp_path / "j.jsonl"))
    assert len(res["deleted"]) == 2
    assert _count(db, "SELECT COUNT(*) FROM demo_events WHERE event_type='tool_called'") == 1
    assert _count(db, "SELECT COUNT(*) FROM demo_events WHERE event_type='user_turn'") == 1  # baru → guard
    monkeypatch.setenv("TENANT_ID", TENANT_A)
    with pytest.raises(rt.RetentionError, match="platform"):
        rt.preview("demo-transcript", "platform", db=str(db))


def test_tenant_records_scope_active_and_other_tenant(db):
    with pytest.raises(rt.RetentionError, match="UUID"):
        rt.preview("tenant-records", "default", db=str(db))
    plan = rt.preview("tenant-records", TENANT_A, db=str(db))
    reasons = {s["reason"] for s in plan["skipped"]}
    assert {"active_ticket", "active_call"} <= reasons
    res = rt.apply(plan, "tenant-records", TENANT_A, journal=str(db.parent.parent / "j.jsonl"))
    assert not res["errors"]
    q = "SELECT COUNT(*) FROM {} WHERE tenant_id=?"
    assert _count(db, q.format("tickets"), TENANT_A) == 1             # tiket aktif (open) tetap
    assert _count(db, q.format("calls"), TENANT_A) == 1               # panggilan aktif tetap
    assert _count(db, q.format("reservations"), TENANT_A) == 0
    assert _count(db, q.format("chat_events"), TENANT_A) == 0
    for table in ("tickets", "calls", "reservations", "chat_events"):  # tenant lain utuh
        assert _count(db, q.format(table), TENANT_B) >= 1
    assert _count(db, q.format("tickets"), TENANT_B) == 2 and _count(db, q.format("calls"), TENANT_B) == 2


def test_tenant_records_transaction_rollback_and_changed_row(db, monkeypatch):
    plan = rt.preview("tenant-records", TENANT_A, db=str(db))
    with sqlite3.connect(db) as c:  # baris berubah setelah preview → skip
        c.execute("UPDATE reservations SET status='diubah' WHERE tenant_id=?", (TENANT_A,))
    real_rows = rt._rows

    def boom(conn, table, *a, **k):
        if table == "tickets" and a and len(a) >= 3 and a[2] is not None:
            raise sqlite3.OperationalError("simulasi")
        return real_rows(conn, table, *a, **k)

    monkeypatch.setattr(rt, "_rows", boom)
    res = rt.apply(plan, "tenant-records", TENANT_A, journal=str(db.parent.parent / "j.jsonl"))
    assert {"id": "tickets", "error": "OperationalError"} in res["errors"]
    assert _count(db, "SELECT COUNT(*) FROM tickets WHERE tenant_id=?", TENANT_A) == 2  # rollback
    assert any(s["reason"] == "changed_since_plan" for s in res["skipped"] if s["id"].startswith("reservations:"))
    assert _count(db, "SELECT COUNT(*) FROM reservations WHERE tenant_id=?", TENANT_A) == 1
