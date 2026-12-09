from __future__ import annotations

import socket
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import src.retention as _pkg  # late-bound: callers patch this name on the package

from .constants import (
    CANONICAL_CP_MODULE,
    DEFAULT_GUARD_S,
    MIN_GUARD_S,
    RETENTION_POLICY_VERSION,
    _INBOX_AUTHORITY,
)
from .errors import RetentionError
from .paths import _check_tenant, _resolve_db
from .plan import _plan_id, apply, preview
from .rows import _preview_rows_canonical, _ro


# ---------- DATA-POLICY guarded policy entrypoints (DP-R1/DP-R2) --------------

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
        "plan_version": 2, "policy_version": _pkg.POLICY_VERSION, "category": "tenant-records",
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

