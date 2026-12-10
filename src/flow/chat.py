"""Apply the published agent flow to customer messages and delivered chat replies."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from src.flow import ask_gate, runtime
from src.flow.render import ask_text
from src.prompts.hours import net_slots, slot_phrases_from_text


_REFERENCE = re.compile(
    r"(?:resi|nomor[_ ]?(?:pesanan|referensi)|kode|referensi|tracking)", re.I
)
_CODE = re.compile(r"\b(?=[\w-]*\d)[a-z\d][a-z\d-]{4,35}\b", re.I)
_NAME = re.compile(
    r"(?i:\b(?:atas nama|nama saya|saya bernama))\s+([\w' -]+)|(?:^|[.!?]\s+)(?i:saya) ([A-Z][\w'-]*(?: [A-Z][\w'-]*){0,3})(?=[,.!]|$)"
)
_PEOPLE = {
    "berdua": 2,
    "bertiga": 3,
    "berempat": 4,
    "berlima": 5,
    "berenam": 6,
    "bertujuh": 7,
    "berdelapan": 8,
    "bersembilan": 9,
}
_INFO = re.compile(
    r"\b(?:harganya|berapa (?:harga|biaya|tarif)|bagaimana (?:cara|kalau)|biaya|policy|how much|masih bisa (?:di)?(?:ganti|ubah)|bisa (?:di)?ganti)\b",
    re.I,
)
_REQUEST = re.compile(
    r"\b(?:tolong|mohon|please|mau|ingin)\s+(?:bantu\s+)?(?:ajukan|pesan|reservasi|booking|buat(?:kan)? janji|jadwalkan|ubah|ganti|catat|hubung|teruskan|check|book|place|schedule)",
    re.I,
)


def requested_followup(text: str) -> bool:
    return bool(
        _REQUEST.search(text)
        or re.search(
            r"\b(?:paket|pesanan|parcel|order) (?:saya|kami|yang saya)\b.+\b(?:belum sampai|belum tiba|terlambat)\b",
            text,
            re.I,
        )
    )


@dataclass
class ChatTurn:
    action: str = "answer"
    need: dict = field(default_factory=dict)
    question: str = ""
    data: dict = field(default_factory=dict)
    request: str = ""
    notes: str = ""
    #: Text produced by a stored version-2 graph (graph engine selected).
    #: Empty for the legacy runtime, so its behaviour is unchanged.
    graph_reply: str = ""
    #: Exact prompt a graph ``prompt_agent`` node wanted for this turn when no
    #: model was bound in the graph. The orchestrator appends it to this turn's
    #: instructions and never stores it for a later turn.
    node_prompt: str = ""

    def ticket_slots(self):
        labels = {f["key"]: f for f in self.need.get("fields", [])}
        slots = {
            "kebutuhan": (self.need["name"] + " — " + self.request)[:300],
            "flow_need": self.need["id"],
            "flow_fields": dict(self.data),
        }
        details = [
            f"{labels[k]['label']}: {v}" for k, v in self.data.items() if k in labels
        ]
        if self.notes:
            details.append(self.notes)
        if details:
            slots["catatan"] = ". ".join(details)[:1000]
        for k, value in self.data.items():
            f = labels.get(k, {})
            if (
                k == "nama"
                or k in ("tanggal", "jam")
                and f.get("type") in ("date", "time")
            ):
                slots[k] = value
            if (
                f.get("type") == "number"
                and f.get("unit", "").casefold() in ("orang", "tamu", "guests")
                and str(value).isdecimal()
            ):
                slots["pax"] = int(value)
        if "jam" not in slots and any(
            f.get("type") in ("date", "time") for f in labels.values()
        ):
            # An owner can ask for a daypart, but guests may volunteer an exact
            # arrival time too. Keep it usable in the staff confirmation form.
            from src.ticket_wa import agent_tz, normalize_time

            clocks = set(
                re.findall(
                    r"\b(?:pukul|jam|at)\s+((?:[01]?\d|2[0-3])[:.][0-5]\d(?:\s*[ap]\.?m\.?)?)\b(?:\s+(WITA|WIB|WIT|UTC|GMT))?",
                    self.request,
                    re.I,
                )
            )
            if len(clocks) == 1:
                clock, zone = clocks.pop()
                if not zone or zone.upper() == agent_tz()[1]:
                    normalized = normalize_time(
                        re.sub(r"([ap])\.m\.?", r"\1m", clock.casefold())
                    )
                    if normalized:
                        slots["jam"] = normalized
        return slots


def decide(flow: dict, history: list[dict], offerings: list | None = None,
           locale: str = "en") -> ChatTurn:
    state = ask_gate.FlightState()
    previous = ""
    customer_messages = []
    need = None
    for turn in history:
        text = turn["content"]
        if turn["role"] == "assistant":
            previous = text
            continue
        found = runtime.detect_need(flow, text)
        # Asking the policy for an address change or the price of a transfer
        # does not instruct staff to change an address or book a transfer.
        if (
            not need
            and found
            and found.get("lib")
            in ("alamat", "jemput", "janji", "survei", "reservasi", "villa")
            and _INFO.search(text)
            and not _REQUEST.search(text)
        ):
            continue
        pending = runtime.asked_key_in(previous, need)
        # An answer or link completes that topic. A different matched need can
        # start immediately, including during collection for the previous one.
        if need and (
            found
            and found["id"] != need["id"]
            or previous
            and not pending
            and need["action"] in ("answer", "link")
        ):
            state.reset()
            need, pending = None, None
        if not need:
            customer_messages.clear()
        previous_data = dict(state.data)
        runtime.update_from_turn(state, flow, caller_text=text, agent_text=previous)
        previous = ""
        need = runtime.current_need(flow, state)
        if need:
            customer_messages.append(text)
        if not need or state.stopped:
            continue
        for f in need["fields"]:
            key = f["key"]
            if f["type"] == "text" and _REFERENCE.search(key + " " + f["label"]):
                # A complaint narrative isn't a tracking number. Only accept a
                # reference actually identified by the guest or explicitly asked for.
                if pending == key or _REFERENCE.search(text):
                    codes = _CODE.findall(text)
                else:
                    codes = []
                if len(codes) == 1:
                    state.note_answer(key, codes[0])
                elif key not in previous_data and key in state.data:
                    state.data.pop(key)
                    if key in state.asked and pending != key:
                        state.asked.remove(key)
                if pending == key and not codes:
                    state.note_answer(key, "", readable=False)
                continue
            if f["type"] == "text" and key == "nama":
                named = _NAME.search(text)
                if named:
                    value = (named[1] or named[2]).strip()
                    state.note_answer(
                        key,
                        re.split(
                            r"\s+(?:untuk|tanggal|pukul|jam|dengan)\b",
                            value,
                            flags=re.I,
                        )[0],
                    )
            if f["type"] == "number" and f.get("unit", "").casefold() in (
                "orang",
                "tamu",
                "guests",
            ):
                words = re.findall(r"\w+", text.casefold())
                # Count words from the local map (guest-count understanding is
                # deployment data, not a commercial dependency).
                numbers = [_PEOPLE[word] for word in words if word in _PEOPLE]
                if numbers and len(set(numbers)) == 1:
                    state.note_answer(key, str(numbers[0]))
            if f["type"] == "text" and key in ("unit", "produk", "layanan", "kamar"):
                offered = [
                    o["name"]
                    for o in offerings or []
                    if isinstance(o.get("name"), str)
                    and o["name"].casefold() in text.casefold()
                ]
                if len(offered) == 1:
                    state.note_answer(key, offered[0])
            if key == "waktu" and f["type"] == "choice" and key not in state.data:
                clock = net_slots([text]).get("jam", "")
                if re.fullmatch(r"\d{2}\.\d{2}", clock):
                    hour = int(clock[:2])
                    period = (
                        "Pagi"
                        if 5 <= hour < 11
                        else "Siang"
                        if 11 <= hour < 15
                        else "Sore"
                        if 15 <= hour < 18
                        else "Malam"
                    )
                    if period in f.get("options", []):
                        state.note_answer(key, period)
            if f["type"] == "date" and key not in state.data:
                day, _ = slot_phrases_from_text(text)
                if day:
                    state.note_answer(key, day)
            if (
                pending == key
                and f["type"] in ("text", "phone")
                and key not in state.data
            ):
                valid = bool(text.strip()) and "?" not in text
                if f["type"] == "phone":
                    valid = bool(re.fullmatch(r"\+?[\d\s()-]{6,24}", text.strip()))
                state.note_answer(key, text[:300] if valid else "", readable=valid)
            # A number limit belongs to its field; a tracking ID, date, or time
            # elsewhere in the same message must never trigger escalation.
            if f.get("max") is not None and key in state.data:
                state.check_limit(need, key, state.data[key])
        if found and found.get("lib") == "acara" and len(customer_messages) == 1:
            for f in need["fields"]:
                if f["key"] == "catatan" and not f["req"] and len(text.split()) > 3:
                    state.note_answer("catatan", text[:300])
    if not need:
        return ChatTurn(
            action="unmatched" if _REQUEST.search(history[-1]["content"]) else "answer"
        )
    result = ChatTurn(
        need=need, data=dict(state.data), request=" / ".join(customer_messages)
    )
    if state.stopped in (ask_gate.STOP_OVER_LIMIT, ask_gate.STOP_HUMAN):
        result.action = "handoff"
        result.notes = (
            "Melewati batas " + state.over_limit
            if state.over_limit
            else "Pelanggan meminta staf."
        )
        return result
    field_to_ask = state.next_question(need)
    if field_to_ask:
        result.action, result.question = "ask", ask_text(field_to_ask, locale)
        return result
    result.action = need["action"]
    if state.needs_clarification:
        result.notes = "Perlu klarifikasi: " + ", ".join(state.needs_clarification)
    if result.action == "link":
        url = need["link"].strip()
        try:
            parts = urlsplit(url)
            valid = (
                parts.scheme in ("http", "https")
                and parts.hostname
                and not parts.username
                and not re.search(r"\s", url)
            )
        except ValueError:
            valid = False
        if not valid:
            result.action, result.notes = (
                "handoff",
                "Tautan yang diterbitkan perlu diperiksa.",
            )
    return result
