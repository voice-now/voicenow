"""Pekerja antrean tunggu di container tenant (D-19 §4.2, ketahanan).

Langkah `wait` dan penundaan jam tenang tidak bisa diselesaikan di dalam satu
pemanggilan fungsi: sesuatu harus bangun nanti dan melanjutkannya. Pekerja ini
melakukannya — dan karena sumbernya control plane (`automation_runs.resume_at`),
antrean bertahan melewati restart container.

Sifat yang disengaja:

- **Satu thread daemon** per proses, dimulai dari `src/main.py`. Tanpa loop di
  jalur panggilan dan tanpa menahan boot.
- **Gagal diam-diam tapi terlihat.** Setiap putaran dibungkus guard dan galatnya
  dicetak; pekerja tidak boleh menjatuhkan proses yang melayani panggilan.
- **Bisa dimatikan operator.** `AUTOMATION_WORKER=0` menghentikan pekerja;
  `AUTOMATION_WORKER_INTERVAL_S` mengatur jeda (bawaan 30 dtk).
- **Berhenti dengan rapi.** `stop()` mengeset event dan menunggu thread selesai,
  dipakai saat shutdown dan di pengujian.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable

from src.automation import scheduler

_INTERVAL_DEFAULT_S = 30.0


class Worker:
    """Loop yang melanjutkan eksekusi otomasi yang jatuh tempo."""

    def __init__(
        self,
        tenant_id: str,
        *,
        interval_s: float | None = None,
        resume: Callable[[str], list[dict[str, Any]]] | None = None,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self.tenant_id = str(tenant_id or "")
        self.interval_s = interval_s if interval_s is not None else _interval()
        self._resume = resume or scheduler.resume_due
        self._log = log or (lambda message: print(message, flush=True))
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self.ticks = 0
        self.resumed = 0

    # -- siklus hidup ---------------------------------------------------

    def start(self) -> "Worker":
        if not self.tenant_id or self.interval_s <= 0:
            return self
        if self._thread is not None and self._thread.is_alive():
            return self
        self._thread = threading.Thread(target=self._loop, name="automation-worker", daemon=True)
        self._thread.start()
        return self

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        self._thread = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    # -- satu putaran ---------------------------------------------------

    def tick(self) -> list[dict[str, Any]]:
        """Satu putaran: ambil yang jatuh tempo, lanjutkan, hitung."""
        self.ticks += 1
        self._drain_chat()
        try:
            done = self._resume(self.tenant_id) or []
        except Exception as exc:  # noqa: BLE001 — pekerja tidak boleh mematikan proses
            self._log(f"[automation-worker] putaran gagal: {type(exc).__name__}: {exc}")
            return []
        self.resumed += len(done)
        if done:
            self._log(f"[automation-worker] melanjutkan {len(done)} eksekusi")
        return done

    def _drain_chat(self) -> None:
        if self.tenant_id != os.getenv("TENANT_ID"):
            return
        from src.automation import chat_events
        try:
            if chat_events.drain_one(self.tenant_id) not in (None, "pending"):
                self._wake.set()  # Check for another ready event without delaying scheduled reminders.
        except Exception as exc:
            self._log(f"[automation-worker] alur chat: {type(exc).__name__}")

    def _loop(self) -> None:
        next_due = 0.0
        while not self._stop.is_set():
            self._wake.clear()
            if time.monotonic() >= next_due:
                self.tick()
                next_due = time.monotonic() + self.interval_s
            else:
                self._drain_chat()
            self._wake.wait(max(0.0, next_due - time.monotonic()))


def wake_for_chat(tenant: str) -> None:
    """Scheduling only: never run a network effect on the chat or audio thread."""
    with _LOCK:
        worker = _STARTED.get(tenant)
        if worker is not None:
            worker._wake.set()


def _interval() -> float:
    try:
        value = float(os.environ.get("AUTOMATION_WORKER_INTERVAL_S", "").strip())
    except (TypeError, ValueError):
        return _INTERVAL_DEFAULT_S
    return value if value > 0 else _INTERVAL_DEFAULT_S


def enabled() -> bool:
    """Saklar operator; juga mati saat mesin otomasi globalnya mati."""
    if os.environ.get("AUTOMATION_WORKER", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    return scheduler.enabled()


_STARTED: dict[str, Worker] = {}
_LOCK = threading.Lock()


def start_for(tenant_id: str, *, log: Callable[[str], None] | None = None) -> Worker | None:
    """Mulai satu pekerja untuk tenant ini (idempoten)."""
    if not enabled() or not tenant_id:
        return None
    with _LOCK:
        existing = _STARTED.get(tenant_id)
        if existing is not None and existing.running:
            return existing
        worker = Worker(tenant_id, log=log).start()
        _STARTED[tenant_id] = worker
        return worker


def stop_all() -> None:
    with _LOCK:
        for worker in _STARTED.values():
            worker.stop()
        _STARTED.clear()


def started() -> list[str]:
    with _LOCK:
        return [tenant for tenant, worker in _STARTED.items() if worker.running]
