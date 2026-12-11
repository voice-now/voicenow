"""Legacy declarative workflow sections.

Produces the intent-boundary, fallback and closing sections from a tenant
``workflow_config``. Returns an empty list when there is no workflow. ``locale``
selects the instruction text; the section headings stay identifiers.
"""

from __future__ import annotations

from src.prompts.locales import normalize_locale as _loc

# INT-10: workflow deklaratif (docs/17 §5.4) → instruksi prompt (docs/17 §6).
# Hanya dirender bila workflow_config diberikan; tanpanya output identik INT-09.
# Section headings stay internal identifiers (``## BATAS_INTENT_FAQ``); only the
# instruction body is translated.
_WORKFLOW_INTENT_LINES: dict[str, dict[str, tuple[str, str]]] = {
    "id": {
        "faq": (
            "## BATAS_INTENT_FAQ",
            "- Pertanyaan FAQ/info bisnis (layanan, harga, jadwal, kebijakan) TIDAK dilayani lewat telepon ini.\n"
            "- Arahkan penelepon ke staf untuk info tersebut; JANGAN panggil tool search_business_info.",
        ),
        "reservation": (
            "## BATAS_INTENT_RESERVASI",
            "- Reservasi/pemesanan TIDAK dilayani lewat telepon ini.\n"
            "- Arahkan penelepon ke staf; JANGAN panggil tool create_ticket.",
        ),
        "escalation": (
            "## BATAS_INTENT_ESKALASI",
            "- Sambungan ke staf TIDAK tersedia lewat telepon ini.\n"
            "- Catat nomor penelepon dan janjikan staf menelepon balik; JANGAN panggil tool escalate.",
        ),
    },
    "en": {
        "faq": (
            "## BATAS_INTENT_FAQ",
            "- FAQ/business-info questions (services, prices, schedule, policies) are NOT handled on this phone line.\n"
            "- Direct the caller to staff for that information; do NOT call the search_business_info tool.",
        ),
        "reservation": (
            "## BATAS_INTENT_RESERVASI",
            "- Reservations/bookings are NOT handled on this phone line.\n"
            "- Direct the caller to staff; do NOT call the create_ticket tool.",
        ),
        "escalation": (
            "## BATAS_INTENT_ESKALASI",
            "- A live transfer to staff is NOT available on this phone line.\n"
            "- Record the caller's number and promise that staff will call back; do NOT call the escalate tool.",
        ),
    },
}


_WORKFLOW_FALLBACK_LINE: dict[str, tuple[str, str]] = {
    "id": (
        "## FALLBACK",
        "- Bila tidak yakin dengan jawaban atau tool gagal: tawarkan bantuan staf lalu panggil escalate, jangan mengarang.",
    ),
    "en": (
        "## FALLBACK",
        "- If you are unsure of the answer or the tool fails: offer staff help and then call escalate, do not invent.",
    ),
}

def _render_workflow_sections(workflow_config: dict | None, locale: str = "en") -> list[str]:
    """Render workflow_config deklaratif jadi section prompt. [] bila kosong."""
    if not isinstance(workflow_config, dict) or not workflow_config:
        return []
    loc = _loc(locale)
    sections: list[str] = []
    intents = workflow_config.get("intents")
    if isinstance(intents, dict):
        for intent, (heading, body) in _WORKFLOW_INTENT_LINES[loc].items():
            if intents.get(intent) is False:
                sections.append(f"{heading}\n{body}")
    # NR-16: auto_routing (konfirmasi ulang vs langsung) tak dirender lagi — permintaan
    # selalu dicatat apa adanya tanpa konfirmasi ulang (owner 7 Okt).
    fallback = workflow_config.get("fallback")
    if isinstance(fallback, str) and fallback.strip().lower() == "offer_staff":
        sections.append(f"{_WORKFLOW_FALLBACK_LINE[loc][0]}\n{_WORKFLOW_FALLBACK_LINE[loc][1]}")
    closing = workflow_config.get("closing")
    if isinstance(closing, str) and closing.strip():
        head = "Close the call with:" if loc == "en" else "Tutup panggilan dengan:"
        sections.append(f'## PENUTUP\n- {head} "{closing.strip()}"')
    return sections
