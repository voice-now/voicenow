"""INFO INTI block — the facts an S2S agent answers without a tool call.

Part of the :mod:`src.prompts.knowledge` split; the facade re-exports every name here.
"""
from __future__ import annotations

from src.prompts.parts.knowledge.sections import _first_text, _rupiah_short
from src.prompts.parts.knowledge.store import load_yaml


# HUM-06 (§6.4): INFO INTI — fakta yang boleh dijawab LANGSUNG tanpa tool di
# varian prompt S2S. Diambil dari identity/policies/payment/offerings KB tenant;
# key yang tidak ada di KB dilewati (tanpa placeholder, §5.1).
_INFO_INTI_KONTAK_KEYS = ("phone", "whatsapp", "contact", "email")
_INFO_INTI_OFFERING_MAX = 5
# Handset UAT 20 Okt: 60 memotong "…; harga 87 ribu" — harga hilang dari prompt.
_INFO_INTI_NAME_MAX = 120

# INFO INTI row labels. English is the default; the Indonesian labels the agents
# were tuned with stay behind locale="id".
_INFO_INTI_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "address": "Address",
        "hours": "Opening hours",
        "open_now": "Open now",
        "closed_now": "Closed now",
        "parking": "Parking",
        "contact": "Contact",
        "payment": "Payment",
        "facilities": "Facilities",
        "breakfast_yes": "breakfast included",
        "breakfast_no": "breakfast not included",
        "checkin": "check-in",
        "checkout": "check-out",
        "transfer": "airport transfer",
        "menu": "Main menu/services",
        "services": "Main services",
    },
    "id": {
        "address": "Alamat",
        "hours": "Jam buka",
        "open_now": "Saat ini: buka",
        "closed_now": "Saat ini: tutup",
        "parking": "Parkir",
        "contact": "Kontak",
        "payment": "Pembayaran",
        "facilities": "Fasilitas",
        "breakfast_yes": "sarapan termasuk",
        "breakfast_no": "sarapan tidak termasuk",
        "checkin": "check-in",
        "checkout": "check-out",
        "transfer": "transfer bandara",
        "menu": "Menu/layanan andalan",
        "services": "Layanan andalan",
    },
}


def _clip_words(text: str, limit: int) -> str:
    """Potong di batas kata (info andalan tidak berhenti di tengah kata)."""
    t = text.strip()
    if len(t) <= limit:
        return t
    cut = t[:limit].rsplit(" ", 1)[0].rstrip(",;.")
    return (cut or t[:limit]).strip()


def render_info_inti(data: dict | None = None, locale: str | None = None) -> str:
    """Blok INFO INTI varian S2S: alamat, jam buka, parkir, kontak/pembayaran,
    fakta kebijakan ringkas (sarapan/check-in-out/transfer — HUM-08R), lalu
    3–5 menu/layanan andalan + harga bila tersedia.

    Kosong → "" (builder men-skip section — §5.1 tanpa placeholder).

    English-first: ``locale`` defaults to the KB ``identity.language`` (the value
    ``kb_render.render_knowledge_yaml`` writes from the tenant's configured
    language), then to ``en``. The tuned Indonesian labels stay behind
    ``locale="id"``. The ``INFO INTI:`` heading itself stays for both locales: it
    is the section marker that matches ``## INFO_INTI``.
    """
    data = data if data is not None else load_yaml()
    ident = data.get("identity") or {}
    pol = data.get("policies") or {}
    from src.prompts.locales import normalize_locale

    raw_locale = locale if locale is not None else (
        ident.get("language") if isinstance(ident, dict) else None
    )
    loc = normalize_locale(raw_locale)
    labels = _INFO_INTI_LABELS[loc]
    lines: list[str] = []
    alamat = _first_text(ident.get("address"), ident.get("location"))
    if alamat:
        lines.append(f"- {labels['address']}: {alamat}")
    hours = _first_text(pol.get("business_hours"), ident.get("business_hours"))
    if hours:
        from src.prompts.hours import closed_days_note, evaluate_now
        from src.prompts.tts import hours_to_speech

        note = closed_days_note(hours, loc)
        # WA-TIME: digit "10.00 – 22.00" dibaca Omni "sepuluh nol" — render
        # kata alami + status saat ini (WA 3 Nov 01.18 WITA dijawab "buka").
        # English keeps the digits (the English prompt renders clocks as digits too).
        spoken_hours = hours_to_speech(hours) if loc == "id" else hours
        line = f"- {labels['hours']}: {spoken_hours}" + (f" ({note})" if note else "")
        status = evaluate_now(hours)
        if status == "open":
            line += f". {labels['open_now']}"
        elif status == "closed":
            line += f". {labels['closed_now']}"
        lines.append(line)
    parkir = _first_text(pol.get("parking"), pol.get("parkir"), ident.get("parking"))
    if parkir:
        lines.append(f"- {labels['parking']}: {parkir}")
    kontak = _first_text(*(ident.get(k) for k in _INFO_INTI_KONTAK_KEYS), pol.get("contact"))
    if kontak:
        lines.append(f"- {labels['contact']}: {kontak}")
    payment = data.get("payment") or {}
    bayar = _first_text(payment.get("methods"), pol.get("payment"))
    if bayar:
        lines.append(f"- {labels['payment']}: {bayar}")
    # HUM-08R (§8 putaran 2): fakta kebijakan ringkas ikut INFO INTI supaya
    # dijawab LANGSUNG tanpa tool — pertanyaan "sarapan termasuk?" (villa_02,
    # bahasa Inggris) tidak boleh memicu search_business_info. Key yang tidak
    # ada di KB dilewati (tanpa placeholder).
    fasilitas: list[str] = []
    if "breakfast_included" in pol:
        fasilitas.append(labels["breakfast_yes"] if pol.get("breakfast_included")
                         else labels["breakfast_no"])
    _ci = _first_text(pol.get("checkin"), pol.get("check_in"))
    _co = _first_text(pol.get("checkout"), pol.get("check_out"))
    if _ci:
        fasilitas.append(f"{labels['checkin']} {_ci}")
    if _co:
        fasilitas.append(f"{labels['checkout']} {_co}")
    if pol.get("airport_transfer_idr") is not None:
        fasilitas.append(f"{labels['transfer']} {_rupiah_short(pol['airport_transfer_idr'])}")
    if fasilitas:
        lines.append(f"- {labels['facilities']}: " + ", ".join(fasilitas))
    items: list[str] = []
    for o in (data.get("offerings") or [])[:_INFO_INTI_OFFERING_MAX]:
        if not isinstance(o, dict) or not str(o.get("name") or "").strip():
            continue
        label = _clip_words(str(o["name"]), _INFO_INTI_NAME_MAX)
        if o.get("price") is not None:
            label += f" ({_rupiah_short(o['price'])})"
        items.append(label)
    if items:
        lines.append(f"- {labels['menu']}: " + "; ".join(items))
    elif _first_text(pol.get("services")):
        lines.append(f"- {labels['services']}: " + _first_text(pol.get("services")))
    if not lines:
        return ""
    from src.prompts.tts import spell_rupiah

    # Handset 20 Okt: nominal ditulis dalam kata supaya Omni mengucapkannya
    # dalam bahasa Indonesia, bukan "Rp45.000" dibaca Inggris/digit. English
    # keeps "Rp 45.000": digits are the right reading there.
    text = "INFO INTI:\n" + "\n".join(lines)
    return spell_rupiah(text) if loc == "id" else text
