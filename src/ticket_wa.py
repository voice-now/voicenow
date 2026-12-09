"""N02 — tiket → keputusan staf → pesan WhatsApp tenant (drafting + sender).

Kontrak lengkap: runs/N02-TICKET-WHATSAPP/contracts.md.

- `build_draft` — teks pesan dibangun server-side dari slot tiket, staf
  meninjau/mengedit sebelum kirim. Booking negatif (di luar jam buka / field
  kurang) TETAP meminta klarifikasi — tidak pernah menyatakan tersedia/final.
- `resolve_recipient` — penerima HANYA dari `calls.caller` milik call_id
  (server-side); nomor dari klien/staf tidak pernah jadi penerima.
- `send_via_channel` / `process_pending_intents` — pengiriman lewat **seam kanal**
  (:mod:`src.channels.whatsapp_meta`), bukan sesi WhatsApp Web/container. Flag
  `WA_TICKET_SENDER` default OFF. `unknown` tidak pernah di-resend otomatis; crash di
  tengah kirim dibiarkan unknown untuk rekonsiliasi staf.

D-24 (28 November 2026): `src.wa_client`, `tenant_bridge`, dan sesi WA-Web per container
dihapus. Tiket tetap hidup; hanya **transport** yang berubah. Bila modul kanal belum
tersedia (Wave 2), pengiriman gagal dengan :class:`ChannelSendUnavailable` yang
bertipe — bukan import mati dan bukan klaim terkirim.
"""
from __future__ import annotations

import os
import re
import sys
import threading

from src.prompts.locales import normalize_locale

MAX_MESSAGE_LEN = 1000
_sender_tick_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Drafting (server-side; staf meninjau sebelum kirim)
# ---------------------------------------------------------------------------


def _slot_str(slots: dict, key: str) -> str:
    val = slots.get(key)
    if val is None:
        return ""
    return str(val).strip()


_RELATIVE_DAYS = {"hari ini": 0, "today": 0, "malam ini": 0, "nanti malam": 0, "sore ini": 0,
                  "besok": 1, "besok malam": 1, "besok sore": 1, "tomorrow": 1, "lusa": 2}
_UNIT = {"satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7,
         "delapan": 8, "sembilan": 9}
_U = "(" + "|".join(_UNIT) + ")"
_NUM_WORDS = re.compile(rf"\b(?:{_U} puluh(?: {_U})?|{_U} belas|(sepuluh)|(sebelas)|{_U})\b")


def _words_to_digits(text: str) -> str:
    """'dua puluh satu' → '21', 'sepuluh' → '10' (LF-075: spoken dates)."""
    def num(m):
        tens, ones, teen, ten, eleven, unit = m.groups()
        if tens:
            return str(_UNIT[tens] * 10 + _UNIT.get(ones or "", 0))
        if teen:
            return str(10 + _UNIT[teen])
        return "10" if ten else "11" if eleven else str(_UNIT[unit])
    return _NUM_WORDS.sub(num, text)


_TZ_LABEL = {"Asia/Jakarta": "WIB", "Asia/Makassar": "WITA", "Asia/Jayapura": "WIT"}
_HARI = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_BULAN = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
          "September", "Oktober", "November", "Desember")
_WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July",
              "August", "September", "October", "November", "December")


def date_passed(when: dict) -> bool:
    """LF-074: the resolved request date is before today in the agent's zone."""
    from datetime import datetime

    return bool(when.get("date")) and when["date"] < datetime.now(agent_tz()[0]).date().isoformat()


def agent_tz() -> tuple:
    """(ZoneInfo, label) zona agen — sama dgn yang dipakai agen saat panggilan
    (AGENT_TZ, default Asia/Makassar) agar 'besok' dibaca seperti agen membacanya."""
    from zoneinfo import ZoneInfo

    name = os.environ.get("AGENT_TZ", "").strip() or "Asia/Makassar"
    try:
        return ZoneInfo(name), _TZ_LABEL.get(name, name)
    except Exception:
        return ZoneInfo("Asia/Makassar"), "WITA"


def _anchor(created_at):
    from datetime import datetime, timezone

    try:
        d = datetime.fromisoformat(str(created_at).strip().replace("Z", "+00:00").replace(" ", "T"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)  # SQLite datetime('now') = UTC


def resolve_request_date(tanggal, created_at=None) -> dict:
    """Tanggal permintaan → {'date': ISO|None, 'said': teks asli, 'basis'}.

    basis: explicit (YYYY-MM-DD / tgl+bulan+tahun), relative (hari ini/besok/
    lusa, atau tgl+bulan tanpa tahun — dihitung dari waktu permintaan DICATAT
    di zona agen), unclear (tidak dapat dipastikan → klarifikasi), missing.
    Tengah malam–04.00 'besok' ambigu ("besok" = setelah tidur?) → unclear."""
    from datetime import date, timedelta

    from src.prompts.hours import _MONTH_PAT, _MONTHS

    raw = str(tanggal or "").strip()
    if not raw:
        return {"date": None, "said": None, "basis": "missing"}
    low = _words_to_digits(raw.casefold().strip(" .,!?"))
    try:
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", low)
        if m:
            return {"date": date(*map(int, m.groups())).isoformat(), "said": raw, "basis": "explicit"}
        anchor = _anchor(created_at)
        tz, _label = agent_tz()
        local = anchor.astimezone(tz) if anchor else None
        if low in _RELATIVE_DAYS and local is not None:
            if local.hour < 4 and _RELATIVE_DAYS[low]:
                return {"date": None, "said": raw, "basis": "unclear"}
            day = local.date() + timedelta(days=_RELATIVE_DAYS[low])
            return {"date": day.isoformat(), "said": raw, "basis": "relative"}
        m = re.search(rf"\b(\d{{1,2}})\s+{_MONTH_PAT}\b(?:\s+(\d{{4}}))?", low)
        if m:
            day_n, mon, year = int(m.group(1)), _MONTHS[m.group(2)], m.group(3)
            if year:
                return {"date": date(int(year), mon, day_n).isoformat(), "said": raw, "basis": "explicit"}
            if local is not None:
                d = date(local.year, mon, day_n)
                if d < local.date():
                    d = date(local.year + 1, mon, day_n)
                return {"date": d.isoformat(), "said": raw, "basis": "relative"}
        # LF-075: "tanggal 10" without a month = the next 10th on or after the request.
        m = re.fullmatch(r"(?:tanggal|tgl\.?)\s*(\d{1,2})", low)
        if m and local is not None:
            n, today = int(m.group(1)), local.date()
            y, mo = (today.year, today.month) if n >= today.day else \
                (today.year + today.month // 12, today.month % 12 + 1)
            return {"date": date(y, mo, n).isoformat(), "said": raw, "basis": "relative"}
    except ValueError:
        pass
    return {"date": None, "said": raw, "basis": "unclear"}


def normalize_time(jam) -> str | None:
    """'18.00' / '7:30' / 'jam 7 malam' → 'HH.MM'; None bila tak terbaca."""
    from src.prompts.hours import _requested_minutes

    raw = str(jam or "").strip()
    if not raw:
        return None
    try:
        mins = _requested_minutes(raw)
    except Exception:
        mins = None
    return None if mins is None else f"{mins // 60:02d}.{mins % 60:02d}"


def customer_name(slots: dict) -> str:
    """Nama untuk sapaan: hanya slot `nama` yang BUKAN salinan label penelepon
    (relay NR-17 mengisi nama=label layar panggilan, mis. '~Nama' = nama profil
    WhatsApp, bukan nama yang disebut pelanggan)."""
    nama = _slot_str(slots, "nama")
    if not nama or nama == _slot_str(slots, "penelepon") or nama.startswith("~"):
        return ""
    return nama


def human_date(iso: str, locale: str = "id") -> str:
    from datetime import date

    d = date.fromisoformat(iso)
    if normalize_locale(locale) == "en":
        return f"{_WEEKDAYS_EN[d.weekday()]}, {_MONTHS_EN[d.month - 1]} {d.day}, {d.year}"
    return f"{_HARI[d.weekday()]}, {d.day} {_BULAN[d.month - 1]} {d.year}"


def build_draft(
    action: str,
    slots: dict,
    body: str = "",
    business_hours: str | None = None,
    outside: bool = False,
    hours_state: str = "inside",
    created_at=None,
    locale: str = "id",
) -> dict:
    """Susun draft pesan dari data TERSTRUKTUR tiket; staf meninjau/mengedit.

    Return {"message", "clarification", "needs_body", "missing"}.
    `clarification=True` = pesan meminta info (bukan konfirmasi final) — status
    tiket TIDAK boleh naik ke confirmed. REVIEW-01 R4: `hours_state` unknown
    (authority gagal) TIDAK menjadi final (fail-closed). Teks bebas
    `kebutuhan` (bisa berisi transkrip berulang) tidak pernah disalin ke pesan.
    """
    loc = normalize_locale(locale)
    en = loc == "en"
    nama = customer_name(slots)
    sapa = f"Hello {nama}," if nama and en else f"Halo {nama}," if nama else ("Hello," if en else "Halo,")
    when = resolve_request_date(slots.get("tanggal"), created_at)
    jam = normalize_time(slots.get("jam"))
    _tz, tz_label = agent_tz()
    pax = _slot_str(slots, "pax")
    pax_part = (f" for {pax} people" if en else f" untuk {pax} orang") if pax else ""
    date_part = (
        f" on {human_date(when['date'], loc)}" if en else f" pada {human_date(when['date'], loc)}"
    ) if when["date"] else ""
    time_part = (f" at {jam} {tz_label}" if en else f" pukul {jam} {tz_label}") if jam else ""
    if action == "follow_up":
        text = (
            f"{sapa} thank you for contacting us. About your reservation request"
            f"{pax_part}{date_part}{time_part}:"
            if en else
            f"{sapa} terima kasih sudah menghubungi kami. Terkait permintaan reservasi Anda"
            f"{pax_part}{date_part}{time_part}:"
        )
        body_clean = (body or "").strip()
        if body_clean:
            return {"message": f"{text} {body_clean}"[:MAX_MESSAGE_LEN], "clarification": False,
                    "needs_body": False, "missing": []}
        return {"message": text[:MAX_MESSAGE_LEN], "clarification": True, "needs_body": True, "missing": []}

    missing = [k for k, ok in (("tanggal", when["basis"] in ("explicit", "relative")), ("jam", bool(jam))) if not ok]
    is_outside = outside or hours_state == "outside"
    # LF-074: "besok" recorded three days ago resolves to a date that is already over —
    # never a final confirmation; ask for a new date instead.
    past = date_passed(when)
    if missing or is_outside or hours_state == "unknown" or past:
        # Booking negatif: minta klarifikasi — BUKAN klaim tersedia/final.
        intro = (
            f"{sapa} thank you for contacting us. We have noted your reservation request"
            f"{pax_part}{date_part}{time_part}."
            if en else
            f"{sapa} terima kasih sudah menghubungi kami. Permintaan reservasi Anda"
            f"{pax_part}{date_part}{time_part} sudah kami catat."
        )
        if past:
            ask = (
                " That date has passed. May we know the new date you would like?"
                if en else
                " Tanggal tersebut sudah lewat. Boleh kami tahu tanggal baru yang Anda inginkan?"
            )
        elif is_outside and business_hours:
            ask = (
                f" That time is outside our business hours ({business_hours})."
                " Could you choose another time?"
                if en else
                f" Waktu tersebut di luar jam operasional kami ({business_hours}). Boleh pilih waktu lain?"
            )
        elif is_outside:
            ask = (
                " That time is outside our business hours. Could you choose another time?"
                if en else
                " Waktu tersebut di luar jam operasional kami. Boleh pilih waktu lain?"
            )
        elif missing == ["tanggal", "jam"]:
            ask = (
                " May we know the date and time you would like?"
                if en else
                " Boleh kami tahu tanggal dan jam yang Anda inginkan?"
            )
        elif missing == ["tanggal"]:
            ask = (
                " Could you confirm the date you would like?"
                if en else
                " Boleh dikonfirmasi tanggal yang Anda inginkan?"
            )
        elif missing == ["jam"]:
            ask = (
                " May we know the arrival time you would like?"
                if en else
                " Boleh kami tahu jam kedatangan yang Anda inginkan?"
            )
        else:
            ask = (
                " Please reply to this message to confirm the time; our team will"
                " confirm shortly."
                if en else
                " Mohon balas pesan ini untuk memastikan waktunya; tim kami akan segera mengonfirmasi."
            )
        return {"message": (intro + ask)[:MAX_MESSAGE_LEN], "clarification": True,
                "needs_body": False, "missing": missing + (["lewat"] if past else [])}

    text = (
        f"{sapa} thank you for contacting us. Your reservation"
        f"{pax_part}{date_part}{time_part} is confirmed. See you!"
        if en else
        f"{sapa} terima kasih sudah menghubungi kami. Reservasi Anda{pax_part}{date_part}{time_part} "
        "sudah kami konfirmasi. Sampai jumpa!"
    )
    return {"message": text[:MAX_MESSAGE_LEN], "clarification": False, "needs_body": False, "missing": []}


def slots_for_hours_check(slots: dict, created_at=None) -> dict:
    """Salinan slot dgn tanggal relatif sudah di-resolve (cek jam buka memakai
    tanggal saat permintaan dicatat, bukan 'besok' relatif terhadap hari ini)."""
    when = resolve_request_date(slots.get("tanggal"), created_at)
    return {**slots, "tanggal": when["date"] or slots.get("tanggal")}


def _load_business_hours() -> str:
    """Authority jam buka tenant (knowledge.yaml container terbit). Dipisah agar
    bisa di-monkeypatch test; REVIEW-01 R4."""
    from src.prompts import knowledge

    return str((knowledge.load_yaml().get("policies") or {}).get("business_hours") or "").strip()


def detect_hours_state(slots: dict) -> tuple[str, str | None]:
    """Keadaan jam buka utk slot yang diminta: 'inside' | 'outside' | 'unknown'.

    REVIEW-01 R4 (fail-closed): error load/parse, jam buka kosong, atau jam
    tiket kosong → 'unknown' — BUKAN dianggap di dalam jam. Hanya container
    (env TENANT_ID) yang punya authority knowledge.yaml tenant; di host dev
    tanpa TENANT_ID → 'unknown' (tidak pernah final).
    """
    if not os.environ.get("TENANT_ID"):
        return "unknown", None
    try:
        from src.prompts.hours import requested_slot_status

        hours = _load_business_hours()
        if not hours or not slots.get("jam"):
            return "unknown", hours or None
        now = None
        if os.environ.get("NFX_NOW_ISO"):
            from datetime import datetime as _dt

            now = _dt.fromisoformat(os.environ["NFX_NOW_ISO"])
        # REVIEW-02 R4a: mapping eksplisit tiga state kanonis — HANYA "open"
        # yang inside; "closed" = outside; "unknown" (jam/knowledge tak
        # terparse, padahal nonkosong) TETAP unknown — tidak pernah final.
        verdict = requested_slot_status(hours, slots.get("tanggal"), str(slots["jam"]), now=now)
        if verdict == "open":
            return "inside", hours
        if verdict == "closed":
            return "outside", hours
        return "unknown", hours
    except Exception as e:
        print(f"[ticket-wa] cek jam buka gagal (fail-closed: unknown): {e}", file=sys.stderr)
        return "unknown", None


def detect_outside_hours(slots: dict) -> tuple[bool, str | None]:
    """Kompatibilitas lama: wrapper detect_hours_state (True = outside)."""
    state, hours = detect_hours_state(slots)
    return state == "outside", hours


# ---------------------------------------------------------------------------
# Identitas penerima (server-side only)
# ---------------------------------------------------------------------------


def resolve_recipient(call_id: str | None, tenant_id: str) -> str | None:
    """Penerima = calls.caller milik call_id (DB lokal host/container).
    None bila panggilan tak ada/tanpa identitas — intent ditolak 422.

    calls.caller bisa berisi NAMA KONTAK (bukan nomor) bila penelepon tersimpan
    di kontak perangkat; mengirim ke nama bukan identitas penerima yang sah
    (transport menormalkan digit → kosong → gagal). Nilai non-nomor ditolak di
    sini supaya staf melihat "penerima belum terverifikasi" sebelum mengantre,
    bukan kegagalan kirim yang tidak jelas. Akar data (JID numerik saat call)
    adalah integrasi sesi voice agent; lihat runs/AIH-INBOX-20261103.
    """
    if not call_id or call_id == "unknown" or not tenant_id:
        return None
    from src.storage import _conn

    if call_id.startswith("chat-"):
        # Batch 3: a chat-captured request belongs to its AI Inbox conversation; the
        # conversation key (digits or name:<title>) is what the verified sender accepts.
        try:
            with _conn() as c:
                row = c.execute(
                    """SELECT l.conversation_id FROM tickets t JOIN inbox_ticket_links l
                       ON l.tenant_id = t.tenant_id AND l.ticket_id = t.id
                       WHERE t.tenant_id = ? AND t.call_id = ? ORDER BY t.id DESC LIMIT 1""",
                    (tenant_id, call_id)).fetchone()
        except Exception as e:
            print(f"[ticket-wa] baca penerima chat gagal: {e}", file=sys.stderr)
            return None
        return row[0] if row else None

    try:
        with _conn() as c:
            row = c.execute(
                "SELECT caller FROM calls WHERE call_id = ? AND tenant_id = ?",
                (call_id, tenant_id),
            ).fetchone()
    except Exception as e:
        print(f"[ticket-wa] baca penerima gagal: {e}", file=sys.stderr)
        return None
    caller = str(row["caller"]).strip() if row and row["caller"] else ""
    # An opaque Cloud API peer is usable only when the verified tenant runtime
    # stored this official call and the signed inbound chat proves the same peer.
    if str(call_id).startswith('wa-meta-') and caller.startswith('meta:'):
        from src.meta_runtime import verified_contact
        with _conn() as c:
            return caller if verified_contact(c, tenant_id, caller) else None
    if not caller or re.search(r"[A-Za-z]", caller) or len(re.sub(r"\D", "", caller)) < 8:
        return None
    return caller


def recipient_view(call_id: str | None, tenant_id: str) -> dict:
    """Penerima seperti yang AKAN dipakai transport, untuk ditinjau staf.

    status: verified (nomor = thread WhatsApp terverifikasi; send_chat_reply
    akan mengirim), number_unverified (nomor tercatat tapi transport menolak
    thread yang belum terverifikasi), label_only (panggilan hanya mencatat nama
    tampilan — bukan nomor), missing. label = nama tampilan apa adanya tanpa '~'
    (hanya untuk konteks staf, tidak pernah menjadi penerima)."""
    recipient = resolve_recipient(call_id, tenant_id)
    if recipient:
        found = _verified_conversation(tenant_id, recipient)
        if found and found[1].get('official_window_closed'):
            return {'recipient':recipient, 'recipient_status':'verified', 'recipient_label':None,
                    'send_blocker':'official_window_closed'}
        # A saved-contact chat is keyed by its title: show that title, never the key.
        label = found[1]["title"] if found and recipient.startswith("name:") else None
        return {"recipient": recipient, "recipient_status": "verified" if found else "number_unverified",
                "recipient_label": label}
    label = None
    if call_id and tenant_id:
        from src.storage import _conn

        try:
            with _conn() as c:
                row = c.execute("SELECT caller FROM calls WHERE call_id = ? AND tenant_id = ?",
                                (call_id, tenant_id)).fetchone()
            label = (str(row["caller"]).strip().lstrip("~").strip() or None) if row and row["caller"] else None
        except Exception:
            label = None
    return {"recipient": None, "recipient_status": "label_only" if label else "missing",
            "recipient_label": label}


# ---------------------------------------------------------------------------
# Sender worker (loop WA existing; flag WA_TICKET_SENDER default OFF)
# ---------------------------------------------------------------------------


def _verified_conversation(tenant_id: str, recipient: str):
    """Thread yang sudah diverifikasi adapter inbox, atau ``None``.

    D-24 memakai inbox Meta (SA2). Modul inbox bisa belum ada / berubah kontrak saat
    Wave 2, jadi lookup ini **defensif**: tidak ada modul = belum terverifikasi, bukan
    error 500 di halaman tiket. ``staff_verified_conversation`` mengembalikan
    ``(row, meta)`` dengan ``meta['official_window_closed']`` dan ``meta['title']``.
    """
    try:
        from src import inbox_wa  # type: ignore
        from src.storage import _conn

        mode = getattr(inbox_wa, "mode", None)
        verify = getattr(inbox_wa, "staff_verified_conversation", None)
        if not callable(mode) or not callable(verify) or not mode():
            return None
        with _conn() as c:
            return verify(c, tenant_id, recipient)
    except Exception:  # noqa: BLE001 - verifikasi penerima tidak boleh mematikan tiket
        return None


class ChannelSendUnavailable(RuntimeError):
    """Seam kanal Meta belum tersedia — pengiriman tidak bisa dilakukan.

    Bertipe supaya pemanggil melaporkan ``503``/antre, bukan menganggap terkirim.
    """

    code = "channel_send_unavailable"


def ticket_sender_enabled() -> bool:
    return os.environ.get("WA_TICKET_SENDER", "0") == "1"


def _whatsapp_binding(tenant_id: str) -> dict | None:
    """Baris ``channel_bindings`` WhatsApp aktif tenant, atau ``None``.

    Adapter Meta memerlukan baris binding sebagai argumen (bukan tenant_id), jadi
    transport tiket membacanya dari DB — sumber kebenaran yang sama dengan
    :mod:`src.tenant_status`.
    """
    from src.control_plane import db

    esc = str(tenant_id).replace("'", "''")
    raw = db.psql(
        "SELECT jsonb_build_object("
        "'id', id::text, 'tenant_id', tenant_id::text, 'channel', channel, "
        "'external_id', external_id, 'waba_id', waba_id, 'display_name', display_name, "
        "'phone_number', phone_number, 'mode', mode, 'status', status, "
        "'capabilities', capabilities, 'credentials_ref', credentials_ref)::text "
        "FROM public.channel_bindings "
        f"WHERE tenant_id = '{esc}' AND channel = 'whatsapp' AND status = 'active' "
        "ORDER BY updated_at DESC LIMIT 1",
        tuples_only=True,
    ).strip()
    if not raw or raw == "null":
        return None
    try:
        import json as _json

        parsed = _json.loads(raw)
    except Exception:  # noqa: BLE001
        return None
    return parsed if isinstance(parsed, dict) else None


def send_via_channel(tenant_id: str, recipient: str, message: str,
                     *, idempotency_key: str | None = None) -> str:
    """Kirim satu pesan teks tiket lewat seam kanal Meta. Return ``sent|failed_pre_send``.

    Kontrak seam (SA2 `src/channels/whatsapp_meta.send_text`) adalah **async** dan
    menerima baris ``channel_bindings``, bukan ``tenant_id``. Sender tiket sinkron,
    jadi coroutine dijalankan dengan ``asyncio.run`` di thread pemanggil.

    Raises
    ------
    ChannelSendUnavailable
        Modul kanal belum ada, binding WhatsApp aktif tidak ada, atau dipanggil di
        dalam event loop yang sudah berjalan.
    """
    try:
        from src.channels.whatsapp_meta import send_text  # type: ignore
    except Exception as e:  # noqa: BLE001 - Wave 2 belum mendarat
        raise ChannelSendUnavailable(
            f"src.channels.whatsapp_meta.send_text belum tersedia ({type(e).__name__})"
        ) from None
    if not callable(send_text):
        raise ChannelSendUnavailable("src.channels.whatsapp_meta.send_text bukan callable")
    binding = _whatsapp_binding(tenant_id)
    if not binding:
        raise ChannelSendUnavailable(
            f"binding WhatsApp aktif tidak ada untuk tenant {tenant_id}"
        )
    import asyncio

    try:
        result = asyncio.run(
            send_text(binding, recipient, message, idempotency_key=idempotency_key)
        )
    except RuntimeError as e:
        if "event loop" not in str(e).lower():
            raise
        raise ChannelSendUnavailable("sender sinkron dipanggil di dalam event loop") from None
    status = getattr(result, "status", None)
    ok = getattr(result, "ok", None)
    if ok is True or status == "sent":
        return "sent"
    return "failed_pre_send"


def process_pending_intents(tenant_id: str, limit: int = 5) -> int:
    """Kirim intent tiket pending lewat seam kanal Meta. Return jumlah TERKIRIM.

    REVIEW-01 R1/R2 dipertahankan: claim MENGATKAN payload/revision yang dibaca (revisi
    yang committed di antara select dan claim menolak claim lama). Outcome per intent:
    ``sent`` → complete sent; ``failed_pre_send`` → complete failed (aman di-retry staf);
    selain itu → DIBIARKAN unknown tanpa auto-resend (rekonsiliasi staf).

    ``tenant_id`` eksplisit (bukan ``TENANT_ID`` env container) karena proses sekarang
    melayani banyak tenant.
    """
    if not ticket_sender_enabled():
        return 0
    # last_send_outcome sudah tidak ada; lock tetap mencegah dua tick di proses ini
    # memproses intent yang sama bersamaan.
    if not _sender_tick_lock.acquire(blocking=False):
        return 0
    try:
        return _process_pending_intents_locked(tenant_id, limit=limit)
    finally:
        _sender_tick_lock.release()


# D-24: `src/channel_ownership.py` (fence penulis ganda QR vs official) dihapus.
# Pemeriksaan aktor staf tetap dibutuhkan sebelum efek keluar, jadi fungsinya
# dipindah ke sini apa adanya (fail-closed: akses tak terbaca = jangan kirim).


def _actor_dispatch_state(tenant: str, stored_actor: str | None) -> str:
    """Cek aktor staf tepat sebelum efek keluar (``active``/``revoked``/``unavailable``).

    Fail-closed: aktor tak dikenal atau akses staf tak terbaca → ``unavailable``.
    """
    from uuid import UUID

    value = str(stored_actor or "")
    tagged = value.startswith("user:")
    try:
        actor = str(UUID(value.removeprefix("user:")))
    except ValueError:
        # Baris tiket lama menyimpan email (owner-only) atau tanpa aktor (STOP sistem).
        return "revoked" if tagged else "active"
    configured = os.environ.get("TENANT_ID", "").strip()
    if configured and configured != tenant:
        return "revoked"
    from src.tenant_staff_access import actor_for

    try:
        member = actor_for(actor, tenant)
    except Exception:  # noqa: BLE001 — akses staf tak terbaca = jangan kirim
        return "unavailable"
    if member is None:
        return "revoked"
    role = getattr(member, "role", None)
    return "active" if role in ("staff", "owner") else "unavailable"


def _process_pending_intents_locked(tenant_id: str, limit: int = 5) -> int:
    from src.storage import ticket_wa as twa

    if not tenant_id:
        return 0
    sent = 0
    for intent in twa.list_pending_intents(tenant_id, limit=max(1, int(limit))):
        member = _actor_dispatch_state(tenant_id, intent.get("created_by"))
        if member == "unavailable":
            continue
        intent_id = intent["id"]
        intent_revision = intent["revision"]
        intent_message = intent["message"]
        intent_recipient = intent["recipient"] or ""
        attempt_token = __import__("uuid").uuid4().hex
        if not twa.claim_intent(intent_id, intent_revision, intent_message, attempt_token):
            continue  # payload berubah/diklaim worker lain — baca ulang tick berikut
        if member == "revoked":
            twa.complete_attempt(intent_id, attempt_token, "failed", "actor_revoked", "failed")
            continue
        twa.touch_attempt(intent_id, attempt_token)
        try:
            if not twa.intent_owned_by(intent_id, attempt_token):
                twa.add_intent_event(intent_id, "attempt-result", "fenced: ownership lepas sebelum dispatch")
                continue
            outcome = send_via_channel(tenant_id, intent_recipient, intent_message)
        except ChannelSendUnavailable as e:
            twa.add_intent_event(intent_id, "attempt-result", f"channel unavailable: {e}")
            twa.complete_attempt(intent_id, attempt_token, "failed", "channel_unavailable", "failed")
            continue
        except Exception as e:  # noqa: BLE001 - hasil tidak pasti: biarkan unknown
            twa.add_intent_event(
                intent_id, "attempt-result", f"exception: {type(e).__name__}"
            )
            continue
        if outcome == "sent":
            if twa.complete_attempt(intent_id, attempt_token, "sent", event_kind="sent"):
                sent += 1
            else:
                twa.add_intent_event(intent_id, "attempt-result", "fenced: ownership dilepas saat dispatch")
        elif outcome == "failed_pre_send":
            if member == "unavailable":
                twa.hold_before_submit(intent_id, attempt_token)
                continue
            twa.complete_attempt(
                intent_id, attempt_token, "failed",
                detail="actor_revoked" if member == "revoked" else "gagal sebelum kirim (kanal Meta)",
                event_kind="failed",
            )
        else:
            twa.add_intent_event(
                intent_id, "attempt-result", "unknown outcome — menunggu rekonsiliasi staf"
            )
    return sent
