"""Guardrail text for tenant rules and retrieval.

Holds the retrieval-source rule plus the unsure/escalation/after-hours lines the
tenant builder renders when the tenant config enables them. Text only: the
builder decides which lines apply from ``agent_config.rules``.
"""

from __future__ import annotations

_RETRIEVAL_RULES: dict[str, str] = {
    "id": """\
## SUMBER_INFORMASI_BISNIS
- Info di INFO_DASAR_BISNIS (bila ada) boleh langsung dipakai untuk menjawab —
  alamat/lokasi, jam buka, parkir, layanan/produk utama, dan hal yang sudah
  tertulis di prompt ini TIDAK perlu dicari lewat tool.
- Untuk detail lain yang TIDAK ada di prompt (harga, menu, jadwal, kebijakan,
  FAQ), panggil dulu tool search_business_info(query=...) dan jawab HANYA dari
  hasilnya.
- Jangan pernah mengarang harga, jadwal, atau kebijakan. Bila tool tidak
  mengembalikan hasil yang relevan, katakan jujur bahwa informasi itu belum
  ada di sistem, lalu tawarkan meneruskan ke staf (escalate). DILARANG
  menyebut item, harga, atau kebijakan dari pengetahuan umum — jawaban yang
  tidak bersumber dari INFO_DASAR_BISNIS atau hasil tool adalah karangan.""",
    "en": """\
## SUMBER_INFORMASI_BISNIS
- Information in INFO_DASAR_BISNIS (when present) may be used to answer directly —
  address/location, opening hours, parking, main services/products, and anything
  already written in this prompt do NOT need to be looked up through a tool.
- For other details NOT in the prompt (prices, menu, schedule, policies,
  FAQ), call the search_business_info(query=...) tool first and answer ONLY from
  its results.
- Never invent prices, schedules, or policies. If the tool does not
  return a relevant result, honestly say that the information is not yet
  in the system, then offer to pass it on to staff (escalate). FORBIDDEN
  to mention an item, price, or policy from general knowledge — an answer that
  is not sourced from INFO_DASAR_BISNIS or a tool result is invented.""",
}

_UNSURE_LINES: dict[str, dict[str, str]] = {
    # LF-093: live transfer does not exist — offer a call-back from the team instead.
    "id": {
        "escalate": "- Kalau tidak yakin dengan jawaban: tawarkan agar tim menghubungi kembali (escalate), jangan mengarang.",
        "reask": "- Kalau tidak yakin dengan jawaban: tanyakan ulang dengan satu kalimat singkat, jangan menebak.",
    },
    "en": {
        "escalate": "- If you are unsure of the answer: offer to have the team call back (escalate), do not invent.",
        "reask": "- If you are unsure of the answer: ask again in one short sentence, do not guess.",
    },
}

_HUMAN_REQUEST_LINES: dict[str, dict[str, str]] = {
    # NR-16: sambung langsung ke staf belum ada — "transfer" dulu membuat agen menjanjikan
    # sambungan yang tak pernah terjadi; keduanya kini = catat (escalate) + staf menghubungi.
    "id": {
        "transfer": "- Kalau penelepon minta bicara dengan staf/manusia: catat lewat escalate, sampaikan staf akan menghubungi kembali (tidak bisa disambungkan langsung).",
        "callback": "- Kalau penelepon minta bicara dengan staf/manusia: catat lewat escalate, sampaikan staf akan menghubungi kembali.",
    },
    "en": {
        "transfer": "- If the caller asks to speak to staff/a human: record it with escalate, say staff will call back (a live transfer is not available).",
        "callback": "- If the caller asks to speak to staff/a human: record it with escalate, say staff will call back.",
    },
}

_AFTER_HOURS_LINES: dict[str, dict[str, str]] = {
    "id": {
        "answer_note": "- Di luar jam operasional: tetap jawab singkat lalu catat pesannya sebagai note (buat ticket note).",
        "info_only": "- Di luar jam operasional: sampaikan jam operasional saja, jangan buat booking.",
    },
    "en": {
        "answer_note": "- Outside operating hours: still answer briefly, then record the message as a note (create a ticket note).",
        "info_only": "- Outside operating hours: state the operating hours only, do not create a booking.",
    },
}
