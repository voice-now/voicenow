"""DATA-POLICY — metadata kebijakan publik default (candidate, bukan live).

Kontrak: runs/DATA-POLICY/shared-contract.json §policy_metadata.
GET /api/policy mengembalikan default ini apa adanya; status "candidate"
berarti versi tercatat untuk pelabelan UI, BUKAN janji berlaku. Aktivasi
("active" + effective_at) hanya lewat aktivasi runtime eksplisit yang
dilindungi (activate_policy di bawah, disimpan via state file
DATA_POLICY_STATE (0600), dibaca GET tanpa edit source) setelah gate
runtime/canary berikutnya diterima — TIDAK ADA endpoint mutasi publik.

Jam retensi (§retention_choices) dihitung murni dari timestamp tepercaya:
permintaan-hapus = store durable register_verified_request (operator/
admin-bound, idempoten, server timestamp), BUKAN string arbitrer —
verified_delete_due hanya memformat batas dari timestamp terdaftar.
Riwayat lama runs/DATA-PRIV yang menunda trigger/timestamp sebagai
OWNER_DECISION sudah SUPERSEDED oleh shared-contract; modul ini memakai
request store sebagai trigger.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

TERMS_VERSION = "v1.9"
PRIVACY_VERSION = "v1.7"
# c1.6 (AIH-LAUNCH-20261107): sections 2-3 distinguish incoming chat replies
# from reviewed ticket follow-ups; a customer need not have made a voice call.
CONSENT_VERSION = "c1.6"
STATUS_CANDIDATE = "candidate"
STATUS_ACTIVE = "active"


def demo_text_candidate() -> dict[str, Any]:
    """Keep the separately versioned internal demo candidate pinned.

    These hashes bind the exact candidate documents, not their effective date.
    The candidate is opt-in for attended internal evaluation only.
    """
    return {
        "terms_version": "v1.8",
        "privacy_version": "v1.4",
        "consent_version": "demo-text-20261022-v2",
        "status": STATUS_CANDIDATE,
        "effective_at": None,
        "privacy_sha256": "30ca4526d3a47348c5c771746b69e6763cbc3d397c94e87ee739811e827bf29e",
        "terms_sha256": "4b834c18c2e58b752555bf37f2767f40413888d7cd2772f9b99a51c493dff559",
    }

# Jam retensi aktual yang disetujui (hari). full_audio_transcript tidak
# disimpan sama sekali (DP-1/DP-2: src/metrics.py, src/pipeline/core.py).
FULL_AUDIO_TRANSCRIPT_RETAINED = False
TICKETS_POST_VERIFIED_DELETE_DAYS = 30
SNAPSHOT_RETENTION_DAYS = 30
DELETION_LEDGER_MIN_DAYS = 37
TECHNICAL_LOG_RETENTION_DAYS = 14
# Kategori yang tidak pernah disentuh tool purge (src/retention.py hanya
# menyentuh TENANT_TABLES; tidak ada tabel billing/consent di SQLite lokal).
PURGE_EXCLUSIONS = ("billing", "consent")

# State aktivasi runtime: file JSON 0600 milik proses; default = tidak ada
# file (candidate/null). Di luar repo (data/ = runtime, tidak di-track);
# test memakai path sintetis via DATA_POLICY_STATE.
STATE_ENV = "DATA_POLICY_STATE"
STATE_VERSION = 1


class PolicyError(Exception):
    """Aktivasi/metadata kebijakan ditolak."""


def current_policy() -> dict[str, Any]:
    """Default kandidat apa adanya — UI melabeli candidate secara eksplisit."""
    return {
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "consent_version": CONSENT_VERSION,
        "status": STATUS_CANDIDATE,
        "effective_at": None,
    }


def _parse_ts(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def validate_policy(payload: object) -> dict[str, Any]:
    """Sanitasi metadata; yang hilang/rusak = default candidate.

    Tidak pernah diam-diam mengklaim active atau versi yang lebih baru:
    versi harus sama dengan konstanta modul, active wajib membawa
    effective_at ISO yang valid. Kunci asing dibuang.
    """
    default = current_policy()
    if not isinstance(payload, dict):
        return default
    raw: dict[Any, Any] = payload  # type: ignore[assignment]
    pairs: list[tuple[Any, Any]] = list(raw.items())
    data: dict[str, Any] = {k: v for k, v in pairs if isinstance(k, str)}
    if (
        data.get("terms_version") != TERMS_VERSION
        or data.get("privacy_version") != PRIVACY_VERSION
        or data.get("consent_version") != CONSENT_VERSION
    ):
        return default
    status = data.get("status")
    if status not in (STATUS_CANDIDATE, STATUS_ACTIVE):
        return default
    effective = data.get("effective_at")
    if effective is None:
        return default if status == STATUS_ACTIVE else dict(default)
    if _parse_ts(effective) is None:
        return default
    return {
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "consent_version": CONSENT_VERSION,
        "status": status,
        "effective_at": effective,
    }


def _due(request_iso: str | None, *, days: int, now: datetime | None = None) -> str | None:
    start = _parse_ts(request_iso) if request_iso is not None else None
    if start is None:
        return None
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return (start + timedelta(days=days)).isoformat(timespec="seconds")


def request_window(*, requested_iso: str, now: datetime | None = None) -> dict[str, Any]:
    """DP-R1 clock: 30 hari setelah verified request = batas MAKSIMUM hapus.

    MAX semantics (CONTROL-04): verified request langsung eligible — request
    now+1 menit/day29/day30 eligible, >30 eligible + overdue flag. future/
    unverified HOLD. within_window True = eligible dalam jendela (belum due,
    boleh dieksekusi operator); eligible True = verified (due tercapai/
    terlewati tetap boleh dieksekusi, dikenai guard lain).
    deadline_overdue True = due terlewati (laporan overdue, tetap eligible).
    Timestamp tak valid/masa depan = HOLD (eligible False, invalid True)."""
    start = _parse_ts(requested_iso)
    if start is None:
        return {"eligible": False, "within_window": False, "deadline_overdue": False,
                "invalid": True, "due": None, "requested_at": requested_iso}
    due = start + timedelta(days=TICKETS_POST_VERIFIED_DELETE_DAYS)
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    due_iso = due.isoformat(timespec="seconds")
    req_iso = start.isoformat(timespec="seconds")
    if base < start:
        return {"eligible": False, "within_window": False, "deadline_overdue": False,
                "invalid": True, "due": due_iso, "requested_at": requested_iso}
    if base <= due:
        return {"eligible": True, "within_window": True, "deadline_overdue": False,
                "invalid": False, "due": due_iso, "requested_at": req_iso}
    return {"eligible": True, "within_window": False,
            "deadline_overdue": True, "invalid": False,
            "due": due_iso, "requested_at": req_iso}


def verified_delete_due(request_iso: str | None, now: datetime | None = None) -> str | None:
    """Tiket/metadata: maks 30 hari sejak timestamp permintaan hapus terverifikasi."""
    return _due(request_iso, days=TICKETS_POST_VERIFIED_DELETE_DAYS, now=now)


def snapshot_retention_due(created_iso: str | None, now: datetime | None = None) -> str | None:
    """Snapshot: 30 hari sejak pembuatan."""
    return _due(created_iso, days=SNAPSHOT_RETENTION_DAYS, now=now)


def technical_log_due(log_iso: str | None, now: datetime | None = None) -> str | None:
    """Log teknis: 14 hari."""
    return _due(log_iso, days=TECHNICAL_LOG_RETENTION_DAYS, now=now)


def ledger_expiry_eligible(first_entry_iso: str | None, now: datetime | None = None) -> bool:
    """Ledger penghapusan dipertahankan MINIMUM 37 hari; timestamp tak valid
    = tidak boleh kedaluwarsa (fail-closed)."""
    first = _parse_ts(first_entry_iso) if first_entry_iso is not None else None
    if first is None:
        return False
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return (base - first) >= timedelta(days=DELETION_LEDGER_MIN_DAYS)


def ledger_purge_decision(*, first_entry_iso: str | None,
                          latest_entry_iso: str | None = None,
                          backup_dependency: bool | None = None,
                          coverage_known: bool = True,
                          now: datetime | None = None) -> dict[str, Any]:
    """Keputusan purge ledger yang aman (DP-R2): minimum 37 hari TIDAK cukup
    sendirian — tombstone terbaru dan setiap dependensi backup/replay yang
    masih hidup membuat purge DITAHAN. coverage/dependency tak diketahui =
    HOLD (fail-closed), bukan compact/drop spekulatif."""
    if backup_dependency is None or not coverage_known:
        return {"purge": False, "reason": "unknown_dependency_or_coverage_hold"}
    latest = _parse_ts(latest_entry_iso) if latest_entry_iso is not None else None
    if latest is None:
        return {"purge": False, "reason": "latest_tombstone_unknown_hold"}
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    if not ledger_expiry_eligible(first_entry_iso, now=base):
        return {"purge": False, "reason": "min_37d_not_reached"}
    if (base - latest) < timedelta(days=DELETION_LEDGER_MIN_DAYS):
        return {"purge": False, "reason": "recent_tombstone_hold"}
    if backup_dependency:
        return {"purge": False, "reason": "surviving_backup_dependency_hold"}
    return {"purge": True, "reason": "min_37d_and_no_dependency"}


# ---------- DP-R1: durable verified deletion request store -------------------

REQUEST_SCHEMA = 1


def _request_db() -> Path:
    from src import storage

    return Path(storage.DB_PATH)


def _ensure_request_table(conn: Any) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS data_policy_delete_requests ("
        "tenant_id TEXT PRIMARY KEY, "
        "requested_at TEXT NOT NULL, "
        "verified_by TEXT NOT NULL, "
        "receipt TEXT NOT NULL, "
        "schema_v INTEGER NOT NULL)"
    )


def register_verified_request(*, tenant: str, verified_by: str, receipt: str,
                              db: str | None = None,
                              now: datetime | None = None) -> dict[str, Any]:
    """Catat permintaan hapus TERVERIFIKASI (operator/admin-bound, idempoten).

    Timestamp = jam server saat pencatatan (bukan klaim pemanggil); request
    berulang untuk tenant sama TIDAK me-reset clock (first-write-wins).
    verified_by/receipt kosong atau tenant bukan UUID = ditolak.
    Penyimpanan = SQLite operasional yang sama dengan data tenant (bukan
    dict test-only); tabel dibuat idempoten bila belum ada.
    """
    import re as _re
    import sqlite3 as _sqlite3

    if not _re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", tenant or ""
    ):
        raise PolicyError("tenant harus UUID (bukan 'default'/slug)")
    if not (verified_by or "").strip() or not (receipt or "").strip():
        raise PolicyError("verified_by dan receipt wajib eksplisit (operator-bound)")
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    stamp = base.isoformat(timespec="seconds")
    path = Path(db) if db else _request_db()
    if path.suffix != ".db":
        raise PolicyError("db harus file .db operasional")
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = _sqlite3.connect(str(path), timeout=5, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        _ensure_request_table(conn)
        row = conn.execute(
            "SELECT requested_at, verified_by, receipt FROM data_policy_delete_requests"
            " WHERE tenant_id=?", (tenant,),
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO data_policy_delete_requests"
                "(tenant_id, requested_at, verified_by, receipt, schema_v)"
                " VALUES (?,?,?,?,?)",
                (tenant, stamp, verified_by.strip(), receipt.strip(), REQUEST_SCHEMA),
            )
            conn.execute("COMMIT")
            return {"tenant": tenant, "requested_at": stamp,
                    "verified_by": verified_by.strip(),
                    "receipt": receipt.strip(), "created": True}
        conn.execute("COMMIT")
        return {"tenant": tenant, "requested_at": row[0],
                "verified_by": row[1], "receipt": row[2], "created": False}
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()


def get_verified_request(*, tenant: str, db: str | None = None) -> dict[str, Any] | None:
    """Baca request terdaftar; None = belum ada (tak terjadwal)."""
    import re as _re
    import sqlite3 as _sqlite3

    if not _re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", tenant or ""
    ):
        return None
    path = Path(db) if db else _request_db()
    if not path.is_file():
        return None
    conn = _sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        try:
            row = conn.execute(
                "SELECT requested_at, verified_by, receipt FROM data_policy_delete_requests"
                " WHERE tenant_id=?", (tenant,),
            ).fetchone()
        except _sqlite3.Error:
            return None
    finally:
        conn.close()
    if row is None:
        return None
    return {"tenant": tenant, "requested_at": row[0],
            "verified_by": row[1], "receipt": row[2]}


def tenant_purge_eligible(*, tenant: str, active: bool,
                          db: str | None = None,
                          now: datetime | None = None) -> dict[str, Any]:
    """DP-R1 guard: akun aktif = tahan; tanpa request terverifikasi = tahan;
    unverified/asing tidak pernah menjadwalkan purge. 30 hari setelah verified
    request = batas MAKSIMUM hapus: verified langsung eligible dalam jendela
    (within_30d_window eligible, boleh dieksekusi operator); due tercapai =
    verified_window_passed eligible; due terlewati = deadline_overdue
    eligible (laporan overdue, tetap boleh dieksekusi)."""
    if active:
        return {"eligible": False, "reason": "account_active"}
    req = get_verified_request(tenant=tenant, db=db)
    if req is None:
        return {"eligible": False, "reason": "no_verified_request"}
    window = request_window(requested_iso=req["requested_at"], now=now)
    if window["invalid"]:
        return {"eligible": False, "reason": "invalid_request_timestamp_hold"}
    if window["within_window"]:
        return {"eligible": True, "reason": "within_30d_window",
                "due": window["due"], "requested_at": window["requested_at"]}
    reason = "deadline_overdue" if window["deadline_overdue"] else "verified_window_passed"
    return {"eligible": True, "reason": reason,
            "due": window["due"], "requested_at": window["requested_at"]}


# ---------- DP-R3: protected runtime activation state -------------------------

def _state_path(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit)
    return Path(os.environ.get(STATE_ENV, "data/policy_state.json"))


def _parent_chain_secure(dest: Path) -> None:
    """Tolak bila dest/parent dir adalah symlink atau bukan direktori biasa.

    Ancestor jauh (milik root/OS, mis. /private/var) TIDAK dinilai —
    kepemilikan hanya ditegakkan pada dest (bila ada) + parent langsung
    yang kita buat/tulisi. Tidak mengubah apa pun (korban tidak disentuh);
    pemeriksa murni lstat.
    """
    for component in (dest, *dest.absolute().parents):
        try:
            st = component.lstat()
        except FileNotFoundError:
            continue  # _atomic_write_json membuat parent hilang yang aman
        if stat.S_ISLNK(st.st_mode):
            raise PolicyError(f"state path symlink ditolak: {component}")
        if component is not dest and not stat.S_ISDIR(st.st_mode):
            raise PolicyError(f"parent state bukan direktori: {component}")
        if component is dest and not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)):
            raise PolicyError(f"state dest bukan file biasa: {component}")


def _atomic_write_json(dest: Path, record: dict[str, Any]) -> None:
    """Tulis JSON atomik milik proses 0600; tolak symlink/kolisi/unsafe-parent.

    Tulis memakai O_CREAT|O_EXCL|O_NOFOLLOW + nama acak (tanpa follow
    symlink, tanpa timpa korban); fsync file + fsync parent dir; verifikasi
    uid/mode sebelum os.replace. Korban tidak pernah dimodifikasi.
    """
    _parent_chain_secure(dest)
    try:
        current = dest.lstat()
    except FileNotFoundError:
        current = None
    if current is not None and (
        stat.S_ISLNK(current.st_mode) or not stat.S_ISREG(current.st_mode)
    ):
        raise PolicyError("state dest symlink/bukan-file ditolak (korban tak disentuh)")
    if current is not None and (
        current.st_uid != os.geteuid() or stat.S_IMODE(current.st_mode) & 0o077
    ):
        raise PolicyError("state dest asing/mode-longgar ditolak (korban tak disentuh)")
    dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    try:
        pst = dest.parent.lstat()
    except OSError as e:
        raise PolicyError(f"parent state tak bisa diverifikasi: {e}") from e
    if (stat.S_ISLNK(pst.st_mode) or not stat.S_ISDIR(pst.st_mode)
            or pst.st_uid != os.geteuid() or stat.S_IMODE(pst.st_mode) & 0o077):
        raise PolicyError("parent langsung symlink/bukan-dir/asing/mode-longgar ditolak")
    payload = json.dumps(record, ensure_ascii=False, sort_keys=True).encode("utf-8")
    fd: int | None = None
    tmp: Path | None = None
    for _ in range(8):
        tmp = dest.with_name(f"{dest.name}.tmp-{os.getpid()}-{uuid.uuid4().hex[:12]}")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            tmp = None
            continue
        except OSError as e:
            raise PolicyError(f"state sementara tak bisa dibuat aman: {e}") from e
        break
    if fd is None or tmp is None:
        raise PolicyError("kolisi nama state sementara berulang — HOLD")
    try:
        with os.fdopen(fd, "wb") as fh:
            fd = None
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        st = tmp.lstat()
        if (stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode)
                or st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) & 0o077):
            raise PolicyError("state sementara bukan milik proses/0600")
        os.replace(tmp, dest)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    try:
        dirfd = os.open(dest.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)


def _valid_receipt(receipt: object) -> bool:
    return isinstance(receipt, str) and bool(receipt.strip()) and len(receipt.strip()) >= 8


def activate_policy_state(*, confirmed: bool, approved_by: str,
                           gate_receipt: str,
                           effective_at: str | None = None,
                           state_file: str | None = None,
                           now: datetime | None = None) -> dict[str, Any]:
    """Aktivasi runtime terproteksi dengan persistensi atomik + receipt hash.

    Syarat: confirmed=True, approved_by eksplisit, gate_receipt eksplisit
    (bukti gate runtime/canary berikutnya — bool/nama saja bukan otorisasi).
    effective_at tak diberikan = sekarang (UTC); masa depan = aktivasi
    terjadwal (readback tetap candidate sampai waktunya tiba — tidak pernah
    mengklaim premature-active, bahkan +1 detik pun). Aktivasi yang valid TETAP active sampai
    perubahan state/versi eksplisit — tidak ada kedaluwarsa hari-ke-30/40.
    State ditulis atomik 0600 milik proses + receipt sha256 (bukan receipt
    asli) + integrity sha256 atas body; GET membaca via effective_policy()
    dan tahan restart tanpa edit source. Kepercayaan = kepemilikan file
    proses + gate manual; TIDAK PERNAH dipakai untuk mengaktifkan live
    dalam sprint ini (test memakai state sintetis).
    """
    if confirmed is not True or not (approved_by or "").strip():
        raise PolicyError("aktivasi butuh confirmed=True dan approved_by eksplisit")
    if not _valid_receipt(gate_receipt):
        raise PolicyError("aktivasi butuh gate_receipt eksplisit (bukti gate diterima)")
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    if effective_at is None:
        stamp = base.isoformat(timespec="seconds")
    else:
        parsed = _parse_ts(effective_at)
        if parsed is None:
            raise PolicyError("effective_at bukan ISO8601 UTC yang valid")
        stamp = parsed.isoformat(timespec="seconds")
    body = {
        "state_version": STATE_VERSION,
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "consent_version": CONSENT_VERSION,
        "status": STATUS_ACTIVE,
        "effective_at": stamp,
        "approved_by": approved_by.strip(),
    }
    record = {**body, "gate_receipt_sha256": hashlib.sha256(
        gate_receipt.strip().encode()).hexdigest()}
    record["integrity_sha256"] = hashlib.sha256(json.dumps(
        body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    _atomic_write_json(_state_path(state_file), record)
    return dict(body)


def effective_policy(*, state_file: str | None = None,
                      now: datetime | None = None) -> dict[str, Any]:
    """GET /api/policy membaca ini: default candidate/null kecuali state
    aktivasi valid (versi cocok, receipt hash + integrity utuh, effective_at
    sudah tiba). Aktivasi valid TETAP active melewati +30/+40 hari sampai
    perubahan state/versi eksplisit; effective_at masa depan = terjadwal
    (candidate sampai waktunya tiba, tak pernah premature-active —
    future = terjadwal walaupun hanya +1 detik).
    Hilang/rusak/diutak-atik/versi-beda = candidate (fail-closed). Tanpa
    efek samping import; tanpa tulis source."""
    default = current_policy()
    dest = _state_path(state_file)
    try:
        st = dest.lstat()
        if stat.S_ISLNK(st.st_mode) or st.st_uid != os.geteuid() \
                or stat.S_IMODE(st.st_mode) & 0o077 or not stat.S_ISREG(st.st_mode):
            return default
        content = dest.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return default
    try:
        parsed_record = json.loads(content)
    except ValueError:
        return default
    if not isinstance(parsed_record, dict):
        return default
    rec_raw: dict[Any, Any] = parsed_record  # type: ignore[assignment]
    rec_pairs: list[tuple[Any, Any]] = list(rec_raw.items())
    data: dict[str, Any] = {k: v for k, v in rec_pairs if isinstance(k, str)}
    if (
        data.get("terms_version") != TERMS_VERSION
        or data.get("privacy_version") != PRIVACY_VERSION
        or data.get("consent_version") != CONSENT_VERSION
        or data.get("status") != STATUS_ACTIVE
    ):
        return default
    if data.get("state_version") != STATE_VERSION:
        return default
    stamp_obj = data.get("effective_at")
    approved_obj = data.get("approved_by")
    receipt_obj = data.get("gate_receipt_sha256")
    integrity_obj = data.get("integrity_sha256")
    stamp = stamp_obj if isinstance(stamp_obj, str) else ""
    approved = approved_obj if isinstance(approved_obj, str) else ""
    receipt_hash = receipt_obj if isinstance(receipt_obj, str) else ""
    integrity_hash = integrity_obj if isinstance(integrity_obj, str) else ""
    if not stamp or not approved.strip():
        return default
    parsed = _parse_ts(stamp)
    if parsed is None:
        return default
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    if parsed > base:
        return default
    if len(receipt_hash) != 64 or not re.fullmatch(r"[0-9a-f]{64}", receipt_hash):
        return default
    if (len(integrity_hash) != 64 or not re.fullmatch(r"[0-9a-f]{64}", integrity_hash)
            or integrity_hash != hashlib.sha256(json.dumps(
                {k: data[k] for k in ("state_version", "terms_version", "privacy_version",
                                      "consent_version", "status", "effective_at", "approved_by")},
                ensure_ascii=False, sort_keys=True).encode()).hexdigest()):
        return default
    return {
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "consent_version": CONSENT_VERSION,
        "status": STATUS_ACTIVE,
        "effective_at": stamp,
    }


def activate_policy(*, confirmed: bool, approved_by: str,
                    effective_at: str | None = None, now: datetime | None = None) -> dict[str, Any]:
    """Aktivasi runtime eksplisit yang dilindungi — tidak dipanggil route mana pun.

    Memerlukan konfirmasi eksplisit + penanggung jawab; tanpa keduanya
    selalu ditolak. Tanggal berlaku yang tidak diberikan = sekarang (UTC);
    tidak ada tanggal yang dikarang untuk status candidate.
    """
    if confirmed is not True or not approved_by.strip():
        raise PolicyError("aktivasi butuh confirmed=True dan approved_by eksplisit")
    if effective_at is None:
        base = now if now is not None else datetime.now(timezone.utc)
        if base.tzinfo is None:
            base = base.replace(tzinfo=timezone.utc)
        stamp = base.isoformat(timespec="seconds")
    elif _parse_ts(effective_at) is None:
        raise PolicyError("effective_at bukan ISO8601 UTC yang valid")
    else:
        stamp = effective_at
    return {
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "consent_version": CONSENT_VERSION,
        "status": STATUS_ACTIVE,
        "effective_at": stamp,
    }
