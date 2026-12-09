"""Kepemilikan kebijakan ucapan hasil capture (B1 VOICE-REFACTOR-20261107).

Satu sumber aturan ucapan status capture lintas channel. Perbedaan channel
EKSPLISIT (bukan kebetulan):
  - ``voice`` (telepon): tutup dengan menyebut detail canonical SEKALI —
    penelepon tidak membaca tiket di layar.
  - ``text`` (chat/REST UI): SATU kalimat tanpa echo detail — detail terlihat
    di UI tiket.
Anti-kepastian-palsu sama di kedua channel: tidak menjanjikan kanal
follow-up, estimasi waktu, atau kepastian ketersediaan; pencatatan ≠ keputusan
tim (status tetap "menunggu konfirmasi tim"). Konsumen: `src/pipeline/core.py`
(renderer suara) dan `src/ticket.py` (instruksi hasil REST/teks).
"""

from __future__ import annotations

from src.capture_status import (
    NOT_SAVED,
    SAVED,
    STAFF_FINAL,
    UNCERTAIN,
)

# Status khusus: staf akan menghubungi kembali (tool escalate).
ESCALATED = "permintaan_staf"

# Revisi kebijakan ucapan — naikkan bila aturan status capture berubah;
# direkam ke provenance telemetri (B3). r2 (R3-03 RUN3): fase koreksi/detail
# susulan punya instruksi sendiri (akui singkat) — r1 tidak mengenal fase.
REVISION = "sp-2026-11-08-r2"

_ECHO_FIELDS_ORDER = ("nama", "tanggal", "jam", "pax")


def _detail_human(detail: dict | None) -> str:
    if not detail:
        return ""
    parts = [
        f"{k} {detail[k]}"
        for k in _ECHO_FIELDS_ORDER
        if detail.get(k) not in (None, "")
    ]
    return ", ".join(parts)


def _capture_instruction_id(
    status: str, channel: str, detail: dict | None = None, phase: str = "initial",
) -> str:
    """Indonesian capture-status instruction (tuned text, kept byte-identical)."""
    voice = channel == "voice"
    if status == SAVED:
        if voice and phase == "correction":
            # R3-03: koreksi berhasil cukup diakui singkat — kontrak yang sama
            # dengan template_followup_line; status tidak berubah jadi
            # confirmed dan tidak ada instruksi mengulang seluruh penutup.
            return (
                "Koreksi/detail susulan tersimpan. Akui perubahan yang tersimpan secara SINGKAT "
                "(mis. \"Baik, jumlahnya saya ubah menjadi lima orang ya.\") — jangan ulangi "
                "seluruh skrip penutup awal dan jangan membacakan semua detail lama. Status "
                "tetap menunggu konfirmasi tim; sebut ulang statusnya hanya bila penelepon "
                "menanyakan atau perubahan mengubah statusnya. Jangan menjanjikan kanal "
                "follow-up, estimasi waktu, atau kepastian."
            )
        if voice:
            if detail:
                human = _detail_human(detail)
                return (
                    f"Tercatat ({human}). Tutup dengan menyebut detail yang tercatat itu + status "
                    "masih menunggu konfirmasi tim + tim yang menindaklanjuti; jangan menjanjikan "
                    "kanal follow-up, estimasi waktu, atau kepastian, dan jangan menyebut detail "
                    "di luar daftar ini."
                )
            return (
                "Tercatat. Status masih menunggu konfirmasi tim dan tim yang menindaklanjuti; "
                "jangan menjanjikan kanal follow-up, estimasi waktu, atau kepastian, dan jangan "
                "mengarang detail yang tidak ada di hasil ini."
            )
        return (
            "Sampaikan SATU kalimat: permintaannya sudah dicatat dan tim yang menindaklanjuti, "
            "statusnya masih menunggu konfirmasi tim. Jangan membacakan ulang detail, jangan "
            "bertanya data lain, jangan menjanjikan ketersediaan."
        )
    if status == NOT_SAVED:
        if voice:
            return (
                "Belum tercatat: pencatatan belum berhasil. Katakan jujur bahwa permintaannya "
                "belum tercatat dan tawarkan mencoba lagi; jangan mengklaim permintaan sudah "
                "beres atau akan sampai ke tim."
            )
        return (
            "Tambahan/perubahan permintaan barusan BELUM tersimpan, jadi tim belum menerimanya. "
            "Sampaikan jujur dan singkat bahwa tambahan itu belum bisa dicatat lewat panggilan ini "
            "(ralat bila tadi sudah bilang dicatat/ditambahkan). Jangan menyebut sistem, database, "
            "atau error, dan jangan menjanjikan tim akan menindaklanjuti tambahan itu."
        )
    if status == STAFF_FINAL:
        # RV03: DUA fakta sekaligus — keputusan staf atas permintaan lama tetap
        # final, DAN perubahan/permintaan baru ini belum tercatat (tidak
        # disamarkan dengan status permintaan lama).
        if voice:
            return (
                "Permintaan sebelumnya sudah ditindaklanjuti staf, keputusannya final. TAPI "
                "perubahan/permintaan baru ini BELUM tercatat — katakan jujur bahwa perubahan "
                "barunya belum berhasil dicatat, ralat singkat bila tadi sudah bilang dicatat. "
                "Jangan mencatat ulang atau membuka permintaan lama, jangan menyebut sistem atau "
                "error, dan jangan menjanjikan penerusan perubahan itu."
            )
        return (
            "Keputusan staf atas permintaan sebelumnya tetap final, tetapi perubahan baru BELUM "
            "tersimpan — sampaikan singkat bahwa perubahan itu belum bisa dicatat (ralat bila "
            "tadi sudah bilang dicatat). Jangan menghidupkan permintaan lama dan jangan "
            "menjanjikan penerusan perubahan itu."
        )
    if status == UNCERTAIN:
        if voice:
            return (
                "Belum dapat dipastikan apakah permintaan sudah tercatat. Katakan jujur belum "
                "dapat dipastikan; jangan mengklaim pencatatan berhasil atau gagal, dan jangan "
                "mencatat ulang sekarang."
            )
        return (
            "Belum dapat dipastikan apakah permintaan sudah tercatat. Jangan mengklaim salah "
            "satu; pemeriksaan akhir panggilan yang merekonsiliasi."
        )
    if status == ESCALATED:
        return (
            "Sampaikan permintaan sudah dicatat dan staf akan menghubungi kembali, lalu tanyakan "
            "apakah ada lagi. Panggilan TIDAK diputus."
        )
    raise ValueError(f"status kebijakan ucapan tidak dikenal: {status!r}")


def _capture_instruction_en(
    status: str, channel: str, detail: dict | None = None, phase: str = "initial",
) -> str:
    """English capture-status instruction (English-first default)."""
    voice = channel == "voice"
    if status == SAVED:
        if voice and phase == "correction":
            return (
                "Correction/follow-up details saved. Acknowledge the saved change BRIEFLY "
                "(e.g. \"Alright, I've changed it to five people.\") — do not repeat the whole "
                "opening closing script and do not read back all the old details. The status "
                "stays waiting for the team's confirmation; repeat the status only if the "
                "caller asks or the change alters it. Do not promise a follow-up channel, a "
                "time estimate, or certainty."
            )
        if voice:
            if detail:
                human = _detail_human(detail)
                return (
                    f"Recorded ({human}). Close by naming the recorded details + the "
                    "still-waiting-for-the-team status + that the team follows up; do not "
                    "promise a follow-up channel, a time estimate, or certainty, and do not "
                    "mention details outside this list."
                )
            return (
                "Recorded. The status is still waiting for the team's confirmation and the "
                "team follows up; do not promise a follow-up channel, a time estimate, or "
                "certainty, and do not invent details that are not in this result."
            )
        return (
            "Say ONE sentence: the request has been recorded and the team follows up, its "
            "status is still waiting for the team's confirmation. Do not read the details "
            "back, do not ask for other data, do not promise availability."
        )
    if status == NOT_SAVED:
        if voice:
            return (
                "Not recorded: saving did not succeed. Say honestly that the request has not "
                "been recorded and offer to try again; do not claim the request is done or "
                "will reach the team."
            )
        return (
            "The latest addition/change to the request was NOT saved, so the team has not "
            "received it. Say honestly and briefly that the addition cannot be recorded "
            "through this call (correct it if you said it was recorded/added earlier). Do not "
            "mention the system, database, or an error, and do not promise the team will act "
            "on that addition."
        )
    if status == STAFF_FINAL:
        # RV03: two facts at once — the staff decision on the old request is
        # final AND this new change is not recorded (never blurred together).
        if voice:
            return (
                "The earlier request has already been handled by staff and its decision is "
                "final. BUT this new change/request is NOT recorded — say honestly that the "
                "new change could not be recorded, with a brief correction if you said it was "
                "recorded earlier. Do not re-record or reopen the old request, do not mention "
                "the system or an error, and do not promise that the change will be passed on."
            )
        return (
            "The staff decision on the earlier request stays final, but the new change is NOT "
            "saved — say briefly that the change cannot be recorded (correct it if you said "
            "earlier that it was recorded). Do not revive the old request and do not promise "
            "that the change will be passed on."
        )
    if status == UNCERTAIN:
        if voice:
            return (
                "It cannot be confirmed whether the request has been recorded. Say honestly "
                "that it cannot be confirmed; do not claim the recording succeeded or failed, "
                "and do not re-record now."
            )
        return (
            "It cannot be confirmed whether the request has been recorded. Do not claim either "
            "way; the end-of-call check reconciles it."
        )
    if status == ESCALATED:
        return (
            "Say that the request has been recorded and staff will call back, then ask if "
            "there is anything else. The call is NOT disconnected."
        )
    raise ValueError(f"status kebijakan ucapan tidak dikenal: {status!r}")


def capture_instruction(
    status: str, channel: str, detail: dict | None = None, phase: str = "initial",
    locale: str = "en",
) -> str:
    """Instruksi ucapan untuk satu status capture pada satu channel + fase.

    R3-03: `phase` = fase interaksi yang DITENTUKAN SERVER (domain outcome +
    canonical saved diff — bukan boolean dari model):
      - ``initial``: capture pertama permintaan baru.
      - ``correction``: detail susulan/koreksi yang di-merge/update ke tiket
        yang sama (tiket sudah ada sebelumnya).
    Fase hanya mengubah rasa SAVED; status gagal/tidak pasti/staf-final
    kebijakannya sama untuk semua fase (kejujuran tidak tergantung fase).

    English-first: ``locale`` defaults to ``en``; the tuned Indonesian
    instruction set stays behind ``locale="id"``. A caller that knows the
    tenant language should pass it, exactly like the prompt builders.
    """
    from src.prompts.locales import normalize_locale

    if normalize_locale(locale) == "id":
        return _capture_instruction_id(status, channel, detail, phase)
    return _capture_instruction_en(status, channel, detail, phase)


def booking_engine_instruction(
    status: str,
    reference_code: str,
    no_show_timer_minutes: int = 0,
) -> str:
    """Instruksi ucapan jujur untuk hasil Booking Engine terintegrasi (docs/04-voicenow-integration.md).

    - confirmed: boleh menyebut reservasi sudah terkonfirmasi + kode VN-... + hold timer.
    - not_confirmed: WAJIB menyebut permintaan dicatat dan sedang menunggu konfirmasi tim.
    Dilarang mengarang tautan ubah/batal (fitur v1.1).
    """
    if status == "confirmed":
        hold_note = (
            f" Meja ditahan selama {int(no_show_timer_minutes)} menit dari jam kedatangan."
            if no_show_timer_minutes and int(no_show_timer_minutes) > 0
            else ""
        )
        return (
            f"Reservasi Anda sudah terkonfirmasi dengan kode {reference_code}.{hold_note} "
            "Jangan mengarang tautan ubah atau batal."
        )
    if status == "not_confirmed":
        return (
            f"Permintaan reservasi Anda sudah kami catat dengan kode {reference_code} "
            "dan sedang menunggu konfirmasi tim kami. Jangan mengarang tautan ubah atau batal."
        )
    raise ValueError(f"status booking engine tidak dikenal: {status!r}")


# ---- aturan penutup per FASE untuk template prompt (RV05) -------------------
#
# Satu pemilik makna penutup dengan `capture_instruction`: template TIDAK
# lagi menuliskan kebijakan penutupnya sendiri. Contoh dialog (few-shot)
# tetap milik profil — contoh fase awal, maknanya mengikuti kebijakan ini.


def template_capture_line(locale: str = "en") -> str:
    """Fase permintaan BARU (S2S): tutup dengan detail tercatat sekali + status.

    Makna identik dengan capture_instruction(SAVED, "voice", detail).
    ``locale="id"`` = teks lama apa adanya; default ``en`` = terjemahan.
    """
    if locale == "id":
        return (
            "Ada permintaan → create_ticket dengan detail yang disebut, lalu tutup dengan menyebut "
            "SEKALI detail yang tercatat + status BELUM dikonfirmasi tim, mis. \"Baik, saya catat "
            "untuk empat orang besok jam tiga sore ya — statusnya masih menunggu konfirmasi tim.\" "
            "Ini menutup pencatatan, bukan konfirmasi booking."
        )
    return (
        "There is a request → create_ticket with the details mentioned, then close by naming "
        "the recorded details ONCE + the NOT-yet-confirmed-by-the-team status, e.g. \"Alright, "
        "I've noted four people tomorrow at three in the afternoon — it is still waiting for "
        "the team's confirmation.\" This closes the recording, not a booking confirmation."
    )


def template_legacy_capture_line(tutup: str, locale: str = "en") -> str:
    """Fase permintaan BARU (legacy/HUM-04): teks persis sebelum refactor,
    kini dimiliki speech_policy — template hanya merender (RV05)."""
    if locale == "id":
        return (
            f"- Penelepon minta reservasi/booking/janji temu/pesanan/minta dihubungi → panggil "
            f"create_ticket dengan detail yang sudah ia sebut, lalu tutup dengan SATU kalimat: \"{tutup}\""
        )
    return (
        f"- The caller asks for a reservation/booking/appointment/order/asks to be contacted → call "
        f"create_ticket with the details they have already given, then close with ONE sentence: \"{tutup}\""
    )


def template_followup_line(locale: str = "en") -> str:
    """Fase susulan/KOREKSI: akui perubahan singkat — tanpa mengulang skrip
    awal atau semua detail lama (RV05: frasa penutup tidak diwajibkan
    berulang pada setiap koreksi)."""
    if locale == "id":
        return (
            "Detail susulan/koreksi → create_ticket lagi, lalu akui perubahan terbarunya secara "
            "SINGKAT (mis. \"Baik, saya ubah jadi lima orang ya.\") — jangan ulangi seluruh skrip "
            "penutup atau semua detail lama. Status tetap menunggu konfirmasi tim; sebut ulang "
            "statusnya hanya bila penelepon menanyakan atau relevan dengan perubahan itu."
        )
    return (
        "Follow-up/correction details → create_ticket again, then acknowledge the latest change "
        "BRIEFLY (e.g. \"Alright, I've changed it to five people.\") — do not repeat the whole "
        "closing script or every old detail. The status stays waiting for the team's confirmation; "
        "repeat the status only if the caller asks or it is relevant to the change."
    )
