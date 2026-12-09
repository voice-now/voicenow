"""Tool definitions (OpenAI-compatible) and the per-vertical/tenant filters.

Data-only source of truth: ``TOOLS_SCHEMA`` is the Indonesian schema and the
``*_EN`` mirrors carry the English copy. Every filter returns a NEW list, so the
global schema is never mutated by a per-tenant call.
"""
from __future__ import annotations

from src.tools.base import TENANT_TOOL_NAMES, _KNOWN_TOOLS
from src.tools.browser import NAVIGATE_TARGETS
from src.tools.validation import required_for_tool


_VERTICAL_ARG = {
    "vertical": {
        "type": "string",
        "description": "Vertikal bisnis: 'villa' (default), 'restaurant', 'sales_meeting', 'clinic'.",
        "enum": ["villa", "restaurant", "sales_meeting", "clinic", "voice_now",
                 "retail", "properti", "logistik"],
    },
}

_SLOT_ARGS = {
    "nama": {"type": "string", "description": "Nama pemesan/pasien/caller."},
    "tanggal": {"type": "string", "description": "Tanggal APA ADANYA dari ucapan caller."},
    "pax": {"type": "integer", "description": "Jumlah orang/pasien."},
    "malam": {"type": "integer", "description": "Jumlah malam menginap (villa)."},
    "jam": {"type": "string", "description": "Jam kedatangan, mis. '19.00' (restaurant/clinic)."},
    "dokter": {"type": "string", "description": "Nama dokter (clinic)."},
    "keluhan": {"type": "string", "description": "Keluhan pasien (clinic)."},
    "area": {"type": "string", "description": "Area meja: indoor / outdoor / bar (restaurant)."},
    "room_pref": {"type": "string", "description": "Preferensi kamar (villa)."},
    "catatan": {"type": "string", "description": "Catatan tambahan."},
    # BT-01: slot vertical baru (retail/properti/logistik).
    "kebutuhan": {"type": "string", "description": "Kebutuhan/permintaan caller (retail/logistik), mis. 'tukar barang', 'keluhan kiriman'."},
    "resi": {"type": "string", "description": "Nomor resi kiriman (logistik)."},
    "minat": {"type": "string", "description": "Unit/produk yang diminati (properti)."},
}


def _schema(
    name: str, description: str, required: list[str], extra: dict | None = None, optional_slots: tuple[str, ...] = ()
) -> dict:
    # Slot lintas vertikal sengaja DIPERTAHANKAN (dokter di check_availability/create_ticket dll. —
    # enum vertical adalah guard-nya; prune hanya tool non-slot-filling).
    props = {k: _SLOT_ARGS[k] for k in required if k in _SLOT_ARGS}
    props.update({k: _SLOT_ARGS[k] for k in optional_slots if k in _SLOT_ARGS})
    props.update(_VERTICAL_ARG)
    props.update(extra or {})
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": props,
                "required": required,
                "additionalProperties": False,
            },
        },
    }

# English translations of the model-facing tool descriptions (English is the
# default prompt language). ``TOOLS_SCHEMA`` stays the Indonesian source of
# truth — nothing is removed — and these entries are used only when a prompt is
# rendered with ``locale="en"`` (see prompts/sections.py `_build_tools_section`).
# Parameter descriptions are localized by ``localize_tools_schema`` below, so
# the schema sent to the model is English too (``TOOLS_SCHEMA_EN``).
TOOL_DESC_EN: dict[str, str] = {
    "check_availability": (
        "Check availability for a date & party size (room/table). Not for price "
        "questions — that is search_business_info. Pass the date exactly as spoken "
        "+ pax as an integer."
    ),
    "find_tickets": (
        "Find past tickets/reservations by name/date (max 5). Use it BEFORE "
        "update_ticket when the caller does not know the id. Do NOT call it for a "
        "new booking — that is create_ticket. Output: list of tickets + id."
    ),
    "create_ticket": (
        "Record the caller's request to pass to the team (reservation/booking, "
        "appointment, meeting, order, complaint, request to be contacted). DO NOT "
        "check or promise availability. Fill in what they have already mentioned; "
        "for details not yet mentioned follow the request rules in the prompt — "
        "whatever the answer, still call this tool. Follow-up details → call it again."
    ),
    "update_ticket": (
        "Change a ticket by id (from find_tickets). Only fields with writable=true "
        "in the profile may be changed."
    ),
    "escalate": (
        "Record it so staff call the caller back (the call is not disconnected). "
        "ONLY when the caller asks to speak to staff or agrees to be contacted by staff."
    ),
    "search_business_info": (
        "Look up specific information in the knowledge base (menu, prices, policies, "
        "FAQ). Use it for 'how much is it', 'what is ...', 'what menu do you have', "
        "'cancellation policy'. Do NOT call it for information already written in this "
        "prompt (opening hours, main services, anything already stated). Not for "
        "recording a reservation/booking request. A question with several topics → call "
        "once PER TOPIC in the same turn. The query param is 2–6 keywords, use the item "
        "name exactly as the caller said it (in any language)."
    ),
    "preview_ticket": (
        "During roleplay (you are the receptionist of the caller's business, they are "
        "the customer), show on the caller's screen an example summary of a request "
        "that lands in their team's dashboard. Call it once after the caller states the "
        "request and its main details. Display only: it saves nothing and is not a "
        "confirmation of availability."
    ),
}

TOOLS_SCHEMA: list[dict] = [
    _schema(
        "check_availability",
        # NR-16: tenant tak lagi ditawari tool ini (profil); tinggal jalur demo/eval tanpa pin.
        "Cek ketersediaan untuk tanggal & jumlah orang (kamar/meja). Bukan untuk pertanyaan harga — itu search_business_info. Tanggal apa adanya + pax integer.",
        ["tanggal", "pax"],
        optional_slots=("jam", "malam", "dokter", "area", "room_pref"),
    ),
    _schema(
        "find_tickets",
        "Cari tiket/reservasi lama by nama/tanggal (maks 5). Pakai SEBELUM update_ticket jika caller tidak tahu id-nya. JANGAN panggil untuk booking baru — itu create_ticket. Output: daftar tiket + id.",
        [],
        optional_slots=("nama", "tanggal"),
    ),
    # NR-16 (owner 7 Okt) + HUM-04 (capture-only v2): agen bukan CRM — tak punya
    # data meja/kamar/jadwal, jadi permintaan dicatat apa adanya & diteruskan ke
    # tim. Deskripsi tool selaras section PERMINTAAN: boleh SATU pertanyaan
    # lanjutan lebih dulu, apa pun jawabannya tetap dicatat.
    {
        "type": "function",
        "function": {
            "name": "create_ticket",
            "description": "Catat permintaan penelepon untuk diteruskan ke tim (reservasi/booking, janji temu, meeting, pesanan, keluhan, minta dihubungi). JANGAN mengecek atau menjanjikan ketersediaan. Isi apa yang sudah ia sebut; untuk detail yang belum disebut ikuti aturan permintaan di prompt — apa pun jawabannya, tetap panggil tool ini. Detail susulan → panggil lagi.",
            "parameters": {
                "type": "object",
                "properties": {
                    "kebutuhan": {"type": "string", "description": "Ringkasan permintaan dengan kata-kata penelepon, HANYA detail yang benar-benar ia sebut — mis. 'reservasi meja <tanggal> <jam> untuk <jumlah> orang' (LF-099: contoh berisi nilai nyata dulu ikut disebut agen sebagai fakta)."},
                    "nama": {"type": "string", "description": "Nama penelepon — hanya bila ia menyebutnya."},
                    "tanggal": {"type": "string", "description": "Tanggal persis seperti diucapkan, mis. 'besok', 'tanggal sepuluh'."},
                    "jam": {"type": "string", "description": "Jam persis seperti diucapkan."},
                    "pax": {"type": "integer", "description": "Jumlah orang — hanya bila disebut."},
                    "catatan": {"type": "string", "description": "Detail lain yang disebut penelepon."},
                },
                "required": ["kebutuhan"],
                "additionalProperties": False,
            },
        },
    },
    _schema(
        "update_ticket",
        "Ubah tiket by id (dari find_tickets). Hanya field dengan writable=true di profile yang boleh diubah.",
        ["id"],
        {"id": {"type": "integer", "description": "ID tiket dari find_tickets."}},
        optional_slots=("tanggal", "pax", "jam", "catatan"),
    ),
    _schema(
        "escalate",
        "Catat agar staf menghubungi penelepon kembali (panggilan tidak diputus). HANYA bila penelepon minta bicara dengan staf atau setuju dihubungi staf.",
        ["reason"],
        {"reason": {"type": "string", "description": "Alasan eskalasi."},
         "summary": {"type": "string", "description": "Ringkasan AI 1-2 kalimat utk staf callback (opsional)."}},
        optional_slots=(),
    ),
    {
        "type": "function",
        "function": {
            "name": "search_business_info",
            "description": "Cari informasi spesifik di knowledge base (menu, harga, kebijakan, FAQ). Pakai untuk 'berapa harga', 'apa itu ...', 'ada menu apa', 'kebijakan batal'. JANGAN panggil untuk info yang sudah tertulis di prompt ini (jam buka, layanan utama, apa pun yang sudah tertera). Bukan untuk mencatat permintaan reservasi/booking. Pertanyaan berisi beberapa topik → panggil sekali PER TOPIK dalam giliran yang sama. Param query 2–6 kata kunci, pakai nama item persis seperti diucapkan penelepon (bahasa apa pun).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "2–6 kata kunci; nama item persis seperti diucapkan penelepon."},
                    "top_k": {"type": "integer", "description": "Maks hasil (default 5)."},
                    "max_chars": {"type": "integer", "description": "Cap total respons (default 3200)."},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "navigate_browser",
            # DEMO-V2: tujuan enum (server memetakan ke halaman/bagian); izin bertingkat ada di prompt demo.
            "description": "Show a part of the Voice Now site on the caller's screen: scroll to and highlight a section on the same page, or open another page. Scrolling/highlighting only needs to be announced; offer briefly before changing page.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "enum": list(NAVIGATE_TARGETS),
                               "description": "Destination section/page. On the landing page prefer its own sections: fitur (calls and chat), kalkulator, cara-kerja, industri, keamanan, faq. Other pages only when needed: booking, bahasa, use-case-<industry>, bantuan (support), keamanan-detail, privasi, syarat, refund."},
                    "reason": {"type": "string", "description": "Alasan singkat."},
                },
                "required": ["target", "reason"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fill_calculator",
            "description": "Fill the loss calculator on the caller's screen with their own numbers and get the estimated monthly loss to say aloud. Use it only after the caller states missed orders per week and the value of one order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "orders_per_week": {"type": "integer", "minimum": 1, "maximum": 30, "description": "Orders or customers missed per week."},
                    "order_value": {"type": "integer", "minimum": 100000, "maximum": 5000000, "description": "Value of one order in rupiah."},
                },
                "required": ["orders_per_week", "order_value"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "preview_ticket",
            # LANDING-V3-T2: demo publik saja; tidak menyimpan tiket.
            "description": "Saat roleplay (kamu resepsionis bisnis penelepon, ia pelanggannya), tampilkan di layar penelepon contoh ringkasan permintaan yang masuk ke dashboard timnya. Panggil sekali setelah penelepon menyebut permintaan dan detail utamanya. Hanya tampilan: tidak menyimpan apa pun dan bukan konfirmasi ketersediaan.",
            "parameters": {
                "type": "object",
                "properties": {
                    "request": {"type": "string", "description": "Jenis permintaan singkat, mis. Booking meja, Reservasi kamar, Janji temu."},
                    "business_name": {"type": "string", "description": "Nama bisnis dalam roleplay, bila disebut."},
                    "customer_name": {"type": "string", "description": "Nama pelanggan dalam roleplay, bila disebut."},
                    "when": {"type": "string", "description": "Hari, tanggal, atau jam seperti diucapkan, bila disebut."},
                    "party_size": {"type": "integer", "minimum": 1, "maximum": 500, "description": "Jumlah orang, bila disebut."},
                    "notes": {"type": "string", "description": "Catatan lain dari pelanggan, bila ada."},
                },
                "required": ["request"],
                "additionalProperties": False,
            },
        },
    },
]

# --- English parameter descriptions (locale="en" schema) ---------------------
#
# ``TOOLS_SCHEMA`` above is the Indonesian source of truth; these rows mirror
# every model-facing parameter description. ``localize_tools_schema`` builds
# ``TOOLS_SCHEMA_EN`` from them, and the locale-aware accessors below return the
# English copy by default. The Indonesian schema object itself never mutates.

_SLOT_ARGS_EN: dict[str, dict] = {
    "nama": {"type": "string", "description": "Booking/patient/caller name."},
    "tanggal": {"type": "string", "description": "Date EXACTLY as the caller said it."},
    "pax": {"type": "integer", "description": "Number of people/patients."},
    "malam": {"type": "integer", "description": "Number of nights (villa)."},
    "jam": {"type": "string", "description": "Arrival time, e.g. '19.00' (restaurant/clinic)."},
    "dokter": {"type": "string", "description": "Doctor's name (clinic)."},
    "keluhan": {"type": "string", "description": "Patient complaint (clinic)."},
    "area": {"type": "string", "description": "Table area: indoor / outdoor / bar (restaurant)."},
    "room_pref": {"type": "string", "description": "Room preference (villa)."},
    "catatan": {"type": "string", "description": "Additional notes."},
    "kebutuhan": {
        "type": "string",
        "description": "The caller's need/request (retail/logistics), e.g. 'exchange an item', "
        "'shipment complaint'.",
    },
    "resi": {"type": "string", "description": "Shipment tracking number (logistics)."},
    "minat": {"type": "string", "description": "Unit/product of interest (property)."},
}

_VERTICAL_ARG_EN = {
    "vertical": {
        "type": "string",
        "description": "Business vertical: 'villa' (default), 'restaurant', 'sales_meeting', 'clinic'.",
        "enum": ["villa", "restaurant", "sales_meeting", "clinic", "voice_now",
                 "retail", "properti", "logistik"],
    },
}

# Per-tool parameters whose description is not a shared slot.
TOOL_PARAM_DESC_EN: dict[str, dict[str, str]] = {
    "create_ticket": {
        "kebutuhan": (
            "Summary of the request in the caller's own words, ONLY the details they "
            "actually mentioned — e.g. 'table reservation <date> <time> for <party size>' "
            "(LF-099: an example with real values used to be read by the agent as fact)."
        ),
        "nama": "Caller name — only when they mention it.",
        "tanggal": "The date exactly as spoken, e.g. 'tomorrow', 'the tenth'.",
        "jam": "The time exactly as spoken.",
        "pax": "Number of people — only when mentioned.",
        "catatan": "Other details the caller mentioned.",
    },
    "update_ticket": {
        "id": "Ticket id from find_tickets.",
    },
    "escalate": {
        "reason": "Escalation reason.",
        "summary": "1-2 sentence AI summary for the staff callback (optional).",
    },
    "search_business_info": {
        "query": "2–6 keywords; the item name exactly as the caller said it.",
        "top_k": "Max results (default 5).",
        "max_chars": "Cap on the total response (default 3200).",
    },
    "navigate_browser": {
        "target": (
            "Destination section/page. On the landing page prefer its own sections: "
            "fitur (calls and chat), kalkulator, cara-kerja, industri, keamanan, faq. "
            "Other pages only when needed: booking, bahasa, use-case-<industry>, "
            "bantuan (support), keamanan-detail, privasi, syarat, refund."
        ),
        "reason": "Short reason.",
    },
    "fill_calculator": {
        "orders_per_week": "Orders or customers missed per week.",
        "order_value": "Value of one order in rupiah.",
    },
    "preview_ticket": {
        "request": "Short request type, e.g. Table booking, Room reservation, Appointment.",
        "business_name": "Business name in the roleplay, if mentioned.",
        "customer_name": "Customer name in the roleplay, if mentioned.",
        "when": "Day, date, or time as spoken, if mentioned.",
        "party_size": "Number of people, if mentioned.",
        "notes": "Other notes from the customer, if any.",
    },
}

_PARAM_DESC_EN: dict[str, str] = {
    **{key: spec["description"] for key, spec in _SLOT_ARGS_EN.items()},
    **{key: spec["description"] for key, spec in _VERTICAL_ARG_EN.items()},
}


def localize_tools_schema(tools: list[dict] | None, locale: str = "en") -> list[dict] | None:
    """Copy ``tools`` with English descriptions for ``locale="en"``.

    Returns a new list of new dicts; the input (``TOOLS_SCHEMA`` or a per-tenant
    copy) is never mutated. Unknown tool/parameter names keep their description,
    and Indonesian (``locale="id"``) returns the input unchanged.
    """
    import copy

    from src.prompts.locales import normalize_locale

    if tools is None or normalize_locale(locale) != "en":
        return tools
    out: list[dict] = []
    for tool in tools:
        entry = copy.deepcopy(tool)
        fn = entry.get("function") if isinstance(entry, dict) else None
        if not isinstance(fn, dict):
            out.append(entry)
            continue
        name = str(fn.get("name") or "")
        desc = TOOL_DESC_EN.get(name)
        if desc:
            fn["description"] = desc
        params = fn.get("parameters")
        if isinstance(params, dict) and isinstance(params.get("properties"), dict):
            per_tool = TOOL_PARAM_DESC_EN.get(name) or {}
            for param, spec in params["properties"].items():
                if not isinstance(spec, dict):
                    continue
                replacement = per_tool.get(param) or _PARAM_DESC_EN.get(param)
                if replacement:
                    spec["description"] = replacement
        out.append(entry)
    return out

TOOLS_SCHEMA_EN: list[dict] = localize_tools_schema(TOOLS_SCHEMA, "en") or []


def _base_tools_schema(locale: str = "en") -> list[dict]:
    from src.prompts.locales import normalize_locale

    return TOOLS_SCHEMA_EN if normalize_locale(locale) == "en" else TOOLS_SCHEMA


# --- Workflow declarative filter (INT-10, docs/17 §6) --------------------------

WORKFLOW_TOOL_MAP: dict[str, list[str]] = {
    "faq": ["search_business_info"],
    # HUM-04: check_availability dihapus dari peta — tenant hanya punya 3 tool
    # catat (TENANT_TOOL_NAMES) dan check_availability tidak diekspos lagi.
    "reservation": ["create_ticket"],
    "escalation": ["escalate"],
}


def tools_schema_for_names(names: list[str] | None, locale: str = "en") -> list[dict]:
    """Schema tool terfilter by nama eksplisit (MKT-01 demo tools.enabled).

    Returns a NEW list; global TOOLS_SCHEMA tak tersentuh. Nama tidak dikenal
    diabaikan; None → schema penuh (perilaku lama); list kosong → []
    (tanpa tool — stream LLM meng-omit param tools untuk list kosong,
    lihat src/services/llm.py). ``locale`` picks the English copy (default).
    """
    base = _base_tools_schema(locale)
    if not isinstance(names, list):
        return list(base)
    wanted = {n for n in names if isinstance(n, str) and n.strip()}
    return [t for t in base if t["function"]["name"] in wanted]


def tools_for_workflow(workflow_config: dict | None = None, locale: str = "en") -> list[dict]:
    """Per-tenant tool schema filtered by workflow intents.

    Returns a NEW list; the global TOOLS_SCHEMA is never mutated so
    concurrent tenants are unaffected. Absent/empty/all-true → set tenant
    (HUM-04: 3 tool catat, bukan schema penuh — tenant/demo tak boleh dikirimi
    check_availability/find_tickets/update_ticket/navigate_browser).
    """
    base = tools_schema_for_names(list(TENANT_TOOL_NAMES), locale)
    if not isinstance(workflow_config, dict):
        return base
    intents = workflow_config.get("intents")
    if not isinstance(intents, dict):
        return base
    hidden = {
        tool
        for intent, tools in WORKFLOW_TOOL_MAP.items()
        if intents.get(intent) is False
        for tool in tools
    }
    if not hidden:
        return base
    return [t for t in base if t["function"]["name"] not in hidden]


# --- BT-01/BT-02: schema per vertical ----------------------------------------

# HUM-04 (K3): dulu "tanyakan dulu bila belum disebut" — bertabrakan dengan
# aturan permintaan capture-only. Tool ini TIDAK diekspos ke tenant; deskripsi
# tetap dibersihkan untuk jalur eval/demo yang memilihnya eksplisit.
_CHECK_AVAILABILITY_DESC_HEAD = (
    "Cek ketersediaan untuk tanggal & slot yang diminta. Pakai untuk "
    "'ada kamar/meja/dokter kosong?'. JANGAN panggil untuk pertanyaan "
    "harga saja — itu search_business_info. Butuh: "
)
_CHECK_AVAILABILITY_DESC_TAIL = (
    " — isi apa adanya dari ucapan penelepon bila sudah disebut; "
    "jangan menginterogasi detail satu per satu. "
    "Output: opsi tersedia + harga."
)


def _check_availability_entry(required: list[str], profile: dict, required_slots: set[str]) -> dict:
    """``check_availability`` entry with the profile's required + optional slots."""
    optional = [
        s
        for s in (profile.get("slots") or {})
        if s not in required_slots and s in _SLOT_ARGS
    ]
    props = {k: _SLOT_ARGS[k] for k in required if k in _SLOT_ARGS}
    props.update({k: _SLOT_ARGS[k] for k in optional})
    props.update(_VERTICAL_ARG)
    return {
        "type": "function",
        "function": {
            "name": "check_availability",
            "description": _CHECK_AVAILABILITY_DESC_HEAD + ", ".join(required) + _CHECK_AVAILABILITY_DESC_TAIL,
            "parameters": {
                "type": "object",
                "properties": props,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


def tools_schema_for_vertical(vertical: str, locale: str = "en") -> list[dict]:
    """Schema tool terfilter + required per profil vertical (BT-01/BT-02).

    Tool di luar daftar `tools` profil dibuang (mis. retail/logistik tanpa
    check_availability); required dua tool slot dihitung dari slots required
    profil. Return list BARU; TOOLS_SCHEMA global tak tersentuh. ``locale``
    localizes the model-facing descriptions (en default; id keeps the schema).
    """
    from src.booking import load_profile

    prof = load_profile(vertical)
    allowed = set(prof.get("tools") or _KNOWN_TOOLS)
    req_slots_set = {s for s, spec in (prof.get("slots") or {}).items() if spec.get("required")}
    out: list[dict] = []
    for t in TOOLS_SCHEMA:
        name = t["function"]["name"]
        if name not in allowed:
            continue
        if name == "check_availability":
            out.append(_check_availability_entry(required_for_tool(name, vertical), prof, req_slots_set))
        else:
            out.append(t)
    return localize_tools_schema(out, locale) or []


def tools_schema_for_tenant(locale: str = "en") -> list[dict] | None:
    """Schema per vertical HANYA bila vertical di-pin server (contextvar/env).

    Tanpa pin → None (pemanggil pakai TOOLS_SCHEMA penuh — perilaku lama untuk
    demo/eval). Container tenant dan call tenant in-process otomatis dapat
    schema vertical-nya masing-masing.
    """
    from src.booking import pinned_vertical

    v = pinned_vertical()
    if not v:
        return None
    try:
        return tools_schema_for_vertical(v, locale)
    except (FileNotFoundError, ValueError):
        return None
