"""DATA-PRIV DATA-03 — pembersihan data terkontrol (default PREVIEW).

    python -m src.retention preview --tenant T --category C [--root DIR | --db FILE] [--out plan.json]
    python -m src.retention apply   --tenant T --category C --plan plan.json --journal FILE
    python -m src.retention scopes --journal FILE    # inventaris scope, read-only
    python -m src.retention reapply --journal FILE --tenant T --category C [--db FILE | --root DIR]

Kebijakan: runs/DATA-PRIV/policy-matrix.csv. Kategori eksplisit (tanpa "semua"):

  call-audio       <recordings>/<call_id>_{far,near}.wav           P-01: tidak boleh ada
  call-transcript  <recordings>/<call_id>_turns.jsonl berisi teks  P-02: tidak boleh ada
  demo-transcript  SQLite demo_events user_turn/agent_turn         P-10 (tenant=platform)
  tenant-records   SQLite calls/tickets/reservations/chat_events   P-20 permintaan hapus
                   untuk SATU tenant UUID; tiket aktif/panggilan aktif dilewati

Pengaman: identitas tenant dicocokkan dengan env proses (container: TENANT_ID;
host: "host"/"platform"), root hanya direktori bernama `recordings` (bukan
symlink), file hanya dari listdir non-rekursif dengan nama ketat, symlink/
file baru-ditulis dilewati, plan berisi fingerprint + plan_id hash dan
divalidasi ulang per target saat apply, batas item/waktu, jurnal hanya
identitas (tanpa isi). Hapus SQLite = logical delete dalam transaksi
(secure_delete best-effort) — BUKAN jaminan pemusnahan fisik di WAL,
salinan file, ekspor, atau backup. mtime HANYA dipakai sebagai guard
file-sedang-ditulis, bukan hitung mundur retensi.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import socket
import sqlite3
import stat
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

POLICY_VERSION = "DATA-PRIV-2026-10-14"
CATEGORIES = ("call-audio", "call-transcript", "demo-transcript", "tenant-records")
FILE_CATEGORIES = {
    "call-audio": re.compile(r"^[A-Za-z0-9._-]{1,128}_(far|near)\.wav$"),
    "call-transcript": re.compile(r"^[A-Za-z0-9._-]{1,128}_turns\.jsonl$"),
}
TEXT_KEYS = frozenset({"user_text", "agent_text", "text", "transcript"})
DEMO_TEXT_EVENTS = ("user_turn", "agent_turn")
TENANT_TABLES = ("ticket_wa_intent_events", "ticket_wa_intents", "call_followup_events", "reservations", "tickets", "chat_events", "calls", "message_templates")  # urutan hapus
ACTIVE_TICKET = ("open", "escalated")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
DEFAULT_GUARD_S = 900  # file/baris <15 menit = mungkin panggilan aktif / sedang ditulis
MIN_GUARD_S = 300
_INBOX_TARGET = {"id": "inbox:tenant", "identity": {"key": "tenant-inbox"}, "fp": ["tenant-inbox", "v1"]}
_INBOX_AUTHORITY = object()
_INBOX_TABLES = frozenset({"inbox_tenant_tombstones", "inbox_conversations", "inbox_incoming",
                           "inbox_outbox", "inbox_handoff_issues", "inbox_handoff_events"})


class RetentionError(Exception):
    """Kondisi yang membatalkan seluruh operasi (bukan skip per target)."""


# ---------- identitas & store ------------------------------------------------

def _check_tenant(category: str, tenant: str) -> None:
    env_tid = (os.environ.get("TENANT_ID") or "").strip()
    if category in FILE_CATEGORIES:
        expected = env_tid or "host"
        if tenant != expected:
            raise RetentionError(f"tenant {tenant!r} != identitas proses {expected!r}")
    elif category == "demo-transcript":
        if tenant != "platform" or env_tid:
            raise RetentionError("demo-transcript hanya --tenant platform di host (tanpa TENANT_ID)")
    elif category == "tenant-records":
        if not UUID_RE.match(tenant):
            raise RetentionError("tenant-records butuh UUID tenant (bukan 'default'/slug)")
        if env_tid and env_tid != tenant:
            raise RetentionError(f"container tenant {env_tid!r} tidak boleh menghapus tenant lain")
    else:
        raise RetentionError(f"kategori tidak dikenal: {category!r}")


def _resolve_root(root: str | None, *, allow_absent_root: bool = False) -> Path:
    from src.metrics import RECORDINGS_DIR

    p = Path(root) if root else Path(RECORDINGS_DIR)
    # lstat does not hide EACCES as 'absent'. Every ancestor must exist and
    # be a real directory; only the final recordings entry may be missing.
    for component in reversed([p, *p.parents]):
        try:
            st = component.lstat()
        except FileNotFoundError:
            if component != p or not allow_absent_root or p.name != "recordings":
                raise RetentionError("root harus direktori 'recordings' yang ada")
            os.listdir(p.parent)  # permission/read errors must never become success
            resolved_parent = p.parent.resolve()
            real = resolved_parent / p.name
            if real.name != "recordings":
                raise RetentionError(f"root harus direktori 'recordings' yang ada: {real}")
            return real
        if stat.S_ISLNK(st.st_mode):
            raise RetentionError("root recordings dan parent tidak boleh symlink")
        if not stat.S_ISDIR(st.st_mode):
            raise RetentionError("root harus direktori 'recordings' yang ada")
    real = p.resolve()
    if real.name != "recordings":
        raise RetentionError(f"root harus direktori 'recordings' yang ada: {real}")
    os.listdir(real)  # also reject an unreadable existing root with zero targets
    return real


def _resolve_db(db: str | None) -> Path:
    from src import storage

    p = Path(db) if db else Path(storage.DB_PATH)
    if p.is_symlink() or not p.is_file() or p.suffix != ".db":
        raise RetentionError(f"db harus file .db biasa yang ada: {p}")
    return p.resolve()


def _store_for(category: str, root: str | None, db: str | None, *, allow_absent_root: bool = False) -> Path:
    if (root and category not in FILE_CATEGORIES) or (db and category in FILE_CATEGORIES):
        raise RetentionError("root/db tidak cocok dengan kategori")
    if allow_absent_root and category not in FILE_CATEGORIES:
        raise RetentionError("allow-absent-root hanya untuk kategori recordings")
    return (_resolve_root(root, allow_absent_root=allow_absent_root)
            if category in FILE_CATEGORIES else _resolve_db(db))


# ---------- aturan per kategori ---------------------------------------------

def _file_fp(st: os.stat_result) -> list[int]:
    return [st.st_ino, st.st_size, st.st_mtime_ns]


def _has_text_keys(path: Path) -> bool | None:
    """True bila ada baris berkunci teks; None bila tak bisa diklasifikasi.
    Hanya nama kunci yang diperiksa — isi tidak pernah dikeluarkan."""
    try:
        for line in path.read_text(encoding="utf-8", errors="strict").splitlines():
            if line.strip() and TEXT_KEYS & set(json.loads(line)):
                return True
    except (ValueError, OSError, TypeError):
        return None
    return False


def _file_reason(store: Path, name: str, category: str, now: float, guard_s: int) -> tuple[str | None, list[int] | None]:
    """(alasan_skip, fingerprint). alasan None = eligible."""
    if not FILE_CATEGORIES[category].match(name):
        return "name_mismatch", None
    p = store / name
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return "already_absent", None
    if p.is_symlink():
        return "symlink", None
    if not p.is_file() or p.resolve().parent != store:
        return "not_regular_file", None
    if now - st.st_mtime < guard_s:
        return "active_or_recent", None
    if category == "call-transcript":
        has = _has_text_keys(p)
        if has is None:
            return "unparseable", None
        if not has:
            return "metrics_only", None
    return None, _file_fp(st)


def _preview_files(store: Path, category: str, now: float, guard_s: int, max_items: int):
    targets, skipped = [], []
    pat = FILE_CATEGORIES[category]
    for name in sorted(os.listdir(store)):
        if not pat.match(name):
            continue  # file lain (greeting, harness, dll.) bukan urusan kategori ini
        reason, fp = _file_reason(store, name, category, now, guard_s)
        if reason:
            skipped.append({"id": name, "reason": reason})
        elif len(targets) < max_items:
            targets.append({"id": name, "fp": fp, "identity": _file_identity(store, name)})
        else:
            skipped.append({"id": name, "reason": "batch_limit"})
    return targets, skipped


def _ro(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)


def _ts_recent(ts: str | None, now: float, guard_s: int, naive_utc: bool = False) -> bool:
    """Guard aktif. Naive = waktu lokal (storage: datetime.now()), kecuali kolom
    CURRENT_TIMESTAMP SQLite (tickets) yang UTC. Tak valid/kosong → dianggap
    baru (skip), bukan dihapus."""
    if not ts:
        return True
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return True
    if dt.tzinfo is None and naive_utc:
        dt = dt.replace(tzinfo=timezone.utc)
    ts_epoch = dt.timestamp() if dt.tzinfo else time.mktime(dt.timetuple())
    return now - ts_epoch < guard_s


def _row_rule(table: str, category: str) -> str:
    if category == "demo-transcript":
        return "event_type IN ('user_turn','agent_turn')"
    if table == "ticket_wa_intent_events":
        return "intent_id IN (SELECT id FROM ticket_wa_intents WHERE tenant_id = ?)"
    return "tenant_id = ?"


def _rows(conn: sqlite3.Connection, table: str, category: str, tenant: str, ids: list[int] | None = None):
    if table == "call_followup_events":
        sql = ("SELECT e.rowid, e.created_at, COALESCE(t.status, 'orphan'), "
               "e.call_id || char(0) || e.event_id, NULL, e.created_at "
               "FROM call_followup_events e LEFT JOIN tickets t ON t.id=e.ticket_id "
               "AND t.tenant_id=e.tenant_id AND t.call_id=e.call_id WHERE e.tenant_id=? AND t.id IS NULL")
        params: list = [tenant]
        if ids is not None:
            sql += f" AND e.rowid IN ({','.join('?' * len(ids))})"
            params += ids
        return conn.execute(sql + " ORDER BY e.rowid", params).fetchall()
    cols = {
        "demo_events": "id, ts, event_type, NULL, NULL, ts",
        "tickets": "id, updated_at, status, NULL, NULL, created_at",
        "calls": "rowid, started_at, ended_at, call_id, NULL, started_at",
        "reservations": "id, created_at, status, NULL, NULL, created_at",
        "chat_events": "id, ts, status, NULL, NULL, ts",
        "ticket_wa_intents": "id, updated_at, status, NULL, NULL, created_at",
        "ticket_wa_intent_events": "id, ts, kind, NULL, NULL, ts",
        "message_templates": "id, updated_at, 'active', NULL, NULL, created_at",
    }[table]
    idcol = "rowid" if table == "calls" else "id"
    sql = f"SELECT {cols} FROM {table} WHERE {_row_rule(table, category)}"  # noqa: S608 — nama tabel dari konstanta
    params: list = [] if category == "demo-transcript" else [tenant]
    if ids is not None:
        sql += f" AND {idcol} IN ({','.join('?' * len(ids))})"
        params += ids
    return conn.execute(sql + f" ORDER BY {idcol}", params).fetchall()


def _ts_valid(ts: str | None, *, naive_utc: bool = False) -> bool:
    """True bila timestamp parseable (bukan bukti umur — hanya validitas)."""
    if not ts or not isinstance(ts, str):
        return False
    try:
        datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _row_reason(table: str, row, now: float, guard_s: int, *, authoritative: bool = False) -> str | None:
    _id, ts, state, _cid, _ = row[:5]
    if table == "calls" and state is None:
        # Panggilan sedang berjalan (active unrequested): tak pernah dihapus,
        # bahkan di bawah otoritas kanonis — permintaan terverifikasi tak bisa
        # mencakup panggilan yang dimulai setelah verifikasi.
        return "active_call"
    if authoritative:
        # Di bawah otoritas hapus terverifikasi milik sendiri, filter
        # housekeeping aktif/recent lokal digantikan otoritas kanonis: open/
        # recent VALID ikut eligible. Timestamp INVALID tetap HOLD (bukan
        # eligible, bukan hapus permanen). Foreign/billing/consent tak pernah
        # masuk scope TENANT_TABLES/tenant ini.
        if not _ts_valid(ts, naive_utc=table in ("tickets", "call_followup_events")):
            return "invalid_ts_hold"
        return None
    if table == "message_templates":
        # Saved tenant configuration is retained until an authorized account
        # deletion; ordinary record housekeeping must not erase reusable text.
        return "tenant_configuration"
    if table in ("tickets", "call_followup_events") and state in ACTIVE_TICKET:
        return "active_ticket"
    if _ts_recent(ts, now, guard_s, naive_utc=table in ("tickets", "call_followup_events")):
        return "active_or_recent_or_invalid_ts"
    return None


def _row_identity(table: str, row) -> dict:
    # calls.rowid berubah saat rekonstruksi/VACUUM; call_id + waktu mulai tetap.
    # Tabel lain memakai PK AUTOINCREMENT + waktu pembuatan (bukan updated_at).
    if table == "call_followup_events":
        call_id, event_id = row[3].split("\0", 1)
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", event_id):
            event_id = "sha256:" + hashlib.sha256(event_id.encode()).hexdigest()
        return {"key": hashlib.sha256((call_id + "\0" + event_id).encode()).hexdigest(), "born": str(row[5])}
    return {"key": row[3] if table == "calls" else row[0], "born": str(row[5])}


def _tables(category: str) -> tuple[str, ...]:
    return ("demo_events",) if category == "demo-transcript" else TENANT_TABLES


def _ticket_followups_snapshot(conn: sqlite3.Connection, tenant: str, ticket_id: int) -> tuple[str, int]:
    """Content-free fingerprint of both tenant-scoped follow-up tables.

    The caller must hold a consistent read transaction during preview or an
    IMMEDIATE write transaction during apply. Missing tables are represented
    explicitly, so a schema change also requires a fresh preview.
    """
    tables = ("ticket_manual_call_followups", "call_followup_events")
    existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    snapshot = []
    total = 0
    for table in tables:
        if table not in existing:
            snapshot.append([table, None])
            continue
        rows = conn.execute(f"SELECT * FROM {table} WHERE tenant_id=? AND ticket_id=?",  # noqa: S608
                            (tenant, ticket_id)).fetchall()
        def safe_value(value):
            return {"blob_hex": value.hex()} if isinstance(value, bytes) else value
        encoded = sorted(json.dumps([safe_value(value) for value in row], ensure_ascii=True,
                                    separators=(",", ":")) for row in rows)
        total += len(encoded)
        snapshot.append([table, encoded])
    digest = hashlib.sha256(json.dumps(snapshot, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()
    return digest, total


# ---------- DATA-POLICY guarded policy entrypoints (DP-R1/DP-R2) --------------

RETENTION_POLICY_VERSION = "DATA-POLICY-2026-10-16"


def _policy_tables_ok(db: Path) -> dict[str, int]:
    """Catat baris tabel eksklusi (billing/consent) bila koeksis di store nyata.

    Tabel eksklusi TIDAK PERNAH disentuh purge (bukan bagian TENANT_TABLES);
    koeksistensi tidak menolak operasi — pemakaian mengembalikan hitungan
    untuk verifikasi untouched pasca-apply. {} = tak ada tabel eksklusi.
    """
    with _ro(db) as conn:
        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    counts: dict[str, int] = {}
    for table in ("billing", "invoices", "subscriptions", "consents"):
        if table in existing:
            try:
                with _ro(db) as conn:
                    counts[table] = conn.execute(
                        f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            except sqlite3.Error:
                counts[table] = -1
    return counts


def _excluded_tables_untouched(db: Path, before: dict[str, int]) -> None:
    """Fail-closed pasca-apply: baris eksklusi harus identik (atau -1 = tak terbaca)."""
    after = _policy_tables_ok(db)
    if after != before:
        raise RetentionError(f"tabel eksklusi berubah saat purge: {before} -> {after}")


CANONICAL_CP_MODULE = "src.control_plane.data_policy"


def _cp_adapter():
    """Canonical adapter seam (RETENTION-04/CONTROL-04 interface contract).

    Returns the CONTROL-04 canonical module when present (integration), else
    None. RETENTION-04 never fabricates authority: no SQLite tenants-table
    reads, no boolean bypass. Tests may inject an explicit stub ONLY at this
    import seam, labeled UNIT_STUB.
    """
    import importlib as _il

    try:
        return _il.import_module("src.control_plane.data_policy")
    except ImportError:
        return None


def _read_canonical_authority(*, tenant: str) -> dict:
    """Otoritas hapus kanonis: dibaca SEKALI via read_deletion_authority
    (kontrak interface data-runtime04-1: hanya register_verified_deletion +
    read_deletion_authority — tidak ada metode ketiga). Owner/binding
    diekstrak dari dict otoritas aktual, bukan dari metode inventi.

    Eligible hanya canonical-deleted + verified request durable owner-sama.
    30 hari = MAX (overdue = informational, tetap eligible); tanpa modul
    kanonis = HOLD ( INTEGRATE). Missing/unavailable/foreign = HOLD di
    pemanggil, sebelum mutasi apa pun.
    """
    cp = _cp_adapter()
    if cp is None:
        raise RetentionError(
            "modul kanonis src.control_plane.data_policy belum tersedia — HOLD "
            "(integrasi DATA-R04-INTEGRATE)")
    try:
        auth = cp.read_deletion_authority(tenant=tenant)
    except (PermissionError, ValueError, RuntimeError) as e:
        raise RetentionError(f"otoritas kanonis gagal: {e}") from e
    if not isinstance(auth, dict) or auth.get("tenant_id") != tenant:
        raise RetentionError("otoritas kanonis: binding tenant mismatch — HOLD")
    if not isinstance(auth.get("owner_id"), str) or not auth.get("owner_id"):
        raise RetentionError("otoritas kanonis: owner binding hilang — HOLD")
    for key in ("verified_at", "deadline_at"):
        if not isinstance(auth.get(key), str) or not auth.get(key):
            raise RetentionError(f"otoritas kanonis: {key} hilang — HOLD")
    if auth.get("eligible") is not True:
        raise RetentionError(
            f"otoritas kanonis belum eligible — HOLD ({auth.get('reason', 'unknown')})")
    return auth


def _verified_window_ok(*, tenant: str, db: Path, active: bool, now: float) -> dict:
    from datetime import datetime as _dt
    from datetime import timezone as _tz

    from src import policy_metadata as _pm

    verdict = _pm.tenant_purge_eligible(
        tenant=tenant, active=active, db=str(db),
        now=_dt.fromtimestamp(now, _tz.utc),
    )
    if not verdict.get("eligible"):
        raise RetentionError(f"purge ditahan: {verdict.get('reason')}")
    return verdict


def policy_preview_canonical(*, tenant: str, db: str | None = None,
                             guard_s: int = DEFAULT_GUARD_S,
                             max_items: int = 500,
                             now: float | None = None) -> dict:
    """Preview purge tenant via otoritas kanonis (RETENTION-04/CONTROL-04).

    Alur: otoritas aktual dibaca SEKALI via read_deletion_authority ->
    owner/binding diekstrak dari dict otoritas -> preview row aktual
    (authoritative: open/recent valid milik sendiri eligible; invalid-ts,
    active-call, foreign, billing/consent tetap dilindungi). Tanpa modul
    kanonis = HOLD. Plan mengikat tenant/owner/verified_at/deadline dan
    divalidasi ulang segar saat apply.
    """
    from src import storage

    stamp = time.time() if now is None else now
    store = _resolve_db(db if db is not None else str(storage.DB_PATH))
    auth = _read_canonical_authority(tenant=tenant)
    excluded_before = _policy_tables_ok(store)
    _check_tenant("tenant-records", tenant)
    guard_s = max(MIN_GUARD_S, int(guard_s))
    targets, skipped = _preview_rows_canonical(store, tenant, stamp, guard_s, max_items)
    by_reason: dict[str, int] = {}
    for s in skipped:
        by_reason[s["reason"]] = by_reason.get(s["reason"], 0) + 1
    plan = {
        "plan_version": 2, "policy_version": POLICY_VERSION, "category": "tenant-records",
        "tenant": tenant, "host": socket.gethostname(), "store": str(store),
        "created_at": datetime.fromtimestamp(stamp, timezone.utc).isoformat(timespec="seconds"),
        "guard_s": guard_s, "targets": targets, "skipped": skipped,
        "summary": {"eligible": len(targets), "skipped_by_reason": by_reason, "bytes": None},
    }
    plan["canonical_authority"] = {
        "module": CANONICAL_CP_MODULE,
        "tenant_id": auth["tenant_id"],
        "owner_id": auth["owner_id"],
        "verified_at": auth["verified_at"],
        "deadline_at": auth["deadline_at"],
        "deadline_overdue": auth.get("deadline_overdue", False),
        "authoritative": True,
        "excluded_rows_before": excluded_before,
    }
    plan["plan_id"] = _plan_id(plan)
    return plan


def policy_apply_canonical(plan: dict, *, tenant: str,
                           max_items: int = 500, max_seconds: float = 60.0,
                           journal: str, now: float | None = None) -> dict:
    """Apply plan policy_preview_canonical; otoritas dibaca SEGAR (sekali,
    aktual) dan SEMUA binding plan (tenant/owner/verified_at/deadline) +
    eligible dibandingkan sebelum mutasi. HOLD bila berubah/asing/hilang/
    tak-tersedia. Journal wajib."""
    from src import storage

    stamp = time.time() if now is None else now
    db_arg = plan.get("store")
    store = _resolve_db(db_arg if isinstance(db_arg, str) else str(storage.DB_PATH))
    bound = plan.get("canonical_authority") or {}
    if bound.get("module") != CANONICAL_CP_MODULE or bound.get("authoritative") is not True:
        raise RetentionError("plan bukan dari policy_preview_canonical")
    auth = _read_canonical_authority(tenant=tenant)
    if bound.get("tenant_id") != tenant or bound.get("owner_id") != auth.get("owner_id"):
        raise RetentionError("binding tenant/owner plan != otoritas kanonis — HOLD")
    for key in ("verified_at", "deadline_at"):
        if bound.get(key) != auth.get(key):
            raise RetentionError(f"otoritas kanonis berubah sejak preview ({key}) — HOLD")
    excluded_before = _policy_tables_ok(store)
    if bound.get("excluded_rows_before") != excluded_before:
        raise RetentionError("tabel eksklusi berubah sejak preview — buat preview baru")
    res = apply(plan, "tenant-records", tenant, max_items, max_seconds, journal, now=stamp,
                authoritative=True, _inbox_authority=_INBOX_AUTHORITY)
    _excluded_tables_untouched(store, excluded_before)
    res["canonical_revalidated"] = {
        "verified_at": auth["verified_at"],
        "deadline_overdue": auth.get("deadline_overdue", False),
    }
    return res


def _canonical_account_status(*, tenant: str, db: Path) -> str | None:
    """Status lifecycle kanonis dari store operasional yang sama.

    Kanonis = tabel `tenants(id|tenant_id, owner_id, status)` — binding
    akun-pemilik/tenant dibaca dari skema ini; tanpa kolom owner_id =
    bukan skema kanonis (None = HOLD di pemanggil, bukan klaim dari string
    pemanggil). Status dibaca apa adanya dari kolom `status` (draft/
    provisioning/awaiting_qr/active/suspended/expired/deleted); suspend saja
    TIDAK membuktikan akun dihapus/nonaktif. Baris hilang = unknown_tenant.
    """
    with _ro(db) as conn:
        try:
            existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        except sqlite3.Error:
            return None
    if "tenants" not in existing:
        return None
    with _ro(db) as conn:
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(tenants)")]
        except sqlite3.Error:
            return None
    idcol = "tenant_id" if "tenant_id" in cols else ("id" if "id" in cols else None)
    if idcol is None or "status" not in cols or "owner_id" not in cols:
        return None
    with _ro(db) as conn:
        try:
            row = conn.execute(
                f"SELECT status FROM tenants WHERE {idcol}=?", (tenant,)).fetchone()
        except sqlite3.Error:
            return None
    if row is None:
        return "unknown_tenant"
    status = str(row[0] or "").strip().lower()
    return status or "unknown_status"


def policy_preview_tenant_records(*, tenant: str, db: str | None = None,
                                   active: bool,
                                   guard_s: int = DEFAULT_GUARD_S,
                                   max_items: int = 500,
                                   now: float | None = None) -> dict:
    """Entrypoint retensi tenant-records yang dijaga kebijakan (DP-R1).

    Menolak sebelum preview bila: akun aktif, tanpa request terverifikasi
    durable, jendela 30 hari belum lewat. Tidak mengubah apa pun (preview
    read-only seperti preview biasa). Tabel eksklusi yang koeksis dicatat +
    diverifikasi untouched (bukan alasan menolak).
    """
    from src import storage

    stamp = time.time() if now is None else now
    store = _resolve_db(db if db is not None else str(storage.DB_PATH))
    excluded_before = _policy_tables_ok(store)
    verdict = _verified_window_ok(tenant=tenant, db=store, active=active, now=stamp)
    plan = preview("tenant-records", tenant, db=str(store), guard_s=guard_s,
                   max_items=max_items, now=stamp)
    plan["retention_policy"] = {
        "version": RETENTION_POLICY_VERSION,
        "verified_request_at": verdict["requested_at"],
        "purge_due": verdict["due"],
        "exclusions": ["billing", "consent"],
        "excluded_rows_before": excluded_before,
    }
    plan["plan_id"] = _plan_id(plan)
    return plan


def policy_apply_tenant_records(plan: dict, *, tenant: str,
                                active: bool,
                                max_items: int = 500, max_seconds: float = 60.0,
                                journal: str, now: float | None = None) -> dict:
    """Apply via plan policy_preview_tenant_records; guard diverifikasi ulang
    (jendela + eksklusi) sebelum mutasi. Journal wajib (aturan apply biasa)."""
    from src import storage

    stamp = time.time() if now is None else now
    db_arg = plan.get("store")
    store = _resolve_db(db_arg if isinstance(db_arg, str) else str(storage.DB_PATH))
    excluded_before = _policy_tables_ok(store)
    _verified_window_ok(tenant=tenant, db=store, active=active, now=stamp)
    if plan.get("retention_policy", {}).get("version") != RETENTION_POLICY_VERSION:
        raise RetentionError("plan bukan dari policy_preview_tenant_records")
    if plan.get("retention_policy", {}).get("excluded_rows_before") != excluded_before:
        raise RetentionError("tabel eksklusi berubah sejak preview — buat preview baru")
    res = apply(plan, "tenant-records", tenant, max_items, max_seconds, journal, now=stamp,
                authoritative=True)
    _excluded_tables_untouched(store, excluded_before)
    return res


def preview_technical_log_retention(*, root: str, days: int = 14,
                                    now: float | None = None) -> dict:
    """Inventaris log teknis *.log lebih tua dari `days` (default 14, DP-R2).

    Read-only: kembalikan kandidat (path, mtime ISO, bytes); tidak menghapus.
    Root harus direktori biasa (bukan symlink); traversal di luar root
    ditolak; file yang tak bisa di-stat dilewati dengan alasan (fail-open
    untuk inventaris, fail-closed untuk hapus — penghapusan via apply biasa
    tidak disediakan di sini)."""
    from datetime import datetime as _dt
    from datetime import timezone as _tz

    base = Path(root)
    try:
        st = base.lstat()
    except FileNotFoundError:
        raise RetentionError("root log tidak ada")
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise RetentionError("root log harus direktori biasa (bukan symlink)")
    real = base.resolve()
    stamp = time.time() if now is None else now
    cutoff = stamp - days * 86400
    candidates, skipped = [], []
    for name in sorted(os.listdir(real)):
        if not name.endswith(".log"):
            continue
        p = real / name
        try:
            lst = p.lstat()
        except OSError:
            skipped.append({"id": name, "reason": "stat_failed_hold"})
            continue
        if p.is_symlink() or not p.is_file() or p.resolve().parent != real:
            skipped.append({"id": name, "reason": "not_regular_file_hold"})
            continue
        if lst.st_mtime >= cutoff:
            skipped.append({"id": name, "reason": "within_retention"})
            continue
        candidates.append({
            "id": name,
            "mtime": _dt.fromtimestamp(lst.st_mtime, _tz.utc).isoformat(timespec="seconds"),
            "bytes": lst.st_size,
        })
    return {"root": str(real), "days": days,
            "cutoff": _dt.fromtimestamp(cutoff, _tz.utc).isoformat(timespec="seconds"),
            "candidates": candidates, "skipped": skipped,
            "mutated": False}


def _log_fp(path: Path, st: "os.stat_result") -> list:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return [st.st_mtime_ns, st.st_size, digest.hexdigest()]


def apply_technical_log_retention(plan: dict, *, root: str | None = None,
                                  max_items: int = 500,
                                  now: float | None = None) -> dict:
    """Apply aktual atas plan preview_technical_log_retention (DP-R1).

    Setiap kandidat divalidasi ulang (nama .log, file biasa bukan symlink
    dalam root, fingerprint mtime+size+sha256 sama, masih di luar jendela);
    berubah/hilang = skip, bukan hapus. `days` plan HARUS sama dengan retensi
    log teknis kanonis (14) — NaN/negatif/nol/bogus = ditolak sebelum mutasi
    (fail-closed; override pendek arbitrer dilarang, owner-locked 14 berlaku).
    Tanpa journal (log teknis bukan bagian scope replay journal).
    """
    from src.policy_metadata import TECHNICAL_LOG_RETENTION_DAYS as _log_days

    if plan.get("plan_version") != 2 or plan.get("category") != "technical-log":
        raise RetentionError("plan bukan dari preview_technical_log_retention")
    if plan.get("plan_id") != _plan_id(plan):
        raise RetentionError("plan_id tidak cocok (plan diubah)")
    try:
        plan_days = float(plan.get("days", _log_days))
    except (TypeError, ValueError):
        raise RetentionError("days plan log bukan angka valid — HOLD")
    if not (plan_days == float(_log_days)):
        raise RetentionError(
            f"days plan log {plan.get('days')!r} != retensi kanonis {_log_days} — HOLD")
    base = Path(root) if root is not None else Path(plan["root"])
    try:
        st = base.lstat()
    except FileNotFoundError:
        raise RetentionError("root log tidak ada")
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise RetentionError("root log harus direktori biasa (bukan symlink)")
    real = base.resolve()
    if real != Path(plan["root"]).resolve():
        raise RetentionError("root plan tidak sama dengan root aktual")
    from src.policy_metadata import TECHNICAL_LOG_RETENTION_DAYS as _log_days

    days = plan.get("days", _log_days)
    stamp = time.time() if now is None else now
    cutoff = stamp - float(days) * 86400
    res: dict = {"deleted": [], "already_absent": [], "skipped": [], "errors": []}
    for target in list(plan.get("candidates", []))[: max(0, max_items)]:
        name = target.get("id", "")
        if not isinstance(name, str) or not name.endswith(".log") or "/" in name:
            res["skipped"].append({"id": name, "reason": "name_mismatch"})
            continue
        p = real / name
        try:
            lst = p.lstat()
        except FileNotFoundError:
            res["already_absent"].append(name)
            continue
        except OSError as e:
            res["errors"].append({"id": name, "error": type(e).__name__})
            continue
        if p.is_symlink() or not p.is_file() or p.resolve().parent != real:
            res["skipped"].append({"id": name, "reason": "not_regular_file_hold"})
            continue
        if lst.st_mtime >= cutoff:
            res["skipped"].append({"id": name, "reason": "within_retention"})
            continue
        try:
            fp = _log_fp(p, lst)
        except OSError as e:
            res["errors"].append({"id": name, "error": type(e).__name__})
            continue
        if fp != target.get("fp"):
            res["skipped"].append({"id": name, "reason": "changed_since_plan"})
            continue
        try:
            os.unlink(p)
            res["deleted"].append(name)
        except OSError as e:
            res["errors"].append({"id": name, "error": type(e).__name__})
    res["remaining"] = len(plan.get("candidates", [])) - len(res["deleted"]) - len(
        res["already_absent"]) - len(res["skipped"]) - len(res["errors"])
    return res


def _manifest_ts_valid(manifest: dict) -> bool:
    """Manifest snapshot valid = created_at/completed_at ISO parseable (UTC-aware)."""
    from datetime import datetime as _dt
    from datetime import timezone as _tz

    for key in ("created_at", "completed_at"):
        raw = manifest.get(key)
        if isinstance(raw, str):
            try:
                parsed = _dt.fromisoformat(raw)
            except ValueError:
                continue
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=_tz.utc)
            return True
    return False


def _known_root_metadata_file(run: Path) -> bool:
    """True hanya untuk file metadata root yang faktual dipahami (SAFE-01).

    last-run.json = status operasional cmd_backup (bukan unit, bukan
    dependensi); bentuknya diverifikasi (dict dengan kunci 'units' list).
    .lock sidecar / file dot lain BUKAN metadata yang dipahami. Apapun yang
    lain = unknown (HOLD di pemanggil), bukan diabaikan diam-diam.
    """
    if run.name == "last-run.json":
        try:
            if run.is_symlink() or not run.is_file():
                return False
            m = json.loads(run.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return isinstance(m, dict) and isinstance(m.get("units"), list)
    return False


def _known_backup_op_lock(run: Path) -> bool:
    """True hanya untuk lock operasi backup aktual BACKUP_DIR/.lock.

    File lock cmd_backup (nama tepat `.lock`, file biasa bukan symlink)
    adalah identitas koordinasi yang dikenal — kehadirannya bukan UNKNOWN
    dan bukan dependensi. Symlink/non-file `.lock` TIDAK dikenal (HOLD di
    pemanggil). Dotfile lain tetap UNKNOWN; tanpa blanket-ignore.
    """
    if run.name != ".lock":
        return False
    try:
        if run.is_symlink() or not run.is_file():
            return False
    except OSError:
        return False
    return True


def _scan_backup_dependency(backup_dir: str) -> bool | None:
    """Surviving-backup dependency dari inventaris aktual (RETENTION-04).

    True = minimal satu manifest final valid; False = root genuinely kosong
    (terinspeksi penuh, tanpa manifest/unit content); None = UNKNOWN
    fail-closed (symlink/malformed/partial/tak-terbaca/dir unit berisi tanpa
    manifest — tak pernah false-empty). File metadata root yang faktual
    dipahami (last-run.json bentuk valid) bukan unit dan bukan unknown;
    file stray lain di root = UNKNOWN. Dir unit kosong bukan dependensi.
    """
    bdir = Path(backup_dir)
    try:
        if bdir.is_symlink() or not bdir.is_dir():
            return None
        try:
            top = bdir.resolve()
        except OSError:
            return None
        if not top.is_dir():
            return None
        try:
            run_dirs = sorted(p for p in top.iterdir())
        except OSError:
            return None
        manifests = 0
        unknown = False
        for run in run_dirs:
            try:
                if run.is_symlink():
                    unknown = True
                    continue
                if not run.is_dir():
                    if _known_root_metadata_file(run):
                        continue
                    if _known_backup_op_lock(run):
                        continue  # lock operasi backup aktual: koordinasi, bukan dependensi
                    unknown = True
                    continue
            except OSError:
                unknown = True
                continue
            try:
                units = sorted(p for p in run.iterdir())
            except OSError:
                unknown = True
                continue
            for unit in units:
                try:
                    if unit.is_symlink() or not unit.is_dir():
                        unknown = True
                        continue
                except OSError:
                    unknown = True
                    continue
                if unit.name.endswith(".partial"):
                    unknown = True
                    continue
                try:
                    entries = list(unit.iterdir())
                except OSError:
                    unknown = True
                    continue
                if not entries:
                    continue
                mf = unit / "manifest.json"
                try:
                    if mf.is_symlink() or not mf.is_file():
                        unknown = True
                        continue
                    m = json.loads(mf.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    unknown = True
                    continue
                if (isinstance(m, dict) and m.get("unit")
                        and m.get("format") == "voice-now-backup/1"
                        and _manifest_ts_valid(m)):
                    manifests += 1
                else:
                    unknown = True
        if unknown:
            return None
        return manifests > 0
    except OSError:
        return None


def _open_backup_op_lock_held(backup_dir: str) -> tuple:
    """Buka + kunci operasi backup persisten dan TAHAN (RET-S03-STABLE-LOCK).

    Bukan probe: fd EX-locked yang sama dipegang dari SEBELUM keputusan
    dependensi awal sampai commit tmp-fsync/rescan/rename/finally. Absen =
    dibuat 0600 eksklusif vs cmd_backup (path hilang BUKAN berarti tanpa
    writer). Urutan lock tetap: backup-op fd DULU, lalu sidecar journal di
    dalam — supaya aktor kooperatif tak pernah deadlock. Symlink/asing/HOLD
    = (None, pesan) tanpa keputusan optimistis.
    """
    import deploy.vn_backup as _vb

    return _vb._acquire_backup_op_lock(Path(backup_dir))


def _backup_op_lock_held(backup_dir: str) -> bool:
    """True bila lock operasi backup aktual sedang dipegang penulis (RET-S02).

    Probe non-blocking pada BACKUP_DIR/.lock yang ADA; gagal-kunci =
    backup berjalan = HOLD. Tak pernah membuat lock di sini. Absen =
    False (tak ada penulis untuk dikoordinasi); symlink/tak-terbaca/
    asing/unsafe = True (HOLD, bukan no-lock). Guard minimal eksisting:
    file biasa + uid milik proses + tanpa write group/other.
    """
    lock = Path(backup_dir) / ".lock"
    try:
        if lock.is_symlink():
            return True
        if not lock.is_file():
            return False
    except OSError:
        return True
    try:
        fd = os.open(lock, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return True
    try:
        try:
            st = os.fstat(fd)
        except OSError:
            return True
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid()
                or st.st_mode & 0o022):
            return True
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def _decide_ledger_purge(*, content: str, journal: str,
                         backup_dir: str | None = None,
                         now: float | None = None) -> dict:
    """Inti keputusan purge ledger dari isi journal aktual (RETENTION-04).

    Dipakai preview (read-only) dan prune (di bawah exclusive lock): timestamp
    entri aktual + dependensi backup aktual hasil rescan. coverage/dependency
    tak diketahui = HOLD, bukan compact spekulatif.
    """
    from datetime import datetime as _dt
    from datetime import timezone as _tz

    from src import policy_metadata as _pm

    try:
        operations = _read_ledger(content)
    except RetentionError as e:
        raise RetentionError(f"journal ledger malformed/unreadable — HOLD: {e}") from e
    entries: dict[tuple, list[str]] = {}
    for line in content.splitlines():
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except ValueError:
            raise RetentionError("journal ledger malformed/unreadable — HOLD")
        if not isinstance(e, dict):
            raise RetentionError("journal ledger malformed/unreadable — HOLD")
        scope = (e.get("category"), e.get("tenant"), e.get("store"))
        entries.setdefault(scope, []).append(str(e.get("ts", "")))
    stamp = time.time() if now is None else now
    base = _dt.fromtimestamp(stamp, _tz.utc)
    backup_known = _scan_backup_dependency(backup_dir) if backup_dir is not None else None
    per_scope = []
    for scope in sorted(operations):
        raw_stamps = entries.get(scope, [])
        stamps = sorted(t for t in raw_stamps if _pm._parse_ts(t) is not None)
        coverage_ok = bool(stamps) and len(stamps) == len(raw_stamps)
        decision = _pm.ledger_purge_decision(
            first_entry_iso=stamps[0] if stamps else None,
            latest_entry_iso=stamps[-1] if stamps else None,
            backup_dependency=backup_known,
            coverage_known=coverage_ok,
            now=base,
        )
        per_scope.append({"scope": {"category": scope[0], "tenant": scope[1],
                                    "source_store": scope[2]},
                          "recorded_targets": len(operations[scope]),
                          "first_entry": stamps[0] if stamps else None,
                          "latest_entry": stamps[-1] if stamps else None,
                          **decision})
    eligible = [s for s in per_scope if s.get("purge")]
    partial_hold = bool(eligible) and len(eligible) != len(per_scope)
    return {"journal": str(Path(journal).resolve()), "scopes": per_scope,
            "surviving_backup_dependency": backup_known,
            "mutated": False,
            "partial_hold": partial_hold,
            "note": "purge ledger butuh keputusan owner/OPS; preview ini read-only"}


def preview_ledger_purge(*, journal: str, backup_dir: str | None = None,
                         now: float | None = None) -> dict:
    """Preview purge ledger dari inventaris aktual (DP-R1/RETENTION-04).

    Keputusan per scope memakai ledger_purge_decision atas timestamp entri
    journal AKTUAL dan dependensi backup AKTUAL hasil rescan penuh
    (_scan_backup_dependency: manifest final valid = surviving dependency;
    kosong-terinspeksi-penuh = False; symlink/malformed/partial/tak-terbaca/
    dir-unit-tanpa-manifest = UNKNOWN → HOLD fail-closed, tak pernah
    false-empty). Bukan bool pemanggil. TIDAK menghapus apa pun.
    """
    with _open_journal(journal, None, "", writable=False) as fh:
        content = fh.read()
    return _decide_ledger_purge(content=content, journal=journal,
                                backup_dir=backup_dir, now=now)


def _preview_rows(db: Path, category: str, tenant: str, now: float, guard_s: int, max_items: int):
    targets, skipped = [], []
    with _ro(db) as conn:
        conn.execute("BEGIN")
        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in _tables(category):
            if table not in existing:
                continue
            for row in _rows(conn, table, category, tenant):
                rid = f"{table}:{row[0]}"
                reason = _row_reason(table, row, now, guard_s)
                if reason:
                    skipped.append({"id": rid, "reason": reason})
                elif len(targets) < max_items:
                    target = {"id": rid, "fp": [str(row[1]), str(row[2])],
                              "identity": _row_identity(table, row)}
                    if table == "tickets":
                        target["followups_fp"] = _ticket_followups_snapshot(conn, tenant, row[0])[0]
                    targets.append(target)
                else:
                    skipped.append({"id": rid, "reason": "batch_limit"})
    return targets, skipped


def _preview_rows_canonical(db: Path, tenant: str, now: float, guard_s: int, max_items: int):
    """Preview baris authoritative: tenant milik sendiri, tiket open/recent
    ikut eligible (otoritas kanonis menggantikan filter housekeeping lokal).
    Foreign-tenant, billing/consent, snapshot/replay tidak disentuh (di luar
    TENANT_TABLES/tenant ini)."""
    targets, skipped = [], []
    with _ro(db) as conn:
        conn.execute("BEGIN")
        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        present = existing & _INBOX_TABLES
        if present and present != _INBOX_TABLES:
            raise RetentionError("skema inbox tidak lengkap — HOLD")
        if present:
            if max_items > 0:
                targets.append(dict(_INBOX_TARGET))
            else:
                skipped.append({"id": "inbox:tenant", "reason": "batch_limit"})
        for table in _tables("tenant-records"):
            if table not in existing:
                continue
            for row in _rows(conn, table, "tenant-records", tenant):
                rid = f"{table}:{row[0]}"
                reason = _row_reason(table, row, now, guard_s, authoritative=True)
                if reason:
                    skipped.append({"id": rid, "reason": reason})
                elif len(targets) < max_items:
                    target = {"id": rid, "fp": [str(row[1]), str(row[2])],
                              "identity": _row_identity(table, row)}
                    if table == "tickets":
                        target["followups_fp"] = _ticket_followups_snapshot(conn, tenant, row[0])[0]
                    targets.append(target)
                else:
                    skipped.append({"id": rid, "reason": "batch_limit"})
    return targets, skipped


# ---------- plan --------------------------------------------------------------

def _plan_id(plan: dict) -> str:
    body = {k: v for k, v in plan.items() if k != "plan_id"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def preview(category: str, tenant: str, root: str | None = None, db: str | None = None,
            guard_s: int = DEFAULT_GUARD_S, max_items: int = 500, now: float | None = None,
            *, allow_absent_root: bool = False) -> dict:
    """Rencana penghapusan TANPA mengubah apa pun (SQLite dibuka read-only)."""
    _check_tenant(category, tenant)
    guard_s = max(MIN_GUARD_S, int(guard_s))
    now = time.time() if now is None else now
    store = _store_for(category, root, db, allow_absent_root=allow_absent_root)
    if allow_absent_root and not store.exists():
        targets, skipped = [], [{"id": str(store), "reason": "absent_root_verified"}]
    elif category in FILE_CATEGORIES:
        targets, skipped = _preview_files(store, category, now, guard_s, max_items)
    else:
        targets, skipped = _preview_rows(store, category, tenant, now, guard_s, max_items)
    by_reason: dict[str, int] = {}
    for s in skipped:
        by_reason[s["reason"]] = by_reason.get(s["reason"], 0) + 1
    plan = {
        "plan_version": 2, "policy_version": POLICY_VERSION, "category": category,
        "tenant": tenant, "host": socket.gethostname(), "store": str(store),
        "created_at": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"),
        "guard_s": guard_s, "targets": targets, "skipped": skipped,
        "summary": {"eligible": len(targets), "skipped_by_reason": by_reason,
                    "bytes": sum(t["fp"][1] for t in targets) if category in FILE_CATEGORIES else None},
    }
    plan["plan_id"] = _plan_id(plan)
    return plan


# ---------- apply ---------------------------------------------------------------

def _validate_plan(plan: dict, category: str, tenant: str) -> Path:
    if plan.get("plan_id") != _plan_id(plan):
        raise RetentionError("plan_id tidak cocok (plan diubah)")
    if plan.get("policy_version") != POLICY_VERSION:
        raise RetentionError(f"policy_version plan {plan.get('policy_version')!r} != {POLICY_VERSION!r}")
    if plan.get("category") != category or plan.get("tenant") != tenant:
        raise RetentionError("kategori/tenant argumen tidak sama dengan plan")
    _check_tenant(category, tenant)
    if plan.get("host") != socket.gethostname():
        raise RetentionError("plan dibuat di host lain")
    store = Path(plan["store"])
    actual = _store_for(category, str(store) if category in FILE_CATEGORIES else None,
                        None if category in FILE_CATEGORIES else str(store))
    if actual != store:
        raise RetentionError("store plan tidak sama dengan store aktual")
    if plan.get("plan_version") != 2 or not isinstance(plan.get("targets"), list):
        raise RetentionError("plan_version/targets tidak valid; buat preview baru")
    for target in plan["targets"]:
        _validate_target(target, category, fingerprint=True)
    return store


def apply(plan: dict, category: str, tenant: str, max_items: int = 500, max_seconds: float = 60.0,
          journal: str | None = None, now: float | None = None, *,
          authoritative: bool = False, _inbox_authority=None) -> dict:
    """Terapkan plan: setiap target divalidasi ulang; perubahan keadaan = skip.

    authoritative=True HANYA via kwarg panggilan internal tervalidasi
    (policy_apply_canonical setelah revalidasi otoritas segar, atau
    policy_apply_tenant_records setelah guard jendela+eksklusi). Flag dalam
    body plan (hashable, buatan pemanggil) TIDAK PERNAH mengaktifkan mode
    authoritative di apply generik — pemalsuan plan tidak menaikkan hak.
    """
    store = _validate_plan(plan, category, tenant)
    if any(t["id"] == "inbox:tenant" for t in plan["targets"]) and _inbox_authority is not _INBOX_AUTHORITY:
        raise RetentionError("target inbox memerlukan otoritas penghapusan kanonis")
    guard_s = int(plan["guard_s"])
    deadline = time.monotonic() + max(0.0, max_seconds)
    res = {"deleted": [], "already_absent": [], "skipped": [], "errors": [], "remaining": 0}
    todo = list(plan["targets"])[: max(0, max_items)]
    res["remaining"] = len(plan["targets"]) - len(todo)
    if not journal:
        raise RetentionError("journal eksternal wajib sebelum penghapusan")
    fh = None
    try:
        fh = _open_journal(journal, store, category)
        # N01 handoff: the authority path is explicit, not a guessed empty dir.
        # EX sidecar remains held through quiescence, ledger and deletion.
        authority = os.environ.get('PRIVACY_JOURNAL_DIR', '').strip()
        if authority and UUID_RE.fullmatch(tenant):
            canonical = Path(authority) / f'{tenant}.jsonl'
            if Path(journal).absolute() == canonical.absolute():
                # D-24: migrasi VPS/container (lh_migration) dihapus; tidak ada
                # lagi migration hold yang bisa menahan journal privacy. Handoff
                # tetap eksplisit lewat PRIVACY_JOURNAL_DIR di atas.
                pass
        op_id = uuid.uuid4().hex
        _journal(plan, fh, "intent", op_id, targets=[_ledger_target(t) for t in todo])
    except OSError as e:
        if fh is not None:
            fh.close()
        res["errors"].append({"id": "journal", "error": type(e).__name__})
        res["remaining"] += len(todo)
        return res
    try:
        try:
            _apply_targets(store, category, tenant, todo, guard_s, deadline, res, now,
                           authoritative=authoritative)
        except (OSError, sqlite3.Error) as e:
            res["errors"].append({"id": "store", "error": type(e).__name__})
        _journal(plan, fh, "complete", op_id, **res)
    except OSError as e:
        # Intent sudah fsync sebelum mutasi; kegagalan completion tidak menghilangkan
        # identitas yang wajib diperiksa ulang saat restore.
        res["errors"].append({"id": "journal", "error": type(e).__name__})
    finally:
        fh.close()  # juga melepas flock
    return res


def _apply_targets(store: Path, category: str, tenant: str, todo: list[dict],
                   guard_s: int, deadline: float, res: dict, now: float | None,
                   *, authoritative: bool = False) -> None:
    if category in FILE_CATEGORIES:
        for i, t in enumerate(todo):
            if time.monotonic() > deadline:
                res["remaining"] += len(todo) - i
                break
            cur_now = time.time() if now is None else now
            reason, fp = _file_reason(store, t["id"], category, cur_now, guard_s)
            if reason == "already_absent":
                res["already_absent"].append(t["id"])
            elif reason:
                res["skipped"].append({"id": t["id"], "reason": reason})
            elif fp != t["fp"] or _file_identity(store, t["id"]) != t["identity"]:
                res["skipped"].append({"id": t["id"], "reason": "changed_since_plan"})
            else:
                try:
                    os.unlink(store / t["id"])
                    res["deleted"].append(t["id"])
                except OSError as e:
                    res["errors"].append({"id": t["id"], "error": type(e).__name__})
    else:
        # Hold the same process lock as Send/resolve across event + intent
        # deletion. A worker beyond its final guard cannot be revoked safely.
        from contextlib import ExitStack
        from src.storage.ticket_wa import dispatch_ownership
        inbox_targets = [t for t in todo if t["id"] == "inbox:tenant"]
        rows = [t for t in todo if t["id"] != "inbox:tenant"]
        if inbox_targets:
            if time.monotonic() >= deadline:
                res["remaining"] += len(inbox_targets)
            else:
                from src.inbox_state import delete_tenant_inbox
                with sqlite3.connect(str(store), timeout=5) as conn:
                    delete_tenant_inbox(conn, tenant)
                res["deleted"].append("inbox:tenant")
        ids = {int(t["id"].partition(":")[2]) for t in rows
               if t["id"].startswith("ticket_wa_intents:")}
        event_ids = [int(t["id"].partition(":")[2]) for t in rows
                     if t["id"].startswith("ticket_wa_intent_events:")]
        if event_ids:
            with _ro(store) as conn:
                for eid in event_ids:
                    row = conn.execute("SELECT intent_id FROM ticket_wa_intent_events WHERE id=?", (eid,)).fetchone()
                    if row:
                        ids.add(row[0])
        with ExitStack() as locks:
            for iid in sorted(ids):
                if not locks.enter_context(dispatch_ownership(iid, db_path=store)):
                    res["skipped"] += [{"id": t["id"], "reason": "dispatch_in_progress"} for t in rows]
                    return
            _apply_rows(store, category, tenant, rows, guard_s, deadline, res, now,
                        authoritative=authoritative)


def _apply_rows(db: Path, category: str, tenant: str, todo: list[dict], guard_s: int,
                deadline: float, res: dict, now: float | None, *,
                authoritative: bool = False) -> None:
    by_table: dict[str, dict[int, dict]] = {}
    for t in todo:
        table, rid = t["id"].split(":", 1)
        by_table.setdefault(table, {})[int(rid)] = t
    for table in _tables(category):
        planned = by_table.get(table)
        if not planned:
            continue
        if time.monotonic() > deadline:
            res["remaining"] += len(planned)
            continue
        conn = sqlite3.connect(str(db), timeout=5, isolation_level=None)
        try:
            conn.execute("PRAGMA secure_delete=ON")  # best-effort, bukan jaminan fisik
            conn.execute("BEGIN IMMEDIATE")
            cur_now = time.time() if now is None else now
            current = {r[0]: r for r in _rows(conn, table, category, tenant, list(planned))}
            ok_ids = []
            for rid, target in planned.items():
                row = current.get(rid)
                if row is None:
                    res["already_absent"].append(f"{table}:{rid}")
                elif _row_reason(table, row, cur_now, guard_s, authoritative=authoritative):
                    res["skipped"].append({"id": f"{table}:{rid}", "reason": _row_reason(table, row, cur_now, guard_s, authoritative=authoritative)})
                elif ([str(row[1]), str(row[2])] != target["fp"]
                      or _row_identity(table, row) != target["identity"]):
                    res["skipped"].append({"id": f"{table}:{rid}", "reason": "changed_since_plan"})
                elif table == "tickets" and (
                    (snap := _ticket_followups_snapshot(conn, tenant, rid))[0] != target.get("followups_fp")
                    and (target.get("followups_fp") is not None or snap[1] > 0)
                ):
                    # Legacy plans/journals have no child proof: allow only if
                    # there are no child rows. Never infer coverage from parent.
                    res["skipped"].append({"id": f"{table}:{rid}", "reason": "followups_changed_since_plan"})
                else:
                    ok_ids.append(rid)
            if ok_ids:
                if table == "tickets" and conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ticket_manual_call_followups'"
                ).fetchone():
                    conn.execute(
                        "DELETE FROM ticket_manual_call_followups WHERE tenant_id=? AND ticket_id IN "
                        f"({','.join('?' * len(ok_ids))})", [tenant, *ok_ids])
                if table == "tickets" and conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='call_followup_events'"
                ).fetchone():
                    # Remove the event linkage in the same transaction as its
                    # parent, including on journal replay into a restored DB.
                    conn.execute(
                        "DELETE FROM call_followup_events WHERE tenant_id=? AND ticket_id IN "
                        f"({','.join('?' * len(ok_ids))})", [tenant, *ok_ids])
                if table == "ticket_wa_intent_events":
                    conn.execute(
                        "UPDATE ticket_wa_intents SET attempt_token=NULL, attempt_at=NULL, "
                        "detail='privacy_deletion' WHERE tenant_id=? AND id IN "
                        f"(SELECT intent_id FROM ticket_wa_intent_events WHERE id IN ({','.join('?' * len(ok_ids))}))",
                        [tenant, *ok_ids])
                idcol = "rowid" if table in ("calls", "call_followup_events") else "id"
                params: list = ([] if category == "demo-transcript" else [tenant]) + ok_ids
                conn.execute(
                    f"DELETE FROM {table} WHERE {_row_rule(table, category)} "  # noqa: S608
                    f"AND {idcol} IN ({','.join('?' * len(ok_ids))})", params,
                )
            conn.execute("COMMIT")
            res["deleted"] += [f"{table}:{rid}" for rid in ok_ids]
        except sqlite3.Error as e:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            res["errors"].append({"id": table, "error": type(e).__name__})
        finally:
            conn.close()


def _ledger_target(target: dict) -> dict:
    result = {"id": target["id"], "identity": target["identity"]}
    if "followups_fp" in target:
        result["followups_fp"] = target["followups_fp"]
    return result


def _file_identity(store: Path, name: str) -> dict:
    digest = hashlib.sha256()
    with (store / name).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return {"key": name, "sha256": digest.hexdigest()}


def _validate_target(target: dict, category: str, fingerprint: bool = False) -> None:
    if not isinstance(target, dict) or not isinstance(target.get("id"), str):
        raise RetentionError("identitas target tidak valid")
    name = target["id"]
    if 'ticket_delete' in target:
        proof = target['ticket_delete']
        if (category != 'tenant-records' or not name.startswith('tickets:')
                or not isinstance(proof, dict) or set(proof) != {'call_hash', 'source_hash'}
                or not all(isinstance(v, str) and re.fullmatch('[0-9a-f]{64}', v) for v in proof.values())):
            raise RetentionError('invalid ticket deletion proof')
    if "followups_fp" in target:
        fp = target["followups_fp"]
        if (category != "tenant-records" or not name.startswith("tickets:")
                or not isinstance(fp, str) or not re.fullmatch(r"[0-9a-f]{64}", fp)):
            raise RetentionError("fingerprint followup tidak valid")
    if name == "inbox:tenant":
        if (category != "tenant-records" or target.get("identity") != _INBOX_TARGET["identity"]
                or (fingerprint and target.get("fp") != _INBOX_TARGET["fp"])):
            raise RetentionError("target inbox tidak valid")
        return
    if category in FILE_CATEGORIES:
        if not FILE_CATEGORIES[category].fullmatch(name):
            raise RetentionError("nama target di luar kategori")
        identity = target.get("identity")
        if (not isinstance(identity, dict) or set(identity) != {"key", "sha256"}
            or identity["key"] != name or not isinstance(identity["sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", identity["sha256"])):
            raise RetentionError("identitas file tidak valid")
    else:
        table, sep, rid = name.partition(":")
        identity = target.get("identity")
        if table not in _tables(category) or not sep or not rid.isdigit() or int(rid) < 1:
            raise RetentionError("tabel/id target tidak valid")
        if not isinstance(identity, dict) or set(identity) != {"key", "born"}:
            raise RetentionError("identitas row tidak valid")
        if not isinstance(identity["born"], str) or not identity["born"]:
            raise RetentionError("waktu pembuatan row tidak valid")
        key = identity["key"]
        if table == "call_followup_events":
            if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key):
                raise RetentionError("event identity tidak valid")
        elif table == "calls":
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", key):
                raise RetentionError("call_id tidak valid")
        elif type(key) is not int or key != int(rid):
            raise RetentionError("PK row tidak valid")
    if fingerprint:
        fp = target.get("fp")
        size = 3 if category in FILE_CATEGORIES else 2
        kind = int if category in FILE_CATEGORIES else str
        if not isinstance(fp, list) or len(fp) != size or any(type(v) is not kind for v in fp):
            raise RetentionError("fingerprint target tidak valid")


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _journal_lock_path(journal: Path) -> Path:
    """Sidecar lock stabil untuk SATU identitas journal (SAFE-01).

    flock pada inode journal TIDAK bertahan melintasi os.rename (prune
    mengganti inode): writer yang membuka path lama lalu menulis setelah
    rename kehilangan entri di inode ter-unlink. Sidecar ini (nama tetap,
    se-direktori dengan journal) dipegang SEMUA jalur append/prune/scopes/
    replay SEBELUM inode journal dibuka, dan identitas inode diverifikasi
    ulang setelah lock — overlap tulis-vs-rename menjadi serial: kontensi =
    HOLD/retry bersih, tak pernah hilang diam-diam. Satu file lock + flock,
    di dalam modul journal ini (bukan framework baru).
    """
    return journal.parent / f".{journal.name}.lock"


class _LockedJournal:
    """fh journal + sidecar lock yang dilepas saat close.

    lock_fd None = read-only atas journal yang belum pernah ditulis: tak ada
    sidecar untuk dipegang (dan tak boleh dibuat) — tak ada penulis/pruner
    untuk dikoordinasi.
    """

    def __init__(self, fh, lock_fd: int | None):
        self._fh = fh
        self._lock_fd = lock_fd

    def __getattr__(self, name):
        return getattr(self._fh, name)

    def close(self) -> None:
        try:
            self._fh.close()
        finally:
            if self._lock_fd is not None:
                try:
                    fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
                finally:
                    os.close(self._lock_fd)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def _check_journal_boundary(journal: Path, store: Path, category: str) -> None:
    boundary = store.resolve() if category in FILE_CATEGORIES else store.resolve().parent
    if journal == boundary or boundary in journal.parents:
        raise RetentionError("journal harus di luar store sumber dan target restore")


def _open_journal(journal: str, store: Path | None, category: str, *, writable: bool = True):
    p = Path(journal)
    # SAFE-01: guard rantai unresolved DULU (tanpa resolve sebelum guard);
    # resolve hanya setelah guard lolos, dan identitas diverifikasi ulang
    # setelah sidecar lock dipegang.
    if any(q.is_symlink() for q in (p, *p.parents)):
        raise RetentionError("journal harus di luar store dan bukan symlink")
    if writable:
        missing = []
        parent = p.parent
        while True:
            try:
                exists = parent.exists()
            except OSError:
                exists = False
            if exists:
                break
            missing.append(parent)
            parent = parent.parent
        p.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        for directory in reversed(missing):
            _fsync_dir(directory.parent)
    lock_path = _journal_lock_path(p)
    if any(q.is_symlink() for q in (lock_path, *lock_path.parents)):
        raise RetentionError("journal lock path bukan rantai direktori biasa — HOLD")
    # CF02-READONLY: read-only NEVER creates the sidecar — `scopes`/ledger-preview
    # must not write to the filesystem. The sidecar is persistent (every
    # writer/pruner creates it before the first append/rename and never unlinks
    # it), so its absence means no writer/pruner has ever run here and there is
    # nothing to exclude; the journal-inode flock below still covers that inode.
    # When it does exist it is the SAME inode the writer holds, so the SH lock
    # still serialises reader vs append/prune.
    if writable:
        lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    else:
        try:
            lock_fd = os.open(lock_path, os.O_RDWR | os.O_NOFOLLOW)
        except FileNotFoundError:
            lock_fd = None
    try:
        if lock_fd is not None:
            lst = os.fstat(lock_fd)
            if not stat.S_ISREG(lst.st_mode) or lst.st_uid != os.geteuid() or lst.st_mode & 0o077:
                raise RetentionError("journal lock harus file biasa milik proses dengan mode 0600")
            try:
                fcntl.flock(lock_fd, (fcntl.LOCK_EX if writable else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            except BlockingIOError as e:
                raise RetentionError("journal sedang dipakai operasi lain — HOLD/retry") from e
        real = p.resolve()
    except Exception:
        if lock_fd is not None:
            os.close(lock_fd)
        raise
    if store is not None:
        try:
            _check_journal_boundary(real, store, category)
        except Exception:
            if lock_fd is not None:
                try:
                    fcntl.flock(lock_fd, fcntl.LOCK_UN)
                finally:
                    os.close(lock_fd)
            raise
    if writable:
        missing = []
        parent = real.parent
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        # Direktori sudah dibuat pra-lock dari rantai unresolved; ulangi
        # hanya bila resolve mengubah ejaan (tanpa menelan OSError baru).
        if missing:
            real.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            for directory in reversed(missing):
                _fsync_dir(directory.parent)
    elif not real.exists():
        if lock_fd is not None:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            finally:
                os.close(lock_fd)
        raise RetentionError("journal tidak ada; restore tidak boleh dibuka tanpa bukti")
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT if writable else os.O_RDONLY
    fd = os.open(real, flags | os.O_NOFOLLOW, 0o600)
    release_lock = True
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise RetentionError("journal harus file biasa milik proses dengan mode 0600")
        # SAFE-01: verifikasi identitas aktual setelah lock — path yang
        # di-resolve sebelum/saat lock harus menunjuk inode yang dibuka
        # (mendeteksi replace antara resolve dan open).
        try:
            cur = p.lstat()
        except FileNotFoundError:
            cur = None
        if cur is None or (cur.st_dev, cur.st_ino) != (st.st_dev, st.st_ino):
            raise RetentionError("journal berubah antara lock dan open — HOLD/retry")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if lock_fd is None:
            # CF03-FIRSTUSE: sebuah writer/pruner PERTAMA yang konkuren bisa
            # membuat sidecar lalu me-rename journal SETELAH ENOENT kita tetapi
            # SEBELUM kita mengunci inode ini — kita lalu memegang inode BARU
            # sementara pruner masih memiliki inode lama + sidecar, sehingga
            # lock EX sidecar tak lagi menyerialkan kita. Validasi ulang di
            # bawah kunci inode: bila sidecar sudah muncul, HOLD/retry — bukan
            # read tak terlindungi. Tetap read-only: hanya membuka sidecar yang
            # SUDAH ada (tanpa O_CREAT, tanpa tulis).
            try:
                probe = os.open(lock_path, os.O_RDONLY | os.O_NOFOLLOW)
            except FileNotFoundError:
                probe = None
            if probe is not None:
                os.close(probe)
                raise RetentionError("journal sidecar muncul saat read-only — HOLD/retry")
        fh = os.fdopen(fd, "a+" if writable else "r", encoding="utf-8")
        fd = None
        try:
            fh.seek(0)
            scopes = _read_ledger(fh.read())  # invalid ledger rejected before mutation
            # A source ledger restored inside an old snapshot is not authoritative,
            # even when replay points to a different target. Also applies to scopes.
            for source_category, _, source_store in scopes:
                _check_journal_boundary(real, Path(source_store), source_category)
            fh.seek(0)
            if writable:
                _fsync_dir(real.parent)
            release_lock = False
            return _LockedJournal(fh, lock_fd)
        except Exception:
            fh.close()
            raise
    finally:
        if fd is not None:
            os.close(fd)
        if release_lock and lock_fd is not None:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(lock_fd)


def _journal_now_iso() -> str:
    """Server timestamp journal: UTC nyata (tak bergantung TZ proses/test)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _journal(plan: dict, fh, event: str, op_id: str, **result) -> None:
    entry = {"journal_version": 2, "event": event, "op_id": op_id,
             "ts": _journal_now_iso(), "plan_id": plan["plan_id"],
             "policy_version": plan["policy_version"], "category": plan["category"], "tenant": plan["tenant"],
             "host": plan["host"], "store": plan["store"], "logical_delete": True, **result}
    fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    fh.flush()
    os.fsync(fh.fileno())


def _read_ledger(content: str) -> dict:
    """Validasi semua entri sebelum replay; completion kosong membatalkan intent."""
    operations: dict[str, dict] = {}
    try:
        for line in content.splitlines():
            if not line.strip():
                continue
            e = json.loads(line)
            if not isinstance(e, dict):
                raise RetentionError("entri journal bukan object")
            if e.get("journal_version") != 2:
                if e.get("deleted") == []:
                    continue
                if isinstance(e.get("pruned_scopes"), list):
                    continue
                raise RetentionError("journal legacy tanpa identitas stabil; perlu rekonsiliasi operator")
            if "pruned_scopes" in e:
                # RETENTION-04: tombstones are validated, never ignored. A valid
                # prune tombstone is journal_version 2 + event complete +
                # non-empty pruned_scopes list of "category/tenant/abs-store"
                # strings (store part is an absolute path, so split in 2).
                _tomb = e.get("pruned_scopes")
                if (e.get("journal_version") != 2 or e.get("event") != "complete"
                        or not isinstance(_tomb, list) or not _tomb):
                    raise RetentionError("entri tombstone prune tidak valid")
                for _s in _tomb:
                    _parts = _s.split("/", 2) if isinstance(_s, str) else []
                    if (len(_parts) != 3 or not _parts[0] or not _parts[1]
                            or not _parts[2].startswith("/")):
                        raise RetentionError("entri tombstone prune tidak valid")
                continue
            category, tenant, source = e["category"], e["tenant"], e["store"]
            if category not in CATEGORIES or not isinstance(tenant, str):
                raise RetentionError("scope journal tidak valid")
            if ((category == "demo-transcript" and tenant != "platform")
                or (category == "tenant-records" and not UUID_RE.fullmatch(tenant))
                or (category in FILE_CATEGORIES and tenant != "host" and not UUID_RE.fullmatch(tenant))):
                raise RetentionError("tenant journal tidak valid")
            if not isinstance(source, str) or not Path(source).is_absolute() or os.path.normpath(source) != source:
                raise RetentionError("source store journal tidak valid")
            if ((category in FILE_CATEGORIES and Path(source).name != "recordings")
                or (category not in FILE_CATEGORIES and Path(source).suffix != ".db")):
                raise RetentionError("source store di luar kategori")
            if e["policy_version"] != POLICY_VERSION or not re.fullmatch(r"[a-f0-9]{64}", e["plan_id"]):
                raise RetentionError("versi/plan journal tidak valid")
            op_id = e["op_id"]
            if not isinstance(op_id, str) or not re.fullmatch(r"[a-f0-9]{32}", op_id):
                raise RetentionError("operation journal tidak valid")
            scope = (category, tenant, source)
            if e["event"] == "intent":
                if op_id in operations or not isinstance(e.get("targets"), list):
                    raise RetentionError("intent journal duplikat/tidak valid")
                for target in e["targets"]:
                    _validate_target(target, category)
                if len({t["id"] for t in e["targets"]}) != len(e["targets"]):
                    raise RetentionError("target intent duplikat")
                operations[op_id] = {"scope": scope, "targets": e["targets"], "complete": False}
            elif e["event"] == "complete":
                op = operations.get(op_id)
                deleted = e["deleted"]
                if (op is None or op["complete"] or op["scope"] != scope or not isinstance(deleted, list)
                    or any(not isinstance(n, str) for n in deleted)
                    or not set(deleted) <= {t["id"] for t in op["targets"]}):
                    raise RetentionError("completion journal tidak cocok dengan intent")
                op["targets"] = [t for t in op["targets"] if t["id"] in deleted]
                op["complete"] = True
            else:
                raise RetentionError("event journal tidak valid")
    except (KeyError, TypeError, ValueError) as e:
        raise RetentionError("journal terpotong atau struktur tidak valid") from e
    scopes: dict[tuple, list] = {}
    for op in operations.values():
        targets = scopes.setdefault(op["scope"], [])
        for target in op["targets"]:
            if target not in targets:
                targets.append(target)
    for _scope, _targets in scopes.items():
        _targets.sort(key=lambda t: json.dumps(t, sort_keys=True))
    return scopes


def journal_scopes(journal: str) -> list[dict]:
    with _open_journal(journal, None, "", writable=False) as fh:
        scopes = _read_ledger(fh.read())
    return [{"category": c, "tenant": t, "source_store": s, "targets": len(targets)}
            for (c, t, s), targets in scopes.items() if targets]


def reapply(journal: str, category: str, tenant: str, *, root: str | None = None, db: str | None = None,
            source_store: str | None = None, max_items: int = 500, max_seconds: float = 60.0,
            allow_absent_root: bool = False) -> list[dict]:
    """Replay hanya identitas terhapus/intent belum selesai dari SATU scope eksplisit.
    Source-store boleh dipetakan ke path restore baru; tidak pernah ditulis kembali.
    Semua ledger divalidasi sebelum mutasi. Tidak ada preview kategori-wide."""
    _check_tenant(category, tenant)
    if max_items < 1:
        raise RetentionError("max-items replay harus positif")
    store = _store_for(category, root, db, allow_absent_root=allow_absent_root)
    source = source_store or str(store)
    if not Path(source).is_absolute() or os.path.normpath(source) != source:
        raise RetentionError("source-store harus path absolut normal")
    if ((category in FILE_CATEGORIES and Path(source).name != "recordings")
        or (category not in FILE_CATEGORIES and Path(source).suffix != ".db")):
        raise RetentionError("source-store di luar kategori")
    with _open_journal(journal, store, category, writable=False) as fh:
        scopes = _read_ledger(fh.read())
        return _replay_scoped(scopes, category, tenant, store, source, max_items, max_seconds,
                              allow_absent_root=allow_absent_root)


def _replay_scoped(scopes: dict, category: str, tenant: str, store: Path, source: str,
                   max_items: int, max_seconds: float, *, allow_absent_root: bool = False) -> list[dict]:
    if (category, tenant, source) not in scopes:
        if any(c == category and t == tenant for c, t, _ in scopes):
            raise RetentionError("source-store tidak cocok dengan scope journal")
        raise RetentionError("scope category/tenant/source-store tidak ditemukan dalam journal")
    targets = scopes[(category, tenant, source)]
    deadline = time.monotonic() + max(0.0, max_seconds)
    result = {"category": category, "tenant": tenant, "store": str(store), "source_store": source,
              "scope_found": True, "deleted": [], "already_absent": [], "skipped": [], "errors": [], "remaining": 0}
    if allow_absent_root and not store.exists():
        result.update(status="absent_root_verified", absence_verified=True,
                      already_absent=[target["id"] for target in targets])
        return [result]
    if not targets:
        result["status"] = "no_recorded_deletions"
        return [result]
    # Validasi ulang hanya identitas asal; rowid/fp baru dari store hasil restore.
    for start in range(0, len(targets), max_items):
        if time.monotonic() >= deadline:
            result["remaining"] += len(targets) - start
            break
        selected = []
        batch = targets[start:start + max_items]
        if category in FILE_CATEGORIES:
            for target in batch:
                reason, fp = _file_reason(store, target["id"], category, time.time(), DEFAULT_GUARD_S)
                if reason == "already_absent":
                    result["already_absent"].append(target["id"])
                elif reason:
                    result["skipped"].append({"id": target["id"], "reason": reason})
                elif _file_identity(store, target["id"]) != target["identity"]:
                    result["skipped"].append({"id": target["id"], "reason": "identity_mismatch"})
                else:
                    selected.append({"id": target["id"], "fp": fp, "identity": target["identity"]})
        else:
            with _ro(store) as conn:
                for target in batch:
                    if target["id"] == "inbox:tenant":
                        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                        present = existing & _INBOX_TABLES
                        if not present:
                            # D-24: store yang tidak pernah punya inbox WhatsApp Web
                            # (schema inbox SQLite dihapus; inbox kini stateless di
                            # Supabase dengan cascade per tenant) tidak punya baris
                            # untuk dihapus di sini — catat sebagai sudah-absent,
                            # bukan HOLD yang menggantung selamanya.
                            result["already_absent"].append("inbox:tenant")
                        elif present != _INBOX_TABLES:
                            # Sebagian tabel ada = cakupan tidak diketahui → tetap HOLD.
                            result["errors"].append({"id": "inbox:tenant", "error": "incomplete_inbox_schema"})
                        else:
                            selected.append(dict(_INBOX_TARGET))
                        continue
                    table = target["id"].partition(":")[0]
                    identity = target["identity"]
                    if 'ticket_delete' in target:
                        _replay_ticket_delete(store, tenant, target, result)
                        continue
                    if table == "calls":
                        match = conn.execute("SELECT rowid FROM calls WHERE tenant_id=? AND call_id=?",
                                             (tenant, identity["key"])).fetchone()
                        ids = [match[0]] if match else []
                    elif table == "call_followup_events":
                        matches = [r for r in _rows(conn, table, category, tenant)
                                   if _row_identity(table, r) == identity]
                        if len(matches) > 1:
                            result["skipped"].append({"id": target["id"], "reason": "ambiguous_identity"})
                            continue
                        if not matches:
                            # An older backup may contain the ticket which was
                            # manually deleted in the source. Do not discard its
                            # dedupe record or claim it was absent on replay.
                            linked = conn.execute(
                                "SELECT e.rowid, e.created_at, t.status, e.call_id || char(0) || e.event_id, "
                                "NULL, e.created_at FROM call_followup_events e JOIN tickets t "
                                "ON t.id=e.ticket_id AND t.tenant_id=e.tenant_id AND t.call_id=e.call_id "
                                "WHERE e.tenant_id=?", (tenant,)).fetchall()
                            if any(_row_identity(table, r) == identity for r in linked):
                                result["skipped"].append({"id": target["id"], "reason": "linked_ticket_requires_review"})
                                continue
                        ids = [matches[0][0]] if matches else []
                    else:
                        ids = [identity["key"]]
                    rows = _rows(conn, table, category, tenant, ids) if ids else []
                    row = rows[0] if rows else None
                    if row is None:
                        result["already_absent"].append(target["id"])
                    elif _row_identity(table, row) != identity:
                        result["skipped"].append({"id": target["id"], "reason": "identity_mismatch"})
                    elif (reason := _row_reason(table, row, time.time(), DEFAULT_GUARD_S)):
                        result["skipped"].append({"id": target["id"], "reason": reason})
                    else:
                        item = {"id": f"{table}:{row[0]}", "fp": [str(row[1]), str(row[2])],
                                "identity": identity}
                        if "followups_fp" in target:
                            item["followups_fp"] = target["followups_fp"]
                        selected.append(item)
        if selected:
            # Ledger asal sudah durable dan terkunci; replay tidak membuat scope
            # inspeksi baru atau menulis ulang bukti sumber. Tetap validasi target ulang.
            res = {"deleted": [], "already_absent": [], "skipped": [], "errors": [], "remaining": 0}
            _apply_targets(store, category, tenant, selected, DEFAULT_GUARD_S, deadline, res, None)
            for key in ("deleted", "already_absent", "skipped", "errors"):
                result[key] += res[key]
            result["remaining"] += res["remaining"]
    return [result]


@contextlib.contextmanager
def ticket_deletion_intent(tenant: str, ticket_id: int, *, journal: str | None = None):
    """Authenticated staff delete: fsync privacy intent before touching local data.

    The API supplies the verified tenant. No implicit journal directory is
    allowed: operators must bind the same authority used by backup/restore.
    """
    from src import storage
    _check_tenant('tenant-records', tenant)
    if journal is None:
        root = os.environ.get('PRIVACY_JOURNAL_DIR', '').strip()
        if not root or not Path(root).is_absolute():
            raise RetentionError('ticket deletion journal unavailable')
        journal = str(Path(root) / f'{tenant}.jsonl')
    store = Path(storage.DB_PATH).resolve()
    with storage._conn() as c:
        row = c.execute('SELECT * FROM tickets WHERE id=? AND tenant_id=?', (ticket_id, tenant)).fetchone()
        if not row:
            yield False
            return
        call_hash, source_hash = storage._ticket_deletion_hashes(c, row)
        target = {'id': f'tickets:{ticket_id}', 'identity': {'key': ticket_id, 'born': row['created_at']},
                  'ticket_delete': {'call_hash': call_hash, 'source_hash': source_hash}}
    plan = {'policy_version': POLICY_VERSION, 'category': 'tenant-records', 'tenant': tenant,
            'host': socket.gethostname(), 'store': str(store), 'targets': [target]}
    plan['plan_id'] = _plan_id(plan)
    with _open_journal(journal, store, 'tenant-records') as fh:
        if os.environ.get('PRIVACY_JOURNAL_DIR'):
            # D-24: lh_migration dihapus — journal privacy tidak lagi ditahan migrasi.
            pass
        op = uuid.uuid4().hex
        _journal(plan, fh, 'intent', op, targets=[target])
        yield True  # host may now obtain the same deletion from the tenant container
        result = {'deleted': [], 'already_absent': [], 'skipped': [], 'errors': [], 'remaining': 0}
        _replay_ticket_delete(store, tenant, target, result)
        if result['skipped'] or result['errors']:
            # Keep the durable intent so restore cannot silently undo a
            # deletion whose dispatch or storage result needs reconciliation.
            raise RetentionError('ticket deletion requires reconciliation')
        _journal(plan, fh, 'complete', op, deleted=[target['id']])


def delete_ticket_authorized(tenant: str, ticket_id: int, *, journal: str | None = None) -> bool:
    with ticket_deletion_intent(tenant, ticket_id, journal=journal) as found:
        return found


def _replay_ticket_delete(store: Path, tenant: str, target: dict, result: dict) -> None:
    """Replay only this recorded ticket identity, including its message drafts."""
    from src import storage
    proof, identity = target['ticket_delete'], target['identity']
    with sqlite3.connect(str(store), timeout=5) as c:
        c.row_factory = sqlite3.Row
        c.execute('BEGIN IMMEDIATE')
        c.execute(storage.TICKET_TOMBSTONES_SCHEMA)
        row = c.execute('SELECT * FROM tickets WHERE id=? AND tenant_id=?', (identity['key'], tenant)).fetchone()
        if row and (row['created_at'] != identity['born'] or storage._ticket_deletion_hashes(c, row)
                    != (proof['call_hash'], proof['source_hash'])):
            result['skipped'].append({'id': target['id'], 'reason': 'identity_mismatch'})
            return
        try:
            if row:
                storage._delete_ticket_locked(c, row['id'], db_path=store)
            c.execute('INSERT OR IGNORE INTO ticket_request_tombstones(tenant_id,call_hash,source_hash) VALUES (?,?,?)',
                       (tenant, proof['call_hash'], proof['source_hash']))
        except ValueError:
            c.rollback()
            result['skipped'].append({'id': target['id'], 'reason': 'dispatch_in_progress'})
            return
        result['deleted' if row else 'already_absent'].append(target['id'])


# ---------- CLI ------------------------------------------------------------------

def _resolve_policy_active(*, tenant: str, db: Path, verified_by: str = "",
                           receipt: str = "", attest_inactive: bool = False) -> bool:
    """Binding lifecycle kanonis untuk CLI operator (DP-R1).

    Kanonis = tabel `tenants` aktual di store operasional (id/tenant_id +
    owner_id + status, seperti public.tenants(id,owner_id,status) di skema
    CP) bila ada: status active/draft/provisioning/awaiting_qr/expired =
    HOLD; deleted/closed/inactive = jalan     (dievaluasi ulang saat apply);
    suspended/unknown/missing = HOLD (suspend saja TIDAK membuktikan akun
    dihapus/nonaktif — suspend = status operasional sementara, bukan
    permintaan hapus terverifikasi). Tanpa sumber kanonis = HOLD — kwarg
    lama attest_inactive diterima lalu diabaikan (kompatibilitas replay
    kontrak lama; boolean bypass telah dihapus DP03-R1). TIDAK PERNAH
    bool/nama pemanggil saja. verified_by/receipt diterima untuk audit
    (operator-bound), bukan bukti.
    """
    status = _canonical_account_status(tenant=tenant, db=db)
    if status is None or status in ("unknown_tenant", "unknown_status"):
        raise RetentionError(
            "tanpa binding lifecycle kanonis (tabel tenants id/owner_id/status) — HOLD")
    if status in ("active", "draft", "provisioning", "awaiting_qr", "expired",
                  "suspended"):
        raise RetentionError(f"status kanonis {status} bukan deleted/closed/inactive — purge ditahan")
    if status in ("deleted", "closed", "inactive"):
        return False
    raise RetentionError(f"status kanonis tak dikenal ({status}) — HOLD")


def _register_request_cmd(a) -> int:
    """DATA-POLICY DP03-R1 / RETENTION-04 SAFE-01: operator terproteksi
    mendaftarkan verified deletion via modul kanonis (kontrak
    data-runtime04-1: tenant + owner_id eksplisit + verified_by + receipt).

    Tanpa modul kanonis = HOLD bersih (rc 3). Tidak pernah menulis otoritas
    lokal SQLite-tenants dan tidak pernah memakai boolean bypass. Timestamp =
    jam server saat pencatatan (first-write-wins idempoten, di sisi kanonis).
    """
    return _canonical_register_cmd(a)


def _canonical_register_cmd(a) -> int:
    """RETENTION-04: register via modul kanonis (kontrak data-runtime04-1).

    Tanpa modul = HOLD bersih (rc 3). Tidak pernah menulis otoritas lokal.
    """
    cp = _cp_adapter()
    if cp is None:
        print(json.dumps({"status": "aborted", "error": "RetentionError",
                          "message": "modul kanonis src.control_plane.data_policy belum "
                                     "tersedia — HOLD (integrasi DATA-R04-INTEGRATE)"},
                         ensure_ascii=False))
        return 3
    try:
        rec = cp.register_verified_deletion(
            tenant=a.tenant, owner_id=a.owner_id,
            verified_by=a.verified_by, receipt=a.receipt)
        print(json.dumps({"status": "registered", **rec}, ensure_ascii=False))
        return 0
    except (PermissionError, ValueError, RuntimeError) as e:
        print(json.dumps({"status": "aborted", "error": type(e).__name__, "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3


def _cmd_canonical_preview(a) -> int:
    from src import storage

    try:
        plan = policy_preview_canonical(
            tenant=a.tenant, db=(a.db if a.db else str(storage.DB_PATH)),
            guard_s=a.guard_s, max_items=a.max_items)
        if a.out:
            Path(a.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({k: plan[k] for k in ("plan_id", "category", "tenant", "host", "store", "summary")}
                         | {"canonical_authority": plan["canonical_authority"]}, ensure_ascii=False))
        return 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3


def _cmd_canonical_apply(a) -> int:
    try:
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        res = policy_apply_canonical(
            plan, tenant=a.tenant,
            max_items=a.max_items, max_seconds=a.max_seconds, journal=a.journal)
        print(json.dumps({"plan_id": plan["plan_id"], **{k: (len(v) if isinstance(v, list) else v)
                                                        for k, v in res.items() if k != "canonical_revalidated"},
                          "canonical_revalidated": res.get("canonical_revalidated")}, ensure_ascii=False))
        return 2 if res["errors"] or res["skipped"] or res["remaining"] else 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3
    except (OSError, UnicodeError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "error", "error": type(e).__name__}), file=sys.stdout)
        return 2


def _cmd_policy_preview(a) -> int:
    from src import storage

    try:
        db = _resolve_db(a.db if a.db else str(storage.DB_PATH))
        active = _resolve_policy_active(tenant=a.tenant, db=db)
        plan = policy_preview_tenant_records(
            tenant=a.tenant, db=str(db), active=active,
            guard_s=a.guard_s, max_items=a.max_items)
        if a.out:
            Path(a.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({k: plan[k] for k in ("plan_id", "category", "tenant", "host", "store", "summary")}
                         | {"retention_policy": plan["retention_policy"]}, ensure_ascii=False))
        return 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3


def _cmd_policy_apply(a) -> int:
    from src import storage

    try:
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        db_arg = plan.get("store")
        db = _resolve_db(db_arg if isinstance(db_arg, str) else str(storage.DB_PATH))
        active = _resolve_policy_active(tenant=a.tenant, db=db)
        res = policy_apply_tenant_records(
            plan, tenant=a.tenant, active=active,
            max_items=a.max_items, max_seconds=a.max_seconds, journal=a.journal)
        print(json.dumps({"plan_id": plan["plan_id"], **{k: (len(v) if isinstance(v, list) else v)
                                                        for k, v in res.items()}}, ensure_ascii=False))
        return 2 if res["errors"] or res["skipped"] or res["remaining"] else 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3
    except (OSError, UnicodeError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "error", "error": type(e).__name__}), file=sys.stdout)
        return 2


def _cmd_log_preview(a) -> int:
    from src.policy_metadata import TECHNICAL_LOG_RETENTION_DAYS as _log_days

    try:
        try:
            days = float(a.days)
        except (TypeError, ValueError):
            raise RetentionError("days log bukan angka valid — HOLD")
        if days != float(_log_days):
            raise RetentionError(
                f"--days {a.days!r} != retensi kanonis {_log_days} — HOLD")
        inv = preview_technical_log_retention(root=a.root, days=a.days)
        for c in inv["candidates"]:
            c["fp"] = _log_fp(Path(inv["root"]) / c["id"],
                              (Path(inv["root"]) / c["id"]).lstat())
        plan = {"plan_version": 2, "category": "technical-log",
                "root": inv["root"], "days": inv["days"], "cutoff": inv["cutoff"],
                "candidates": inv["candidates"], "skipped": inv["skipped"]}
        plan["plan_id"] = _plan_id(plan)
        if a.out:
            Path(a.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"plan_id": plan["plan_id"], "root": plan["root"],
                          "eligible": len(plan["candidates"]),
                          "skipped": len(plan["skipped"])}, ensure_ascii=False))
        return 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3


def _cmd_log_apply(a) -> int:
    try:
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        res = apply_technical_log_retention(plan, root=a.root, max_items=a.max_items)
        print(json.dumps({"plan_id": plan["plan_id"], **{k: (len(v) if isinstance(v, list) else v)
                                                        for k, v in res.items()}}, ensure_ascii=False))
        return 2 if res["errors"] or res["skipped"] or res["remaining"] else 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3
    except (OSError, UnicodeError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "error", "error": type(e).__name__}), file=sys.stdout)
        return 2


def _cmd_ledger_preview(a) -> int:
    try:
        inv = preview_ledger_purge(journal=a.journal, backup_dir=a.backup_dir)
        print(json.dumps(inv, ensure_ascii=False))
        holds = sum(1 for s in inv["scopes"] if not s.get("purge"))
        return 0 if not inv["scopes"] or holds == len(inv["scopes"]) else 1
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3
    except (OSError, UnicodeError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "error", "error": type(e).__name__}), file=sys.stdout)
        return 2


def _cmd_snapshot_preview(a) -> int:
    """DATA-POLICY DP03-R2: preview snapshot purge 30 hari per-snapshot (read-only).

    Membaca manifest final via cmd_retention_check yang sama (tiap run snapshot
    dilaporkan terpisah dengan umur dari created_at manifest); EXPIRED =
    kandidat purge owner/OPS, HOLD/UNKNOWN = ditahan. TIDAK menghapus apa pun."""
    import deploy.vn_backup as _vb

    class _A:
        days = a.days

    rc = _vb.cmd_retention_check(_A())
    print(json.dumps({"cmd": "snapshot-preview", "days": a.days,
                      "rc": rc,
                      "note": "EXPIRED=kandidat purge owner/OPS; HOLD/UNKNOWN=ditahan; tanpa hapus"},
                     ensure_ascii=False))
    return rc


def _cmd_snapshot_apply(a) -> int:
    """DATA-POLICY DP03-R2/RETENTION-04: apply snapshot purge destruktif guarded.

    Mendelegasikan ke deploy.vn_backup.cmd_retention_apply: hanya unit
    EXPIRED terverifikasi (manifest final valid + fingerprint cocok) yang
    dihapus; HOLD apapun = abort penuh tanpa hapus. rc diteruskan apa adanya
    (0 = dihapus/idempoten-ok, 2 = HOLD/unknown, 1 = gagal).
    """
    import deploy.vn_backup as _vb

    class _A:
        days = a.days

    rc = _vb.cmd_retention_apply(_A())
    print(json.dumps({"cmd": "snapshot-apply", "days": a.days, "rc": rc,
                      "note": "EXPIRED terverifikasi dihapus; HOLD=ditahan tanpa hapus"},
                     ensure_ascii=False))
    return rc


def _cmd_ledger_apply(a) -> int:
    """DATA-POLICY DP03-R2/RETENTION-04: apply purge ledger destruktif guarded.

    Recompute eligibilitas segar di bawah exclusive lock via _ledger_prune_scopes
    (payload preview apapun dari pemanggil TIDAK dipercaya — preview ulang di
    dalam lock; new row scope apapun / backup baru = HOLD; hanya full-eligible
    snapshot yang di-prune). Server clock nyata; knob --now dihapus (pengujian
    deterministik memakai fixture timestamp lama).
    """
    return _ledger_prune_scopes(journal=a.journal, backup_dir=a.backup_dir)


def _ledger_prune_scopes(*, journal: str, backup_dir: str | None = None) -> int:
    """Tulis ulang journal tanpa baris scope eligible (RETENTION-04 race-safe).

    Seluruh keputusan direcompute SEGAR di bawah dua lock berurutan tetap:
    fd operasi backup (EX, dari SEBELUM keputusan awal sampai rename/finally)
    lalu sidecar journal exclusive di dalamnya. Kooperatif cmd_backup tak
    bisa membuat manifest setelah probe; unkooperatif terdeteksi rescan
    segar setelah tmp-fsync. Tulis atomic (tmp+rename+fsync). New row scope
    apapun / backup baru / invalid = HOLD tanpa tulis. Gagal tulis = journal
    lama utuh + replay terbaca. Lock dilepas TANPA unlink (inode persisten).
    """
    jp_unresolved = Path(journal)
    for q in (jp_unresolved, *jp_unresolved.parents):
        try:
            st = q.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(st.st_mode):
            print(json.dumps({"status": "aborted", "error": "RetentionError",
                              "message": "journal path symlink — HOLD"}, ensure_ascii=False))
            return 3
    jp = jp_unresolved.resolve()
    op_fd = None
    if backup_dir is not None:
        res = _open_backup_op_lock_held(backup_dir)
        op_fd = res[0]
        if op_fd is None:
            print(json.dumps({"status": "no_op",
                              "message": f"backup sedang berjalan ({res[1]}) — HOLD, journal lama utuh"},
                             ensure_ascii=False))
            return 0
    try:
        with _open_journal(str(jp), None, "", writable=True) as fh:
            content = fh.read()
            try:
                inv = _decide_ledger_purge(content=content, journal=str(jp),
                                           backup_dir=backup_dir)
            except RetentionError as e:
                print(json.dumps({"status": "aborted", "error": "RetentionError",
                                  "message": str(e)}, ensure_ascii=False))
                return 3
            eligible = [s for s in inv["scopes"] if s.get("purge")]
            held = [s for s in inv["scopes"] if not s.get("purge")]
            if not inv["scopes"] or not eligible:
                print(json.dumps({"status": "no_op", "eligible": len(eligible),
                                  "held": len(held),
                                  "message": "tidak ada scope ledger eligible — HOLD semua"},
                                 ensure_ascii=False))
                return 0
            if held:
                # RETENTION-04 race (a): unrelated-scope row landed after the
                # operator's preview — pruning the eligible subset now would
                # strand a partial journal. HOLD everything, keep all rows.
                print(json.dumps({"status": "no_op", "eligible": len(eligible),
                                  "held": len(held),
                                  "message": "scope lain HOLD — prune parsial ditolak, semua baris dipertahankan"},
                                 ensure_ascii=False))
                return 0
            targets = {(s["scope"]["category"], s["scope"]["tenant"],
                        s["scope"]["source_store"]) for s in eligible}
            scopes_seen: set = set()
            drop = 0
            for line in content.splitlines():
                if not line.strip():
                    continue
                e = json.loads(line)
                scope = (e.get("category"), e.get("tenant"), e.get("store"))
                scopes_seen.add(scope)
                if scope in targets:
                    drop += 1
            if scopes_seen != targets:
                raise RetentionError(
                    "scope berubah sejak evaluasi — HOLD, tak ada yang di-prune")
            if drop == 0:
                print(json.dumps({"status": "no_op",
                                  "message": "scope eligible tak ditemukan di journal"},
                                 ensure_ascii=False))
                return 0
            if backup_dir is not None:
                recheck = _scan_backup_dependency(backup_dir)
                if recheck != inv["surviving_backup_dependency"]:
                    print(json.dumps({"status": "no_op",
                                      "message": "dependensi backup berubah selama prune — HOLD, journal lama utuh"},
                                     ensure_ascii=False))
                    return 0
            keep_text = ""
            tombstone = {"journal_version": 2, "event": "complete",
                        "pruned_scopes": sorted(f"{c}/{t}/{s}" for (c, t, s) in targets),
                        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "note": "ledger prune tombstone (baris scope eligible usai 37d+tanpa-dependensi)"}
            new_text = keep_text + json.dumps(tombstone, ensure_ascii=False) + "\n"
            tmp = jp.parent / f".ledger-prune-{os.getpid()}.tmp"
            tfd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                with os.fdopen(tfd, "w", encoding="utf-8") as tf:
                    tfd = None
                    tf.write(new_text)
                    tf.flush()
                    os.fsync(tf.fileno())
                if backup_dir is not None:
                    commit_check = _scan_backup_dependency(backup_dir)
                    if commit_check != inv["surviving_backup_dependency"]:
                        print(json.dumps({"status": "no_op",
                                          "message": "dependensi backup berubah di jendela commit — HOLD, journal lama utuh"},
                                         ensure_ascii=False))
                        return 0
                os.rename(tmp, jp)
                _fsync_dir(jp.parent)
            finally:
                if tfd is not None:
                    os.close(tfd)
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    except (OSError, RetentionError, ValueError) as e:
        print(json.dumps({"status": "aborted", "error": type(e).__name__, "message": str(e)},
                         ensure_ascii=False))
        return 3
    finally:
        if op_fd is not None:
            import deploy.vn_backup as _vb2

            _vb2._release_backup_op_lock(op_fd)
    print(json.dumps({"status": "pruned", "scopes": len(targets), "lines_dropped": drop}, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.retention", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("preview", "apply"):
        sp = sub.add_parser(name)
        sp.add_argument("--tenant", required=True)
        sp.add_argument("--category", required=True, choices=CATEGORIES)
        sp.add_argument("--max-items", type=int, default=500)
    pv = sub.choices["preview"]
    pv.add_argument("--root")
    pv.add_argument("--db")
    pv.add_argument("--guard-s", type=int, default=DEFAULT_GUARD_S)
    pv.add_argument("--allow-absent-root", action="store_true",
                    help="verifikasi dan catat recordings absen (snapshot mengecualikan rekaman)")
    pv.add_argument("--out", help="tulis plan JSON (identitas+fingerprint saja)")
    ap_ = sub.choices["apply"]
    ap_.add_argument("--plan", required=True)
    ap_.add_argument("--max-seconds", type=float, default=60.0)
    # Wajib eksplisit: jurnal di dalam store yang di-backup ikut mundur saat restore
    # (tests/test_retention_restore.py) — lokasi ditentukan handoff-backup.md.
    ap_.add_argument("--journal", required=True)
    rp = sub.add_parser("reapply", help="setelah restore: terapkan ulang jurnal sebelum akses dibuka")
    rp.add_argument("--journal", required=True)
    rp.add_argument("--tenant", required=True)
    rp.add_argument("--category", required=True, choices=CATEGORIES)
    rp.add_argument("--root")
    rp.add_argument("--db")
    rp.add_argument("--source-store", help="path store asli dalam journal bila target restore berbeda")
    rp.add_argument("--allow-absent-root", action="store_true",
                    help="verifikasi dan catat recordings absen; ledger dan exact scope tetap wajib")
    rp.add_argument("--max-items", type=int, default=500)
    rp.add_argument("--max-seconds", type=float, default=60.0)
    scopes = sub.add_parser("scopes", help="daftar scope journal yang perlu replay, read-only")
    scopes.add_argument("--journal", required=True)
    pp = sub.add_parser("policy-preview", help="kanonis: preview purge tenant via otoritas kanonis (read-only, default operatif)")
    pp.add_argument("--tenant", required=True)
    pp.add_argument("--db")
    pp.add_argument("--guard-s", type=int, default=DEFAULT_GUARD_S)
    pp.add_argument("--max-items", type=int, default=500)
    pp.add_argument("--out", help="tulis plan JSON (identitas+fingerprint saja)")
    pp.set_defaults(func=_cmd_canonical_preview)
    pa = sub.add_parser("policy-apply", help="kanonis: apply plan policy-preview (revalidasi otoritas segar)")
    pa.add_argument("--tenant", required=True)
    pa.add_argument("--plan", required=True)
    pa.add_argument("--journal", required=True)
    pa.add_argument("--max-items", type=int, default=500)
    pa.add_argument("--max-seconds", type=float, default=60.0)
    pa.set_defaults(func=_cmd_canonical_apply)
    rr = sub.add_parser("register-request", help="kanonis: daftarkan verified deletion (operator, owner eksplisit, server timestamp)")
    rr.add_argument("--tenant", required=True)
    rr.add_argument("--owner-id", required=True)
    rr.add_argument("--db")
    rr.add_argument("--verified-by", required=True)
    rr.add_argument("--receipt", required=True)
    rr.set_defaults(func=_register_request_cmd)
    cp = sub.add_parser("canonical-register", help="RETENTION-04: register verified deletion via modul kanonis (CONTROL-04 provenance)")
    cp.add_argument("--tenant", required=True)
    cp.add_argument("--owner-id", required=True)
    cp.add_argument("--verified-by", required=True)
    cp.add_argument("--receipt", required=True)
    cp.set_defaults(func=_canonical_register_cmd)
    cx = sub.add_parser("canonical-preview", help="RETENTION-04: preview purge tenant via otoritas kanonis (read-only)")
    cx.add_argument("--tenant", required=True)
    cx.add_argument("--db")
    cx.add_argument("--guard-s", type=int, default=DEFAULT_GUARD_S)
    cx.add_argument("--max-items", type=int, default=500)
    cx.add_argument("--out", help="tulis plan JSON (identitas+fingerprint saja)")
    cx.set_defaults(func=_cmd_canonical_preview)
    ca = sub.add_parser("canonical-apply", help="RETENTION-04: apply plan canonical-preview (revalidasi otoritas segar)")
    ca.add_argument("--tenant", required=True)
    ca.add_argument("--plan", required=True)
    ca.add_argument("--journal", required=True)
    ca.add_argument("--max-items", type=int, default=500)
    ca.add_argument("--max-seconds", type=float, default=60.0)
    ca.set_defaults(func=_cmd_canonical_apply)
    lp = sub.add_parser("log-preview", help="DATA-POLICY DP-R1: inventaris + plan log teknis >--days (read-only)")
    lp.add_argument("--root", required=True)
    lp.add_argument("--days", type=float, default=14)
    lp.add_argument("--out", help="tulis plan JSON (identitas+fingerprint saja)")
    lp.set_defaults(func=_cmd_log_preview)
    la = sub.add_parser("log-apply", help="DATA-POLICY DP-R1: apply plan log-preview (guarded)")
    la.add_argument("--plan", required=True)
    la.add_argument("--root")
    la.add_argument("--max-items", type=int, default=500)
    la.set_defaults(func=_cmd_log_apply)
    gp = sub.add_parser("ledger-preview", help="DATA-POLICY DP-R1: keputusan purge ledger dari inventaris aktual (read-only)")
    gp.add_argument("--journal", required=True)
    gp.add_argument("--backup-dir", help="BACKUP_DIR manifest aktual untuk dependensi surviving backup")
    gp.set_defaults(func=_cmd_ledger_preview)
    ga = sub.add_parser("ledger-apply", help="DATA-POLICY DP03-R2: prune scope ledger eligible guarded (journal locking)")
    ga.add_argument("--journal", required=True)
    ga.add_argument("--backup-dir", help="BACKUP_DIR manifest aktual untuk dependensi surviving backup")
    ga.set_defaults(func=_cmd_ledger_apply)
    sp = sub.add_parser("snapshot-preview", help="DATA-POLICY DP03-R2: inventaris retensi snapshot 30 hari per-snapshot (read-only)")
    sp.add_argument("--days", type=float, default=30)
    sp.set_defaults(func=_cmd_snapshot_preview)
    sa = sub.add_parser("snapshot-apply", help="DATA-POLICY DP03-R2: apply snapshot purge guarded (fail-closed, tanpa hapus otomatis)")
    sa.add_argument("--days", type=float, default=30)
    sa.set_defaults(func=_cmd_snapshot_apply)
    a = ap.parse_args(argv)
    if hasattr(a, "func"):
        return a.func(a)
    try:
        if a.cmd == "reapply":
            runs = reapply(a.journal, a.category, a.tenant, root=a.root, db=a.db, source_store=a.source_store,
                           max_items=a.max_items, max_seconds=a.max_seconds, allow_absent_root=a.allow_absent_root)
            print(json.dumps([{k: (len(v) if isinstance(v, list) else v) for k, v in r.items()} for r in runs],
                             ensure_ascii=False))
            return 2 if any(r["errors"] or r["skipped"] or r["remaining"] for r in runs) else 0
        if a.cmd == "scopes":
            print(json.dumps(journal_scopes(a.journal), ensure_ascii=False))
            return 0
        if a.cmd == "preview":
            plan = preview(a.category, a.tenant, a.root, a.db, a.guard_s, a.max_items,
                           allow_absent_root=a.allow_absent_root)
            if a.out:
                Path(a.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
            print(json.dumps({k: plan[k] for k in ("plan_id", "category", "tenant", "host", "store", "summary")},
                             ensure_ascii=False))
            return 0
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        res = apply(plan, a.category, a.tenant, a.max_items, a.max_seconds, a.journal)
        print(json.dumps({"plan_id": plan["plan_id"], **{k: (len(v) if isinstance(v, list) else v)
                                                       for k, v in res.items()}}, ensure_ascii=False))
        return 2 if res["errors"] or res["skipped"] or res["remaining"] else 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)}, ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3
    except (OSError, sqlite3.Error, UnicodeError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "error", "error": type(e).__name__}), file=sys.stdout)
        return 2


if __name__ == "__main__":
    sys.exit(main())
