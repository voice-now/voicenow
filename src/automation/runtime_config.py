"""Snapshot otomasi untuk container tenant, dengan cache (D-19 §4.1).

Container tidak memegang kredensial Supabase. Snapshot otomasi aktif datang dari
control plane lewat bridge tenant (`POST /api/internal/tenant/automations`),
mengikuti pola cache `agent-config` yang sudah ada.

Sifat yang disengaja:

- **Fail-closed.** Bridge gagal dan tidak ada snapshot yang masih segar → mesin
  tidak menjalankan apa pun. Lebih baik tidak ada otomasi daripada menjalankan
  versi lama yang mungkin sudah dimatikan pemilik.
- **Segar lebih penting daripada cepat.** TTL pendek (bawaan 120 dtk) supaya
  menonaktifkan otomasi berlaku cepat; perubahan config lain memakai TTL sendiri.
- **Tanpa I/O saat impor.** Modul ini murni sampai `snapshot()` dipanggil.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

FetchFn = Callable[[], dict[str, Any] | None]

DEFAULT_TTL_S = 120.0
_STATE: dict[str, tuple[float, dict[str, Any]]] = {}
_LOCK = threading.Lock()


def _ttl() -> float:
    try:
        value = float(os.environ.get("AUTOMATION_SNAPSHOT_TTL_S", "").strip())
    except (TypeError, ValueError):
        return DEFAULT_TTL_S
    return value if value > 0 else DEFAULT_TTL_S


@dataclass
class Snapshot:
    """Potongan keadaan yang dibutuhkan mesin untuk satu tenant."""

    available: bool = False
    automations: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)
    switches: dict[str, Any] = field(default_factory=dict)
    flow: dict[str, Any] | None = None
    #: Zona waktu tenant dari Pengetahuan (kosong = pakai AGENT_TZ/bawaan).
    timezone: str = ""
    #: Nomor yang sudah berhenti (ternormalisasi). Dihormati semua otomasi.
    optouts: list[str] = field(default_factory=list)
    fetched_at: float = 0.0

    @classmethod
    def from_payload(cls, payload: dict[str, Any] | None) -> "Snapshot":
        if not isinstance(payload, dict):
            return cls()
        automations = [a for a in (payload.get("automations") or []) if isinstance(a, dict)]
        usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        switches = payload.get("switches") if isinstance(payload.get("switches"), dict) else {}
        return cls(
            available=bool(payload.get("available")),
            automations=automations,
            usage=usage,
            switches=switches,
            flow=payload.get("flow") if isinstance(payload.get("flow"), dict) else None,
            timezone=str(payload.get("timezone") or ""),
            optouts=[str(x) for x in (payload.get("optouts") or []) if str(x).strip()],
            fetched_at=time.monotonic(),
        )

    def for_trigger(self, trigger_type: str, *, need: str = "",
                    outcome: str = "") -> list[dict[str, Any]]:
        """Otomasi aktif yang pemicunya cocok, sudah tersaring filter pemicu."""
        out: list[dict[str, Any]] = []
        for item in self.automations:
            version = item.get("version") if isinstance(item.get("version"), dict) else {}
            trigger = version.get("trigger") if isinstance(version.get("trigger"), dict) else {}
            if str(trigger.get("type") or "") != trigger_type:
                continue
            if need and str(trigger.get("need") or "") not in ("", need):
                continue
            wanted = str(trigger.get("outcome") or "all")
            if outcome and trigger_type == "call_ended" and wanted not in ("all", outcome):
                continue
            out.append(item)
        return out

    def is_opted_out(self, recipient: str) -> bool:
        """True bila nomor ini pernah mengirim BERHENTI/STOP."""
        from src.automation import guards

        key = guards.normalize_recipient(recipient)
        return bool(key) and any(guards.normalize_recipient(x) == key for x in self.optouts)

    def sent_to_customer_24h(self, recipient: str) -> int:
        from src.automation import guards

        key = guards.normalize_recipient(recipient)
        per_customer = self.usage.get("per_customer_24h")
        if not isinstance(per_customer, dict):
            return 0
        for stored, count in per_customer.items():
            if guards.normalize_recipient(stored) == key:
                try:
                    return int(count)
                except (TypeError, ValueError):
                    return 0
        return 0

    def sent_to_tenant_today(self) -> int:
        try:
            return int(self.usage.get("tenant_today") or 0)
        except (TypeError, ValueError):
            return 0


def default_fetch() -> dict[str, Any] | None:
    """Ambil snapshot otomasi dari control plane (D-24: host, tanpa bridge container).

    Pemanggil menyuntikkan ``fetch`` pada sebagian besar jalur; default ini hanya
    dipakai bila host ingin membaca snapshot sendiri. Karena tabel snapshot kini
    dibaca langsung dari Supabase oleh pemanggil, fungsi ini fail-closed (``None``)
    alih-alih mengklaim data yang tidak terbaca.
    """
    return None


def snapshot(tenant_id: str, *, fetch: FetchFn | None = None, force: bool = False) -> Snapshot:
    """Snapshot terbaru milik tenant; kosong (fail-closed) bila tidak terbaca."""
    key = str(tenant_id or "")
    if not key:
        return Snapshot()
    now = time.monotonic()
    with _LOCK:
        cached = _STATE.get(key)
        if cached and not force and now - cached[0] < _ttl():
            return Snapshot(**{**_payload_to_kwargs(cached[1])})
    payload = (fetch or default_fetch)()
    if not isinstance(payload, dict):
        return Snapshot()
    snap = Snapshot.from_payload(payload)
    with _LOCK:
        _STATE[key] = (now, _snapshot_to_payload(snap))
    return snap


def _snapshot_to_payload(snap: Snapshot) -> dict[str, Any]:
    return {
        "available": snap.available,
        "automations": snap.automations,
        "usage": snap.usage,
        "switches": snap.switches,
        "flow": snap.flow,
        "timezone": snap.timezone,
        "optouts": list(snap.optouts),
    }


def _payload_to_kwargs(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "available": bool(payload.get("available")),
        "automations": payload.get("automations") or [],
        "usage": payload.get("usage") or {},
        "switches": payload.get("switches") or {},
        "flow": payload.get("flow"),
        "timezone": str(payload.get("timezone") or ""),
        "optouts": payload.get("optouts") or [],
        "fetched_at": time.monotonic(),
    }


def clear(tenant_id: str | None = None) -> None:
    """Buang cache (dipakai test dan setelah perubahan otomasi)."""
    with _LOCK:
        if tenant_id is None:
            _STATE.clear()
        else:
            _STATE.pop(str(tenant_id), None)
