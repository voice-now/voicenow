"""Render a KB section by name (offerings/policies/FAQ/legal/payment).

Part of ``src/prompts/knowledge.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

from src.prompts.knowledge import (  # shared namespace: bound before this part
    LEGAL_SUBKEYS,
    load_yaml,
)


def _rupiah_short(n: int) -> str:
    """Compact 'Rp 1.500.000' string for prompt context. Full spoken form via tts.rupiah_to_words."""
    return f"Rp {n:,}".replace(",", ".")


def _render_offerings(items: list[dict], default_unit: str = "malam") -> str:
    """Renderer generik: sisipkan field opsional hanya bila ada.

    Urutan: name, pax, price, pool, desc. Data villa lengkap merender
    identik dengan renderer kamar lama.
    """
    lines = []
    for o in items:
        bits = [o["name"]]
        if o.get("pax") is not None:
            bits.append(f"{o['pax']} orang")
        if o.get("price") is not None:
            unit = o.get("unit") or default_unit
            bits.append(_rupiah_short(o["price"]) + (f"/{unit}" if unit else ""))
        if o.get("pool"):
            bits.append("kolam pribadi" if o["pool"] == "private" else "kolam bersama")
        if o.get("desc"):
            bits.append(str(o["desc"]))
        # name dipisah ':', field berikutnya ', ' — sama dengan render kamar lama.
        lines.append(f"- {bits[0]}: " + ", ".join(bits[1:]))
    return "\n".join(lines)  # HUM-04: kosong → "", bagian di-skip builder (tanpa placeholder)


def _render_policies(p: dict) -> str:
    bits = []
    if p.get("business_hours"):
        bits.append(f"Jam operasional: {p['business_hours']}")
    if p.get("checkin") and p.get("checkout"):
        bits.append(f"Check-in {p['checkin']}, check-out {p['checkout']}")
    if p.get("cancellation_days") is not None:
        bits.append(f"Batal gratis sampai {p['cancellation_days']} hari sebelum menginap")
    if p.get("breakfast_included"):
        bits.append("Sarapan termasuk")
    if p.get("airport_transfer_idr"):
        bits.append(f"Antar-jemput bandara {_rupiah_short(p['airport_transfer_idr'])}")
    return ". ".join(bits) + "." if bits else ""  # HUM-04: kosong → "" (tanpa placeholder)


def _render_faq(items: list[dict]) -> str:
    if not items:
        return ""  # HUM-04: kosong → "" (tanpa placeholder)
    lines = []
    for item in items:
        lines.append(f'Q: {item["q"]}\nA: {item["a"]}')
    return "\n".join(lines)


def _render_legal(legal: dict) -> str:
    """Render section LEGAL: kebijakan terms/privacy/refund siap-ucap.

    Setiap blok selalu diakhugi rujukan halaman sumber agar agen menyebut
    halaman resminya (kriteria funnel: jawaban → halaman).
    """
    if not legal:
        return ""  # HUM-04: kosong → "" (tanpa placeholder)
    titles = {"terms": "SYARAT & KETENTUAN", "privacy": "PRIVASI", "refund": "PENGEMBALIAN DANA (REFUND)"}
    out = []
    for sub in LEGAL_SUBKEYS:
        items = legal.get(sub) or []
        if not items:
            continue
        out.append(f"{titles[sub]}:")
        out.extend(f"- {x}" for x in items)
        out.append("")
    return "\n".join(out).strip()


def _render_payment(payment: dict) -> str:
    """Render section PEMBAYARAN: metode, siklus, top-up, rujukan refund."""
    if not payment:
        return ""  # HUM-04: kosong → "" (tanpa placeholder)
    lines = ["PEMBAYARAN:"]
    if payment.get("methods"):
        lines.append(f"- Metode: {payment['methods']}")
    if payment.get("billing_cycle"):
        lines.append(f"- Siklus: {payment['billing_cycle']}")
    if payment.get("topup"):
        lines.append(f"- Top-up: {payment['topup']}")
    if payment.get("refund_ref"):
        lines.append(f"- Refund: {payment['refund_ref']}")
    if payment.get("source_page"):
        lines.append(f"- Rujukan: {payment['source_page']}")
    return "\n".join(lines)


def _first_text(*values) -> str:
    for v in values:
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def render_section(name: str, data: dict | None = None, *, chat_vertical: str | None = None) -> str:
    """Render a knowledge section by name. `data` defaults to load_yaml() result."""
    data = data if data is not None else load_yaml()
    if name == "offerings":
        return _render_offerings(data["offerings"], "malam" if chat_vertical in (None, "villa") else "")
    if name == "policies":
        policies = data["policies"]
        body = _render_policies(policies)
        if chat_vertical is None:
            return body
        ident = data["identity"]
        details = (("Alamat", _first_text(ident.get("address"), ident.get("location"))),
                   ("Parkir", _first_text(policies.get("parking"), policies.get("parkir"), ident.get("parking"))),
                   ("Layanan", _first_text(policies.get("services"))))
        return "\n".join(line for line in [body, *(f"{label}: {value}" for label, value in details if value)] if line)
    if name == "faq":
        return _render_faq(data["faq"])
    if name == "legal":
        return _render_legal(data.get("legal") or {})
    if name == "payment":
        return _render_payment(data.get("payment") or {})
    raise ValueError(f"unknown knowledge section: {name}")
