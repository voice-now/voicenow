"""English mirrors of the model-facing tool and parameter descriptions.

Part of :mod:`src.tools.schema`; see its package docstring.
"""
from __future__ import annotations

from .definitions import TOOLS_SCHEMA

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
