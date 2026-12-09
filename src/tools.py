"""Tool schema (OpenAI-compatible) + dispatch dict. Single source of truth."""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextvars
import inspect
import os
import re
import sys
import urllib.parse
from typing import Any, Callable

ToolFn = Callable[[dict], Any]

# A4 VOICE-REFACTOR-20261107: klasifikasi efek samping tool — satu pemilik
# definisi untuk allowlist, retry, konteks server, barge guard, dan event.
# escalate MENULIS tiket (domain write), navigate_browser efek eksternal
# non-tiket; keduanya tidak digolongkan "baca" hanya karena namanya bukan
# create/update.
WRITE_TOOLS: set[str] = {"create_ticket", "update_ticket", "escalate"}
# DEMO-V2: fill_calculator mengubah UI pengunjung (slider kalkulator) — efek eksternal, bukan baca.
# LANDING-V3-T2: preview_ticket menampilkan ringkasan roleplay di layar pengunjung (tanpa DB).
EXTERNAL_TOOLS: set[str] = {"navigate_browser", "fill_calculator", "preview_ticket"}
READ_ONLY_TOOLS: set[str] = {"search_business_info", "check_availability", "find_tickets"}
# Alias kompatibilitas untuk caller lama; kini mencakup escalate (menulis tiket
# → barge guard menahannya seperti tulis lainnya). Shim dipindahkan di sprint C.
MUTATING_TOOLS = WRITE_TOOLS

# HUM-04 (keputusan owner 7 Okt + sprint §2): agen panggilan = penangkap
# permintaan di atas CRM. SET TOOL TENANT/DEMO final — dipakai jalur tenant
# (schema profil) dan fallback tanpa pin (legacy/eval/demo S2S). Tool lain
# (`check_availability`, `find_tickets`, `update_ticket`, `navigate_browser`)
# tetap ada di kode/`TOOLS_SCHEMA` untuk dashboard/REST/demo marketing
# (dipilih eksplisit lewat `allowed_tools`), TIDAK dikirim ke jalur tenant.
TENANT_TOOL_NAMES: tuple[str, ...] = ("create_ticket", "escalate", "search_business_info")


class ToolError(Exception):
    """Envelope for tool failures — never leak stack trace to LLM/user.

    Raise inside a tool fn with a friendly user_message; run_with_timeout
    converts it to {"ok": False, "error": user_message} and preserves
    retryable for read-timeout retries.
    """

    def __init__(self, user_message: str, retryable: bool = False) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.retryable = retryable


# --- Timeout config ----------------------------------------------------------

try:
    TOOL_TIMEOUT_DEFAULT_S: int = int(os.environ.get("TOOL_TIMEOUT_DEFAULT_S", "15"))
except (TypeError, ValueError):
    TOOL_TIMEOUT_DEFAULT_S = 15

TOOL_TIMEOUTS: dict[str, int] = {
    "search_business_info": 4,  # NR-03: embed ≤3 dtk + RPC ≤4 dtk dipotong di sini
    "check_availability": 10,
    "find_tickets": 10,
    "create_ticket": 30,
    "update_ticket": 30,
    "escalate": 5,
    "navigate_browser": 5,
    "fill_calculator": 3,
    "preview_ticket": 3,
}

# NR-03: timeout TIDAK retryable — dulu memicu percobaan kedua yang juga
# ditunggu penuh (≥2x durasi tool hening sebelum jawaban apa pun).
_TIMEOUT_PAYLOAD: dict = {"ok": False, "error": "lookup timed out"}

# NR-03: executor bersama, BUKAN executor default loop. _execute_batch memakai
# asyncio.run, yang saat selesai menunggu executor default sampai thread tool
# selesai (Py3.13 shutdown_default_executor, ≤300 dtk) — timeout tool jadi tak
# membatasi waktu tunggu penelepon. Thread yang ditinggal selesai di latar.
# ponytail: 32 worker global; naikkan bila tool lambat menumpuk lintas panggilan.
_TOOL_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=32, thread_name_prefix="tool")


async def run_with_timeout(fn: Callable[[dict], Any], args: dict, timeout_s: int) -> dict:
    if args.get("__timeout_test__"):
        try:
            await asyncio.wait_for(asyncio.sleep(timeout_s + 1), timeout=timeout_s)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            return dict(_TIMEOUT_PAYLOAD)
        return dict(_TIMEOUT_PAYLOAD)
    try:
        if inspect.iscoroutinefunction(fn):
            return await asyncio.wait_for(fn(args), timeout=timeout_s)
        loop = asyncio.get_running_loop()
        # ONB-R1: run_in_executor TIDAK menyalin contextvars — tenant_id_var yang
        # diset Orchestrator.run hilang di thread executor, sehingga tool read-only
        # (search_business_info) jalan sebagai tenant DUMMY dan preview onboarding
        # dilayani KB demo host alih-alih chunk milik tenant. copy_context() +
        # ctx.run menyematkan snapshot context di thread eksekusi.
        ctx = contextvars.copy_context()
        fut = loop.run_in_executor(_TOOL_POOL, lambda: ctx.run(fn, args))
        try:
            return await asyncio.wait_for(fut, timeout=timeout_s)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            try:
                fut.cancel()
            except Exception:
                pass
            return dict(_TIMEOUT_PAYLOAD)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        return dict(_TIMEOUT_PAYLOAD)
    except concurrent.futures.TimeoutError:
        return dict(_TIMEOUT_PAYLOAD)
    except Exception as e:
        # ToolError keeps friendly message + retryable flag, never leaks traceback
        if isinstance(e, ToolError):
            payload: dict = {"ok": False, "error": e.user_message}
            if e.retryable:
                payload["retryable"] = True
            return payload
        return {"ok": False, "error": str(e)}


def _wrap_with_timeout(name: str, fn: Callable[[dict], dict]) -> Callable[[dict], Any]:
    timeout_s = TOOL_TIMEOUTS.get(name, TOOL_TIMEOUT_DEFAULT_S)

    async def wrapper(args: dict) -> dict:
        return await run_with_timeout(fn, args, timeout_s)

    return wrapper  # type: ignore[return-value]

# DEMO-FIX-404: slug use-case yang benar-benar ada di situs marketing
# (web/lib/i18n/dictionaries/id.ts useCase.pages). Regex lama menerima slug
# apa pun → agent bisa mengarang /use-case/scafe → user melihat 404.
VALID_USE_CASE_SLUGS = {"hospitality", "restoran", "klinik", "retail", "properti", "logistik"}
# Sinonim umum yang diucapkan/diketik user → slug kanonik (lowercase).
_USE_CASE_SLUG_SYNONYMS = {
    "scafe": "restoran", "cafe": "restoran", "kafe": "restoran", "resto": "restoran",
    "restaurant": "restoran", "warung": "restoran",
    "hotel": "hospitality", "villa": "hospitality", "homestay": "hospitality",
    "hospitalities": "hospitality",
    "spa": "klinik", "clinic": "klinik",
    "toko": "retail", "store": "retail", "toko-online": "retail",
    "property": "properti", "sewa": "properti",
    "kurir": "logistik", "pengiriman": "logistik", "logistic": "logistik",
}


def _canonical_use_case_slug(slug: str) -> str | None:
    """Slug tak dikenal → slug kanonik via sinonim; None bila tetap tak dikenal."""
    s = (slug or "").strip().lower()
    if s in VALID_USE_CASE_SLUGS:
        return s
    return _USE_CASE_SLUG_SYNONYMS.get(s)


# NAV-01: SEMUA halaman publik marketing boleh jadi tujuan navigate_browser.
# Teks regex ini MIRRORED VERBATIM di web/hooks/use-call-session.ts dan
# web/hooks/use-sse.ts — tests/test_navigate_allowlist_sync.py membandingkan
# ketiganya secara literal; jangan ubah satu tempat saja.
# Navigation stays on real product/doc pages. Pricing, plan comparison and
# signup targets are intentionally absent: the voice agent does not tour or
# open commercial pages on the caller's behalf.
_NAVIGATE_PATH_ALLOW = re.compile(r"^\/(?:$|booking\/?|language\/?|use-case\/?|use-case\/[\w-]+\/?|support\/?|security\/?|privacy\/?|terms\/?|refund\/?)$")
_NAVIGATE_FRAG_ALLOW = re.compile(r"^(?:demo|faq|cara-kerja|keamanan|fitur|kalkulator|industri)$")
_NAVIGATE_BLOCK = re.compile(r"^\/(?:api|tickets|knowledge|ops|dashboard|onboarding)(?:\/|$)")

# DEMO-V2: tujuan tertutup untuk agen demo — model memilih enum, server memetakan
# ke path#fragmen (tidak ada URL karangan). Fragmen = id elemen di halaman yang
# di-scroll + disorot klien; daftar-* membuka pendaftaran (wajib izin, lihat prompt).
NAVIGATE_TARGETS: dict[str, str] = {
    "beranda": "/",
    "fitur": "/#fitur",
    "kalkulator": "/#kalkulator",
    "cara-kerja": "/#cara-kerja",
    "industri": "/#industri",
    "keamanan": "/#keamanan",
    "faq": "/#faq",
    "booking": "/booking",
    "bahasa": "/language",
    "use-case": "/use-case",
    **{f"use-case-{slug}": f"/use-case/{slug}" for slug in sorted(VALID_USE_CASE_SLUGS)},
    "bantuan": "/support",
    "keamanan-detail": "/security",
    "privasi": "/privacy",
    "syarat": "/terms",
    "refund": "/refund",
}


def _normalize_navigate_url(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return s
    # DEMO-FIX-404: sinonim slug use-case → slug kanonik sejak awal.
    m = re.match(r"^/?(?:use-case|usecase|use_case)/([\w-]+)/?$", s.strip().lower())
    if m:
        canon = _canonical_use_case_slug(m.group(1))
        if canon is not None:
            return f"/use-case/{canon}"
    if not s.startswith("/"):
        s = "/" + s.lstrip("/")
    parsed = urllib.parse.urlparse(s)
    path = parsed.path.lower()
    frag = parsed.fragment.lower() if parsed.fragment else ""
    s = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, path, parsed.params, parsed.query, frag))
    return s

# --- Validation (strict schema, unknown-tool trap) ---------------------------

# P2-2: sinkron dengan provision.VALID_VERTICALS (retail/properti/logistik).
_VALID_VERTICALS = {"villa", "restaurant", "sales_meeting", "clinic", "voice_now",
                    "retail", "properti", "logistik"}

_KNOWN_TOOLS = {
    "check_availability",
    "find_tickets",
    "create_ticket",
    "update_ticket",
    "escalate",
    "search_business_info",
    "navigate_browser",
    "fill_calculator",
    "preview_ticket",
}

_TOOL_REQUIRED: dict[str, list[str]] = {
    "check_availability": ["tanggal", "pax"],
    "find_tickets": [],
    "create_ticket": [],  # NR-16: catat apa adanya; kebutuhan kosong diisi transkrip (orchestrator)
    "update_ticket": ["id"],
    "escalate": ["reason"],
    "search_business_info": ["query"],
    # DEMO-V2: target (enum) atau url lama — diperiksa navigate_browser sendiri.
    "navigate_browser": ["reason"],
    "fill_calculator": ["orders_per_week", "order_value"],
    "preview_ticket": ["request"],
}


def validate_tool_call(name: str, args: dict) -> dict:
    if not isinstance(name, str) or name not in _KNOWN_TOOLS:
        return {"ok": False, "error": f"unknown tool: {name}"}
    if not isinstance(args, dict):
        return {"ok": False, "error": "args must be object"}
    # BT-02: required per vertical — pin server menang atas args LLM; tanpa
    # pin mengikuti args.vertical (jalur legacy) → villa.
    from src.booking import active_vertical

    required = required_for_tool(name, active_vertical(args))
    missing: list[str] = []
    for key in required:
        if key not in args:
            missing.append(key)
            continue
        val = args[key]
        if val is None:
            missing.append(key)
        elif isinstance(val, str) and not val.strip():
            missing.append(key)
    if missing:
        return {"ok": False, "error": f"slot wajib belum ada: {', '.join(missing)}. Tanyakan nilainya ke caller, jangan mengarang."}
    # enum: vertical must be known if provided
    if "vertical" in args and args["vertical"] is not None and str(args["vertical"]).strip():
        v = str(args["vertical"]).strip()
        if v not in _VALID_VERTICALS:
            return {"ok": False, "error": f"vertical harus salah satu dari {', '.join(sorted(_VALID_VERTICALS))}. Jangan isi nilai lain."}
    # clamp search_business_info (mutate args in place, never error)
    if name == "search_business_info":
        raw_tk = args.get("top_k")
        try:
            tk = int(raw_tk) if raw_tk is not None and str(raw_tk).strip() != "" else 5
        except Exception:
            tk = 5
        args["top_k"] = max(1, min(10, tk))
        raw_mc = args.get("max_chars")
        try:
            mc = int(raw_mc) if raw_mc is not None and str(raw_mc).strip() != "" else 2400
        except Exception:
            mc = 2400
        args["max_chars"] = max(500, min(4000, mc))
    return {"ok": True}


# --- Dispatch: new generic verbs delegate to ticket.py, aliases delegate to new

def _profile(args: dict) -> dict:
    """BT-02: profil vertical final — pin server (contextvar/env) mengalahkan
    args.vertical dari LLM; tanpa pin → args (jalur legacy) → villa."""
    from src.booking import active_vertical, load_profile

    return load_profile(active_vertical(args))


# --- BT-02: required & schema per vertical ------------------------------------

_SLOT_TOOL_REQUIRED_UNIVERSAL = {
    "check_availability": ["tanggal", "pax"],
}


def required_for_tool(name: str, vertical: str) -> list[str]:
    """Slot wajib tool untuk satu vertical — diturunkan dari slots required
    profil (satu sumber kebenaran), bukan tabel statis.

    create_ticket: selalu nama+confirmed; tanggal hanya bila profil required;
    sisanya slot required profil (jam/keluhan/kebutuhan/resi/pax...).
    villa hasilnya == _TOOL_REQUIRED statis (byte-identik dengan pra-BT).
    """
    # NR-16: create_ticket = pencatat permintaan (kebutuhan saja) untuk semua vertical.
    if name != "check_availability":
        return list(_TOOL_REQUIRED.get(name, []))
    from src.booking import load_profile

    try:
        prof = load_profile(vertical)
    except (FileNotFoundError, ValueError):
        return list(_SLOT_TOOL_REQUIRED_UNIVERSAL.get(name, _TOOL_REQUIRED.get(name, [])))
    req_slots = [
        s for s, spec in (prof.get("slots") or {}).items() if spec.get("required")
    ]
    if "check_availability" not in (prof.get("tools") or []):
        return list(_TOOL_REQUIRED.get(name, []))
    return ["tanggal"] + [s for s in req_slots if s not in ("nama", "tanggal")]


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
        fn = t["function"]
        name = fn["name"]
        if name not in allowed:
            continue
        if name == "check_availability":
            required = required_for_tool(name, vertical)
            optional = [
                s
                for s in (prof.get("slots") or {})
                if s not in req_slots_set and s in _SLOT_ARGS
            ]
            props = {k: _SLOT_ARGS[k] for k in required if k in _SLOT_ARGS}
            props.update({k: _SLOT_ARGS[k] for k in optional})
            props.update(_VERTICAL_ARG)
            desc = fn["description"]
            if name == "check_availability":
                # HUM-04 (K3): dulu "tanyakan dulu bila belum disebut" —
                # bertabrakan dengan aturan permintaan capture-only. Tool ini
                # TIDAK diekspos ke tenant; deskripsi tetap dibersihkan untuk
                # jalur eval/demo yang memilihnya eksplisit.
                desc = (
                    "Cek ketersediaan untuk tanggal & slot yang diminta. Pakai untuk "
                    "'ada kamar/meja/dokter kosong?'. JANGAN panggil untuk pertanyaan "
                    "harga saja — itu search_business_info. Butuh: "
                    + ", ".join(required)
                    + " — isi apa adanya dari ucapan penelepon bila sudah disebut; "
                    "jangan menginterogasi detail satu per satu. "
                    "Output: opsi tersedia + harga."
                )
            out.append({
                "type": "function",
                "function": {
                    "name": name,
                    "description": desc,
                    "parameters": {
                        "type": "object",
                        "properties": props,
                        "required": required,
                        "additionalProperties": False,
                    },
                },
            })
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


def _check_availability(args: dict) -> dict:
    from src.booking import check_availability

    return check_availability(args, _profile(args))


def _find_tickets(args: dict) -> dict:
    from src.ticket import find_tickets
    from src.call_context import tenant_id_var

    # The model controls args; only the server's call context or tenant
    # container configuration may select the tenant for a read operation.
    tenant = str(tenant_id_var.get() or "").strip()
    if not tenant or tenant == "unknown":
        tenant = os.environ.get("TENANT_ID", "").strip()
    if not tenant or tenant == "unknown":
        if os.environ.get("SUPABASE_URL"):
            return {"ok": False, "error": "tenant unavailable"}
        tenant = "default"
    safe_args = {key: value for key, value in args.items() if not key.startswith("_")}
    return find_tickets({**safe_args, "_tenant_id": tenant}, _profile(safe_args))


def _automation_variables(result: dict, tenant_id: str) -> dict:
    """Variabel template otomasi dari hasil tool (bukan tebakan)."""
    slots = result.get("slots") if isinstance(result.get("slots"), dict) else {}
    out = {
        "bisnis": os.environ.get("TENANT_NAME", "") or "",
        "jam_buka": "",
        "nama": str(slots.get("nama") or ""),
        "nomor": str(slots.get("telepon") or slots.get("nomor") or ""),
        "kebutuhan": str(slots.get("kebutuhan") or ""),
        "tanggal": str(slots.get("tanggal") or ""),
        "jam": str(slots.get("jam") or ""),
        "jumlah": str(slots.get("pax") or ""),
        "status": str(result.get("status") or "Perlu keputusan"),
        "ringkasan": str(result.get("ai_summary") or slots.get("kebutuhan") or ""),
        "durasi": "",
        "hasil": str(result.get("status") or ""),
    }
    return {k: v for k, v in out.items() if v != ""}


def _fire_automation(kind: str, result: dict, args: dict) -> None:
    """Picu otomasi di latar belakang; TIDAK pernah menahan atau menggagalkan tool.

    Otomasi adalah efek samping dari permintaan yang sudah tercatat, jadi ia
    berjalan di thread sendiri: penambahan latensi pada jalur suara = nol, dan
    kegagalannya hanya terlihat di log.
    """
    try:
        if not result or not isinstance(result, dict) or not result.get("ok"):
            return
        from src.automation import scheduler

        if not scheduler.enabled():
            return
        tenant = args.get("__tenant_id__") or args.get("_tenant_id") or ""
        if not tenant or tenant == "unknown":
            from src.call_context import tenant_id_var

            tenant = tenant_id_var.get()
        if not tenant or tenant == "unknown":
            return
        ticket_id = result.get("id") or result.get("ticket_id") or ""
        if not ticket_id:
            return
        variables = _automation_variables(result, tenant)
        from src import ticket_wa
        from src.storage import ticket_wa as ticket_store
        call_id = str(args.get('__call_id__') or args.get('_call_id') or result.get('call_id') or '')
        recipient = ticket_wa.resolve_recipient(call_id, tenant)
        variables.pop('nomor', None)
        if recipient and not recipient.startswith('name:'):
            variables['nomor'] = recipient
        if call_id:
            try:
                variables['ticket_source'] = ticket_store.ticket_source(tenant, call_id, int(ticket_id))
                variables['ticket_call_id'] = call_id
            except (ValueError, TypeError):
                pass  # Operational steps that require a canonical request fail closed.
        request_when = None
        try:
            from datetime import datetime as _dt

            raw = str((result.get("slots") or {}).get("tanggal") or "")
            request_when = _dt.fromisoformat(raw) if raw else None
        except Exception:
            request_when = None
        import threading as _threading

        def _run() -> None:
            try:
                scheduler.request_event(
                    tenant,
                    kind=kind,
                    request_id=str(ticket_id),
                    variables=variables,
                    recipient=variables.get('nomor', ''),
                    recipient_verified=bool(variables.get('nomor')),
                    request_when=request_when,
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[automation] {kind} gagal: {type(exc).__name__}", file=sys.stderr)

        _threading.Thread(target=_run, daemon=True, name=f"automation-{kind}").start()
    except Exception as exc:  # noqa: BLE001 — efek samping tidak boleh menjatuhkan tool
        print(f"[automation] jadwal gagal: {type(exc).__name__}", file=sys.stderr)


def _create_ticket(args: dict) -> dict:
    # NR-16: tool suara = pencatat permintaan; ticket.create_ticket (slot + gate
    # konfirmasi) tetap untuk REST /api/tickets dari dashboard.
    from src.ticket import capture_request as create_ticket
    from src.call_context import call_id_var

    cid = args.get("__call_id__") or args.get("_call_id") or call_id_var.get()
    tid = args.get("__tenant_id__")
    try:
        from src.call_context import tenant_id_var as _tvar

        if tid is None:
            tid = _tvar.get()
    except Exception:
        pass
    extra: dict = {"_call_id": cid}
    if tid is not None:
        extra["_tenant_id"] = tid
    args = {**args, **extra}
    result = create_ticket(args, _profile(args))
    _fire_automation("request_new", result, args)
    return result


def _update_ticket(args: dict) -> dict:
    from src.ticket import update_ticket
    from src.call_context import call_id_var

    cid = args.get("__call_id__") or args.get("_call_id") or call_id_var.get()
    tid = args.get("__tenant_id__")
    try:
        from src.call_context import tenant_id_var as _tvar

        if tid is None:
            tid = _tvar.get()
    except Exception:
        pass
    extra: dict = {"_call_id": cid}
    if tid is not None:
        extra["_tenant_id"] = tid
    args = {**args, **extra}
    result = update_ticket(args, _profile(args))
    status = str((result or {}).get("status") or "") if isinstance(result, dict) else ""
    if status == "confirmed":
        _fire_automation("request_confirmed", result, args)
    elif status == "completed":
        _fire_automation("request_done", result, args)
    return result


def _escalate(args: dict) -> dict:
    from src.ticket import escalate

    if not args.get("__tenant_id__"):
        try:
            from src.call_context import tenant_id_var as _tvar

            args = {**args, "__tenant_id__": _tvar.get()}
        except Exception:
            pass
    return escalate(args, _profile(args))


def _count_tokens(text: str) -> int:
    try:
        import tiktoken  # type: ignore

        return len(tiktoken.get_encoding("cl100k_base").encode(text))
    except Exception:
        return max(1, len(text) // 4)


# HUM-07 (§6.5) — cache lookup KB per tenant untuk `search_business_info`.
# Prospek 7 Okt: tiap pencarian membayar `kb_is_local` + `doc_token_count` +
# `kb_token_count`; `doc_token_count`/`kb_token_count` menembak Supabase
# (client init + query ±0,2 dtk PROSES PERTAMA, lalu 0 karena cache rag) dan
# `_embed_query` dingin ±0,8 dtk. Hasil lookup hanya berubah saat KB tenant
# berubah → TTL 5 menit (pola sama FASE-1.7 di rag `_token_counts`); lookup
# dijalankan sekali di awal panggilan lewat `warm_kb_lookup_cache()` sehingga
# pencarian pertama tidak lagi membayar cold-start.
_KB_LOOKUP_TTL_S = 300.0
_KB_LOOKUP_CACHE: dict[str, tuple[float, tuple[bool, int, int]]] = {}


def _kb_lookup_cached(tenant_id: str | None) -> tuple[bool, int, int]:
    """(kb_is_local, doc_tokens, kb_tokens) per tenant — cache TTL 300 dtk.

    Nilai mentah dari jalur lama (fallback baca knowledge.yaml bila
    `kb_token_count` gagal) dipertahankan apa adanya; yang ditambahkan hanya
    cache + satu titik pemanggilan.
    """
    import time as _time

    key = tenant_id or ""
    hit = _KB_LOOKUP_CACHE.get(key)
    if hit is not None and (_time.monotonic() - hit[0]) < _KB_LOOKUP_TTL_S:
        return hit[1]
    from src.storage.rag import doc_token_count, kb_is_local, kb_token_count

    local_kb = kb_is_local(tenant_id)
    doc_tokens = doc_token_count(tenant_id)
    token_count = 0
    try:
        token_count = kb_token_count(tenant_id)
    except Exception:
        if local_kb:
            try:
                from pathlib import Path as _P

                yp = _P("data/knowledge.yaml")
                if not yp.exists():
                    yp = _P(__file__).resolve().parents[1] / "data" / "knowledge.yaml"
                if yp.exists():
                    token_count = _count_tokens(yp.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                token_count = 0
    value = (bool(local_kb), int(doc_tokens or 0), int(token_count or 0))
    _KB_LOOKUP_CACHE[key] = (_time.monotonic(), value)
    return value


def warm_kb_lookup_cache(tenant_id: str | None = None, *, warm_embed: bool = True) -> dict:
    """Panaskan lookup KB + klien embedding SEBELUM pencarian pertama.

    Best-effort (gagal = tidak fatal): `_kb_lookup_cached` mengisi cache TTL dan
    satu `_embed_query` pemanasan membuat TLS/klien DashScope siap sehingga
    kueri model pertama hanya membayar round-trip (±0,12 dtk terukur), bukan
    handshake (±0,8 dtk). Return ringkasan untuk log.
    """
    out: dict = {"lookup": None, "embed_ms": None, "error": None}
    try:
        out["lookup"] = _kb_lookup_cached(tenant_id)
    except Exception as e:
        out["error"] = str(e)
    if warm_embed:
        try:
            import time as _time

            from src.storage.rag import _embed_query

            t0 = _time.monotonic()
            _embed_query("jam buka layanan")
            out["embed_ms"] = round((_time.monotonic() - t0) * 1000, 1)
        except Exception as e:
            out["error"] = out["error"] or str(e)
    return out


def _apply_budget(rows: list[dict], budget: int, limit_k: int) -> tuple[list[dict], bool]:
    """Cap by token budget dropping lowest rank (last). rows sorted by score desc."""
    out: list[dict] = []
    total = 0
    for r in rows:
        body = r.get("body") or r.get("body_text") or r.get("snippet") or ""
        tok = _count_tokens(body)
        if total + tok > budget:
            remain = budget - total
            if remain > 20 and len(body) > 20:
                body = body[: remain * 4]
                r = dict(r)
                r["body"] = body
                r["_truncated"] = True
                out.append(r)
                total += remain
            break
        out.append(r)
        total += tok
        if len(out) >= limit_k:
            break
    truncated = total >= budget or len(out) < len(rows)
    return out, truncated


def _fast_path(q: str, top_k: int, max_chars: int, evidence_tokens: int) -> tuple[list[dict], bool, int]:
    from src.storage import _raw_search_kb

    raw = _raw_search_kb(q, top_k * 4)
    truncated = False
    capped: list[dict] = []
    total = 0
    total_tok = 0
    for r in raw:
        body = r.get("body_text") or ""
        tok = _count_tokens(body)
        if total + len(body) > max_chars or total_tok + tok > evidence_tokens:
            truncated = True
            remain_chars = max_chars - total
            remain_tok = evidence_tokens - total_tok
            if remain_chars > 0 and remain_tok > 20:
                body = body[: min(remain_chars, remain_tok * 4)]
            else:
                break
        capped.append({"section": r["section"], "pointer_line": r["pointer_line"], "snippet": body, "citation": {"title": r["section"], "chunk_index": 0, "document_id": None}})
        total += len(body)
        total_tok += _count_tokens(body)
        if len(capped) >= top_k:
            break
    return capped, truncated, len(raw)


def _hybrid_search(q: str, rewritten_q: str, tenant_id: str, top_k: int, max_chars: int, evidence_tokens: int, ef_search_default: int, _rag_path_out: list | None = None) -> tuple[list[dict], bool, int, int, float]:
    import logging as _log
    import time as _time

    _logger = _log.getLogger(__name__)
    from src.storage import _raw_search_kb

    t0 = _time.monotonic()
    # JDG-C3: rag_path menandai sumber baris yang dikembalikan — "hybrid" bila
    # RPC Supabase sukses, "fts_fallback" bila jatuh ke FTS lokal. Ditulis ke
    # holder _rag_path_out (bukan return ke-6) agar mock/fake _hybrid_search
    # lama (5-tuple) di test lain tetap kompatibel. Driver transkrip
    # (scripts/jdg_text_eval.py, milik C2) membaca output["rag_path"].
    rag_path = "hybrid"
    query_emb = None
    try:
        from src.storage.rag import _embed_query

        query_emb = _embed_query(rewritten_q)
    except Exception:
        query_emb = None
    match_count = 25
    hybrid_rows: list[dict] = []
    ef = ef_search_default
    try:
        from src.storage.rag import hybrid_search_chunks

        # ponytail: retry "ef_search bump →100" dibuang — ef tak pernah sampai ke RPC
        # (_set_guc no-op), jadi panggilan kedua = hasil identik + ±200 ms per pencarian.
        # Kembalikan bila ef_search benar-benar dikirim ke pgvector.
        # AIH-RAG-HYBRID-20261115: voice = urutan dense. Hybrid@25 kalah dari dense di korpus
        # 152 chunk (MRR 0,678 vs 0,811, p<0,001): chunk boilerplate pemenang FTS melompati
        # jawaban dense. Inbox (top-4, default hybrid) tidak berubah. Rollback: hapus mode=.
        hybrid_rows = hybrid_search_chunks(rewritten_q, query_emb, tenant_id, match_count=match_count, ef_search=ef,
                                           mode="dense")
    except Exception as e:
        rag_path = "fts_fallback"
        _logger.warning("[rag] hybrid failed %s, fallback FTS", e)
    from src.storage.rag import kb_is_local

    # KB lokal (yaml) hanya cadangan bila milik tenant ini — di host itu KB demo Voice Now.
    if not hybrid_rows and kb_is_local(tenant_id):
        rag_path = "fts_fallback"
        raw = _raw_search_kb(q, top_k * 4)
        hybrid_rows = [{"body": r.get("body_text"), "title": r.get("section"), "chunk_index": 0, "document_id": None, "score": 1.0 / (1 + i)} for i, r in enumerate(raw)]
    try:
        hybrid_rows = sorted(hybrid_rows, key=lambda x: float(x.get("score") or 0), reverse=True)
    except Exception:
        pass
    capped_rows, truncated = _apply_budget(hybrid_rows, evidence_tokens, top_k)
    # NR-10a: cap max_chars sungguhan — dulu hanya memotong baris terakhir bila
    # kelebihan < panjangnya, jadi 5×2000 char lolos utuh (prompt turn2 7,4k token
    # vs 2,2k tanpa sampah → TTFT & biaya naik). Isi per baris sampai total ≤ cap.
    # NR-22: jatah adil per baris — satu chunk menu panjang (SIGNATURE BOWLS 1735 char)
    # dulu menghabiskan anggaran sehingga "honey tempeh sama red rice" kehilangan chunk
    # PICK YOUR RICE BASE (sim: "Red Rice belum ada di catatan"), dan sisa potongan
    # 3 char ("Men") ikut terkirim. ponytail: rata, bukan bobot skor — ubah bila top-1 sering terpotong.
    _share = max(350, max_chars // max(1, len(capped_rows)))
    _kept: list[dict] = []
    _total = 0
    for r in capped_rows:
        body = r.get("body") or ""
        room = min(max_chars - _total, _share)
        if room < 120:
            truncated = True
            break
        if len(body) > room:
            r = dict(r)
            r["body"] = body[:room]
            truncated = True
        _kept.append(r)
        _total += len(r.get("body") or "")
    capped_rows = _kept
    results: list[dict] = []
    for r in capped_rows:
        body = r.get("body") or ""
        title = r.get("title") or r.get("section") or ""
        citation = {"title": title, "chunk_index": r.get("chunk_index", 0), "document_id": r.get("document_id")}
        results.append({"section": title or r.get("section") or "RAG", "pointer_line": str(r.get("chunk_index", "")), "snippet": body, "citation": citation, "score": r.get("score")})
    retrieved = len(hybrid_rows)
    dt_ms = (_time.monotonic() - t0) * 1000
    if _rag_path_out is not None:
        _rag_path_out.append(rag_path)
    return results, truncated, retrieved, ef, dt_ms


def _search_business_info(args: dict) -> dict:
    """Search the tenant knowledge base (no commercial funnel in the core)."""
    return _search_business_info_kb(args)


def _search_business_info_kb(args: dict) -> dict:
    from src.storage import init_db
    import logging as _log
    _logger = _log.getLogger(__name__)
    init_db()
    q = (args.get("query") or "").strip()
    if not q:
        return {"ok": True, "results": [], "truncated": False}
    raw_tk = args.get("top_k")
    try:
        top_k = int(raw_tk) if raw_tk is not None and str(raw_tk).strip() != "" else 5
    except Exception:
        top_k = 5
    # NR-22: skor RRF menu sangat datar (top-8 dalam 0,004) — chunk "PICK YOUR RICE BASE"
    # di peringkat 6 untuk "honey tempeh sama red rice" → minimal 8 baris, jatah char
    # dibagi rata di _hybrid_search (anggaran total tetap).
    top_k = max(8, min(10, top_k))
    raw_mc = args.get("max_chars")
    try:
        max_chars = int(raw_mc) if raw_mc is not None and str(raw_mc).strip() != "" else 3200
    except Exception:
        max_chars = 3200  # NR-10a: ±1,5 chunk (chunk 2000 char) — 1800 memotong chunk teratas (sim 6 Okt)
    max_chars = max(500, min(4000, max_chars))
    try:
        rag_threshold = int(os.environ.get("RAG_THRESHOLD_TOKENS", "10000") or "10000")
    except Exception:
        rag_threshold = 10000
    try:
        evidence_tokens = int(os.environ.get("RAG_EVIDENCE_TOKENS", "5000") or "5000")
    except Exception:
        evidence_tokens = 5000
    evidence_tokens = max(4000, min(6000, evidence_tokens))
    try:
        ef_search_default = int(os.environ.get("RAG_EF_SEARCH", "40") or "40")
    except Exception:
        ef_search_default = 40
    ef_search_default = max(10, min(500, ef_search_default))
    tenant_id = args.get("__tenant_id__") or args.get("_tenant_id")
    if not tenant_id:
        try:
            from src.call_context import tenant_id_var as _tvar

            tenant_id = _tvar.get()
            if tenant_id in ("unknown", "", None):
                tenant_id = None
        except Exception:
            tenant_id = None
    tenant_id = tenant_id or os.environ.get("TENANT_ID") or "00000000-0000-0000-0000-000000000000"
    tenant_id = str(tenant_id).strip() or "00000000-0000-0000-0000-000000000000"

    # Dokumen tenant dulu: fast-path (FTS yaml lokal) hanya untuk KB lokal milik
    # tenant ini yang belum punya dokumen. Host yang melayani preview tenant lain
    # tak boleh menjawab dari yaml-nya (KB demo Voice Now).
    # HUM-07: satu lookup ter-cache (TTL 300 dtk) menggantikan tiga panggilan
    # langsung per pencarian.
    local_kb, doc_tokens, token_count = _kb_lookup_cached(tenant_id)
    if not local_kb and not doc_tokens:
        # ONB-R1 observability: jalur senyap ini tak terlihat di journald (log
        # INFO src.tools tidak sampai), padahal inilah tanda tenant tanpa KB —
        # bukti retrieval yang dibutuhkan saat verifikasi funnel.
        print(f"[rag] empty tenant={str(tenant_id)[:8]} q_len={len(q)} (tenant tanpa dokumen KB & bukan KB lokal)", file=sys.stderr)
        return {"ok": True, "results": [], "truncated": False}
    pronouns = {"itu", "tersebut", "ini"}
    q_lower_words = set(q.lower().split())
    has_pronoun = bool(q_lower_words & pronouns) or any(p in q.lower() for p in pronouns)
    rewritten_q = q
    if has_pronoun:
        _logger.info("[rag] heuristic pronoun detected q_len=%d", len(q))
    # FASE-1.3: ambang kata dinaikkan 3 → 6 supaya cocok dengan kontrak yang
    # ditulis prompt sendiri ke model ("Param query 2-6 kata Bahasa Indonesia",
    # section TOOL). Dengan ambang 3, query khas LLM (5-6 kata) SELALU jatuh ke
    # hybrid: round-trip Supabase 180-300 ms (dipanggil dua kali saat recall
    # rendah) yang pada KB demo mengembalikan 0 baris, lalu tetap fallback ke
    # FTS lokal yang menjawab dalam ~1 ms.
    use_fast = local_kb and not doc_tokens and (token_count < rag_threshold) and (len(q.split()) <= 6) and (not has_pronoun)
    if rag_threshold == 0:
        use_fast = False
    if use_fast:
        capped, truncated, retrieved = _fast_path(q, top_k, max_chars, evidence_tokens)
        _logger.info("[rag] fast-path token_count=%s q_len=%d retrieved=%s used=%s budget=%s", token_count, len(q), retrieved, len(capped), evidence_tokens)
        print(f"[rag] fast-path tenant={str(tenant_id)[:8]} q_len={len(q)} token_count={token_count} retrieved={retrieved} used={len(capped)}", file=sys.stderr)
        return {"ok": True, "results": capped, "truncated": truncated, "rag_path": "fts_fallback"}
    _path_holder: list = []
    try:
        results, truncated, retrieved, ef, dt_ms = _hybrid_search(q, rewritten_q, tenant_id, top_k, max_chars, evidence_tokens, ef_search_default, _path_holder)
    except TypeError:
        # Fake _hybrid_search lama di test (tanpa param holder) — fallback
        # tanpa penanda; rag_path default "hybrid".
        results, truncated, retrieved, ef, dt_ms = _hybrid_search(q, rewritten_q, tenant_id, top_k, max_chars, evidence_tokens, ef_search_default)
    rag_path = _path_holder[0] if _path_holder else "hybrid"
    _logger.info("[rag] hybrid token_count=%s q_len=%d ef=%s retrieved=%s used=%s dt_ms=%.1f budget=%s truncated=%s", token_count, len(q), ef, retrieved, len(results), dt_ms, evidence_tokens, truncated)
    print(f"[rag] hybrid tenant={str(tenant_id)[:8]} q_len={len(q)} token_count={token_count} ef={ef} retrieved={retrieved} used={len(results)} dt_ms={dt_ms:.1f} mode=dense", file=sys.stderr)
    return {"ok": True, "results": results, "truncated": truncated, "rag_path": rag_path}


def navigate_browser(payload: dict) -> dict:
    target = payload.get("target")
    if isinstance(target, str) and target.strip():
        mapped = NAVIGATE_TARGETS.get(target.strip().lower())
        if mapped is None:
            return {"ok": False, "error": "target not allowed"}
        payload["url"] = mapped
    if isinstance(payload.get("url"), str):
        payload["url"] = _normalize_navigate_url(payload["url"])
    url = (payload.get("url") or "").strip()
    if not url:
        return {"ok": False, "error": "url not allowed"}
    if "://" in url or url.startswith("//"):
        return {"ok": False, "error": "url not allowed"}
    if "javascript:" in url.lower():
        return {"ok": False, "error": "url not allowed"}
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme or parsed.netloc:
        return {"ok": False, "error": "url not allowed"}
    decoded_path = urllib.parse.unquote(parsed.path or "/")
    if ".." in decoded_path.split("/"):
        return {"ok": False, "error": "url not allowed"}
    if _NAVIGATE_BLOCK.match(decoded_path):
        return {"ok": False, "error": "url not allowed"}
    if not _NAVIGATE_PATH_ALLOW.match(decoded_path):
        return {"ok": False, "error": "url not allowed"}
    # DEMO-FIX-404: slug use-case harus benar-benar ada di situs. Slug tak
    # dikenal dinormalisasi via sinonim (scafe/kafe/cafe→restoran, dst.);
    # tetap tak dikenal → ditolak (sebelumnya lolos dan menjadi 404 di web).
    m = re.match(r"^/use-case/([\w-]+)/?$", decoded_path)
    if m:
        canon = _canonical_use_case_slug(m.group(1))
        if canon is None:
            return {"ok": False, "error": "url not allowed"}
        if canon != m.group(1):
            payload["url"] = f"/use-case/{canon}"
            url = payload["url"]
    frag = parsed.fragment
    if frag and not _NAVIGATE_FRAG_ALLOW.match(frag):
        return {"ok": False, "error": "url not allowed"}
    return {"ok": True, "url": url}


# DEMO-V2: loss calculator = landing-page formula (web/app/(marketing)/page.tsx
# LossCalculator): lost = orders/week × value × 4. The ranges and the step match
# the slider so the spoken numbers equal the numbers on screen.
CALC_ORDERS_RANGE = (1, 30)
CALC_VALUE_RANGE = (100_000, 5_000_000)
CALC_VALUE_STEP = 50_000


def fill_calculator(payload: dict) -> dict:
    from src.prompts.tts import _int_to_words

    try:
        orders = int(round(float(payload.get("orders_per_week"))))
        value = int(round(float(payload.get("order_value"))))
    except (TypeError, ValueError):
        return {"ok": False, "error": "numbers are unclear: ask for missed orders per week and the value of one order"}
    if not (CALC_ORDERS_RANGE[0] <= orders <= CALC_ORDERS_RANGE[1]):
        return {"ok": False, "error": (
            "missed orders per week must be between 1 and 30; explain the range politely "
            "and ask for a number inside it, never say 'outside the calculator range'"
        )}
    value = int(round(value / CALC_VALUE_STEP)) * CALC_VALUE_STEP
    if not (CALC_VALUE_RANGE[0] <= value <= CALC_VALUE_RANGE[1]):
        return {"ok": False, "error": (
            "the value of one order must be between Rp100,000 and Rp5,000,000; explain the range politely "
            "and ask for a number inside it, never say 'outside the calculator range'"
        )}
    lost = orders * value * 4
    words = lambda n: _int_to_words(n) + " rupiah"  # noqa: E731
    instruksi = (
        f"The caller's calculator on screen is filled. Say the estimated loss: about {words(lost)} per month. "
        "Do not claim savings or compare it with a price; answer follow-up questions from the knowledge base and "
        "offer the relevant next step."
    )
    return {"ok": True, "orders_per_week": orders, "order_value": value, "lost": lost,
            "instruksi": instruksi}


# LANDING-V3-T2: hanya demo publik. Roleplay (agen = resepsionis bisnis penelepon)
# menghasilkan contoh ringkasan yang tampil di layar pengunjung lewat event
# tool_result; TIDAK menulis tiket, tidak menyimpan apa pun. Teks dipotong dan
# angka jumlah orang dijepit supaya kartu di layar tetap wajar.
_PREVIEW_TEXT_FIELDS = {"business_name": 60, "request": 60, "customer_name": 40, "when": 60, "notes": 120}


def preview_ticket(payload: dict) -> dict:
    slots: dict = {}
    for key, cap in _PREVIEW_TEXT_FIELDS.items():
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            slots[key] = " ".join(val.split())[:cap]
    if "request" not in slots:
        return {"ok": False, "error": "jenis permintaan belum jelas: tanyakan dulu apa yang ingin dipesan"}
    try:
        pax = int(payload.get("party_size")) if payload.get("party_size") not in (None, "") else None
    except (TypeError, ValueError):
        pax = None
    if pax is not None and 1 <= pax <= 500:
        slots["party_size"] = pax
    return {"ok": True, "slots": slots,
            "instruksi": ("Ringkasan sudah tampil di layar penelepon sebagai contoh yang masuk ke dashboard timnya. "
                          "Tutup roleplay: katakan tim bisnis yang mengonfirmasi, jangan mengonfirmasi ketersediaan, "
                          "lalu kembali sebagai resepsionis Voice Now dan simpulkan manfaatnya dalam satu kalimat.")}


TOOL_DISPATCH: dict[str, ToolFn] = {
    "check_availability": _wrap_with_timeout("check_availability", _check_availability),
    "find_tickets": _wrap_with_timeout("find_tickets", _find_tickets),
    "create_ticket": _wrap_with_timeout("create_ticket", _create_ticket),
    "update_ticket": _wrap_with_timeout("update_ticket", _update_ticket),
    "escalate": _wrap_with_timeout("escalate", _escalate),
    "search_business_info": _wrap_with_timeout("search_business_info", _search_business_info),
    "navigate_browser": _wrap_with_timeout("navigate_browser", navigate_browser),
    "fill_calculator": _wrap_with_timeout("fill_calculator", fill_calculator),
    "preview_ticket": _wrap_with_timeout("preview_ticket", preview_ticket),
}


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


# --- Schema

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
